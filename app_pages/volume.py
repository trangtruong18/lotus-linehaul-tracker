import streamlit as st

from tracker import ui

f = ui.sidebar_filters()
st.title("Volume and Network")
measure = st.segmented_control("Measure", ["Moved parcels", "Left-behind parcels"], default="Moved parcels",
                               required=True)
lanes = ui.lanes()

if measure == "Moved parcels":
    df = ui.completed_trips(f)[["route_id", "planned_departure", "loaded_parcels"]].copy()
    df["hour"] = df.planned_departure.str[11:13].astype(int)
    df = df.rename(columns={"loaded_parcels": "parcels"})
    time_note = "planned departure hour of each trip"
else:
    if f["owners"]:
        st.info("Left-behind parcels aren't split by truck owner. Clear the truck owner filter to see them.")
        st.stop()
    df = ui.pick(ui.table("route_demand").merge(lanes[["route_id", "truck_type", "base_departure_hour"]], on="route_id"), f)
    df = df.rename(columns={"left_behind_parcels": "parcels", "base_departure_hour": "hour"})
    time_note = "first departure hour of the route"
    st.caption("Counted at the end of each day, so a parcel left behind for two days counts twice.")
df["parcels"] = df["parcels"].astype(float)
if df["parcels"].sum() == 0:
    st.info("No parcels for these filters.")
    st.stop()

by_lane = df.groupby("route_id", as_index=False)["parcels"].sum().merge(lanes, on="route_id")
by_lane = by_lane[by_lane.parcels > 0]

# 1. When
hourly = df.groupby(["route_id", "hour"], as_index=False)["parcels"].sum()
hourly = hourly.merge(lanes[["route_id", "region", "direction"]], on="route_id")
peak = hourly.groupby("hour")["parcels"].sum()
st.subheader("When")
split = st.segmented_control("Colour by", ["Region", "Direction"], default="Region", required=True)
st.markdown(f"**{measure} by {time_note}.** Peak: {peak.idxmax():02d}:00 ({peak.max():,.0f})")
ui.show(ui.stacked(hourly, "hour", split.lower(), "parcels",
                   ui.REGION_COLOURS if split == "Region" else ui.DIRECTION_COLOURS), "hours")

# 2. Where
st.subheader("Where")
c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
width = c1.slider("Line width, lowest to highest volume", 1, 20, (1, 9))
names = c2.toggle("Hub names", value=True)
ui.show(ui.flow_map(by_lane, "parcels", measure, width, names), "map")
st.caption("Hub positions are invented. Filter to one region to zoom in on its routes.")

# 3. Which hubs and lanes
st.subheader("Which hubs and lanes")
top = by_lane.groupby("origin_hub")["parcels"].sum().nlargest(10)
st.markdown(f"**Top {len(top)} origin hubs, {measure.lower()}**")
ui.show(ui.bars(top.index, top.values, digits=0), "hubs")

by_lane["share_region"] = by_lane.parcels / by_lane.groupby("region").parcels.transform("sum") * 100
by_lane["share_all"] = by_lane.parcels / by_lane.parcels.sum() * 100
detail = by_lane.sort_values("parcels", ascending=False)[
    ["region", "origin_hub", "destination_hub", "direction", "parcels", "share_region", "share_all"]]
st.markdown("**Lane detail**")
st.dataframe(detail, hide_index=True, width="stretch", column_config={
    "region": "Region", "origin_hub": "From", "destination_hub": "To", "direction": "Direction",
    "parcels": st.column_config.ProgressColumn(measure, format="localized", min_value=0, max_value=float(detail.parcels.max())),
    "share_region": st.column_config.NumberColumn("% of region", format="%.1f%%"),
    "share_all": st.column_config.NumberColumn("% of all shown", format="%.1f%%")})
st.download_button("Download CSV", detail.to_csv(index=False).encode("utf-8-sig"), "lane_detail.csv", "text/csv")
