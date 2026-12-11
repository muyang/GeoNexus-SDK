"""Compile existing resources into an authenticated, contract-checked GeoNode."""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import marshal
import os
import re
import subprocess
import sys
import threading
from contextlib import suppress
from datetime import timedelta
from pathlib import Path
from typing import Any

import jsonschema

from ..admission import NodeAnnouncement, ResourceDeclaration, ToolBinding
from ..admission.models import digest, utcnow
from ..geocard import GeoCard
from geonexus_core.geomcp.protocol import INVALID_PARAMS, GeoMCPProtocolError

from ..geomcp.server import GeoMCPServer
from ..geonode import GeoNode
from .models import Inventory, ResourceSpec

OBJECT = {"type": "object", "properties": {}, "additionalProperties": False}


def callable_code_digest(handler):
    """Snapshot Python code and callable closures without executing it.

    Mutable state, imported dependencies and remote implementations are not attested.
    """
    seen, pieces = set(), []

    def collect(function, depth=0):
        if id(function) in seen or depth > 8:
            return
        seen.add(id(function))
        code = getattr(function, "__code__", None)
        if code is not None:
            pieces.append(hashlib.sha256(marshal.dumps(code)).hexdigest())
        for cell in getattr(function, "__closure__", None) or ():
            with suppress(ValueError):
                value = cell.cell_contents
                if callable(value):
                    collect(value, depth + 1)

    collect(handler)
    return digest(pieces) if pieces else None


def bounded_file(root: Path, path: str, limit: int) -> bytes:
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise ValueError("Data path is outside the approved root or missing")
    with resolved.open("rb") as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise ValueError("Data exceeds configured byte budget")
    return value


def local_capacity():
    memory = None
    with suppress(ValueError, OSError, AttributeError):
        memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
    if memory is None and sys.platform == "darwin":
        with suppress(ValueError, OSError, subprocess.TimeoutExpired):
            output = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if output.returncode == 0:
                memory = int(output.stdout.strip()) / 2**30
    return {
        "cpu_cores": os.cpu_count(),
        "memory_gib": memory,
        "gpu_count": None,
        "basis": "local_inspection_not_independent_attestation",
        "live_free_capacity": "unknown",
    }


class FactoryNode:
    """No plugin autoload, shell commands, network discovery or implicit approval."""

    def __init__(
        self,
        inventory: Inventory,
        *,
        api_key: str | None = None,
        handlers=None,
        credentials=None,
        governance=None,
        api_key_principals=None,
    ):
        if not api_key and not api_key_principals:
            raise ValueError("An execution credential is required")
        self.inventory = Inventory.model_validate_json(inventory.model_dump_json())
        if any(r.adapter == "local-compute" for r in self.inventory.resources):
            observed = local_capacity()
            missing = {
                k: observed[k]
                for k in ("cpu_cores", "memory_gib")
                if getattr(self.inventory.node.capacity, k) is None and observed[k]
            }
            capacity = self.inventory.node.capacity.model_copy(update=missing)
            self.inventory = self.inventory.model_copy(
                update={"node": self.inventory.node.model_copy(update={"capacity": capacity})}
            )
        self._handlers = dict(handlers or {})
        self._credentials = credentials
        self._slots = threading.BoundedSemaphore(inventory.max_concurrency)
        self._root = Path(inventory.resource_root).resolve()
        self.node = GeoNode(name=inventory.node.name, enable_plugins=False)
        self.node.server = _BoundedServer(
            name=inventory.node.name,
            engine=self.node.runtime,
            geocard_registry=self.node.geocard_registry,
            skill_registry=self.node.skill_registry,
            artifact_roots=[],
            api_key_principals=api_key_principals,
        )
        if governance is not None:
            self.node.server.configure_extension("operations", governance=governance)
        if api_key:
            self.node.server.api_keys.add(api_key)
        if governance is not None:
            self.node.runtime.credential_resolver = governance.credentials
        # Never expose the owner's entire working directory via the legacy artifact route.
        self.node.server.artifact_roots = []
        self._resources: list[ResourceDeclaration] = []
        self._calls: dict[str, Any] = {}
        self._limits: dict[str, Any] = {}
        self._lock = threading.Lock()
        for spec in self.inventory.resources:
            self._register(spec)
        if any(r.card["type"] == "model" and r.binding for r in self._resources):
            self.node.server.model_backend = _FactoryModels(self)

    def _register(self, spec: ResourceSpec):
        card = {
            "geocard_version": "1.0",
            "id": spec.resource_id,
            "type": spec.kind,
            "name": spec.name,
            "description": spec.description,
            "compliance": {"sensitivity": spec.visibility},
            "provenance": {},
            **copy.deepcopy(spec.metadata),
        }
        for key in ("provider", "source"):
            if getattr(spec, key):
                card["provenance"][key] = getattr(spec, key)
        if spec.license:
            card["license"] = spec.license
        profile = "catalog/1"
        schema_in, schema_out = spec.input_schema, spec.output_schema
        handler = None
        artifact_digest = None
        if spec.adapter in {"geojson", "csv"}:
            assert spec.path is not None
            resource_path = spec.path
            data = bounded_file(self._root, resource_path, self.inventory.max_file_bytes)
            artifact_digest = hashlib.sha256(data).hexdigest()
            parsed = self._parse(spec, data)
            profile = "geojson/1" if spec.adapter == "geojson" else "table/1"
            schema_in = OBJECT
            schema_out = {
                "type": "object",
                "required": ["data", "sha256", "media_type"],
                "properties": {
                    "data": {"type": "object"},
                    "sha256": {"const": artifact_digest},
                    "media_type": {"type": "string"},
                },
            }

            def read(params, context):
                current = bounded_file(self._root, resource_path, self.inventory.max_file_bytes)
                if hashlib.sha256(current).hexdigest() != artifact_digest:
                    raise ValueError("Data changed; rebuild and re-review the new snapshot")
                return {
                    "data": self._parse(spec, current),
                    "sha256": artifact_digest,
                    "media_type": "application/geo+json"
                    if spec.adapter == "geojson"
                    else "application/json",
                }

            handler = read
            if spec.adapter == "csv":
                card["x-geonexus"] = {"columns": parsed["columns"]}
        elif spec.adapter == "local-compute":
            capacity = local_capacity()
            card["runtime"] = {}
            if capacity["cpu_cores"]:
                card["runtime"]["cpu"] = capacity["cpu_cores"]
            if capacity["memory_gib"]:
                card["runtime"]["memory"] = f"{capacity['memory_gib']:.6f}Gi"
            # A capacity card is not an arbitrary remote-code execution service.
            card["x-geonexus"] = {"capacity_observation": capacity}
        elif spec.adapter == "python":
            if spec.handler not in self._handlers or not callable(self._handlers[spec.handler]):
                raise ValueError("Handler is not registered by the trusted embedding application")
            handler = self._handlers[spec.handler]
            implementation = callable_code_digest(handler)
            card["x-geonexus"] = {
                "python_code_digest": implementation,
                "dependency_and_state_attestation": "unknown",
            }
            original_handler = handler

            def check_implementation(params, context):
                if callable_code_digest(original_handler) != implementation:
                    raise ValueError("Handler code changed; rebuild and re-review")
                return original_handler(params, context)

            handler = check_implementation
            profile = "callable/1"
        elif spec.adapter == "http-json":
            handler = self._http_handler(spec)
            profile = "http-json/1"
        if handler is not None:
            assert schema_in is not None and schema_out is not None
            if (
                schema_in is None
                or schema_out is None
                or schema_in.get("type") != "object"
                or schema_out.get("type") != "object"
            ):
                raise ValueError("Runnable resources require object input and output contracts")
            card["access"] = {
                "protocol": "geomcp",
                "endpoint": self.inventory.node.endpoint + "/geomcp",
                "auth": "apikey",
            }
        extension = card.setdefault("x-geonexus", {})
        extension.update(
            profile=profile,
            adapter_config_digest=digest(spec),
            version_kind="provider_release" if spec.version else "metadata_snapshot",
        )
        if artifact_digest:
            extension["artifact_sha256"] = artifact_digest
            extension["content_digest"] = digest(parsed)
        # Missing release identity stays explicit, even though snapshots have local hashes.
        version = spec.version or "snapshot-" + digest(card)
        binding = None
        if handler is not None:
            assert schema_in is not None and schema_out is not None
            alias = (
                spec.resource_id
                if re.fullmatch(r"[A-Za-z0-9._-]{1,54}", spec.resource_id)
                else digest(spec.resource_id)[:24]
            )
            binding = ToolBinding(
                tool="resource." + alias, input_schema=schema_in, output_schema=schema_out
            )
            jsonschema.Draft202012Validator.check_schema(schema_in)
            jsonschema.Draft202012Validator.check_schema(schema_out)
            wrapped = self._checked(spec.resource_id, handler, binding)
            self._calls[spec.resource_id] = wrapped
        resource = ResourceDeclaration(
            card=card,
            version=version,
            visibility=spec.visibility,
            publication=spec.publication,
            binding=binding,
        )
        self.node.register_geocard(GeoCard.from_dict(resource.card))
        if binding:
            self.node.register_skill(
                binding.tool,
                wrapped,
                description=spec.description,
                input_schema=binding.input_schema,
                output_schema=binding.output_schema,
                geocard=GeoCard.from_dict(resource.card),
            )
        self._resources.append(resource)

    @staticmethod
    def _parse(spec, data):
        if spec.adapter == "geojson":
            value = json.loads(data)
            if (
                not isinstance(value, dict)
                or value.get("type") != "FeatureCollection"
                or not isinstance(value.get("features"), list)
            ):
                raise ValueError("Expected actual GeoJSON FeatureCollection content")
            for feature in value["features"]:
                if (
                    not isinstance(feature, dict)
                    or feature.get("type") != "Feature"
                    or "geometry" not in feature
                ):
                    raise ValueError("Malformed GeoJSON feature")
            # Do not fabricate CRS, extent, units or scientific validation.
            return value
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("CSV needs unique column names")
        rows = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise ValueError("CSV rows disagree with the header")
        return {"columns": reader.fieldnames, "rows": rows}

    def _checked(self, identity, handler, binding):
        def run(params, context):
            # Validators are self-contained: no remote JSON Schema reference retrieval.
            _validate(binding.input_schema, params)
            if not self._slots.acquire(blocking=False):
                raise ValueError("Node concurrency budget exhausted")
            try:
                with self._lock:
                    self._limits[identity] = self._limits.get(identity, 0) + 1
                try:
                    result = handler(copy.deepcopy(params), context)
                except Exception:
                    raise ValueError(
                        "Resource execution failed; inspect private node logs"
                    ) from None
                if not isinstance(result, dict):
                    raise ValueError("Execution must return an object")
                _validate(binding.output_schema, result)
                return result
            finally:
                self._slots.release()

        return run

    def _http_handler(self, spec):
        def call(params, context):
            import httpx

            headers = {}
            if spec.credential_ref:
                if self._credentials is None and self.node.server.governance is None:
                    raise ValueError("Credential resolver unavailable")
                if self.node.server.governance is not None:
                    key = context.credential(spec.resource_id, spec.credential_ref)
                else:
                    key = self._credentials(spec.credential_ref)
                if not key:
                    raise ValueError("Resource credential unavailable")
                headers["X-API-Key"] = key
            with (
                httpx.Client(
                    follow_redirects=False, timeout=self.inventory.timeout_seconds, trust_env=False
                ) as client,
                client.stream("POST", spec.endpoint, json=params, headers=headers) as response,
            ):
                if not 200 <= response.status_code < 300:
                    raise ValueError("Upstream execution failed")
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > self.inventory.max_file_bytes:
                        raise ValueError("Upstream response exceeds byte budget")
                return json.loads(content)

        return call

    def announcement(self, *, now=None, ttl_seconds=3600):
        now = now or utcnow()
        if not 60 <= ttl_seconds <= 86400:
            raise ValueError("Announcement TTL must be 60..86400 seconds")
        return NodeAnnouncement(
            node=self.inventory.node,
            revision=self.inventory.revision,
            declared_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
            resources=self._resources,
        )

    def create_app(self):
        app = self.node.create_app()
        private = any(r.visibility != "public" for r in self._resources)
        from starlette.responses import JSONResponse

        @app.middleware("http")
        async def snapshot_and_auth(request, call_next):
            if request.url.path.rstrip("/") == "/artifact":
                return JSONResponse(
                    {"error": "Factory exposes selected resources only"}, status_code=404
                )
            expected = request.headers.get("X-GeoNexus-Manifest-Digest")
            if expected and expected != self.announcement().digest:
                return JSONResponse({"error": "Node snapshot changed; re-plan"}, status_code=409)
            if (
                private
                and request.url.path != "/health"
                and request.headers.get("X-API-Key") not in self.node.server.api_keys
            ):
                return JSONResponse(
                    {"error": "Authentication required for private node metadata"}, status_code=401
                )
            return await call_next(request)

        return app

    def mcp_server(self):
        if any(r.visibility != "public" for r in self._resources) and (
            os.environ.get("GEONEXUS_NODE_API_KEY") not in self.node.server.api_keys
        ):
            raise PermissionError("Private discovery requires an authenticated embedding")
        from ..mcp_adapter import create_mcp_server

        return create_mcp_server(self.node.server)

    def create_mcp_app(self):
        from starlette.responses import JSONResponse

        from ..mcp_adapter import create_streamable_http_app

        app = create_streamable_http_app(self.node.server)
        private = any(r.visibility != "public" for r in self._resources)
        keys = {key.encode() for key in self.node.server.api_keys}
        expected_digest = self.announcement().digest.encode()

        class Guard:
            async def __call__(self, scope, receive, send):
                if scope["type"] == "http":
                    expected = dict(scope.get("headers", [])).get(b"x-geonexus-manifest-digest")
                    if expected and expected != expected_digest:
                        await JSONResponse(
                            {"error": "Node snapshot changed; re-plan"}, status_code=409
                        )(scope, receive, send)
                        return
                if (
                    private
                    and scope["type"] == "http"
                    and dict(scope.get("headers", [])).get(b"x-api-key") not in keys
                ):
                    await JSONResponse({"error": "Authentication required"}, status_code=401)(
                        scope, receive, send
                    )
                    return
                await app(scope, receive, send)

        return Guard()


def _validate(schema, instance):
    # External refs can leak payloads through network resolution; fail rather than fetch.
    def refs(value):
        if isinstance(value, dict):
            for key in ("$ref", "$dynamicRef", "$recursiveRef"):
                if key in value and not str(value[key]).startswith("#"):
                    raise ValueError("Only local JSON Schema references are supported")
            for v in value.values():
                refs(v)
        elif isinstance(value, list):
            for v in value:
                refs(v)

    refs(schema)
    from referencing import Registry

    if next(
        jsonschema.Draft202012Validator(schema, registry=Registry()).iter_errors(instance), None
    ):
        raise ValueError("Instance violates declared execution contract")
    json.dumps(instance, allow_nan=False)


class _BoundedServer(GeoMCPServer):
    """Factory connectors are explicit; do not accept arbitrary delegation hints."""

    def execute(self, params):
        if any(
            getattr(params, name, None)
            for name in ("contract_binding", "pushdown_spec", "federated_sources")
        ):
            raise GeoMCPProtocolError(
                INVALID_PARAMS,
                "Factory accepts reviewed local bindings; route cross-node plans through the host executor",
            )
        return super().execute(params)

    def capabilities(self):
        result = super().capabilities()
        result["v2"] = {"contract_binding": False, "pushdown": False, "federation": False}
        return result


class _FactoryModels:
    """Use the same checked resource handler for native geo.invoke and geo.execute."""

    compute_gate = False

    def __init__(self, owner):
        self.owner = owner

    def provider_names(self):
        return ["factory-checked"]

    def invoke_card(self, card, inputs, *, params=None, timeout=None):
        from ..model import ModelOutcome

        if params:
            return ModelOutcome.failure("invalid_spec", "Use the model's declared input contract")
        handler = self.owner._calls.get(card.id)
        if handler is None:
            return ModelOutcome.failure("invalid_spec", "Model has no configured execution binding")
        try:
            from ..geonode.skill import SkillContext
            from ..operations.identity import CURRENT, WORKSPACE

            principal = CURRENT.get()
            context = SkillContext(
                principal=principal,
                tenant=principal.tenant if principal else None,
                workdir=str(WORKSPACE.get()) if WORKSPACE.get() else None,
                node_name=self.owner.inventory.node.name,
                credential_resolver=self.owner.node.runtime.credential_resolver
                if hasattr(self.owner.node.runtime, "credential_resolver")
                else None,
            )
            output = handler(inputs or {}, context)
            return ModelOutcome(
                status="succeeded",
                outputs=output,
                model_id=card.id,
                provider="factory-checked",
                compute_node=self.owner.inventory.node.node_id,
            )
        except Exception:
            return ModelOutcome.failure(
                "execution_error", "Model execution or contract check failed"
            )
