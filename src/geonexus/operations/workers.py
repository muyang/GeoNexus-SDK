"""Opt-in bounded operational workers. Configured endpoints only, never request URLs."""

from __future__ import annotations

import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

from ..admission.models import Principal
from .federation import signed
from .probes import protocol_probe


class AuditWorker:
    """Authorized independent local inspector: health/protocol/bindings only.

    Resource execution, license, and scientific checks need separately authorized
    reviewers and methods; this worker cannot manufacture those attestations.
    """

    def __init__(
        self,
        service,
        *,
        reviewer,
        private_key,
        endpoints,
        tools=None,
        credentials=None,
        interval=60,
        batch_size=4,
    ):
        self.service, self.reviewer, self.key = service, reviewer, private_key
        self.endpoints = dict(endpoints)
        self.tools = dict(tools or {})
        self.credentials = credentials
        self.interval, self.batch_size = interval, min(4, max(1, batch_size))
        self.next_at, self.failures, self.errors = {}, {}, {}

    def tick(self):
        now = time.monotonic()
        candidates = [n for n in self.endpoints if now >= self.next_at.get(n, 0)]
        # oldest/never checked first; jitter prevents simultaneous retry storms.
        candidates.sort(key=lambda n: self.next_at.get(n, 0))
        with ThreadPoolExecutor(max_workers=self.batch_size) as pool:
            list(pool.map(self._check, candidates[: self.batch_size]))

    def _check(self, node):
        challenge = None
        try:
            challenge = self.service.challenge(
                node,
                reviewer=self.reviewer,
                actor=Principal(
                    subject="local-audit-scheduler", scopes=frozenset({"operations:audit"})
                ),
            )
            headers = self.credentials(node) if self.credentials else None
            try:
                layers = protocol_probe(
                    self.endpoints[node], expected_tools=self.tools.get(node, ()), headers=headers
                )
                outcome = "pass" if all(layers.values()) else "fail"
            except Exception:
                layers, outcome = {"transport": False, "protocol": False, "bindings": False}, "fail"
            payload = {
                **challenge,
                "issued_at": self.service.clock(),
                "outcome": outcome,
                "evidence_digest": self.service.record_probe_evidence(layers),
            }
            self.service.receipt(
                signed(payload, self.key),
                Principal(subject=self.reviewer, scopes=frozenset({"operations:report"})),
            )
            self.errors.pop(node, None)
            self.failures[node] = 0 if outcome == "pass" else self.failures.get(node, 0) + 1
        except Exception as exc:
            self.errors[node] = type(
                exc
            ).__name__  # no endpoint payloads, credentials or arbitrary exception strings
            self.failures[node] = self.failures.get(node, 0) + 1
        failures = self.failures.get(node, 0)
        delay = self.interval if not failures else min(300, 15 * 2 ** min(failures - 1, 5))
        self.next_at[node] = time.monotonic() + delay * random.uniform(0.8, 1.2)


class RegistrySubscriptions:
    def __init__(self, service, peers, *, transport=None, interval=60):
        """peers: host-enrolled {registry_id:{url, api_key}}; no dynamic URL discovery."""
        from ..admission.models import endpoint_url

        self.service = service
        self.peers = {k: {**v, "url": endpoint_url(v["url"])} for k, v in peers.items()}
        if not set(peers).issubset(service.peer_keys):
            raise ValueError("Pin each peer signing key before subscribing")
        self.transport, self.interval = transport, interval
        self.next_at, self.failures, self.errors = {}, {}, {}

    def pull(self, origin):
        import httpx

        peer = self.peers[origin]
        with self.service.db() as db:
            row = db.execute("SELECT seq FROM op_cursors WHERE origin=?", (origin,)).fetchone()
        after = row["seq"] if row else 0
        with (
            httpx.Client(
                transport=self.transport, trust_env=False, follow_redirects=False, timeout=5
            ) as client,
            client.stream(
                "GET",
                peer["url"] + "/operations/changes",
                params={"after": after, "limit": 100},
                headers={"X-API-Key": peer["api_key"]},
            ) as response,
        ):
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > 1024 * 1024:
                    raise ValueError("Federation batch exceeds 1 MiB")
        return self.service.consume(
            origin,
            json.loads(data),
            Principal(
                subject="registry:" + self.service.registry_id,
                scopes=frozenset({"operations:sync"}),
            ),
        )

    def tick(self):
        def pull_one(origin):
            try:
                self.pull(origin)
                self.failures[origin] = 0
                self.errors.pop(origin, None)
            except Exception as exc:
                self.failures[origin] = self.failures.get(origin, 0) + 1
                self.errors[origin] = type(exc).__name__
            delay = (
                self.interval
                if not self.failures.get(origin)
                else min(300, 15 * 2 ** min(self.failures[origin] - 1, 5))
            )
            self.next_at[origin] = time.monotonic() + delay * random.uniform(0.8, 1.2)

        due = [o for o in self.peers if time.monotonic() >= self.next_at.get(o, 0)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(pull_one, due[:4]))


class LeaseReporter:
    """Owner-side self reporting. Explicit current manifest/status, never independent proof.

    Sequence is reserved durably before sending; retries may skip a sequence but cannot
    reuse one after a crash. Hosting scheduler calls tick; no thread starts on import.
    """

    def __init__(
        self,
        ledger,
        *,
        registry_url,
        node_id,
        api_key,
        manifest_digest,
        status,
        transport=None,
        interval=60,
    ):
        from ..admission.models import endpoint_url

        self.ledger, self.url = ledger, endpoint_url(registry_url)
        self.node, self.key = node_id, api_key
        self.manifest_digest, self.status = manifest_digest, status
        self.transport, self.interval = transport, max(15, min(120, interval))
        self.next_at, self.error = 0, None
        with ledger.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS lease_sequences(registry TEXT,node TEXT,seq INTEGER NOT NULL,PRIMARY KEY(registry,node))"
            )

    def tick(self):
        if time.monotonic() < self.next_at:
            return
        from urllib.parse import quote

        import httpx

        try:
            digest = self.manifest_digest()
            status = self.status()
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or status not in {"available", "degraded", "unavailable"}
            ):
                raise ValueError("Current owner declaration/status required")
            with self.ledger.db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT seq FROM lease_sequences WHERE registry=? AND node=?",
                    (self.url, self.node),
                ).fetchone()
                sequence = (row["seq"] if row else 0) + 1
                db.execute(
                    "INSERT OR REPLACE INTO lease_sequences VALUES (?,?,?)",
                    (self.url, self.node, sequence),
                )
            now = time.time()
            with httpx.Client(
                transport=self.transport, trust_env=False, follow_redirects=False, timeout=5
            ) as client:
                response = client.post(
                    self.url + "/operations/nodes/" + quote(self.node, safe="") + "/heartbeat",
                    headers={"X-API-Key": self.key},
                    json={
                        "manifest_digest": digest,
                        "sequence": sequence,
                        "issued_at": now,
                        "expires_at": now + min(300, self.interval * 3),
                        "status": status,
                    },
                )
                response.raise_for_status()
                if response.json().get("accepted") is not True:
                    raise ValueError("Self report was not accepted")
            self.error = None
        except Exception as error:
            self.error = type(error).__name__
        self.next_at = time.monotonic() + self.interval * random.uniform(0.8, 1.2)
