"""Compatibility shim — the implementation lives in ``geonexus_core.geocard.loader``.

Existing imports (``from geonexus.geocard.loader import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geocard.loader import (  # noqa: F401
    Any,
    GeoCard,
    GeoCardError,
    Path,
    _parse_file,
    annotations,
    json,
    load_geocard,
    load_geocard_dict,
    load_many,
    os,
    validate_card_schema,
    yaml,
)

__all__ = [
    "Any",
    "GeoCard",
    "GeoCardError",
    "Path",
    "_parse_file",
    "annotations",
    "json",
    "load_geocard",
    "load_geocard_dict",
    "load_many",
    "os",
    "validate_card_schema",
    "yaml",
]
