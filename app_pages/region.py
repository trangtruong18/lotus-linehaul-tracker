import streamlit as st

from tracker import data, ui

f = ui.sidebar_filters()
kpi, targets = ui.filtered_kpi(f["types"], f["owners"], f["routes"]), ui.table("kpi_targets")
start, end = f["start"], f["end"]

st.title("Region Deep Dive")
c1, c2, _ = st.columns([1, 1, 2])
with c1:
    region = st.selectbox("Region to study", f["regions"])
with c2:
    metric = st.selectbox("KPI", data.KPIS, format_func=lambda m: data.METRICS[m][0])
name, unit = data.METRICS[metric][0], data.METRICS[metric][4]

mine = data.weekly(kpi[kpi.region == region], metric).set_axis(["x", "y"], axis=1)
others = kpi[kpi.region.isin(f["regions"]) & (kpi.region != region)]
if mine["y"].isna().all():
    st.info(f"{name}: {ui.why_missing(metric, f).lower()}.")
else:
    lines = [(region, mine, ui.BLUE)]
    if not others.empty:
        lines.append(("Other regions", data.weekly(others, metric).set_axis(["x", "y"], axis=1), ui.GRAY))
    st.markdown(f"**{name} by week: {region}{' and the other regions' if len(lines) > 1 else ''}** (selected period shaded)")
    ui.show(ui.line(lines, unit, data.target(targets, metric, region), shade=(start, end)), "compare")

trucks = ui.table("trucks")
done = ui.completed_trips(f, [region])
status = ui.pick(ui.table("truck_status").merge(trucks[["truck_id", "truck_type", "ownership"]], on="truck_id"), f, [region])
left, right = st.columns(2)
with left:
    late = done.loc[done.is_ontime == 0, "delay_reason"].value_counts()
    st.markdown(f"**Why trips were late** ({late.sum():,} late trips)")
    if late.empty:
        st.info("No late trips for these filters.")
    else:
        ui.show(ui.bars(late.index, late.values, digits=0), "delay")
with right:
    idle = status.loc[status.status == "Idle", "idle_reason"].value_counts()
    st.markdown(f"**Why in-house trucks were idle** ({idle.sum():,} truck-days)")
    if f["routes"]:
        st.caption("Trucks aren't tied to one route, so the route filter doesn't apply here.")
    if idle.empty:
        st.info("No idle in-house trucks for these filters.")
    else:
        ui.show(ui.bars(idle.index, idle.values, digits=0), "idle")

st.markdown("**Daily volume: forecast and actual new parcels**")
if f["owners"]:
    st.caption("Volume belongs to a route, so the truck owner filter doesn't apply here.")
demand = ui.pick(ui.table("route_demand").merge(ui.table("routes")[["route_id", "truck_type"]], on="route_id"), f, [region])
daily = demand.groupby("date", as_index=False)[["forecast_parcels", "new_parcels"]].sum()
ui.show(ui.line([("Actual", daily[["date", "new_parcels"]].set_axis(["x", "y"], axis=1), ui.BLUE),
                 ("Forecast", daily[["date", "forecast_parcels"]].set_axis(["x", "y"], axis=1), ui.GRAY)]), "demand")

st.markdown("**Routes, lowest on-time rate first**")
if done.empty:
    st.info("No trips match these filters.")
    st.stop()
r = done.groupby("route_id").agg(trips=("trip_id", "count"), ontime=("is_ontime", "sum"),
                                 loaded=("loaded_parcels", "sum"), capacity=("capacity_parcels", "sum"),
                                 cost=("cost_vnd", "sum")).reset_index()
r["On-time %"] = (r.ontime / r.trips * 100).astype(float).round(1)
r["Occupancy %"] = (r.loaded / r.capacity * 100).astype(float).round(1)
r["VND per parcel"] = (r.cost / r.loaded).astype(float).round(0)
r = r.merge(ui.table("routes")[["route_id", "origin_hub", "destination_hub", "distance_km"]], on="route_id")
st.dataframe(r.sort_values("On-time %")[["route_id", "origin_hub", "destination_hub", "distance_km", "trips",
                                         "On-time %", "Occupancy %", "VND per parcel"]]
             .rename(columns={"route_id": "Route", "origin_hub": "From", "destination_hub": "To",
                              "distance_km": "Distance (km)", "trips": "Trips"}),
             width="stretch", hide_index=True)
