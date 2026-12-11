"""Shared helpers for the case studies: paths, study areas, keys and a throw-away local node.

Nothing here is part of the SDK. It keeps each case short.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import socket
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

# Study areas (west, south, east, north; EPSG:4326)
NAIROBI_BBOX = [36.65, -1.45, 37.11, -1.16]  # Nairobi County
SHORT_RAINS_BBOX = [37.5, -3.5, 40.5, 0.5]  # semi-arid eastern Kenya, rain mostly Oct-Dec
NINO34_BBOX = [-170.0, -5.0, -120.0, 5.0]  # Nino 3.4 region, 5S-5N, 170W-120W


def out_dir(case_file: str) -> Path:
    """Each case writes its results next to itself, under out/."""
    path = Path(case_file).resolve().parent / "out"
    path.mkdir(exist_ok=True)
    return path


def node_key(env: str = "GEONEXUS_NODE_API_KEY") -> str:
    """The key callers must send. Taken from the environment; a random one for local demos."""
    key = os.environ.get(env)
    if not key:
        key = secrets.token_urlsafe(32)
        os.environ[env] = key
    return key


def read_key(name: str) -> str:
    """Key of another node: GEONEXUS_KEY_<NAME> or ~/.config/geonexus/<name>.key (never printed)."""
    env = os.environ.get("GEONEXUS_KEY_" + name.upper().replace("-", "_"))
    if env:
        return env.strip()
    path = Path.home() / ".config" / "geonexus" / f"{name}.key"
    if not path.exists():
        raise SystemExit(f"no key for {name}: set GEONEXUS_KEY_{name.upper()} or create {path}")
    return path.read_text().strip()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


LOG = HERE / "logs" / "node.log"


@contextlib.contextmanager
def serve(app, port: int, host: str = "127.0.0.1"):
    """Run an ASGI app in a background thread for the duration of a with-block.

    The node's own log (tracebacks of failed calls included) goes to logs/node.log, not the console.
    """
    import logging

    import httpx
    import uvicorn

    LOG.parent.mkdir(exist_ok=True)
    log = logging.getLogger("geonexus")
    if not any(isinstance(h, logging.FileHandler) for h in log.handlers):
        handler = logging.FileHandler(LOG)
        handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False

    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        with contextlib.suppress(httpx.HTTPError):
            if (
                httpx.get(f"http://{host}:{port}/health", timeout=1, trust_env=False).status_code
                < 500
            ):
                break
        time.sleep(0.1)
    try:
        yield f"http://{host}:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def client(endpoint: str, key: str | None, timeout: float = 120):
    """A GeoMCP client that ignores proxy variables (nodes are on loopback or a private network)."""
    import httpx

    from geonexus.geomcp import GeoMCPClient

    return GeoMCPClient(
        endpoint,
        api_key=key,
        timeout=timeout,
        client=httpx.Client(base_url=endpoint, timeout=timeout, trust_env=False),
    )


def factory_node(
    node_id: str,
    name: str,
    resources,
    handlers=None,
    *,
    port: int,
    root=None,
    credentials=None,
    endpoint: str | None = None,
    **inventory,
):
    """Build a FactoryNode from ResourceSpecs, the way a start script does (see case 3).

    endpoint is the address other machines use; it goes into every GeoCard's access block (default: loopback).
    """
    from geonexus.admission.models import NodeDeclaration
    from geonexus.node_factory import FactoryNode, Inventory

    inv = Inventory(
        node=NodeDeclaration(
            node_id=node_id,
            name=name,
            operator="GeoNexus case studies",
            endpoint=endpoint or f"http://127.0.0.1:{port}",
        ),
        resource_root=str(root or DATA),
        resources=list(resources),
        **inventory,
    )
    return FactoryNode(inv, api_key=node_key(), handlers=handlers or {}, credentials=credentials)


def load_case(folder: str, module: str = "run"):
    """Import another case's module by path (e.g. case 9 reuses case 8's data card)."""
    import importlib.util

    path = HERE / folder / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"{folder}.{module}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
