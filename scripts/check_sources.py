"""Hand check of the data layer: fetch each indicator once (or read the cache) and print
the last 3 observations per country plus where the data came from.

Run:  .venv/Scripts/python -m scripts.check_sources
Verify: compare a printed value with the source website (link printed per indicator).
"""
from mcp_server.indicators import INDICATORS
from mcp_server.sources import fetch_indicator

for ind_id in INDICATORS:
    try:
        res = fetch_indicator(ind_id)
    except Exception as exc:  # show the failure, keep checking the others
        print(f"\n### {ind_id}: FAILED -> {type(exc).__name__}: {exc}")
        continue
    p = res["provenance"]
    print(f"\n### {ind_id}  ({p['source']}:{p['dataset']}, cache={p['from_cache']}, "
          f"retrieved {p['retrieved_at']}, source updated {p['source_last_updated']})")
    print(f"    {p['url']}")
    for geo, obs in res["series"].items():
        tail = ", ".join(f"{o['period']}={o['value']}" for o in obs[-3:])
        print(f"    {geo:5s} n={len(obs):3d}  first={obs[0]['period'] if obs else '-'}  last3: {tail}")
