import numpy as np
import pandas as pd
import streamlit as st

from tracker import data, ui

f = ui.sidebar_filters()
st.title("Occupancy")
trips = ui.completed_trips(f)
if trips.empty:
    st.info("No trips match these filters.")
    st.stop()
target = data.target(ui.table("kpi_targets"), "occupancy_rate")


def occupancy(df, rows, cols, min_trips=1):
    """Sum loaded and capacity first, then divide. Cells with too few trips are left blank."""
    s = df.groupby([rows, cols])[["loaded_parcels", "capacity_parcels"]].sum().astype(float)
    s = s[df.groupby([rows, cols]).size() >= min_trips]
    return (s.loaded_parcels / s.capacity_parcels * 100).unstack()


total = trips.loaded_parcels.sum() / trips.capacity_parcels.sum() * 100
st.caption(f"{f['start']:%d/%m/%Y} to {f['end']:%d/%m/%Y}: {total:.1f}% overall, target {target:g}%")

# 1. Heatmaps
t = trips.assign(hour=trips.planned_departure.str[11:13] + ":00", weekday=trips.trip_date.dt.day_name().str[:3])
long_period = (f["end"] - f["start"]).days > 31
t["when"] = t.trip_date - pd.to_timedelta(t.trip_date.dt.weekday, unit="D") if long_period else t.trip_date
wide = occupancy(t, "region", "when").sort_index(axis=1)
wide.columns = [c.strftime("%d %b") for c in wide.columns]
st.markdown(f"**By region and {'week (starting Monday)' if long_period else 'day'}**")
ui.show(ui.heatmap(wide), "heat_region")

week = occupancy(t, "weekday", "hour", min_trips=5).sort_index(axis=1)
week = week.reindex([d for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun") if d in week.index])
st.markdown("**By weekday and planned departure hour**")
if week.empty:
    st.info("Too few trips for this heatmap. Choose a longer period or fewer filters.")
else:
    ui.show(ui.heatmap(week), "heat_hour")
    st.caption("Blank cells have fewer than 5 trips.")

# 2. Routes
days = (f["end"] - f["start"]).days + 1
r = trips.groupby("route_id").agg(trips=("trip_id", "count"), loaded=("loaded_parcels", "sum"),
                                  capacity=("capacity_parcels", "sum")).astype(float).reset_index()
r = r.merge(ui.table("routes")[["route_id", "origin_hub", "destination_hub"]], on="route_id")
r["trips"] = r["trips"].astype(int)
r["occupancy"] = r.loaded / r.capacity * 100
r["parcels_per_day"] = r.loaded / days
st.markdown("**Routes: occupancy and daily volume** (bigger bubble = more trips)")
ui.show(ui.bubbles(r, target), "bubbles")

# 3. What to do about it
needed = np.ceil(r.loaded / (r.capacity / r.trips * target / 100))
r["fewer_trips"] = (r.trips - needed).clip(lower=0).astype(int)
top = r[r.fewer_trips > 0].nlargest(10, "fewer_trips")
st.markdown(f"**Where trips could be cut, if trucks were filled to the {target:g}% target**")
if top.empty:
    st.info("Every route shown already meets the occupancy target.")
else:
    ui.show(ui.bars(top.route_id + "  " + top.origin_hub + " → " + top.destination_hub, top.fewer_trips, digits=0), "cut")
    st.caption(f"Up to {r.fewer_trips.sum():,} fewer trips across all routes shown. This is an upper limit: it pools "
               "volume over the whole period, and real plans also depend on daily volume and delivery times.")
with st.expander("Data table"):
    st.dataframe(r.sort_values("occupancy")[["route_id", "origin_hub", "destination_hub", "trips", "parcels_per_day",
                                             "occupancy", "fewer_trips"]], hide_index=True, width="stretch",
                 column_config={"route_id": "Route", "origin_hub": "From", "destination_hub": "To", "trips": "Trips",
                                "parcels_per_day": st.column_config.NumberColumn("Parcels per day", format="%.0f"),
                                "occupancy": st.column_config.NumberColumn("Occupancy", format="%.1f%%"),
                                "fewer_trips": "Trips to cut (max)"})
