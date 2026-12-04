"""The indicator catalogue: what data this MCP server can serve.

Each entry says WHERE the data comes from (source + dataset + fixed filters), so the
server can build the request, and so every tool result can cite its source.

Design choice: one HTTP request per indicator fetches ALL watched countries at once
(Eurostat accepts several geo= params, ECB accepts IT+DE+FR in the key). A full scan is
therefore 3 requests, which keeps us polite to the public APIs.
"""

# Countries the watcher follows. Codes are Eurostat/ECB two-letter codes.
# EA21 = euro area, 21 countries (Bulgaria joined on 1 Jan 2026), back-calculated by
# Eurostat for the whole period. Verified 4 Dec 2026: EA20 returns no unemployment data
# any more. The ECB long-term-rate series are per country, so bond yields use countries only.
WATCH_GEOS = ["IT", "DE", "FR", "ES"]

# Data is always fetched from this period onward, so the cache key never changes.
# Tools then slice the series by the caller's `start`.
FETCH_START = "2015-01"

INDICATORS = {
    "hicp_inflation": {
        "name": "HICP inflation, all items (annual rate of change)",
        "unit": "% change on same month of previous year",
        "frequency": "monthly",
        "source": "eurostat",
        # prc_hicp_minr = HICP under ECOICOP version 2 (from January 2026 data).
        # The old prc_hicp_manr was frozen at Dec 2025 (checked 4 Dec 2026).
        "dataset": "prc_hicp_minr",
        # Fixed (non-geo, non-time) dimensions, so each country is exactly one series.
        "filters": {"freq": "M", "unit": "RCH_A", "coicop18": "TOTAL"},
        "geos": WATCH_GEOS + ["EA21"],
    },
    "unemployment_rate": {
        "name": "Unemployment rate, total, seasonally adjusted",
        "unit": "% of active population",
        "frequency": "monthly",
        "source": "eurostat",
        "dataset": "une_rt_m",
        "filters": {"freq": "M", "s_adj": "SA", "age": "TOTAL", "sex": "T", "unit": "PC_ACT"},
        "geos": WATCH_GEOS + ["EA21"],
    },
    "bond_yield_10y": {
        "name": "10-year government bond yield (Maastricht convergence criterion)",
        "unit": "% per annum",
        "frequency": "monthly",
        "source": "ecb",
        "dataset": "IRS",
        # ECB series key with {geo} replaced by the countries, joined with '+'.
        "key_template": "M.{geo}.L.L40.CI.0000.EUR.N.Z",
        "geos": WATCH_GEOS,
    },
}
