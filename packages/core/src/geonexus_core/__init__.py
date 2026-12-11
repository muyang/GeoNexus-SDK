"""GeoNexus SDK for Python — kernel edition.

The layers that know only **cards and the protocol**:

* :mod:`geonexus_core.geocard` — the contract (model, validation, builder, loader)
* :mod:`geonexus_core.geomcp` — the protocol (JSON-RPC envelope, methods, client)
* :mod:`geonexus_core.registry` — discovery (register, search, review)
* :mod:`geonexus_core.planning` — planning contracts (profile roles, TaskSpec)
* :mod:`geonexus_core.agent_contracts` — delegation contracts

The import name is ``geonexus_core`` so this package can coexist with the full
SDK (``geonexus``) in one environment; the same suffix is used by the Rust
(``geonexus_core``) and TypeScript (``@geonexus/core``) editions.

Server runtimes, adapters (OGE, STAC, OGC), the task graph and the CLI live in
the full SDK; they are deliberately absent here.
"""

__version__ = "1.2.0"
__all__ = ["__version__"]
