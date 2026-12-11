"""GeoCard completeness profile (GeoCard_Explained modules × ISO 19115-1).

The JSON Schema says what a card *may* contain; this profile says what a card
*must* contain before it is published. It is deliberately not part of the
schema: GeoCard 1.0 cards stay valid, and the profile can be evaluated at the
three moments that matter:

- ``discoverable`` — L1 is complete: a caller can find and shortlist it;
- ``invocable``    — L2 is complete for its type: a caller can invoke it correctly;
- ``publishable``  — no ``error`` finding: every mandatory module and the
  type-specific branch are present.

Every finding carries the module, the card path, its disclosure tier and
whether :func:`geonexus.geocard.generate.finalize` can fill it automatically
(``autofix``), so a generation tool, a reviewer and an LLM repair agent all
read the same machine-readable list.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from geonexus_core.geocard.codelists import DATA_TYPES, OPERATOR_TYPES

from .disclosure import tier_of

ERROR, WARNING, INFO = "error", "warning", "info"

#: Findings that decide whether a caller can invoke the resource correctly
#: (the technical contract), independent of the field's disclosure tier.
CONTRACT_CODES = frozenset({"crs", "extent", "input-contract", "output-contract", "execution-mode"})
#: Findings that decide whether a caller can find and shortlist the resource.
#: (Band/Field detail matters for matching and publication, not for being found.)
DISCOVERY_CODES = frozenset({"subject-category", "capability-tags"})


@dataclass(frozen=True)
class Finding:
    code: str
    module: str
    path: str
    severity: str
    message: str
    autofix: bool = False
    suggestion: Any = None

    @property
    def tier(self) -> str:
        return tier_of(self.path)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "tier": self.tier}


@dataclass
class ProfileReport:
    card_id: str
    card_type: str
    strict: bool
    findings: list[Finding] = field(default_factory=list)

    def _blocking(self, codes: frozenset[str]) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR and f.code in codes]

    @property
    def discoverable(self) -> bool:
        """L1 is complete: the card can be found and shortlisted."""
        return not self._blocking(DISCOVERY_CODES)

    @property
    def invocable(self) -> bool:
        """The technical contract is complete: a caller can invoke it correctly."""
        return not self._blocking(CONTRACT_CODES)

    @property
    def publishable(self) -> bool:
        return not [f for f in self.findings if f.severity == ERROR]

    @property
    def score(self) -> float:
        """Share of profile checks passed (errors weigh 1, warnings 0.5)."""
        checks = self._checks or 1
        penalty = sum(
            1 if f.severity == ERROR else 0.5 for f in self.findings if f.severity != INFO
        )
        return round(max(0.0, 1 - penalty / checks), 3)

    _checks: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "type": self.card_type,
            "strict": self.strict,
            "discoverable": self.discoverable,
            "invocable": self.invocable,
            "publishable": self.publishable,
            "score": self.score,
            "findings": [f.to_dict() for f in self.findings],
        }


def _get(data: dict[str, Any], path: str) -> Any:
    value: Any = data
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _present(value: Any) -> bool:
    return value not in (None, "", [], {})


def assess(card: Any, *, strict: bool | None = None) -> ProfileReport:
    """Evaluate a card (GeoCard or dict) against the publication profile.

    ``strict`` defaults to ``True`` for GeoCard 1.1 cards. For 1.0/0.1 cards
    the mandatory-module checks are downgraded to warnings, so legacy cards
    are reported, not blocked.
    """
    data = card.to_dict() if hasattr(card, "to_dict") else dict(card)
    ctype = str(data.get("type", ""))
    if strict is None:
        strict = data.get("geocard_version") == "1.1"
    report = ProfileReport(str(data.get("id", "")), ctype, strict)
    mandatory = ERROR if strict else WARNING

    def check(
        ok: bool,
        code: str,
        module: str,
        path: str,
        severity: str,
        message: str,
        autofix: bool = False,
        suggestion: Any = None,
    ) -> None:
        report._checks += 1
        if not ok:
            report.findings.append(
                Finding(code, module, path, severity, message, autofix, suggestion)
            )

    has = lambda path: _present(_get(data, path))  # noqa: E731

    # -- Mandatory: Resource Basis ------------------------------------------- #
    check(
        has("metadata.provider"),
        "metadata-provider",
        "Resource Basis",
        "metadata.provider",
        mandatory,
        "Metadata Provider (who maintains this card) is missing.",
        autofix=True,
    )
    check(
        has("metadata.created") or has("metadata.revised"),
        "metadata-timestamp",
        "Resource Basis",
        "metadata.created",
        mandatory,
        "Metadata Timestamp is missing.",
        autofix=True,
    )
    # -- Mandatory: Resource Identification ---------------------------------- #
    check(
        has("citation.identifiers"),
        "citation-id",
        "Resource Identification",
        "citation.identifiers",
        WARNING,
        "No Citation ID (e.g. DOI); the card id is used as the identifier.",
        autofix=True,
    )
    check(
        has("topic_categories"),
        "subject-category",
        "Resource Identification",
        "topic_categories",
        mandatory,
        "Subject Category (ISO MD_TopicCategoryCode) is missing; it drives L1 discovery.",
    )
    check(
        has("metadata.locale.language"),
        "default-language",
        "Resource Identification",
        "metadata.locale",
        mandatory,
        "Default Language is missing.",
        autofix=True,
    )
    # -- Mandatory: Citation -------------------------------------------------- #
    parties = list(_get(data, "citation.responsible") or [])
    check(
        bool(parties),
        "responsible-party",
        "Citation",
        "citation.responsible",
        mandatory,
        "No Responsible Party: whom to credit and whom to ask.",
        autofix=has("provenance.provider"),
    )
    check(
        any(p.get("role") for p in parties) or not parties,
        "party-role",
        "Citation",
        "citation.responsible",
        WARNING,
        "Responsible parties should state a CI_RoleCode role.",
    )
    check(
        any(p.get("email") or p.get("url") or p.get("phone") for p in parties) or not parties,
        "contact",
        "Citation",
        "citation.responsible",
        mandatory,
        "No Contact (email/url/phone) on any responsible party.",
    )
    check(
        has("citation.online") or has("access.endpoint"),
        "online-resource",
        "Citation",
        "citation.online",
        WARNING,
        "No Online Resource describing the asset.",
        autofix=has("access.endpoint"),
    )
    # -- Mandatory: Multilingual --------------------------------------------- #
    check(
        has("metadata.locale.encoding"),
        "encoding",
        "Multilingual",
        "metadata.locale",
        WARNING,
        "Character Set Encoding is not declared.",
        autofix=True,
    )
    other = [loc.get("language") for loc in (_get(data, "metadata.other_locales") or [])]
    localized = set((_get(data, "i18n") or {}).keys())
    missing_i18n = [lang for lang in other if lang and lang not in localized]
    check(
        not missing_i18n,
        "multilingual-display",
        "Multilingual",
        "i18n",
        mandatory,
        f"Other locales declared without Multilingual Display strings: {missing_i18n}.",
    )

    # -- Type-specific: Data -------------------------------------------------- #
    if ctype in DATA_TYPES:
        spatial_data = ctype == "data"
        if spatial_data:
            check(
                has("spatial.crs"),
                "crs",
                "Data Spatiotemporal Info",
                "spatial.crs",
                ERROR,
                "Coordinate Reference System is missing.",
            )
            check(
                has("spatial.bbox") or has("spatial.geometry"),
                "extent",
                "Data Spatiotemporal Info",
                "spatial.bbox",
                ERROR,
                "Spatial extent is missing; the contract gate cannot validate requests.",
            )
            check(
                has("spatial.resolution") or has("temporal.interval") or has("fields"),
                "resolution",
                "Data Spatiotemporal Info",
                "spatial.resolution",
                WARNING,
                "Spatiotemporal Resolution is not declared.",
            )
        check(
            has("temporal.start") or has("temporal.end"),
            "temporal-extent",
            "Data Spatiotemporal Info",
            "temporal",
            WARNING,
            "Temporal extent is not declared.",
        )
        check(
            has("size"),
            "size",
            "Data Spatiotemporal Info",
            "size",
            WARNING,
            "Resource Size is not declared.",
        )
        check(
            has("bands") or has("fields"),
            "content",
            "Data Resource Content",
            "bands",
            mandatory,
            "Neither Band Information nor Field Information is declared.",
        )

    # -- Type-specific: Operator ---------------------------------------------- #
    if ctype in OPERATOR_TYPES:
        check(
            has("inputs"),
            "input-contract",
            "Operator Technical Contract",
            "inputs",
            ERROR,
            "Input Contract is missing: callers cannot build a valid request.",
        )
        check(
            has("outputs"),
            "output-contract",
            "Operator Technical Contract",
            "outputs",
            ERROR,
            "Output Contract is missing.",
        )
        check(
            has("execution.mode"),
            "execution-mode",
            "Operator Technical Contract",
            "execution",
            mandatory,
            "Execution Mode (sync/async/batch/stream) is missing.",
        )
        check(
            has("capabilities") or has("tags"),
            "capability-tags",
            "Operator Capability Semantics",
            "capabilities",
            ERROR,
            "No Capability Tags: the operator cannot be discovered.",
        )
        io = list(data.get("inputs") or []) + list(data.get("outputs") or [])
        check(
            all(_present(f.get("semantics")) or f.get("type") in {"string", "boolean"} for f in io),
            "variable-semantics",
            "Operator Capability Semantics",
            "inputs",
            WARNING,
            "Some inputs/outputs lack Variable Semantics (concept/unit); agents may mis-bind them.",
        )

    # -- Optional: Restriction Info ------------------------------------------- #
    check(
        _present(data.get("license")),
        "license",
        "Restriction Info",
        "license",
        WARNING,
        "No licence declared: re-use terms are unknown (treated as private).",
    )
    check(
        has("access.auth") or not has("access.endpoint"),
        "auth",
        "Restriction Info",
        "access.auth",
        INFO,
        "Authentication requirement is not declared.",
    )
    return report


def report_table(report: ProfileReport) -> str:
    """Human-readable summary for CLIs."""
    lines = [
        f"{report.card_id} ({report.card_type}) — discoverable={report.discoverable} "
        f"invocable={report.invocable} publishable={report.publishable} score={report.score}"
    ]
    for f in report.findings:
        fix = " [auto]" if f.autofix else ""
        lines.append(f"  {f.severity:7s} {f.tier:3s} {f.module}: {f.message}{fix}")
    return "\n".join(lines)
