"""Compatibility shim — the implementation lives in ``geonexus_core.geomcp.conformance``.

Existing imports (``from geonexus.geomcp.conformance import X``) keep resolving to the
same objects, including private helpers; the full SDK imports the core package
directly.
"""

from geonexus_core.geomcp import conformance as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
del _impl
