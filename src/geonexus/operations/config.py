"""Explicit local deployment configuration. Secrets are resolved from environment only."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .quota import NodeGovernance, QuotaLedger, TenantLimits


def node_policy(path):
    path = Path(path).resolve()
    if path.stat().st_size > 512 * 1024:
        raise ValueError("Node policy exceeds 512 KiB")
    config = json.loads(path.read_text())
    if set(config) - {"state_dir", "principals", "default_limits", "credentials"}:
        raise ValueError("Unknown node policy fields")
    root = (path.parent / config["state_dir"]).resolve()
    principals = {}
    limits: dict[tuple[str, str], TenantLimits] = {}
    for item in config["principals"]:
        key = os.environ.get(item["key_env"], "")
        if not key or key in principals:
            raise ValueError("Missing or duplicated node credential")
        identity = {k: item[k] for k in ["subject", "tenant", "scopes"]}
        identity.update({k: item[k] for k in ["issuer", "key_id", "policy_version"] if k in item})
        budget = TenantLimits(**item.get("limits", config.get("default_limits", {})))
        budget_id = (identity.get("issuer", "local"), identity["tenant"])
        if budget_id in limits and limits[budget_id] != budget:
            raise ValueError("Conflicting local tenant limits")
        limits[budget_id] = budget
        principals[key] = identity
    default = TenantLimits(**config.get("default_limits", {}))
    entries = {
        (e.get("issuer", "local"), e["tenant"], e["resource"], e["reference"]): e["key_env"]
        for e in config.get("credentials", [])
    }

    def credential(context, resource, reference):
        name = entries.get((context.issuer, context.tenant, resource, reference))
        if not name or not os.environ.get(name):
            raise PermissionError("Tenant resource credential unavailable")
        return os.environ[name]

    governance = NodeGovernance(
        QuotaLedger(root / "quota.sqlite3"),
        root / "workspaces",
        limits=lambda c: limits.get((c.issuer, c.tenant), default),
        credentials=credential,
    )
    return governance, principals
