import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, TypeVar

import numpy as np
from PIL import Image

from app.config import Settings
from app.embeddings.encoders import (
    BgeDenseEncoder,
    Bm25SparseEncoder,
    ClipVisionEncoder,
    DenseEncoder,
    EncoderInfo,
    SparseEncoder,
    SparseVector,
    VisionEncoder,
    configure_model_cache,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")


class EncoderUnavailable(RuntimeError):
    def __init__(self, channel: str, reason: str) -> None:
        super().__init__(f"{channel} encoder unavailable: {reason}")
        self.channel = channel
        self.reason = reason


class EncoderOverloaded(RuntimeError):
    pass


@dataclass(slots=True)
class EncoderSlot:
    channel: str
    encoder: Any = None
    error: str | None = None
    loaded: bool = False
    failures: int = 0

    def require(self) -> Any:
        if not self.loaded or self.encoder is None:
            raise EncoderUnavailable(self.channel, self.error or "not loaded")
        return self.encoder


@dataclass(slots=True)
class EncoderRuntime:
    settings: Settings
    dense: EncoderSlot = field(default_factory=lambda: EncoderSlot("dense"))
    sparse: EncoderSlot = field(default_factory=lambda: EncoderSlot("sparse"))
    vision: EncoderSlot = field(default_factory=lambda: EncoderSlot("vision"))
    _executor: ThreadPoolExecutor | None = None
    _in_flight: int = 0

    @classmethod
    def with_encoders(
        cls,
        settings: Settings,
        dense: DenseEncoder | None,
        sparse: SparseEncoder | None,
        vision: VisionEncoder | None,
    ) -> "EncoderRuntime":
        runtime = cls(settings=settings)
        for slot, encoder in ((runtime.dense, dense), (runtime.sparse, sparse), (runtime.vision, vision)):
            if encoder is not None:
                slot.encoder = encoder
                slot.loaded = True
            else:
                slot.error = "not configured"
        return runtime

    @property
    def executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=self.settings.encoder_workers, thread_name_prefix="encoder")
        return self._executor

    def load_all(self, channels: Sequence[str] = ("dense", "sparse", "vision")) -> None:
        configure_model_cache(self.settings)
        try:
            import torch

            torch.set_num_threads(max(1, self.settings.encoder_workers))
        except Exception as error:
            logger.warning("torch_thread_config_failed", extra={"error": str(error)})
        factories: dict[str, tuple[EncoderSlot, Callable[[Settings], Any]]] = {
            "dense": (self.dense, BgeDenseEncoder),
            "sparse": (self.sparse, Bm25SparseEncoder),
            "vision": (self.vision, ClipVisionEncoder),
        }
        for channel in channels:
            slot, factory = factories[channel]
            if slot.loaded:
                continue
            try:
                slot.encoder = factory(self.settings)
                slot.loaded = True
                slot.error = None
            except Exception as error:
                slot.error = f"{type(error).__name__}: {error}"
                logger.exception("encoder_load_failed", extra={"channel": channel})

    async def load_all_async(self, channels: Sequence[str] = ("dense", "sparse", "vision")) -> None:
        await asyncio.get_running_loop().run_in_executor(None, self.load_all, channels)

    async def _run(self, slot: EncoderSlot, function: Callable[[Any], T]) -> T:
        encoder = slot.require()
        limit = self.settings.encoder_workers + self.settings.encoder_queue_limit
        if self._in_flight >= limit:
            raise EncoderOverloaded("Encoder queue is full; retry shortly")
        self._in_flight += 1
        try:
            return await asyncio.get_running_loop().run_in_executor(self.executor, function, encoder)
        except EncoderOverloaded:
            raise
        except Exception as error:
            slot.failures += 1
            raise EncoderUnavailable(slot.channel, f"{type(error).__name__}: {error}") from error
        finally:
            self._in_flight -= 1

    async def dense_query(self, text: str) -> np.ndarray:
        return (await self._run(self.dense, lambda e: e.encode_queries([text])))[0]

    async def dense_documents(self, texts: Sequence[str]) -> np.ndarray:
        return await self._run(self.dense, lambda e: e.encode_documents(list(texts)))

    async def sparse_query(self, text: str) -> SparseVector:
        return (await self._run(self.sparse, lambda e: e.encode_queries([text])))[0]

    async def sparse_documents(self, texts: Sequence[str]) -> list[SparseVector]:
        return await self._run(self.sparse, lambda e: e.encode_documents(list(texts)))

    async def image_vectors(self, images: Sequence[Image.Image]) -> np.ndarray:
        return await self._run(self.vision, lambda e: e.encode_images(list(images)))

    async def clip_text(self, texts: Sequence[str]) -> np.ndarray:
        return await self._run(self.vision, lambda e: e.encode_texts(list(texts)))

    async def warm_up(self) -> dict[str, float]:
        timings: dict[str, float] = {}
        probes: list[tuple[str, Callable[[], Awaitable[Any]]]] = [
            ("dense", lambda: self.dense_query("warm up query")),
            ("sparse", lambda: self.sparse_query("warm up query")),
            ("vision", lambda: self.image_vectors([Image.new("RGB", (32, 32), (128, 128, 128))])),
        ]
        for channel, probe in probes:
            slot = getattr(self, channel)
            if not slot.loaded:
                continue
            started = time.perf_counter()
            try:
                await probe()
            except Exception as error:
                logger.warning("encoder_warm_up_failed", extra={"channel": channel, "error": str(error)})
                continue
            timings[channel] = round((time.perf_counter() - started) * 1000, 1)
        return timings

    def infos(self) -> dict[str, EncoderInfo | None]:
        return {
            slot.channel: slot.encoder.info if slot.loaded and slot.encoder is not None else None
            for slot in (self.dense, self.sparse, self.vision)
        }

    def status(self) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for slot in (self.dense, self.sparse, self.vision):
            info = slot.encoder.info if slot.loaded and slot.encoder is not None else None
            result[slot.channel] = {
                "loaded": slot.loaded,
                "error": slot.error,
                "failures": slot.failures,
                "model": info.name if info else None,
                "revision": info.revision if info else None,
            }
        return result

    def shutdown(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._executor = None
