"""Bounded background observations. Self reports are deliberately not independent proof."""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class NodeObservation:
    status: str = "unverified"
    observed_at: str | None = None
    expires_at: str | None = None
    latency_ms: float | None = None
    consecutive_failures: int = 0
    source: str = "local"
    layers: dict | None = None


def protocol_probe(url, timeout=2, expected_tools=(), *, headers=None):
    """No execution: transport + geo.health + advertised promised bindings.

    Caller authorizes node endpoint; no crawling or arbitrary data downloads.
    Empty skills alone are legal for data/catalog/capacity nodes.
    """
    import httpx

    with httpx.Client(
        timeout=timeout, follow_redirects=False, trust_env=False, headers=headers
    ) as client:
        response = client.get(url.rstrip("/") + "/health")
        response.raise_for_status()
        layers = {"transport": response.json().get("status") == "ok"}
        results = {}
        for method in ["geo.health", "geo.capabilities"]:
            value = client.post(
                url.rstrip("/") + "/geomcp",
                json={"jsonrpc": "2.0", "id": method, "method": method, "params": {}},
            )
            value.raise_for_status()
            payload = value.json()
            if (
                payload.get("id") != method
                or payload.get("error")
                or not isinstance(payload.get("result"), dict)
            ):
                raise ValueError("Invalid protocol response")
            results[method] = payload["result"]
        layers["protocol"] = results["geo.health"].get("status") == "ok"
        caps = results["geo.capabilities"]
        names = {
            x if isinstance(x, str) else x.get("name")
            for x in [*caps.get("skills", []), *caps.get("tools", [])]
        }
        layers["bindings"] = set(expected_tools).issubset(names)
        return layers


class ProbeManager:
    def __init__(self, *, workers=4, ttl=60, probe=None, clock=time.monotonic, audit_budget=60):
        self.ttl, self.clock = ttl, clock
        self.probe = probe or protocol_probe
        self.workers, self.audit_budget = workers, audit_budget
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="geonexus-probe")
        self.lock = threading.RLock()
        self.entries, self.pending, self.next_at = {}, set(), {}
        self.round_started, self.spent = self.clock(), 0
        self._closed = False

    def snapshot(self, url):
        with self.lock:
            value = self.entries.get(url)
            if not value:
                return asdict(NodeObservation())
            expiry, observation = value
            result = asdict(observation)
            if self.clock() >= expiry:
                result["status"] = "unverified"
            return result

    def refresh(self, urls):
        """Nonblocking, bounded queue and per-minute request budget; never wait on I/O."""
        with self.lock:
            now = self.clock()
            if now - self.round_started >= 60:
                self.round_started, self.spent = now, 0
            for url in urls:
                if (
                    self._closed
                    or len(self.pending) >= self.workers
                    or self.spent >= self.audit_budget
                ):
                    break
                if url in self.pending or now < self.next_at.get(url, 0):
                    continue
                self.pending.add(url)
                self.spent += 1
                self.pool.submit(self._check, url)

    def _check(self, url):
        began = self.clock()
        try:
            layers = self.probe(url)
            status = "available" if all(layers.values()) else "degraded"
        except Exception:
            layers, status = (
                {"transport": False, "protocol": False, "bindings": False},
                "unavailable",
            )
        now = self.clock()
        stamp = datetime.now(timezone.utc)
        from datetime import timedelta

        with self.lock:
            prior = self.entries.get(url)
            failures = (
                0 if status == "available" else (prior[1].consecutive_failures if prior else 0) + 1
            )
            delay = (
                self.ttl
                if not failures
                else min(300, 15 * 2 ** min(failures - 1, 5)) * random.uniform(0.8, 1.2)
            )
            observation = NodeObservation(
                status,
                stamp.isoformat(),
                (stamp + timedelta(seconds=self.ttl)).isoformat(),
                max(0, (now - began) * 1000),
                failures,
                layers=layers,
            )
            self.entries[url] = (now + self.ttl, observation)
            self.next_at[url] = now + delay
            self.pending.discard(url)

    def close(self):
        with self.lock:
            self._closed = True
        self.pool.shutdown(wait=True, cancel_futures=True)
