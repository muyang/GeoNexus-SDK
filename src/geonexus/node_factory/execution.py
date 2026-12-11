"""Bounded execution of reviewed resource references using existing GeoMCP."""

from __future__ import annotations

import copy
import time
import uuid
from typing import Any

from geonexus_core.geocard.contracts import ResultManifest

from ..admission import NodeAnnouncement
from ..admission.models import digest, utcnow
from .factory import _validate


class GovernedExecutor:
    def __init__(
        self,
        service,
        *,
        reviewer,
        context_provider,
        client_factory,
        max_calls=10,
        deadline_seconds=60,
        artifact_sink=None,
    ):
        if not 1 <= max_calls <= 1000 or not 0 < deadline_seconds <= 3600:
            raise ValueError("Execution budget out of bounds")
        self.service, self.reviewer = service, reviewer
        self.context_provider, self.client_factory = context_provider, client_factory
        self.max_calls, self.deadline_seconds = max_calls, deadline_seconds
        self.artifact_sink = artifact_sink

    def run(self, steps: list[dict], *, synthetic: bool, accept=None):
        """Ordered DAG: only references to prior completed steps; never evaluate code.

        The host supplies authenticated access/budget/sovereignty decisions and
        a credential-resolving client factory. These are not HTTP body fields.
        """
        if not 1 <= len(steps) <= self.max_calls:
            raise ValueError("Plan exceeds call budget")
        names = [s.get("id") for s in steps]
        if any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
            raise ValueError("Plan step IDs must be nonempty and unique")
        results: dict[str, Any] = {}
        trace = []
        started = time.monotonic()

        def resolve(value):
            if isinstance(value, dict) and "$step" in value:
                if (
                    set(value) != {"$step", "path"}
                    or not isinstance(value["path"], list)
                    or len(value["path"]) > 32
                ):
                    raise ValueError("Invalid step reference")
                if value["$step"] not in results:
                    raise ValueError("Referenced step has not completed")
                current = results[value["$step"]]
                for key in value["path"]:
                    if isinstance(key, bool) or not isinstance(key, (str, int)):
                        raise ValueError("Invalid reference path")
                    current = current[key]
                return copy.deepcopy(current)
            if isinstance(value, dict):
                return {k: resolve(v) for k, v in value.items()}
            if isinstance(value, list):
                return [resolve(v) for v in value]
            return value

        for step in steps:
            if time.monotonic() - started >= self.deadline_seconds:
                raise TimeoutError("Plan dispatch deadline exceeded")
            snapshot = self.service.declaration(step["node_id"], self.reviewer)
            announcement = NodeAnnouncement.model_validate(snapshot["announcement"])
            if announcement.digest != step["manifest_digest"]:
                raise ValueError("Plan snapshot changed; re-plan and re-review")
            resource = next(
                r for r in announcement.resources if r.resource_id == step["resource_id"]
            )
            contexts = {
                r.resource_id: self.context_provider(step["node_id"], r.resource_id)
                for r in announcement.resources
            }
            decision = self.service.eligible(
                step["node_id"],
                resource.resource_id,
                announcement.digest,
                contexts[resource.resource_id],
                component_contexts=contexts,
            )
            if not decision.allowed:
                raise PermissionError("Execution denied: " + "; ".join(decision.reasons))
            if not resource.binding:
                raise ValueError("This executor requires an explicit tool binding")
            params = resolve(step.get("params", {}))
            _validate(resource.binding.input_schema, params)
            request_id = uuid.uuid4().hex
            # No fallback to an unrelated endpoint, default tool or anonymous credential.
            with self.client_factory(announcement.node) as client:
                client.expected_manifest_digest = announcement.digest
                result = client.execute(
                    resource.binding.tool,
                    geocards=[resource.resource_id],
                    params=params,
                    request_id=request_id,
                )
            if result.get("status") != "ok":
                raise ValueError("Resource did not complete successfully")
            output = result["outputs"]
            _validate(resource.binding.output_schema, output)
            if accept is not None and accept(resource, output) is not True:
                raise ValueError("Task result acceptance failed")
            results[step["id"]] = output
            record = {
                "step": step["id"],
                "node_id": step["node_id"],
                "card_id": resource.resource_id,
                "manifest_digest": announcement.digest,
                "resource_digest": resource.digest,
                "request_id": request_id,
                "input_digest": digest(params),
                "output_digest": digest(output),
            }
            trace.append(record)
        artifacts = self.artifact_sink(results) if self.artifact_sink else []
        manifest = ResultManifest(
            execution_id=uuid.uuid4().hex,
            status="succeeded",
            card_ids=[s["resource_id"] for s in steps],
            node_id="governed-orchestrator",
            synthetic=synthetic,
            created_at=utcnow(),
            artifacts=artifacts,
            provenance={"steps": trace, "scientific_validation": "unknown"},
        )
        return {"outputs": results, "result_manifest": manifest.model_dump(mode="json")}
