"""``geonexus card`` lifecycle commands: generate → assess → publish → revise.

    geonexus card generate SOURCE [-o card.yaml]     any source → GeoCard 1.1 draft
    geonexus card assess CARD                        completeness profile (L1/L2/publish)
    geonexus card disclose CARD --level L1           what a caller sees at a tier
    geonexus card diff OLD NEW                       contract-aware, classified changes
    geonexus card revise OLD NEW [-o next.yaml]      next revision (metadata, edition bump)
    geonexus card export-iso CARD [-o card.xml]      ISO 19115-3 XML
    geonexus card import-iso RECORD.xml [-o ...]     ISO 19115-3 / 19139 → GeoCard
    geonexus card publish CARD --registry URL        register, or submit a revision

Every command takes ``--json`` for machine use (CI, agents, the platform).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _load(path: str) -> dict[str, Any]:
    from .geocard import load_geocard_dict

    return load_geocard_dict(path, validate=False)


def _write(card: dict[str, Any], output: str | None) -> None:
    from .geocard import GeoCard

    model = GeoCard.model_validate(card)
    if output:
        model.save(output)
        print(f"Saved {output}", file=sys.stderr)
    else:
        print(model.to_yaml(), end="")


def _emit(payload: Any, as_json: bool, text: str) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2) if as_json else text)


def cmd_generate(args: argparse.Namespace) -> int:
    from .geocard.profile import report_table
    from .register.generate import generate

    overrides = {
        k: v
        for k, v in {
            "id": args.id,
            "name": args.name,
            "description": args.description,
            "license": args.license,
        }.items()
        if v
    }
    if args.tag:
        overrides["tags"] = args.tag
    provider: Any = None
    if args.provider or args.email:
        provider = {"organisation": args.provider, "email": args.email}
    result = generate(
        args.source,
        overrides=overrides,
        operation=args.operation,
        card_type=args.type,
        provider=provider,
        language=args.language,
        country=args.country,
        node_url=args.node_url,
        accept_suggestions=args.accept_suggestions,
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        _write(result.card, args.output)
        lines = [f"source: {result.source_kind}", f"auto-filled: {', '.join(result.filled) or '-'}"]
        for path, value in result.suggestions.items():
            lines.append(f"suggestion: {path} = {value}  (accept with --accept-suggestions)")
        lines += [f"warning: {w}" for w in result.warnings]
        lines.append(report_table(result.report))
        print("\n".join(lines), file=sys.stderr)
    return 0 if result.report.invocable or not args.require_invocable else 2


def cmd_assess(args: argparse.Namespace) -> int:
    from .geocard.profile import assess, report_table

    report = assess(_load(args.card), strict=True if args.strict else None)
    _emit(report.to_dict(), args.json, report_table(report))
    return 0 if report.publishable else 1


def cmd_disclose(args: argparse.Namespace) -> int:
    from .geocard.disclosure import disclose

    view = disclose(_load(args.card), args.level, include_system=args.include_system)
    _emit(view, True, "")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    from .geocard.revision import classify, diff_cards

    changes = diff_cards(_load(args.old), _load(args.new))
    kind = classify(changes)
    text = "\n".join([f"{kind}"] + [f"  {c.kind:10s} {c.tier:3s} {c.summary}" for c in changes])
    _emit({"kind": kind, "changes": [c.to_dict() for c in changes]}, args.json, text)
    return 0


def cmd_revise(args: argparse.Namespace) -> int:
    from .geocard.revision import revise

    card, record = revise(_load(args.old), _load(args.new), by=args.by, note=args.note)
    if args.json:
        print(json.dumps({"card": card, "record": record.to_dict()}, ensure_ascii=False, indent=2))
    else:
        _write(card, args.output)
        print(
            f"revision {record.revision}: {record.kind} (edition {record.edition})",
            file=sys.stderr,
        )
    return 0


def cmd_export_iso(args: argparse.Namespace) -> int:
    from .geocard.iso19115 import to_iso19115_xml

    xml = to_iso19115_xml(_load(args.card))
    if args.output:
        Path(args.output).write_text(xml, encoding="utf-8")
        print(f"Saved {args.output}", file=sys.stderr)
    else:
        print(xml, end="")
    return 0


def cmd_import_iso(args: argparse.Namespace) -> int:
    from .geocard.enrich import finalize
    from .geocard.iso19115 import from_iso_xml

    card = from_iso_xml(Path(args.record).read_bytes(), card_type=args.type)
    card, _, _ = finalize(card)
    _write(card, args.output)
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    from .geocard import GeoCard
    from .geocard.profile import assess, report_table
    from .registry import RegistryClient, RegistryClientError

    data = _load(args.card)
    report = assess(data)
    if not report.publishable and not args.force:
        print(report_table(report), file=sys.stderr)
        print("Not publishable (use --force to submit anyway).", file=sys.stderr)
        return 1
    try:
        with RegistryClient(args.registry, api_key=args.api_key) as client:
            outcome = client.publish(
                GeoCard.model_validate(data), node_url=args.node_url, status=args.status
            )
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    _emit(
        outcome,
        args.json,
        f"{outcome.get('status')}: {data.get('id')} ({outcome.get('kind', 'initial')})",
    )
    return 0


def add_commands(card_sub: Any) -> None:
    """Register the lifecycle subcommands under ``geonexus card``."""
    p = card_sub.add_parser("generate", help="Generate a GeoCard 1.1 draft from any source")
    p.add_argument("source", help="File, URL, STAC/OpenAPI/MCP JSON, ISO XML or GeoCard")
    p.add_argument("-o", "--output", help="Write the card to .yaml/.json")
    p.add_argument("--id")
    p.add_argument("--name")
    p.add_argument("--description")
    p.add_argument("--license")
    p.add_argument("--tag", action="append", help="Discovery tag (repeatable)")
    p.add_argument("--type", help="Force the card type (data, skill, model, ...)")
    p.add_argument("--operation", help="OpenAPI operationId to describe")
    p.add_argument("--provider", help="Metadata provider organisation")
    p.add_argument("--email", help="Metadata provider e-mail")
    p.add_argument("--language", default="eng", help="Default language (ISO 639-2/T)")
    p.add_argument("--country", help="ISO 3166-1 country code")
    p.add_argument("--node-url", help="Node URL used as citation identifier codespace")
    p.add_argument(
        "--accept-suggestions",
        action="store_true",
        help="Write heuristic suggestions (subject categories, execution mode)",
    )
    p.add_argument(
        "--require-invocable",
        action="store_true",
        help="Exit 2 when the technical contract is incomplete",
    )
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_generate)

    p = card_sub.add_parser(
        "assess", help="Completeness profile: discoverable/invocable/publishable"
    )
    p.add_argument("card")
    p.add_argument("--strict", action="store_true", help="Apply 1.1 rules to legacy cards")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_assess)

    p = card_sub.add_parser("disclose", help="Show a card at a disclosure tier")
    p.add_argument("card")
    p.add_argument("--level", choices=["L1", "L2", "L3"], default="L1")
    p.add_argument("--include-system", action="store_true", help="Owner view: add SYS fields")
    p.set_defaults(func=cmd_disclose)

    p = card_sub.add_parser("diff", help="Contract-aware diff of two card revisions")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_diff)

    p = card_sub.add_parser("revise", help="Produce the next revision of a card")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("-o", "--output")
    p.add_argument("--by")
    p.add_argument("--note")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_revise)

    p = card_sub.add_parser("export-iso", help="Export a card as ISO 19115-3 XML")
    p.add_argument("card")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_export_iso)

    p = card_sub.add_parser("import-iso", help="Import an ISO 19115-3 / 19139 record")
    p.add_argument("record")
    p.add_argument("-o", "--output")
    p.add_argument("--type", help="Force the card type")
    p.set_defaults(func=cmd_import_iso)

    p = card_sub.add_parser("publish", help="Register a card, or submit a revision")
    p.add_argument("card")
    p.add_argument("--registry", required=True)
    p.add_argument("--node-url", required=True, help="Endpoint of the node that owns the asset")
    p.add_argument("--api-key")
    p.add_argument("--status", choices=["pending", "approved"])
    p.add_argument("--force", action="store_true", help="Submit even if not publishable")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_publish)
