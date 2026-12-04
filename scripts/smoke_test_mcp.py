"""Hand test of the MCP server through a REAL MCP client over stdio.

This is exactly how the agent will talk to the server: start it as a subprocess, do the
MCP handshake, list its tools, call them. It runs OFFLINE (ECON_WATCH_OFFLINE=1), so it
only reads the cache filled by scripts/check_sources.py and sends no web requests.

Run:     .venv/Scripts/python -m scripts.smoke_test_mcp
Verify:  every line ends in PASS; the z-score is recomputed here independently from the
         raw series (plain Python) and must match what the server says.
"""

import asyncio
import json
import statistics
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

SERVER = StdioServerParameters(
    command=sys.executable,  # the same .venv Python that runs this script
    args=["-m", "mcp_server.server"],
    env=get_default_environment() | {"ECON_WATCH_OFFLINE": "1"},
)
results: list[bool] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {label}  {detail}")


def payload(res):
    """Tool results carry JSON in structuredContent (lists are wrapped in {'result': ...})."""
    data = res.structuredContent
    return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data


async def main() -> None:
    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            check("handshake", init.serverInfo.name == "econ-watch-data", init.serverInfo.name)

            tools = sorted(t.name for t in (await session.list_tools()).tools)
            check("tools listed", tools == ["compare_geos", "get_series", "latest_change", "list_indicators"], str(tools))

            inds = payload(await session.call_tool("list_indicators", {}))
            check("list_indicators", len(inds) == 3, ", ".join(i["indicator_id"] for i in inds))

            s = payload(await session.call_tool("get_series", {"indicator_id": "hicp_inflation", "geo": "IT", "start": "2026-01"}))
            check("get_series IT inflation", len(s["observations"]) > 0 and "url" in s["provenance"],
                  f"{s['observations'][-1]} from {s['provenance']['dataset']}")

            c = payload(await session.call_tool("compare_geos", {"indicator_id": "bond_yield_10y", "start": "2026-09"}))
            check("compare_geos bond yields", len(c["rows"]) >= 1, json.dumps(c["rows"][-1]))

            # Independent recomputation of latest_change from the raw series.
            lc = payload(await session.call_tool("latest_change", {"indicator_id": "hicp_inflation", "geo": "IT"}))
            full = payload(await session.call_tool("get_series", {"indicator_id": "hicp_inflation", "geo": "IT", "start": "2000-01"}))
            v = [o["value"] for o in full["observations"]]
            ch = [b - a for a, b in zip(v[:-1], v[1:])]
            z = (ch[-1] - statistics.fmean(ch[-61:-1])) / statistics.stdev(ch[-61:-1])
            check("latest_change z-score matches recomputation", abs(z - lc["z_score"]) < 0.01,
                  f"server z={lc['z_score']}, recomputed z={z:.2f}, change={lc['change']} ({lc['previous_period']}->{lc['latest_period']})")

            bad = await session.call_tool("get_series", {"indicator_id": "gdp", "geo": "IT"})
            check("unknown indicator is a clean tool error", bad.isError, bad.content[0].text[:90])

    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


asyncio.run(main())
