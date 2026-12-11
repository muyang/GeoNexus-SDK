"""Compatibility shim — the implementation lives in ``geonexus_core.planning``.

Existing imports (``from geonexus.planning import X``) keep resolving to the same
objects; the full SDK imports the core package directly.
"""

import geonexus_core.planning as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
del _impl
