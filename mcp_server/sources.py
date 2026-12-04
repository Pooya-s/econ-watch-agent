"""HTTP clients for Eurostat and the ECB, with a small disk cache.

What this file does, in order:
  1. build the request URL for an indicator (all watched countries in ONE request);
  2. return the cached response if it is fresh enough, otherwise fetch it once;
  3. parse the response into  {geo: [{"period": "2026-10", "value": 1.8}, ...]}
     plus provenance (URL, dataset, retrieval time) that every tool result carries.

Why a cache: all requests leave from the owner's own IP. During development we run the
code many times, and we must not hammer public APIs. Settings (environment variables):
  ECON_WATCH_CACHE_DIR        where responses are stored (default: <repo>/.cache/http)
  ECON_WATCH_CACHE_TTL_HOURS  how old a cached response may be before refetching (default 12)
  ECON_WATCH_OFFLINE=1        never touch the network; use whatever is cached
                              (this is how the evaluation runs on saved fixtures)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

from mcp_server.indicators import FETCH_START, INDICATORS

REPO_ROOT = Path(__file__).resolve().parent.parent
EUROSTAT_BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
ECB_BASE = "https://data-api.ecb.europa.eu/service/data"
# An honest user agent: says what is calling, does not pretend to be a browser.
USER_AGENT = "econ-watch-agent/0.1 (personal research project; weekly run)"


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def _cache_dir() -> Path:
    d = Path(os.environ.get("ECON_WATCH_CACHE_DIR", REPO_ROOT / ".cache" / "http"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cache_path(url: str, label: str) -> Path:
    digest = hashlib.sha1(url.encode()).hexdigest()[:10]
    return _cache_dir() / f"{label}_{digest}.json"


def _fetch_json(url: str, label: str) -> dict:
    """Return {"url", "retrieved_at", "from_cache", "body"} for a URL, using the cache."""
    path = _cache_path(url, label)
    offline = os.environ.get("ECON_WATCH_OFFLINE") == "1"
    ttl_hours = float(os.environ.get("ECON_WATCH_CACHE_TTL_HOURS", "12"))

    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        age_h = (
            datetime.now(timezone.utc) - datetime.fromisoformat(cached["retrieved_at"])
        ).total_seconds() / 3600
        if offline or age_h < ttl_hours:
            return {**cached, "from_cache": True}

    if offline:
        raise RuntimeError(f"Offline mode and no cached response for {url}")

    resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    record = {
        "url": url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "body": resp.json(),
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return {**record, "from_cache": False}


# ---------------------------------------------------------------------------
# URL builders
# ---------------------------------------------------------------------------
def _eurostat_url(ind: dict) -> str:
    params = [("format", "JSON"), ("lang", "EN"), ("sinceTimePeriod", FETCH_START)]
    params += list(ind["filters"].items())
    params += [("geo", g) for g in ind["geos"]]
    return str(httpx.URL(f"{EUROSTAT_BASE}/{ind['dataset']}", params=params))


def _ecb_url(ind: dict) -> str:
    key = ind["key_template"].format(geo="+".join(ind["geos"]))
    params = [("format", "jsondata"), ("startPeriod", FETCH_START)]
    return str(httpx.URL(f"{ECB_BASE}/{ind['dataset']}/{key}", params=params))


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------
def _norm_period(p: str) -> str:
    """'2026M10' -> '2026-10'; '2026-10' stays as it is."""
    m = re.fullmatch(r"(\d{4})M(\d{2})", p)
    return f"{m.group(1)}-{m.group(2)}" if m else p


def _parse_eurostat(body: dict) -> dict[str, list[dict]]:
    """JSON-stat 2.0: values sit in one flat array; position = sum(index_d * stride_d)."""
    ids, sizes = body["id"], body["size"]
    strides = [1] * len(sizes)
    for i in range(len(sizes) - 2, -1, -1):
        strides[i] = strides[i + 1] * sizes[i + 1]
    cat = {d: body["dimension"][d]["category"]["index"] for d in ids}
    values = body.get("value", {})
    if isinstance(values, list):  # JSON-stat allows a dense list as well
        values = {str(i): v for i, v in enumerate(values) if v is not None}

    out: dict[str, list[dict]] = {}
    for geo, g_idx in cat["geo"].items():
        series = []
        for period, t_idx in sorted(cat["time"].items(), key=lambda kv: kv[1]):
            flat = 0
            for d, stride in zip(ids, strides):
                if d == "geo":
                    flat += g_idx * stride
                elif d == "time":
                    flat += t_idx * stride
                # every other dimension is fixed to one value, so its index is 0
            v = values.get(str(flat))
            if v is not None:
                series.append({"period": _norm_period(period), "value": float(v)})
        out[geo] = series
    return out


def _parse_ecb(body: dict) -> dict[str, list[dict]]:
    """SDMX-JSON: series keys like '0:2:0:...' index into the series dimensions."""
    struct = body["structure"]["dimensions"]
    series_dims = struct["series"]
    geo_pos = next(i for i, d in enumerate(series_dims) if d["id"] == "REF_AREA")
    periods = [v["id"] for v in struct["observation"][0]["values"]]

    out: dict[str, list[dict]] = {}
    for key, s in body["dataSets"][0]["series"].items():
        geo = series_dims[geo_pos]["values"][int(key.split(":")[geo_pos])]["id"]
        series = []
        for obs_idx, obs in sorted(s["observations"].items(), key=lambda kv: int(kv[0])):
            if obs and obs[0] is not None:
                series.append({"period": _norm_period(periods[int(obs_idx)]), "value": float(obs[0])})
        out[geo] = series
    return out


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def fetch_indicator(indicator_id: str) -> dict:
    """Fetch (or read from cache) one indicator for all its countries.

    Returns {"series": {geo: [...]}, "provenance": {...}}.
    """
    if indicator_id not in INDICATORS:
        raise ValueError(f"Unknown indicator '{indicator_id}'. Known: {sorted(INDICATORS)}")
    ind = INDICATORS[indicator_id]

    if ind["source"] == "eurostat":
        url = _eurostat_url(ind)
        raw = _fetch_json(url, f"eurostat_{ind['dataset']}")
        series = _parse_eurostat(raw["body"])
        source_updated = raw["body"].get("updated")
    elif ind["source"] == "ecb":
        url = _ecb_url(ind)
        raw = _fetch_json(url, f"ecb_{ind['dataset']}")
        series = _parse_ecb(raw["body"])
        source_updated = raw["body"].get("header", {}).get("prepared")
    else:
        raise ValueError(f"Unknown source {ind['source']}")

    return {
        "series": series,
        "provenance": {
            "source": ind["source"],
            "dataset": ind["dataset"],
            "url": url,
            "retrieved_at": raw["retrieved_at"],
            "from_cache": raw["from_cache"],
            "source_last_updated": source_updated,
        },
    }
