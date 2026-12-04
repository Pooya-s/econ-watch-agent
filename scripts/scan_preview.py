"""Preview of what the agent's scan step will see: latest_change for every series.

Run offline (cache only):  ECON_WATCH_OFFLINE=1 .venv/Scripts/python -m scripts.scan_preview
The |z| >= 2 / 5-year high-low thresholds shown here are the PROPOSED flag rules (PROJECT_SPEC §4);
the real rules will live in agent/rules.py.
"""
from mcp_server.indicators import INDICATORS
from mcp_server.server import latest_change

print(f"{'indicator':18s} {'geo':5s} {'period':8s} {'value':>7s} {'change':>7s} {'z':>6s}  5y-high 5y-low  flag?")
for ind_id, ind in INDICATORS.items():
    for geo in ind["geos"]:
        r = latest_change(ind_id, geo)
        flag = (r["z_score"] is not None and abs(r["z_score"]) >= 2) or r["is_5y_high"] or r["is_5y_low"]
        print(f"{ind_id:18s} {geo:5s} {r['latest_period']:8s} {r['latest_value']:7.3f} {r['change']:7.3f} "
              f"{r['z_score']:6.2f}  {str(r['is_5y_high']):7s} {str(r['is_5y_low']):6s}  {'FLAG' if flag else ''}")
