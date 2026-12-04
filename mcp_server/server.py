"""MCP server: euro-area economic indicators from Eurostat and the ECB.

Run it on its own (it speaks MCP over stdin/stdout, so it waits silently for a client):
    .venv/Scripts/python -m mcp_server.server

Any MCP client can use it: the econ-watch agent (through langchain-mcp-adapters), the
MCP Inspector, or Claude Desktop. That is the point of an MCP server instead of plain
Python functions: one clean boundary, many possible clients.

Division of labour:
  - this server returns FACTS (values, changes, simple statistics) and their SOURCE;
  - the agent applies JUDGEMENT (thresholds, which moves to investigate, the brief).
"""

from __future__ import annotations

import statistics
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_server.indicators import INDICATORS
from mcp_server.sources import fetch_indicator

mcp = FastMCP(
    "econ-watch-data",
    instructions=(
        "Monthly euro-area indicators (inflation, unemployment, 10-year bond yields) for "
        "Italy, Germany, France, Spain and the euro area. Every result includes its source "
        "URL and retrieval time; cite them."
    ),
)

# Window for "is this move unusual?": the previous 60 monthly changes = 5 years.
WINDOW = 60


def _check(indicator_id: str, geo: str) -> dict[str, Any]:
    if indicator_id not in INDICATORS:
        raise ValueError(f"Unknown indicator_id '{indicator_id}'. Call list_indicators first.")
    ind = INDICATORS[indicator_id]
    if geo not in ind["geos"]:
        raise ValueError(f"geo '{geo}' not available for {indicator_id}. Available: {ind['geos']}")
    return ind


@mcp.tool()
def list_indicators() -> list[dict]:
    """List the indicators this server can serve, with unit, frequency, source and countries."""
    return [
        {
            "indicator_id": ind_id,
            "name": ind["name"],
            "unit": ind["unit"],
            "frequency": ind["frequency"],
            "source": f"{ind['source']}:{ind['dataset']}",
            "geos": ind["geos"],
        }
        for ind_id, ind in INDICATORS.items()
    ]


@mcp.tool()
def get_series(indicator_id: str, geo: str, start: str = "2021-01") -> dict[str, Any]:
    """Observations of one indicator for one country from `start` (YYYY-MM) onward.

    Returns the observations as [{period, value}] plus the source (dataset, URL, retrieval time).
    """
    ind = _check(indicator_id, geo)
    data = fetch_indicator(indicator_id)
    obs = [o for o in data["series"].get(geo, []) if o["period"] >= start]
    return {
        "indicator_id": indicator_id,
        "geo": geo,
        "unit": ind["unit"],
        "observations": obs,
        "latest_period": obs[-1]["period"] if obs else None,
        "provenance": data["provenance"],
    }


@mcp.tool()
def compare_geos(indicator_id: str, geos: list[str] | None = None, start: str = "2024-01") -> dict[str, Any]:
    """The same indicator for several countries, aligned by period (missing values are null).

    Leave `geos` empty to get every country this indicator covers.
    """
    ind = INDICATORS.get(indicator_id)
    if ind is None:
        raise ValueError(f"Unknown indicator_id '{indicator_id}'. Call list_indicators first.")
    geos = geos or ind["geos"]
    for g in geos:
        _check(indicator_id, g)
    data = fetch_indicator(indicator_id)
    by_geo = {g: {o["period"]: o["value"] for o in data["series"].get(g, [])} for g in geos}
    periods = sorted({p for g in geos for p in by_geo[g] if p >= start})
    return {
        "indicator_id": indicator_id,
        "unit": ind["unit"],
        "rows": [{"period": p, **{g: by_geo[g].get(p) for g in geos}} for p in periods],
        "provenance": data["provenance"],
    }


@mcp.tool()
def latest_change(indicator_id: str, geo: str) -> dict[str, Any]:
    """The latest value, its change from the previous month, and how unusual that change is.

    `z_score` compares the latest monthly change with the previous 60 monthly changes
    (5 years): (change - mean) / standard deviation. `is_5y_high` / `is_5y_low` say whether
    the latest value is above / below every value of the previous 60 months.
    """
    ind = _check(indicator_id, geo)
    data = fetch_indicator(indicator_id)
    obs = data["series"].get(geo, [])
    if len(obs) < WINDOW + 2:
        raise ValueError(f"Not enough history for {indicator_id}/{geo}: {len(obs)} observations")

    values = [o["value"] for o in obs]
    changes = [b - a for a, b in zip(values[:-1], values[1:])]
    latest_chg = changes[-1]
    past = changes[-WINDOW - 1 : -1]  # the 60 changes before the latest one
    mean, sd = statistics.fmean(past), statistics.stdev(past)
    prior_values = values[-WINDOW - 1 : -1]

    return {
        "indicator_id": indicator_id,
        "geo": geo,
        "unit": ind["unit"],
        "latest_period": obs[-1]["period"],
        "latest_value": values[-1],
        "previous_period": obs[-2]["period"],
        "previous_value": values[-2],
        "change": round(latest_chg, 4),
        "change_mean_5y": round(mean, 4),
        "change_sd_5y": round(sd, 4),
        "z_score": round((latest_chg - mean) / sd, 2) if sd > 0 else None,
        "is_5y_high": values[-1] > max(prior_values),
        "is_5y_low": values[-1] < min(prior_values),
        "provenance": data["provenance"],
    }


if __name__ == "__main__":
    mcp.run()  # stdio transport by default
