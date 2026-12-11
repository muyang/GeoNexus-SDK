"""Compatibility shim — the implementation lives in ``geonexus_core.agent_contracts``.

Existing imports (``from geonexus.agent_contracts import X``) keep resolving to the same
objects; the full SDK imports the core package directly.
"""

import geonexus_core.agent_contracts as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
del _impl
