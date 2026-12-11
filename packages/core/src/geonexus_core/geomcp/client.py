"""GeoMCP client.

:class:`GeoMCPClient` talks to a GeoMCP server over HTTP (FastAPI transport)
using the JSON-RPC 2.0 protocol defined in :mod:`geonexus.geomcp.protocol`.

It handles request ids, error responses, timeouts and response validation.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from .models import SpatialContext, TemporalContext
from .protocol import build_request, make_request_id

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)


def _httpx() -> Any:
    """Import httpx on first use: the HTTP client is a transport binding,
    not part of the dependency-light GeoMCP core (see docs/LAYERING.md)."""
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover - depends on installed extras
        raise ImportError("GeoMCPClient needs httpx: pip install 'geonexus-sdk[http]'") from exc
    return httpx


class GeoMCPClientError(Exception):
    """Raised for transport failures and protocol error responses."""

    def __init__(
        self,
        message: str,
        code: int | None = None,
        data: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data

    def __str__(self) -> str:
        if self.code is not None:
            return f"[{self.code}] {self.message}"
        return self.message


class GeoMCPClient:
    """Synchronous HTTP client for a GeoMCP server.

    Args:
        base_url: Server root URL, e.g. ``http://127.0.0.1:8787``.
        timeout: Request timeout in seconds.
        api_key: Optional ``X-API-Key`` sent on every request. Required when
            the server enforces node authentication (``geo.execute``).
        client: Optional pre-configured ``httpx.Client`` (advanced use).
    """

    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        expected_manifest_digest: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.api_key = api_key
        self.expected_manifest_digest = expected_manifest_digest
        self._client = client or _httpx().Client(base_url=self.base_url, timeout=timeout)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def execute(
        self,
        skill: str,
        geocards: list[str] | None = None,
        spatial: dict[str, Any] | SpatialContext | None = None,
        temporal: dict[str, Any] | TemporalContext | None = None,
        params: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute a skill on the server (``geo.execute``)."""
        spatial_dict = (
            spatial
            if isinstance(spatial, dict)
            else (spatial.model_dump() if spatial is not None else None)
        )
        temporal_dict = (
            temporal
            if isinstance(temporal, dict)
            else (temporal.model_dump() if temporal is not None else None)
        )
        return self._call(
            "geo.execute",
            {
                "skill": skill,
                "geocards": geocards or [],
                "spatial": spatial_dict,
                "temporal": temporal_dict,
                "params": params or {},
                "request_id": request_id,
            },
            request_id=request_id,
        )

    def describe(
        self,
        geocards: list[str] | None = None,
        skills: list[str] | None = None,
        recipes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Describe registered GeoCards, skills and recipes (``geo.describe``)."""
        params: dict[str, Any] = {}
        if geocards is not None:
            params["geocards"] = geocards
        if skills is not None:
            params["skills"] = skills
        if recipes is not None:
            params["recipes"] = recipes
        return self._call("geo.describe", params)

    def plan(
        self,
        recipe: str,
        params: dict[str, Any] | None = None,
        run_id: str = "run",
        resolve: bool = False,
    ) -> dict[str, Any]:
        """Materialise a recipe into a run (``geo.plan``, V1.1).

        Read-only: returns the task graph and deliverables without executing
        anything. Parameter-contract failures come back as error code
        ``2006`` with ``field``/``code`` in ``data`` — which is exactly what a
        parameter form needs to highlight the offending input.
        """
        return self._call(
            "geo.plan",
            {
                "recipe": recipe,
                "params": params or {},
                "run_id": run_id,
                "resolve": resolve,
            },
        )

    def capabilities(self) -> dict[str, Any]:
        """Fetch the server's capability surface (``geo.capabilities``)."""
        return self._call("geo.capabilities", {})

    def conforms_to(self, requirement: str) -> bool:
        """Whether the node satisfies a conformance requirement such as
        ``"recipe/1.0"`` (fetches ``geo.capabilities``; legacy nodes are judged
        from their pre-manifest keys). See :func:`geonexus.geomcp.conforms_to`."""
        from .conformance import conforms_to

        return conforms_to(self.capabilities(), requirement)

    def health(self) -> dict[str, Any]:
        """Call the GeoMCP health method (``geo.health``)."""
        return self._call("geo.health", {})

    # ------------------------------------------------------------------ #
    # Transport
    # ------------------------------------------------------------------ #
    def _call(
        self,
        method: str,
        params: dict[str, Any],
        request_id: str | None = None,
    ) -> dict[str, Any]:
        request_id = request_id or make_request_id()
        payload = build_request(method, params, id=request_id)
        headers = {"X-API-Key": self.api_key} if self.api_key else {}
        if self.expected_manifest_digest:
            headers["X-GeoNexus-Manifest-Digest"] = self.expected_manifest_digest
        httpx = _httpx()
        try:
            response = self._client.post("/geomcp", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise GeoMCPClientError(
                f"GeoMCP request timed out after {self.timeout}s (method={method})"
            ) from exc
        except httpx.HTTPError as exc:
            raise GeoMCPClientError(f"GeoMCP transport error (method={method}): {exc}") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise GeoMCPClientError(
                f"GeoMCP response is not JSON (status={response.status_code})"
            ) from exc

        # Validate the JSON-RPC envelope.
        if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
            raise GeoMCPClientError(
                f"Invalid JSON-RPC response envelope (status={response.status_code})"
            )
        if data.get("id") != request_id:
            raise GeoMCPClientError(
                f"JSON-RPC id mismatch: expected {request_id!r}, got {data.get('id')!r}"
            )
        if "error" in data and data["error"] is not None:
            err = data["error"]
            raise GeoMCPClientError(
                err.get("message", "GeoMCP error"),
                code=err.get("code"),
                data=err.get("data"),
            )
        if "result" not in data:
            raise GeoMCPClientError("JSON-RPC response has neither result nor error")
        result = data["result"]
        if not isinstance(result, dict):
            raise GeoMCPClientError(f"GeoMCP result must be an object, got {type(result).__name__}")
        return result

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self) -> GeoMCPClient:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
