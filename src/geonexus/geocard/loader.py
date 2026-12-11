"""Compatibility shim — the implementation lives in ``geonexus_core.geocard.loader``.

Existing imports (``from geonexus.geocard.loader import X``) keep resolving to the
same objects, including private helpers; the full SDK imports the core package
directly.
"""

from geonexus_core.geocard import loader as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
del _impl
