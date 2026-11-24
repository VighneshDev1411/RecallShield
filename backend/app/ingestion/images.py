import asyncio
import ipaddress
import logging
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import Settings
from app.embeddings.image_input import ImageRejected, PreparedImage, prepare_image
from app.ingestion.parser import safe_image_url
from app.ingestion.snapshot import atomic_write_bytes

logger = logging.getLogger(__name__)
MAX_REDIRECTS = 3


class ImageFetchError(RuntimeError):
    def __init__(self, code: str, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.transient = transient


@dataclass(frozen=True, slots=True)
class FetchedImage:
    prepared: PreparedImage
    local_ref: str


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


async def assert_public_host(host: str) -> None:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ImageFetchError("dns_failure", f"Could not resolve {host}", transient=True) from error
    addresses = {str(info[4][0]) for info in infos}
    if not addresses or not all(is_public_address(address) for address in addresses):
        raise ImageFetchError("private_address", f"Host {host} resolves to a non-public address")


class OfficialImageFetcher:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.external_read_timeout_s, connect=settings.external_connect_timeout_s),
            follow_redirects=False,
            headers={"User-Agent": "RecallShield-academic-prototype/0.1"},
            transport=transport,
        )
        self._resolve_hosts = transport is None

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch(self, url: str) -> FetchedImage:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            safe = safe_image_url(current)
            if safe is None:
                raise ImageFetchError("disallowed_url", f"Image URL is not an allowed HTTPS CPSC host: {current}")
            if self._resolve_hosts:
                await assert_public_host(urlsplit(safe).hostname or "")
            try:
                async with self._client.stream("GET", safe) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise ImageFetchError("bad_redirect", "Redirect without location")
                        current = urljoin(safe, location)
                        continue
                    if response.status_code in (429, 500, 502, 503, 504):
                        raise ImageFetchError("http_retryable", f"HTTP {response.status_code}", transient=True)
                    if response.status_code != 200:
                        raise ImageFetchError("http_error", f"HTTP {response.status_code}")
                    data = await self._read_limited(response)
            except httpx.TransportError as error:
                raise ImageFetchError("transport_error", str(error), transient=True) from error
            try:
                prepared = prepare_image(
                    data,
                    max_bytes=self._settings.max_upload_bytes,
                    max_megapixels=self._settings.max_image_megapixels,
                )
            except ImageRejected as error:
                raise ImageFetchError(error.code, str(error)) from error
            local_ref = self.store(prepared, data)
            return FetchedImage(prepared=prepared, local_ref=local_ref)
        raise ImageFetchError("too_many_redirects", "Too many redirects")

    async def _read_limited(self, response: httpx.Response) -> bytes:
        limit = self._settings.max_upload_bytes
        declared = response.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise ImageFetchError("too_large", "Image exceeds size limit")
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > limit:
                raise ImageFetchError("too_large", "Image exceeds size limit")
            chunks.append(chunk)
        return b"".join(chunks)

    def store(self, prepared: PreparedImage, original: bytes) -> str:
        relative = Path(prepared.sha256[:2]) / f"{prepared.sha256}.{prepared.extension}"
        target = self._settings.image_dir / relative
        if not target.exists():
            atomic_write_bytes(target, original)
        return str(relative)
