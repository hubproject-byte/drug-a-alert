"""Lightweight operational and model monitoring.

Two kinds of signal, exposed at GET /metrics:
- Service health: request counts, errors, latency per route.
- Model behaviour: number of predictions, alert rate, average likelihood.
  If the alert rate or average likelihood drifts far from what was seen at
  training time (stored in the model metadata), the model may need retraining.

In production these counters would be exported to Prometheus/Grafana or a
cloud monitoring service; the measurement points stay the same.
"""

from __future__ import annotations

import threading
from collections import defaultdict


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self.requests: dict[str, int] = defaultdict(int)
        self.errors: dict[str, int] = defaultdict(int)
        self.latency_ms_total: dict[str, float] = defaultdict(float)
        self.predictions = 0
        self.alerts = 0
        self.likelihood_sum = 0.0

    def record_request(self, route: str, status: int, latency_ms: float) -> None:
        with self._lock:
            self.requests[route] += 1
            self.latency_ms_total[route] += latency_ms
            if status >= 500:
                self.errors[route] += 1

    def record_predictions(self, likelihoods, alerts) -> None:
        with self._lock:
            self.predictions += len(likelihoods)
            self.alerts += int(sum(bool(a) for a in alerts))
            self.likelihood_sum += float(sum(likelihoods))

    def snapshot(self, training_reference: dict | None = None) -> dict:
        with self._lock:
            routes = {
                r: {
                    "requests": n,
                    "errors": self.errors.get(r, 0),
                    "avg_latency_ms": round(self.latency_ms_total[r] / n, 2),
                }
                for r, n in self.requests.items()
            }
            model = {
                "predictions": self.predictions,
                "alert_rate": round(self.alerts / self.predictions, 4) if self.predictions else None,
                "avg_likelihood": round(self.likelihood_sum / self.predictions, 4) if self.predictions else None,
            }
        if training_reference:
            model["training_reference"] = training_reference
        return {"routes": routes, "model": model}
