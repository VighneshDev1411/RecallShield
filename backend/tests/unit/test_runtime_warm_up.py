import asyncio
from typing import Any, cast

import numpy as np

from app.config import Settings
from app.embeddings.runtime import EncoderRuntime


class CountingDense:
    def __init__(self) -> None:
        self.calls = 0

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        self.calls += 1
        return np.ones((len(texts), 4), dtype=np.float32)


class FailingSparse:
    def encode_queries(self, texts: list[str]) -> Any:
        raise RuntimeError("boom")


def test_warm_up_runs_loaded_encoders_and_skips_missing() -> None:
    dense = CountingDense()
    runtime = EncoderRuntime.with_encoders(Settings(), cast(Any, dense), None, None)
    try:
        timings = asyncio.run(runtime.warm_up())
    finally:
        runtime.shutdown()
    assert dense.calls == 1
    assert set(timings) == {"dense"}
    assert timings["dense"] >= 0


def test_warm_up_failure_is_not_fatal() -> None:
    runtime = EncoderRuntime.with_encoders(Settings(), None, cast(Any, FailingSparse()), None)
    try:
        timings = asyncio.run(runtime.warm_up())
    finally:
        runtime.shutdown()
    assert timings == {}
    assert runtime.sparse.failures == 1
