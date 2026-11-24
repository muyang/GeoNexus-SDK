"""Automatic GeoCard revision: digest, contract-aware diff, classification.

A revision is classified by what it does to an *existing caller*:

``breaking``    an existing caller can fail (new required input, removed output,
                CRS changed, extent shrunk, stricter licence/auth/quota...)
``compatible``  additive or loosening change in L1/L2 (new optional input,
                wider extent, more bands, new capability...)
``editorial``   L3 only (descriptions, citation, rendering, extensions)
``none``        nothing a caller can see changed (SYS-only edits)
``initial``     the first published revision

Three versions are kept apart on purpose (ISO 19115 keeps them apart too):

- ``metadata.revision`` — the *card* revision (MD_Metadata.dateInfo), every change;
- ``citation.edition`` — the *resource* edition (CI_Citation.edition), declared by
  the owner when the resource itself changes; never bumped by this tool;
- ``interface.version`` — the *contract* version callers pin (MAJOR.MINOR):
  breaking → MAJOR+1, compatible → MINOR+1, editorial → unchanged.

The class also drives the registry's review policy: breaking revisions return
to review while the approved revision stays served.
Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .disclosure import L3, SYS, disclose, tier_of

BREAKING, COMPATIBLE, EDITORIAL, NONE = "breaking", "compatible", "editorial", "none"
INITIAL = "initial"
_RANK = {NONE: 0, EDITORIAL: 1, COMPATIBLE: 2, BREAKING: 3}

#: Ordered restrictiveness for fields whose tightening breaks callers.
_SENSITIVITY = ["public", "internal", "restricted", "confidential", "secret"]
_AUTH_OPEN = {None, "", "none", "anonymous"}


@dataclass(frozen=True)
class Change:
    path: str
    kind: str
    summary: str
    old: Any = None
    new: Any = None

    @property
    def tier(self) -> str:
        return tier_of(self.path)

    def to_dict(self) -> dict[str, Any]:
        out = {"path": self.path, "kind": self.kind, "tier": self.tier, "summary": self.summary}
        if self.old is not None:
            out["old"] = self.old
        if self.new is not None:
            out["new"] = self.new
        return out


@dataclass
class RevisionRecord:
    card_id: str
    revision: int
    kind: str
    digest: str
    previous_digest: str | None
    at: str
    by: str | None = None
    note: str | None = None
    edition: str | None = None
    contract_version: str | None = None
    changes: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Digest
# --------------------------------------------------------------------------- #
def canonical(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def card_digest(card: Any) -> str:
    """sha256 of what callers can see (L1–L3). SYS bookkeeping never changes it."""
    view = disclose(card, L3)
    return "sha256:" + hashlib.sha256(canonical(view).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Diff
# --------------------------------------------------------------------------- #
def _as_dict(card: Any) -> dict[str, Any]:
    return card.to_dict() if hasattr(card, "to_dict") else dict(card)


def _by_name(items: Any) -> dict[str, dict[str, Any]]:
    out = {}
    for item in items or []:
        if isinstance(item, dict) and "name" in item:
            out[str(item["name"])] = item
        elif isinstance(item, str):
            out[item] = {"name": item}
    return out


def _contains(outer: list[float] | None, inner: list[float] | None) -> bool:
    if not outer or not inner or len(outer) != len(inner) or len(outer) not in (4, 6):
        return False
    half = len(outer) // 2
    return all(outer[i] <= inner[i] for i in range(half)) and all(
        outer[i] >= inner[i] for i in range(half, len(outer))
    )


def _named_list(path: str, old: Any, new: Any, *, required_key: bool) -> list[Change]:
    """Inputs / outputs / bands / fields / params: per-item contract changes."""
    changes: list[Change] = []
    before, after = _by_name(old), _by_name(new)
    is_input = path in {"inputs", "params.params"}
    for name in sorted(set(before) - set(after)):
        changes.append(Change(f"{path}.{name}", BREAKING, f"{path} '{name}' removed"))
    for name in sorted(set(after) - set(before)):
        req = bool(after[name].get("required")) and is_input
        kind = BREAKING if req else COMPATIBLE
        what = "required " if req else ""
        changes.append(Change(f"{path}.{name}", kind, f"{what}{path} '{name}' added"))
    for name in sorted(set(before) & set(after)):
        a, b = before[name], after[name]
        for key in ("type", "dtype", "units", "unit", "format"):
            if a.get(key) != b.get(key) and a.get(key) is not None:
                changes.append(
                    Change(
                        f"{path}.{name}.{key}",
                        BREAKING,
                        f"{path} '{name}' {key} changed",
                        a.get(key),
                        b.get(key),
                    )
                )
        if required_key and bool(a.get("required")) != bool(b.get("required")):
            tightened = bool(b.get("required")) and is_input
            changes.append(
                Change(
                    f"{path}.{name}.required",
                    BREAKING if tightened else COMPATIBLE,
                    f"{path} '{name}' became {'required' if b.get('required') else 'optional'}",
                )
            )
        if a.get("semantics") != b.get("semantics"):
            changes.append(
                Change(
                    f"{path}.{name}.semantics",
                    BREAKING if a.get("semantics") else COMPATIBLE,
                    f"{path} '{name}' semantics changed",
                )
            )
        if is_input and (a.get("enum") or b.get("enum")) and a.get("enum") != b.get("enum"):
            narrowed = not set(b.get("enum") or []) >= set(a.get("enum") or [])
            changes.append(
                Change(
                    f"{path}.{name}.enum",
                    BREAKING if narrowed else COMPATIBLE,
                    f"{path} '{name}' allowed values changed",
                )
            )
        rest = {k for k in set(a) | set(b)} - {
            "name",
            "type",
            "dtype",
            "units",
            "unit",
            "format",
            "required",
            "semantics",
            "enum",
        }
        for key in sorted(rest):
            if a.get(key) != b.get(key):
                changes.append(
                    Change(
                        f"{path}.{name}.{key}",
                        EDITORIAL if key in {"description"} else COMPATIBLE,
                        f"{path} '{name}' {key} changed",
                    )
                )
    return changes


def _rank(values: list[str], value: Any) -> int:
    return values.index(value) if value in values else -1


def diff_cards(old: Any, new: Any) -> list[Change]:
    """Contract-aware differences between two revisions of a card."""
    a, b = _as_dict(old), _as_dict(new)
    changes: list[Change] = []
    for key in ("id", "type"):
        if a.get(key) != b.get(key):
            changes.append(Change(key, BREAKING, f"{key} changed", a.get(key), b.get(key)))

    for path in ("inputs", "outputs", "bands", "fields"):
        changes += _named_list(path, a.get(path), b.get(path), required_key=True)
    changes += _named_list(
        "params.params",
        (a.get("params") or {}).get("params"),
        (b.get("params") or {}).get("params"),
        required_key=True,
    )

    sa, sb = a.get("spatial") or {}, b.get("spatial") or {}
    if sa.get("crs") != sb.get("crs") and sa.get("crs"):
        changes.append(Change("spatial.crs", BREAKING, "CRS changed", sa.get("crs"), sb.get("crs")))
    if sa.get("bbox") != sb.get("bbox"):
        if sa.get("bbox") and not _contains(sb.get("bbox"), sa.get("bbox")):
            changes.append(
                Change(
                    "spatial.bbox",
                    BREAKING,
                    "spatial extent shrunk or moved",
                    sa.get("bbox"),
                    sb.get("bbox"),
                )
            )
        else:
            changes.append(
                Change(
                    "spatial.bbox",
                    COMPATIBLE,
                    "spatial extent widened",
                    sa.get("bbox"),
                    sb.get("bbox"),
                )
            )
    if sa.get("resolution") != sb.get("resolution"):
        coarser = (sa.get("resolution") or 0) < (sb.get("resolution") or 0) and sa.get("resolution")
        changes.append(
            Change(
                "spatial.resolution",
                BREAKING if coarser else COMPATIBLE,
                "resolution " + ("coarser" if coarser else "changed"),
                sa.get("resolution"),
                sb.get("resolution"),
            )
        )
    for key in sorted((set(sa) | set(sb)) - {"crs", "bbox", "resolution"}):
        if sa.get(key) != sb.get(key):
            changes.append(Change(f"spatial.{key}", COMPATIBLE, f"spatial {key} changed"))

    ta, tb = a.get("temporal") or {}, b.get("temporal") or {}
    if ta != tb:
        shrunk = (ta.get("start") and (not tb.get("start") or tb["start"] > ta["start"])) or (
            ta.get("end") and tb.get("end") and tb["end"] < ta["end"]
        )
        changes.append(
            Change(
                "temporal",
                BREAKING if shrunk else COMPATIBLE,
                "temporal extent " + ("shrunk" if shrunk else "changed"),
                ta,
                tb,
            )
        )

    ea, eb = a.get("execution") or {}, b.get("execution") or {}
    if ea.get("mode") != eb.get("mode") and ea.get("mode"):
        changes.append(
            Change(
                "execution.mode", BREAKING, "execution mode changed", ea.get("mode"), eb.get("mode")
            )
        )
    for key in sorted((set(ea) | set(eb)) - {"mode"}):
        if ea.get(key) != eb.get(key):
            changes.append(Change(f"execution.{key}", COMPATIBLE, f"execution {key} changed"))

    caps_a = set(_by_name(a.get("capabilities"))) | set()
    caps_b = set(_by_name(b.get("capabilities")))
    for name in sorted(caps_a - caps_b):
        changes.append(Change(f"capabilities.{name}", BREAKING, f"capability '{name}' removed"))
    for name in sorted(caps_b - caps_a):
        changes.append(Change(f"capabilities.{name}", COMPATIBLE, f"capability '{name}' added"))

    if a.get("license") != b.get("license"):
        kind = BREAKING if a.get("license") else COMPATIBLE
        changes.append(
            Change(
                "license",
                kind,
                "licence changed — re-use terms differ",
                a.get("license"),
                b.get("license"),
            )
        )

    aa, ab = a.get("access") or {}, b.get("access") or {}
    if aa.get("auth") != ab.get("auth"):
        stricter = aa.get("auth") in _AUTH_OPEN and ab.get("auth") not in _AUTH_OPEN
        changes.append(
            Change(
                "access.auth",
                BREAKING if stricter else COMPATIBLE,
                "authentication requirement changed",
                aa.get("auth"),
                ab.get("auth"),
            )
        )
    if aa.get("format") != ab.get("format") and aa.get("format"):
        changes.append(
            Change(
                "access.format",
                BREAKING,
                "access format changed",
                aa.get("format"),
                ab.get("format"),
            )
        )
    for key in ("protocol", "endpoint"):
        if aa.get(key) != ab.get(key):
            changes.append(Change(f"access.{key}", EDITORIAL, f"protocol endpoint {key} changed"))

    ca, cb = a.get("compliance") or {}, b.get("compliance") or {}
    if ca.get("sensitivity") != cb.get("sensitivity"):
        raised = _rank(_SENSITIVITY, cb.get("sensitivity")) > _rank(
            _SENSITIVITY, ca.get("sensitivity")
        )
        changes.append(
            Change(
                "compliance.sensitivity",
                BREAKING if raised else COMPATIBLE,
                "sensitivity " + ("raised" if raised else "lowered"),
            )
        )
    if set(ca.get("restrictions") or []) != set(cb.get("restrictions") or []):
        added = set(cb.get("restrictions") or []) - set(ca.get("restrictions") or [])
        changes.append(
            Change(
                "compliance.restrictions",
                BREAKING if added else COMPATIBLE,
                "compliance restrictions changed",
            )
        )
    if ca.get("sovereignty") != cb.get("sovereignty"):
        changes.append(Change("compliance.sovereignty", BREAKING, "sovereignty changed"))

    xa, xb = a.get("constraints") or {}, b.get("constraints") or {}
    for key in ("access", "use"):
        added = set(xb.get(key) or []) - set(xa.get(key) or []) - {"unrestricted"}
        if added:
            changes.append(
                Change(f"constraints.{key}", BREAKING, f"{key} constraints added: {sorted(added)}")
            )
        elif set(xa.get(key) or []) != set(xb.get(key) or []):
            changes.append(Change(f"constraints.{key}", COMPATIBLE, f"{key} constraints relaxed"))
    qa, qb = xa.get("quota") or {}, xb.get("quota") or {}
    for key in sorted(set(qa) | set(qb)):
        if qa.get(key) != qb.get(key):
            tighter = qb.get(key) is not None and (qa.get(key) is None or qb[key] < qa[key])
            changes.append(
                Change(
                    f"constraints.quota.{key}",
                    BREAKING if tighter else COMPATIBLE,
                    f"quota {key} {'tightened' if tighter else 'loosened'}",
                    qa.get(key),
                    qb.get(key),
                )
            )
    if xa.get("use_limitations") != xb.get("use_limitations"):
        changes.append(Change("constraints.use_limitations", COMPATIBLE, "use limitations changed"))

    changes += _legacy_extension(a.get("x-geonexus") or {}, b.get("x-geonexus") or {})

    handled = {
        "id",
        "type",
        "inputs",
        "outputs",
        "bands",
        "fields",
        "params",
        "spatial",
        "temporal",
        "execution",
        "capabilities",
        "license",
        "access",
        "compliance",
        "constraints",
        "metadata",
        "x-geonexus",
    }
    for key in sorted((set(a) | set(b)) - handled):
        if a.get(key) == b.get(key):
            continue
        tier = tier_of(key)
        if tier == SYS:
            continue
        kind = EDITORIAL if tier == L3 or key in {"name", "description"} else COMPATIBLE
        changes.append(Change(key, kind, f"{key} changed"))
    return changes


#: ``x-geonexus`` keys (legacy extension block) that carry the operator contract
#: or the resource identity; everything else in it is documentation.
_X_CONTRACT = ("input_schema", "output_schema")
_X_RESOURCE = ("content_digest", "artifact_sha256", "python_code_digest", "model_id", "artifact")


def _legacy_extension(a: dict[str, Any], b: dict[str, Any]) -> list[Change]:
    changes = []
    for key in sorted(set(a) | set(b)):
        if a.get(key) == b.get(key):
            continue
        path = f"x-geonexus.{key}"
        if key in _X_CONTRACT:
            # Full JSON Schema compatibility is undecidable here; any change to
            # the declared contract is treated as breaking until reviewed.
            kind = BREAKING if a.get(key) else COMPATIBLE
            changes.append(Change(path, kind, f"{key} contract changed"))
        elif key in _X_RESOURCE:
            changes.append(Change(path, COMPATIBLE, f"resource {key} changed (new artifact)"))
        elif key in ("capacity_observation",):
            continue  # observed state, not card content
        else:
            changes.append(Change(path, EDITORIAL, f"extension {key} changed"))
    return changes


def classify(changes: list[Change]) -> str:
    return max((c.kind for c in changes), key=_RANK.__getitem__, default=NONE)


_VERSION = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$")


def bump_contract_version(version: str | None, kind: str) -> str | None:
    """Next ``interface.version`` (MAJOR.MINOR) for a revision of ``kind``.

    Editorial and SYS-only revisions do not change the contract, so they keep
    the version. A non-numeric version (e.g. ``"2024-a"``) is the owner's own
    scheme and is kept.
    """
    if kind not in (BREAKING, COMPATIBLE):
        return version
    match = _VERSION.match(version or "1.0")
    if not match:
        return version
    major, minor = int(match.group(1)), int(match.group(2) or 0)
    return f"{major + 1}.0" if kind == BREAKING else f"{major}.{minor + 1}"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def revise(
    old: Any | None,
    new: Any,
    *,
    by: str | None = None,
    note: str | None = None,
    now: str | None = None,
    manage_contract_version: bool = True,
) -> tuple[dict[str, Any], RevisionRecord]:
    """Produce the next revision of a card and its record.

    ``old`` is the currently published revision (``None`` for the first one).
    The returned card carries updated SYS bookkeeping (``metadata.revision``,
    ``digest``, ``previous_digest``, ``revised``; ``created`` is kept) and the
    contract version ``interface.version``: ``1.0`` on the first revision when
    absent, bumped for breaking/compatible revisions unless the owner already
    changed it. ``citation.edition`` (the resource edition) is never touched.
    """
    now = now or _now()
    data = json.loads(canonical(_as_dict(new)))
    previous = _as_dict(old) if old is not None else None
    prev_meta = (previous or {}).get("metadata") or {}

    if previous is None:
        changes: list[Change] = []
        kind = INITIAL
    else:
        changes = diff_cards(previous, data)
        kind = classify(changes)
    prev_digest = card_digest(previous) if previous is not None else None

    if manage_contract_version:
        interface = dict(data.get("interface") or {})
        old_version = ((previous or {}).get("interface") or {}).get("version")
        if previous is None:
            interface.setdefault("version", "1.0")
        elif interface.get("version") in (None, old_version):
            bumped = bump_contract_version(old_version, kind)
            if bumped:
                interface["version"] = bumped
        if interface:
            data["interface"] = interface

    if previous is not None and kind == NONE and card_digest(data) == prev_digest:
        keep = ("revision", "digest", "previous_digest", "created", "revised")
        data["metadata"] = {
            **(data.get("metadata") or {}),
            **{k: prev_meta[k] for k in keep if k in prev_meta},
        }
        return data, RevisionRecord(
            card_id=str(data.get("id")),
            revision=int(prev_meta.get("revision") or 1),
            kind=NONE,
            digest=prev_digest or card_digest(data),
            previous_digest=prev_meta.get("previous_digest"),
            at=now,
            by=by,
            note=note,
            edition=(data.get("citation") or {}).get("edition"),
            contract_version=(data.get("interface") or {}).get("version"),
        )

    revision = int(prev_meta.get("revision") or 0) + 1
    meta = dict(data.get("metadata") or {})
    meta["created"] = prev_meta.get("created") or meta.get("created") or now
    meta["revised"] = now
    meta["revision"] = revision
    meta.pop("previous_digest", None)
    if prev_digest:
        meta["previous_digest"] = prev_digest
    data["metadata"] = meta
    digest = card_digest(data)
    data["metadata"]["digest"] = digest
    record = RevisionRecord(
        card_id=str(data.get("id")),
        revision=revision,
        kind=kind,
        digest=digest,
        previous_digest=prev_digest,
        at=now,
        by=by,
        note=note,
        edition=(data.get("citation") or {}).get("edition"),
        contract_version=(data.get("interface") or {}).get("version"),
        changes=[c.to_dict() for c in changes],
    )
    return data, record
