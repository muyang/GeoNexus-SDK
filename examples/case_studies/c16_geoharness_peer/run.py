"""Case 16: put your node into GeoHarness as a peer.

Three ways to run it:
  python run.py                      self-check: start the node locally and make the calls GeoHarness makes on a peer
  python run.py --serve --public-url http://<this machine's address>:9842
                                     keep the node up for a real GeoHarness (key from ~/.config/geonexus/ke-climate.key)
  python run.py --check http://<ggpg-host>:9861 --key-name ggpg
                                     read-only check of a node that is already running (health and geo.describe only)

GeoHarness (server/sdk/geonexus.ts) imports a peer like this: GET /health (the "node" field becomes its node id),
POST /geomcp geo.describe with X-API-Key, then each card in "geocards" goes into its registry, as approved for a
configured peer (GH_PEERS) or as pending for one an admin onboards from the UI. The key is read from
GH_NODE_KEY_<ID> or ~/.config/geonexus/<id>.key on the GeoHarness machine.
"""

import argparse
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import factory_node, free_port, load_case, node_key, read_key, serve  # noqa: E402

PEER_ID = "ke-climate"
# GH_PEERS replaces GeoHarness's built-in peer list (server/sdk/geonexus.ts), so the new value must repeat the peers in use.
GH_CURRENT = os.environ.get("GH_PEERS", "<the peers you use now, id=url,...>")


def build(port, endpoint=None):
    c06, c07, c08 = (
        load_case("c06_outlook_model"),
        load_case("c07_agent_brief"),
        load_case("c08_season_2023"),
    )
    # The declaration name is what /health reports; GeoHarness uses it as the node id, so make it the peer id.
    return factory_node(
        PEER_ID,
        PEER_ID,
        [*c08.resources, c06.resources[0], c07.spec],
        {
            "season_report": c08.season_report,
            "outlook": lambda p, ctx: c06.predict(**p),
            "brief": c07.brief,
        },
        port=port,
        endpoint=endpoint,
        timeout_seconds=30,
    )


def rpc(h, url, method, params, key=None):
    r = h.post(
        f"{url}/geomcp",
        json={"jsonrpc": "2.0", "id": "gh-check", "method": method, "params": params},
        headers={"X-API-Key": key} if key else {},
    )
    return r.status_code, r.json()


def licence(card):
    lic = card.get("license")  # a string in GeoCard 1.0, an object in some catalogues
    return (
        (lic.get("id") or lic.get("name") or "?")
        if isinstance(lic, dict)
        else (lic or "not declared")
    )


def peer_check(url, key, sample=None, key_name=None):
    """The calls GeoHarness makes on a peer, with what each answer means for the import."""
    ok = True
    with httpx.Client(trust_env=False, timeout=15) as h:
        health = h.get(f"{url}/health").json()
        print(f"1. GET /health                -> node id in GeoHarness: {health['node']!r}")
        status, body = rpc(h, url, "geo.describe", {}, key)
        cards = body["result"]["geocards"]
        print(
            f"2. geo.describe (with key)    -> {len(cards)} cards to import, {len(body['result']['skills'])} skills"
        )
        host, by_type, bad, listed = urlparse(url).hostname, {}, [], 0
        for i, c in enumerate(cards):
            ep = (c.get("access") or {}).get("endpoint", "")
            by_type[c["type"]] = by_type.get(c["type"], 0) + 1
            if (c.get("x-geonexus") or {}).get("profile") == "catalog/1":
                listed += 1  # a catalogue entry: metadata only, no endpoint by design
            elif urlparse(ep).hostname != host:
                bad.append(f"{c['id']} says {ep or 'nothing'}")
            if i < 6:
                print(f"     {c['type']:6} {c['id']:42} licence {licence(c)}")
        if len(cards) > 6:
            print(f"     ... {len(cards) - 6} more; by type {by_type}")
        print(
            f"     callable cards' endpoints: {'all on ' + host if not bad else f'{len(bad)} not on {host}, e.g. ' + bad[0]}"
            f"{f'; {listed} catalogue entries (metadata only)' if listed else ''}"
        )
        unlicensed = sum(1 for c in cards if licence(c) == "not declared")
        if unlicensed:
            print(
                f"     note: {unlicensed} of {len(cards)} cards declare no licence (imported anyway; readiness counts it as a blocker, case 12)"
            )
        if health["node"] != PEER_ID and key_name and health["node"] != key_name:
            print(
                f"     note: /health names the node {health['node']!r}, the peer id is {key_name!r}; GeoHarness lists it under the /health name"
            )
        ok &= not bad
        if sample:
            skill, params = sample
            status, body = rpc(
                h,
                url,
                "geo.execute",
                {"skill": skill, "geocards": [], "params": params, "request_id": "gh-check-1"},
                key,
            )
            out = body.get("result", {}).get("outputs", {})
            print(
                f"3. geo.execute {skill} -> {status}, {', '.join(f'{k}={out[k]}' for k in list(out)[:4])}"
            )
            status, body = rpc(
                h,
                url,
                "geo.execute",
                {"skill": skill, "geocards": [], "params": params, "request_id": "gh-check-2"},
            )
            print(
                f"4. geo.execute without key    -> HTTP {status}: GeoHarness then asks for GH_NODE_KEY_{PEER_ID.upper().replace('-', '_')}"
                f" or ~/.config/geonexus/{PEER_ID}.key"
            )
            ok &= status == 401
    return ok


def instructions(url):
    print(f"""
On the GeoHarness machine:
  1. key   : put this node's key in ~/.config/geonexus/{PEER_ID}.key (chmod 600) or GH_NODE_KEY_{PEER_ID.upper().replace("-", "_")}
  2. peer  : GH_PEERS replaces the default list, so keep the peers you use:
             export GH_PEERS="{GH_CURRENT},{PEER_ID}={url}"
             npm run dev            # cards are imported as approved (an admin configured the peer)
     or    : as an admin, Settings -> endpoint {url} -> Onboard node (cards arrive as pending for review)
  3. check : GET /api/nodes on the GeoHarness API (:8787) lists {PEER_ID}; its cards appear in the catalogue""")


ap = argparse.ArgumentParser()
ap.add_argument("--serve", action="store_true")
ap.add_argument("--host", default="0.0.0.0")
ap.add_argument("--port", type=int, default=9842)
ap.add_argument(
    "--public-url", help="address GeoHarness uses, e.g. http://100.x.y.z:9842 (Tailscale)"
)
ap.add_argument("--check", metavar="URL")
ap.add_argument("--key-name", help="with --check: key file name under ~/.config/geonexus/")
args = ap.parse_args()

if args.check:
    good = peer_check(
        args.check.rstrip("/"),
        read_key(args.key_name) if args.key_name else None,
        key_name=args.key_name,
    )
    print("\nready to import" if good else "\nfix the warnings above before adding the peer")
elif args.serve:
    if not args.public_url:
        sys.exit(
            "--serve needs --public-url, the address GeoHarness will use (it goes into every card)"
        )
    os.environ.setdefault("GEONEXUS_NODE_API_KEY", read_key(PEER_ID))  # never printed
    node = build(args.port, endpoint=args.public_url.rstrip("/"))
    with serve(node.create_app(), args.port, host=args.host):
        print(f"{PEER_ID} serving on {args.host}:{args.port}, cards advertise {args.public_url}")
        instructions(args.public_url.rstrip("/"))
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
else:
    port = free_port()
    node = build(port)
    with serve(node.create_app(), port) as url:
        good = peer_check(
            url, node_key(), sample=("resource.skill.rain-season", {"year": 2023, "season": "OND"})
        )
        print("\nall checks pass" if good else "\nsome checks failed")
        instructions(f"http://<this machine's address>:{args.port}")
