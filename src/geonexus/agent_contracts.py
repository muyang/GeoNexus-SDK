"""Compatibility shim — the implementation lives in ``geonexus_core.agent_contracts``.

Existing imports (``from geonexus.agent_contracts import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.agent_contracts import (  # noqa: F401
    AgentProfile,
    AgentResult,
    AgentTask,
    Annotated,
    BaseModel,
    ConfigDict,
    Field,
    Literal,
    datetime,
)

__all__ = [
    "AgentProfile",
    "AgentResult",
    "AgentTask",
    "Annotated",
    "BaseModel",
    "ConfigDict",
    "Field",
    "Literal",
    "datetime",
]
