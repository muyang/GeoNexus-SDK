"""Compatibility shim — the implementation lives in ``geonexus_core.geocard.contracts``.

Existing imports (``from geonexus.geocard.contracts import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geocard.contracts import (  # noqa: F401
    Any,
    BaseModel,
    ConfigDict,
    ContractFinding,
    ContractReport,
    ContractRequest,
    ContractValidator,
    Field,
    GeoCard,
    Literal,
    ResultArtifact,
    ResultManifest,
    RuntimeObservation,
    annotations,
    datetime,
    math,
    model_validator,
    validate_contract,
)

__all__ = [
    "Any",
    "BaseModel",
    "ConfigDict",
    "ContractFinding",
    "ContractReport",
    "ContractRequest",
    "ContractValidator",
    "Field",
    "GeoCard",
    "Literal",
    "ResultArtifact",
    "ResultManifest",
    "RuntimeObservation",
    "annotations",
    "datetime",
    "math",
    "model_validator",
    "validate_contract",
]
