# econ-watch-agent

An autonomous agent that watches euro-area economic indicators (inflation, unemployment,
10-year bond yields for Italy, Germany, France, Spain and the euro area), flags unusual
moves, investigates them and drafts a short brief, with every number checked in code
before anything is published. Personal project, work in progress.

## Status
- [x] **MCP server** (`mcp_server/`): 4 tools over Eurostat and ECB data, tested through a real MCP client
- [ ] LangGraph agent with a code-based reviewer gate
- [ ] Weekly GitHub Actions run
- [ ] Evaluation

## Quick start (Windows, Python 3.13)
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m scripts.check_sources     # fetch the 3 indicators once (3 web requests), print latest values
.venv\Scripts\python -m scripts.smoke_test_mcp    # start the MCP server and test it through an MCP client (offline)
```

## MCP server tools
| Tool | Returns |
|---|---|
| `list_indicators()` | the indicator catalogue: unit, frequency, source, countries |
| `get_series(indicator_id, geo, start)` | observations `[{period, value}]` + source URL and retrieval time |
| `compare_geos(indicator_id, geos, start)` | one indicator for several countries, aligned by period |
| `latest_change(indicator_id, geo)` | latest value, monthly change, z-score vs the previous 60 changes, 5-year high/low |

Data sources: Eurostat `prc_hicp_minr` (HICP, ECOICOP 2), Eurostat `une_rt_m`, ECB `IRS`
(long-term interest rates). Each indicator is one request for all countries; responses are
cached on disk (`.cache/`, 12 h) so development does not hammer the public APIs.
