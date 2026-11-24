"""Explicit generation/inspection/serve commands; no background auto-start."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from ..admission import NodeDeclaration, RatingPolicy, rate_node, rate_resource
from ..admission.assessment import assessment_document
from .factory import FactoryNode, bounded_file
from .models import Inventory
from .project import generate_project, scan_files


def main(argv=None):
    parser = argparse.ArgumentParser(prog="geonode-factory")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("resource_root", type=Path)
    init.add_argument("--node-id", required=True)
    init.add_argument("--name", required=True)
    init.add_argument("--operator", required=True)
    init.add_argument("--endpoint", required=True)
    init.add_argument("--output", type=Path, required=True)
    init.add_argument("--include-local-compute", action="store_true")
    for name in ["generate", "inspect", "serve"]:
        command = commands.add_parser(name)
        command.add_argument("inventory", type=Path)
        if name != "serve":
            command.add_argument("--output", type=Path, required=True)
        else:
            command.add_argument("--protocol", choices=["geomcp", "mcp"], default="geomcp")
            command.add_argument("--host", default="127.0.0.1")
            command.add_argument("--port", type=int)
            command.add_argument(
                "--node-policy",
                type=Path,
                help="Explicit local tenant/quota policy; secrets use environment references",
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            inventory = Inventory(
                node=NodeDeclaration(
                    node_id=args.node_id,
                    name=args.name,
                    operator=args.operator,
                    endpoint=args.endpoint,
                ),
                resource_root=str(args.resource_root.resolve()),
                resources=scan_files(args.resource_root),
            )
            if args.include_local_compute:
                from .models import ResourceSpec

                inventory = inventory.model_copy(
                    update={
                        "resources": [
                            *inventory.resources,
                            ResourceSpec(
                                resource_id="compute.local",
                                kind="compute",
                                adapter="local-compute",
                                name="Local CPU capacity",
                                description="Local inspection; independent capacity validation remains unknown",
                            ),
                        ]
                    }
                )
            result = generate_project(inventory, args.output)
        else:
            inventory = Inventory.model_validate(
                yaml.safe_load(
                    bounded_file(args.inventory.parent.resolve(), args.inventory.name, 2_000_000)
                )
            )
            if args.command == "generate":
                result = generate_project(inventory, args.output)
            else:
                key = os.environ.get("GEONEXUS_NODE_API_KEY")
                if args.command == "serve" and not key and not args.node_policy:
                    raise ValueError("Set an execution key")
                governance, principals = None, None
                if args.command == "serve" and args.node_policy:
                    from ..operations.config import node_policy

                    governance, principals = node_policy(args.node_policy)
                factory = FactoryNode(
                    inventory,
                    api_key=key if principals else key or "inspection-only-no-server",
                    governance=governance,
                    api_key_principals=principals,
                )
                if args.command == "inspect":
                    announcement = factory.announcement()
                    policy = RatingPolicy(version="readiness-v2", require_execution_verified=True)
                    raw = {
                        "manifest_digest": announcement.digest,
                        "policy_version": policy.version,
                        "node": rate_node(announcement, policy=policy).model_dump(mode="json"),
                        "resources": {
                            r.resource_id: rate_resource(r, policy=policy).model_dump(mode="json")
                            for r in announcement.resources
                        },
                    }
                    document = assessment_document(announcement, raw)
                    args.output.mkdir(parents=True, exist_ok=False)
                    (args.output / "announcement.json").write_text(
                        announcement.model_dump_json(indent=2)
                    )
                    (args.output / "assessment.json").write_text(
                        json.dumps(document, ensure_ascii=False, indent=2)
                    )
                    from ..remediation import diagnose, write_bundle

                    write_bundle(
                        diagnose(document["snapshot"], document), args.output / "remediation"
                    )
                    result = {
                        "resources": len(announcement.resources),
                        "output": str(args.output),
                        "mode": "offline_no_execution_or_attestation",
                    }
                else:
                    import uvicorn

                    from ..geomcp.security import require_secure_bind

                    require_secure_bind(factory.node.server, args.host)  # C7
                    target = urlsplit(inventory.node.endpoint)
                    if args.protocol == "mcp":
                        app = factory.create_mcp_app()
                    else:
                        app = factory.create_app()
                    uvicorn.run(
                        app,
                        host=args.host,
                        port=args.port or target.port or 8787,
                    )
                    return 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, TypeError, KeyError):
        parser.exit(
            2,
            "Invalid inventory, unsupported adapter, missing credentials or existing output. No automatic approval performed.\n",
        )


if __name__ == "__main__":
    raise SystemExit(main())
