"""Explicit operations service launcher. Does not start nodes or approve resources."""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="geonode-ops")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8791)
    args = parser.parse_args(argv)
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        from ..admission import AdmissionService, NodeAnnouncement, Principal, RatingPolicy
        from ..remediation.journal import RepairJournal
        from .federation import FederationOperations
        from .transport import GatewayIdentity, create_operations_app
        from .workers import AuditWorker, RegistrySubscriptions

        path = args.config.resolve()
        if path.stat().st_size > 512 * 1024:
            raise ValueError("Configuration exceeds 512 KiB")
        config = json.loads(path.read_text())
        root = (path.parent / config["state_dir"]).resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)

        def key(ref):
            value = (path.parent / ref).resolve().read_bytes()
            private = load_pem_private_key(value, password=None)
            if not isinstance(private, Ed25519PrivateKey):
                raise ValueError("Ed25519 key required")
            return private

        reviewers = {
            r["id"]: {
                "org": r["organization"],
                "checks": set(r["checks"]),
                "enabled": r.get("enabled", True),
                "public_key": Ed25519PublicKey.from_public_bytes(
                    base64.b64decode(r["public_key"], validate=True)
                ),
            }
            for r in config.get("reviewers", [])
        }
        admission = AdmissionService(
            root / "admission.sqlite3",
            RatingPolicy(
                version="readiness-v2",
                trusted_issuers=frozenset(reviewers),
                require_execution_verified=True,
            ),
        )
        service = FederationOperations(
            root / "operations.sqlite3",
            registry_id=config["registry_id"],
            signing_key=key(config["signing_key_file"]),
            reviewers=reviewers,
            peer_keys={
                p["id"]: Ed25519PublicKey.from_public_bytes(
                    base64.b64decode(p["public_key"], validate=True)
                )
                for p in config.get("peers", [])
            },
            home_registries=config.get("home_registries", {}),
            daily_audits=config.get("daily_audits", 100),
            admission=admission,
            node_organizations=config["node_organizations"],
        )
        admission.operations = service
        for item in config.get("announcements", []):
            declaration = NodeAnnouncement.model_validate_json(
                (path.parent / item["file"]).read_text()
            )
            with service.db() as db:
                present = db.execute(
                    "SELECT 1 FROM op_nodes WHERE node=?", (declaration.node.node_id,)
                ).fetchone()
            if not present:
                admission.submit(
                    declaration,
                    Principal(subject=item["owner"], scopes=frozenset({"nodes:submit"})),
                )
        tokens = {
            os.environ[a["key_env"]]: Principal(subject=a["subject"], scopes=frozenset(a["scopes"]))
            for a in config.get("api_principals", [])
        }
        if "" in tokens:
            raise ValueError("Empty operations credential")
        gateway = None
        if config.get("gateway_key_env"):
            gateway = GatewayIdentity(
                service, os.environ[config["gateway_key_env"]], config.get("gateway_scopes", [])
            )

        async def authenticate(request):
            if request.headers.get("x-geo-ops-actor"):
                if not gateway:
                    raise PermissionError("Platform gateway is not enrolled")
                return await gateway(request)
            return tokens.get(request.headers.get("x-api-key"))

        workers: list[AuditWorker | RegistrySubscriptions] = []
        if config.get("local_inspector"):
            inspector = config["local_inspector"]
            workers.append(
                AuditWorker(
                    service,
                    reviewer=inspector["id"],
                    private_key=key(inspector["signing_key_file"]),
                    endpoints=inspector["endpoints"],
                    tools=inspector.get("tools"),
                )
            )
        peers = {
            p["id"]: {"url": p["url"], "api_key": os.environ[p["key_env"]]}
            for p in config.get("peers", [])
        }
        if peers:
            workers.append(RegistrySubscriptions(service, peers))
        app = create_operations_app(
            service,
            authenticate,
            journal=RepairJournal(root / "repairs.sqlite3", admission),
            workers=workers,
        )
        from ..admission.transport import create_admission_app

        # Mounted /admission: human reviews/catalog/ratings stay the existing admission API.
        app.mount("/admission", create_admission_app(admission, authenticate))
        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port)
        return 0
    except (ValueError, KeyError, OSError, TypeError):
        parser.exit(
            2,
            "Invalid operations configuration, enrolled key, secret reference or snapshot. Nothing was approved.\n",
        )


if __name__ == "__main__":
    raise SystemExit(main())
