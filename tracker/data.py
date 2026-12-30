"""Load data and calculate KPIs. The dashboard and the assistant both use this file,
so they always give the same number."""
import sqlite3
from pathlib import Path

import pandas as pd

DB = Path(__file__).resolve().parent.parent / "data" / "tracker.db"

# metric: (label, numerator, denominator, multiplier, unit, better)
METRICS = {
    "ontime_rate": ("On-time rate", "ontime_trips", "trips", 100, "%", "Higher"),
    "occupancy_rate": ("Occupancy", "loaded_parcels", "capacity_parcels", 100, "%", "Higher"),
    "left_behind_rate": ("Left-behind rate", "left_behind_parcels", "available_parcels", 100, "%", "Lower"),
    "truck_utilization": ("Truck utilization", "operating_trucks", "inhouse_trucks", 100, "%", "Higher"),
    "geofence_rate": ("Geofence compliance", "geofence_trips", "trips", 100, "%", "Higher"),
    "incident_rate": ("Incidents per 1,000 trips", "incidents", "trips", 1000, "", "Lower"),
    "trips": ("Completed trips", "trips", None, 1, "", None),
    "incidents": ("Incidents", "incidents", None, 1, "", None),
    "cost_vnd": ("Transport cost (VND)", "cost_vnd", None, 1, "", None),
}
KPIS = [m for m, spec in METRICS.items() if spec[2]]


def load(table: str) -> pd.DataFrame:
    """Read one table and turn its date column into real dates."""
    known = {"kpi_daily", "trips", "route_demand", "truck_status", "incidents", "routes",
             "hubs", "trucks", "kpi_definitions", "kpi_targets"}
    if table not in known:
        raise ValueError(f"Unknown table: {table}")
    con = sqlite3.connect(DB)
    try:
        df = pd.read_sql(f"SELECT * FROM {table}", con)
    finally:
        con.close()
    for col in ("date", "trip_date", "incident_date"):
        if col in df:
            df[col] = pd.to_datetime(df[col])
    return df


def between(df, start, end, regions=None, date_col="date"):
    out = df[df[date_col].between(pd.Timestamp(start), pd.Timestamp(end))]
    return out[out["region"].isin(regions)] if regions else out


def value(df, metric):
    """Sum the counts first, then divide. Never average daily percentages."""
    _, num, den, mult, _, _ = METRICS[metric]
    if den is None:
        return float(df[num].sum())
    total = df[den].sum()
    return float(df[num].sum() / total * mult) if total else float("nan")


def build_kpi(tables, types=(), owners=(), routes=()):
    """Rebuild kpi_daily from the detailed tables, so truck type, owner and route can be filtered.

    With no filters the result equals kpi_daily. Some KPIs can't be split by some filters:
    - left-behind parcels belong to a route, not to a truck owner
    - truck utilization belongs to a truck, not to a route, and covers in-house trucks only
    Their counts are set to 0 in those cases, so value() returns "no data".
    """
    trips = tables["trips"].rename(columns={"trip_date": "date"})
    trips = trips.merge(tables["trucks"][["truck_id", "ownership"]], on="truck_id", how="left")
    demand = tables["route_demand"].merge(tables["routes"][["route_id", "truck_type"]], on="route_id")
    status = tables["truck_status"].merge(tables["trucks"][["truck_id", "truck_type", "ownership"]], on="truck_id")
    base = demand[["date", "region"]].drop_duplicates()   # keep every region and day

    for column, chosen in (("truck_type", types), ("ownership", owners), ("route_id", routes)):
        if chosen:   # an empty filter means "all"
            trips = trips[trips[column].isin(chosen)]
            demand = demand[demand[column].isin(chosen)] if column in demand else demand
            status = status[status[column].isin(chosen)] if column in status else status
    if owners:
        demand = demand.iloc[0:0]
    if routes:
        status = status.iloc[0:0]

    done = trips[trips.trip_status == "Completed"].copy()
    done["geofence_trips"] = done.geofence_origin * done.geofence_destination
    keys = ["date", "region"]
    t = done.groupby(keys).agg(trips=("trip_id", "count"), ontime_trips=("is_ontime", "sum"),
                               loaded_parcels=("loaded_parcels", "sum"), capacity_parcels=("capacity_parcels", "sum"),
                               geofence_trips=("geofence_trips", "sum"), cost_vnd=("cost_vnd", "sum"))
    d = demand.assign(available_parcels=demand.new_parcels + demand.carried_in_parcels)
    d = d.groupby(keys)[["left_behind_parcels", "available_parcels"]].sum()
    s = status.assign(operating=status.status == "Operating").groupby(keys).agg(
        operating_trucks=("operating", "sum"), inhouse_trucks=("truck_id", "count"))
    inc = tables["incidents"]
    i = inc[inc.trip_id.isin(done.trip_id)].rename(columns={"incident_date": "date"})
    i = i.groupby(keys).agg(incidents=("incident_id", "count"))

    out = base
    for part in (t, d, s, i):
        out = out.merge(part.reset_index(), on=keys, how="left")
    counts = [c for c in out if c not in keys]
    out[counts] = out[counts].astype("float64").fillna(0)
    return out.sort_values(keys, ignore_index=True)


def grouped(df, metric, by):
    rows = [(key, value(g, metric)) for key, g in df.groupby(by)]
    return pd.DataFrame(rows, columns=["group", "value"])


def weekly(df, metric):
    weeks = df["date"] - pd.to_timedelta(df["date"].dt.weekday, unit="D")
    return grouped(df.assign(week=weeks), metric, "week")


def target(targets, metric, region=None):
    """Target in display units. The 'all regions' target is the most common regional one."""
    t = targets[targets.kpi == metric]
    if t.empty:
        return None
    raw = t.loc[t.region == region, "target"].iloc[0] if region else t["target"].mode().iloc[0]
    return float(raw) * (100 if METRICS[metric][4] == "%" else 1)


def on_target(metric, val, tgt):
    """Compare the rounded number, so the status always agrees with what is displayed.
    Returns None when there is no data."""
    if pd.isna(val):
        return None
    val = round(val, 1)
    return val >= tgt if METRICS[metric][5] == "Higher" else val <= tgt


def fmt(metric, val):
    if pd.isna(val):
        return "no data"
    return f"{val:,.1f}{METRICS[metric][4]}" if METRICS[metric][2] else f"{val:,.0f}"
