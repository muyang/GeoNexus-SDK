"""Compatibility shim — the implementation lives in ``geonexus_core.planning``.

Existing imports (``from geonexus.planning import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.planning import (  # noqa: F401
    BaseModel,
    ConfigDict,
    Field,
    Literal,
    PlanningProfile,
    Role,
    TaskSpec,
    annotations,
    check_role,
    profile_of,
)

__all__ = [
    "BaseModel",
    "ConfigDict",
    "Field",
    "Literal",
    "PlanningProfile",
    "Role",
    "TaskSpec",
    "annotations",
    "check_role",
    "profile_of",
]
