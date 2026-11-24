import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(slots=True)
class MetricsRegistry:
    window: int = 1000
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _counters: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    _latencies: dict[str, deque[float]] = field(default_factory=dict)

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] += amount

    def observe(self, name: str, value_ms: float) -> None:
        with self._lock:
            self._latencies.setdefault(name, deque(maxlen=self.window)).append(value_ms)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            latencies = {}
            for name, values in self._latencies.items():
                if not values:
                    continue
                array = np.asarray(values)
                latencies[name] = {
                    "count": len(values),
                    "p50_ms": round(float(np.percentile(array, 50)), 2),
                    "p95_ms": round(float(np.percentile(array, 95)), 2),
                }
            return {"counters": dict(self._counters), "latency_window": latencies}


METRICS = MetricsRegistry()
