"""Case 14: let an AI assistant call the node. The same resources served as official MCP tools.

Input : MCP tools/list and tools/call over Streamable HTTP, with the node key in X-API-Key
Output: the tool list and a geo_execute result, exactly as an assistant receives them
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import factory_node, free_port, load_case, node_key, serve  # noqa: E402

from geonexus.mcp_client import MCPClientError, MCPToolClient  # noqa: E402

for noisy in ("httpx", "httpx2", "mcp"):  # the MCP libraries log every HTTP exchange at INFO
    logging.getLogger(noisy).setLevel(logging.WARNING)

c08 = load_case("c08_season_2023")
port = free_port()
node = factory_node(
    "ke-rain",
    "Eastern Kenya rainfall",
    c08.resources,
    {"season_report": c08.season_report},
    port=port,
)


def body(result):
    return result.get(
        "structuredContent", result
    )  # MCP returns structured JSON next to a text copy


# create_mcp_app() serves MCP at /mcp; `geonode-factory serve inventory.json --protocol mcp` does the same from the CLI.
with serve(node.create_mcp_app(), port) as url:
    mcp = MCPToolClient.http(f"{url}/mcp", headers={"X-API-Key": node_key()})
    print("MCP tools:", [t.name for t in mcp.list_tools()])
    caps = body(mcp.call_tool("geo_capabilities", {}))
    print("geo_capabilities -> skills:", sorted(s["name"] for s in caps["skills"]))
    out = body(
        mcp.call_tool(
            "geo_execute",
            {"skill": "resource.skill.rain-season", "params": {"year": 2023, "season": "OND"}},
        )
    )["outputs"]
    print(
        "geo_execute -> OND 2023:",
        out["total_mm"],
        "mm,",
        out["percent_of_normal"],
        "% of normal, rank",
        out["rank"],
    )

    stranger = MCPToolClient.http(f"{url}/mcp", headers={"X-API-Key": "wrong"})
    print(
        "wrong key, tools/list:",
        len(stranger.list_tools()),
        "tools (listing is open; running is not)",
    )
    try:
        stranger.call_tool(
            "geo_execute",
            {"skill": "resource.skill.rain-season", "params": {"year": 2023, "season": "OND"}},
        )
    except MCPClientError as e:
        print("wrong key, geo_execute: refused -", type(e).__name__)
    print(f"\nAssistant settings: Streamable HTTP at {url}/mcp with header X-API-Key: <node key>")
