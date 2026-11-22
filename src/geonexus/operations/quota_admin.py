"""Owner-local recovery tool. No registry or remote settlement endpoint."""

import argparse
import json

from .config import node_policy
from .identity import InvocationContext


def main(argv=None):
    parser = argparse.ArgumentParser(prog="geonode-quota")
    for name in ("config", "subject", "tenant", "request", "operator", "reason", "evidence-digest"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--issuer", default="local")
    parser.add_argument("--cpu", type=float, required=True)
    parser.add_argument("--output-bytes", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        governance, _ = node_policy(args.config)
        context = InvocationContext(subject=args.subject, tenant=args.tenant, issuer=args.issuer)
        result = governance.ledger.settle(
            context,
            args.request,
            cpu=args.cpu,
            output_bytes=args.output_bytes,
            error="owner_reconciled_without_result",
            reconciliation={
                "operator": args.operator,
                "reason": args.reason,
                "evidence_digest": args.evidence_digest,
            },
        )
        print(
            json.dumps(
                {k: result[k] for k in ("request", "status", "cpu", "output_bytes")},
                ensure_ascii=False,
            )
        )
        return 0
    except (ValueError, KeyError, OSError, PermissionError):
        parser.exit(
            2, "Local reconciliation failed; verify identity, policy and measured evidence.\n"
        )
