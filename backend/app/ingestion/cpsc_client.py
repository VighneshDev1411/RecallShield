import asyncio
import logging
import random
import time
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode

import httpx
import orjson

from app.config import Settings

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class CpscSourceError(RuntimeError):
    def __init__(self, message: str, *, url: str, status: int | None = None) -> None:
        super().__init__(message)
        self.url = url
        self.status = status


@dataclass(frozen=True, slots=True)
class CpscWindowResponse:
    url: str
    start: date
    end: date
    raw_bytes: bytes
    records: list[dict[str, Any]]


def window_url(base: str, start: date, end: date, date_field: str = "RecallDate") -> str:
    query = urlencode({"format": "json", f"{date_field}Start": start.isoformat(), f"{date_field}End": end.isoformat()})
    return f"{base}?{query}"


def recall_id_url(base: str, recall_id: str) -> str:
    return f"{base}?{urlencode({'format': 'json', 'RecallID': recall_id})}"


class CpscClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.external_read_timeout_s, connect=settings.external_connect_timeout_s),
            headers={"User-Agent": "RecallShield-academic-prototype/0.1", "Accept": "application/json"},
            follow_redirects=False,
            transport=transport,
        )
        self._last_request_at = 0.0
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> "CpscClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def _pace(self) -> None:
        async with self._lock:
            wait = self._settings.cpsc_min_request_interval_s - (time.monotonic() - self._last_request_at)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request_at = time.monotonic()

    async def fetch_json(self, url: str) -> tuple[bytes, list[dict[str, Any]]]:
        attempts = self._settings.external_max_retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            await self._pace()
            try:
                response = await self._client.get(url)
            except httpx.TransportError as error:
                last_error = error
                await asyncio.sleep(self._backoff(attempt))
                continue
            if response.status_code in RETRYABLE_STATUS and attempt < attempts - 1:
                delay = self._retry_after(response) or self._backoff(attempt)
                logger.warning("cpsc_retry", extra={"status": response.status_code, "delay_s": delay})
                await asyncio.sleep(delay)
                continue
            if response.status_code != 200:
                raise CpscSourceError(
                    f"CPSC responded with HTTP {response.status_code}", url=url, status=response.status_code
                )
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type:
                raise CpscSourceError(f"Unexpected content type {content_type!r}", url=url, status=200)
            raw = response.content
            try:
                parsed = orjson.loads(raw)
            except orjson.JSONDecodeError as error:
                raise CpscSourceError(f"Malformed JSON: {error}", url=url, status=200) from error
            if not isinstance(parsed, list):
                raise CpscSourceError("Expected a JSON array of recall records", url=url, status=200)
            return raw, parsed
        raise CpscSourceError(f"CPSC request failed after {attempts} attempts: {last_error}", url=url)

    async def fetch_window(self, start: date, end: date, date_field: str = "RecallDate") -> CpscWindowResponse:
        url = window_url(self._settings.cpsc_api_base, start, end, date_field)
        raw, records = await self.fetch_json(url)
        return CpscWindowResponse(url=url, start=start, end=end, raw_bytes=raw, records=records)

    async def fetch_recall_id(self, recall_id: str) -> tuple[str, bytes, list[dict[str, Any]]]:
        url = recall_id_url(self._settings.cpsc_api_base, recall_id)
        raw, records = await self.fetch_json(url)
        return url, raw, records

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(30.0, 2.0 ** (attempt + 1)) + random.uniform(0, 0.5)

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        header = response.headers.get("retry-after")
        if header is None:
            return None
        try:
            return min(120.0, max(0.0, float(header)))
        except ValueError:
            return None
