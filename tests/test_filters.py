"""Check that the filtered KPIs add up. Run: python tests/test_filters.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import data  # noqa: E402

tables = {n: data.load(n) for n in ("trips", "trucks", "routes", "route_demand", "truck_status", "incidents")}
saved = data.load("kpi_daily").sort_values(["date", "region"], ignore_index=True)
counts = [c for c in saved if c not in ("date", "region")]
full = data.build_kpi(tables)

assert (full[["date", "region"]] == saved[["date", "region"]]).all().all()
assert (full[counts] == saved[counts]).all().all()
print("PASS no filter gives the same numbers as kpi_daily")

both = [data.build_kpi(tables, owners=(o,))[["trips", "ontime_trips", "incidents", "cost_vnd"]].sum() for o in ("In-house", "Vendor")]
assert (sum(both) == full[["trips", "ontime_trips", "incidents", "cost_vnd"]].sum()).all()
print("PASS in-house + vendor = total")

types = [data.build_kpi(tables, types=(t,))[counts].sum() for t in ("5T", "8T", "15T")]
assert (sum(types) == full[counts].sum()).all()
print("PASS the three truck types add up to the total")
