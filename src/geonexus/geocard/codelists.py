"""Compatibility shim — the implementation lives in ``geonexus_core.geocard.codelists``.

Existing imports (``from geonexus.geocard.codelists import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geocard.codelists import (  # noqa: F401
    DATA_TYPES,
    DATE_TYPES,
    EXECUTION_MODES,
    MAINTENANCE_FREQUENCIES,
    ONLINE_FUNCTIONS,
    OPERATOR_TYPES,
    RESTRICTIONS,
    ROLES,
    SCOPES,
    TOPIC_CATEGORIES,
    TYPE_SCOPE,
    annotations,
)

__all__ = [
    "DATA_TYPES",
    "DATE_TYPES",
    "EXECUTION_MODES",
    "MAINTENANCE_FREQUENCIES",
    "ONLINE_FUNCTIONS",
    "OPERATOR_TYPES",
    "RESTRICTIONS",
    "ROLES",
    "SCOPES",
    "TOPIC_CATEGORIES",
    "TYPE_SCOPE",
    "annotations",
]
