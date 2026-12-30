"""Shared Streamlit helpers: cached loading, sidebar filters and chart styling."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tracker import data

BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8a8a8a"
# Each region and direction always keeps its own colour, whatever the filters
REGION_COLOURS = {"Central": BLUE, "Cross Region": ORANGE, "North Metro": AQUA, "North Province": "#f2a600",
                  "South Metro": "#ee7fac", "South Province": "#008a17"}
DIRECTION_COLOURS = {"Hub → Centre": BLUE, "Centre → Hub": ORANGE, "Centre → Centre": AQUA, "Hub → Hub": GRAY}
BLUES = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]


@st.cache_data
def table(name):
    return data.load(name)


@st.cache_data
def filtered_kpi(types, owners, routes):
    names = ("trips", "trucks", "routes", "route_demand", "truck_status", "incidents")
    return data.build_kpi({n: table(n) for n in names}, types, owners, routes)


# ---------- Sidebar filters, shared by every dashboard page ----------

FILTER_KEYS = ["f_period", "f_dates", "f_regions", "f_types", "f_owners", "f_routes"]


def keep_filters():
    """Streamlit forgets a widget that isn't on the current page. Re-saving the value keeps it."""
    for k in FILTER_KEYS:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]


def reset_filters():
    for k in FILTER_KEYS:
        st.session_state.pop(k, None)


def sidebar_filters():
    """Draw the filters and return the choices. An empty choice means "all"."""
    kpi, routes = table("kpi_daily"), table("routes")
    first, last = kpi["date"].min(), kpi["date"].max()
    months = sorted(kpi["date"].dt.to_period("M").unique(), reverse=True)
    labels = {}
    for m in months:
        partial = m == last.to_period("M") and last < m.end_time.normalize()
        labels[m.strftime("%b %Y") + (f" (1-{last.day})" if partial else "")] = m

    with st.sidebar:
        st.markdown("**Filters**")
        period = st.selectbox("Period", [*labels, "All dates", "Custom dates"], key="f_period")
        if period == "Custom dates":
            st.session_state.setdefault("f_dates", (last.date() - pd.Timedelta(days=13), last.date()))
            picked = st.date_input("From and to", min_value=first.date(), max_value=last.date(),
                                   format="DD/MM/YYYY", key="f_dates")
            if len(picked) < 2:
                st.info("Pick an end date too.")
                st.stop()
            start, end = map(pd.Timestamp, picked)
        elif period == "All dates":
            start, end = first, last
        else:
            start, end = labels[period].start_time, min(labels[period].end_time.normalize(), last)

        regions = st.multiselect("Region", sorted(routes.region.unique()), placeholder="All regions", key="f_regions")
        types = st.multiselect("Truck type", ["5T", "8T", "15T"], placeholder="All truck types", key="f_types")
        owners = st.multiselect("Truck owner", ["In-house", "Vendor"], placeholder="All owners", key="f_owners")

        # Only offer routes that match the filters above, and drop choices that no longer match
        match = routes[routes.region.isin(regions or routes.region) & routes.truck_type.isin(types or routes.truck_type)]
        name = {r.route_id: f"{r.route_id} ({r.origin_hub} → {r.destination_hub})" for r in match.itertuples()}
        if "f_routes" in st.session_state:
            st.session_state["f_routes"] = [r for r in st.session_state["f_routes"] if r in name]
        chosen = st.multiselect("Route", list(name), format_func=name.get, placeholder="All routes", key="f_routes")
        st.button("Reset filters", on_click=reset_filters, width="stretch")

    if match.empty:
        st.warning("No routes match this region and truck type. Change or reset the filters.")
        st.stop()
    active = match[match.route_id.isin(chosen)] if chosen else match
    # Choosing both owners is the same as choosing none
    owners = [] if len(owners) == 2 else owners
    return dict(start=start, end=end, period=period, types=tuple(types), owners=tuple(owners),
                routes=tuple(chosen), regions=sorted(active.region.unique()),
                all_regions=active.region.nunique() == routes.region.nunique())


def pick(df, f, regions=None, date_col="date"):
    """Apply the sidebar filters to a detailed table. Skips a filter the table has no column for."""
    out = data.between(df, f["start"], f["end"], regions or f["regions"], date_col)
    for column, chosen in (("truck_type", f["types"]), ("ownership", f["owners"]), ("route_id", f["routes"])):
        if chosen and column in out:
            out = out[out[column].isin(chosen)]
    return out


def completed_trips(f, regions=None):
    trips = table("trips").merge(table("trucks")[["truck_id", "ownership"]], on="truck_id", how="left")
    trips = pick(trips, f, regions, "trip_date")
    return trips[trips.trip_status == "Completed"]


def lanes():
    """Routes with hub positions and direction."""
    hubs = table("hubs").set_index("hub_id")
    r = table("routes").copy()
    for side in ("origin", "destination"):
        for col in ("lat", "lon", "hub_type"):
            r[f"{side}_{col}"] = r[f"{side}_hub"].map(hubs[col])
    short = {"Sorting centre": "Centre", "Hub": "Hub"}
    r["direction"] = r.origin_hub_type.map(short) + " → " + r.destination_hub_type.map(short)
    return r


def why_missing(metric, f):
    """Explain a KPI that a filter switches off."""
    if metric == "left_behind_rate" and f["owners"]:
        return "Not split by truck owner"
    if metric == "truck_utilization" and f["routes"]:
        return "Not split by route"
    if metric == "truck_utilization" and f["owners"] == ("Vendor",):
        return "In-house trucks only"
    return "No trips match the filters"


def previous(f, first):
    """The period to compare with, and its label. None when there is no earlier data."""
    start, end = f["start"], f["end"]
    if f["period"] in ("All dates", "Custom dates"):
        days = (end - start).days + 1
        prev = start - pd.Timedelta(days=days), start - pd.Timedelta(days=1)
        label = f"previous {days} days"
    elif end == start + pd.offsets.MonthEnd(0):
        prev, label = (start - pd.DateOffset(months=1), start - pd.Timedelta(days=1)), "previous month"
    else:   # partial month: same days of the month before
        prev_start = start - pd.DateOffset(months=1)
        prev, label = (prev_start, prev_start + (end - start)), "same days last month"
    return (prev, label) if prev[0] >= first else (None, "")


def style(fig, unit="", height=320):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=8, b=8), hovermode="x unified",
                      legend=dict(orientation="h", y=1.12, x=0), xaxis_title=None, yaxis_title=None)
    fig.update_yaxes(ticksuffix=unit, gridcolor="rgba(128,128,128,0.18)", zeroline=False)
    fig.update_xaxes(showgrid=False)
    return fig


def line(series, unit="", target=None, shade=None):
    """series: list of (name, dataframe with x and y, colour). shade: (start, end) to highlight."""
    fig = go.Figure()
    for name, df, colour in series:
        fig.add_scatter(x=df["x"], y=df["y"], name=name, mode="lines", line=dict(color=colour, width=2),
                        hovertemplate="%{y:,.1f}" + unit)
    if target is not None:
        fig.add_hline(y=target, line=dict(color=GRAY, width=1, dash="dash"),
                      annotation_text=f"Target<br>{target:g}{unit}", annotation_position="right")
    if shade:
        fig.add_vrect(x0=shade[0], x1=shade[1], fillcolor="rgba(128,128,128,0.14)", line_width=0, layer="below")
    style(fig, unit)
    fig.update_layout(showlegend=len(series) > 1, margin_r=56 if target is not None else 8)
    return fig


def bars(labels, values, unit="", digits=1):
    fig = go.Figure(go.Bar(x=values, y=labels, orientation="h", marker=dict(color=BLUE, cornerradius=4),
                           text=[f"{v:,.{digits}f}{unit}" for v in values], textposition="outside",
                           cliponaxis=False, hovertemplate="%{y}: %{text}<extra></extra>"))
    style(fig, height=44 * len(labels) + 30)
    fig.update_layout(hovermode="closest", bargap=0.35, margin=dict(l=8, r=60, t=8, b=8))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(autorange="reversed", ticksuffix="  ", showgrid=False)
    return fig


def show(fig, key):
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def stacked(df, x, split, y, colours):
    """Stacked columns by hour. df needs the columns named in x, split and y."""
    fig = go.Figure()
    wide = df.pivot_table(index=x, columns=split, values=y, aggfunc="sum", fill_value=0).reindex(range(24), fill_value=0)
    for name in [c for c in colours if c in wide]:
        fig.add_bar(x=[f"{h:02d}:00" for h in wide.index], y=wide[name], name=name,
                    marker=dict(color=colours[name], line=dict(color="white", width=1)),
                    hovertemplate="%{y:,.0f}")
    style(fig, height=340)
    fig.update_layout(barmode="stack", bargap=0.25, showlegend=True)
    return fig


def heatmap(wide, unit="%"):
    """wide: one row per line of the heatmap, one column per x value."""
    fig = go.Figure(go.Heatmap(z=wide.values, x=list(wide.columns), y=list(wide.index), xgap=2, ygap=2,
                               colorscale=BLUES, colorbar=dict(ticksuffix=unit, thickness=10, outlinewidth=0),
                               hovertemplate="%{y}, %{x}: %{z:.1f}" + unit + "<extra></extra>", hoverongaps=False))
    style(fig, height=46 * len(wide) + 70)
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(type="category")
    fig.update_yaxes(autorange="reversed", ticksuffix="  ", showgrid=False, type="category")
    return fig


def _arc(a, b, bend=0.14, n=24):
    """A curved line between two points. A → B and B → A bend to opposite sides, so both stay visible."""
    t = np.linspace(0, 1, n)
    mid = ((a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend)
    return [(1 - t) ** 2 * a[i] + 2 * t * (1 - t) * mid[i] + t ** 2 * b[i] for i in (0, 1)]


def flow_map(df, value, label, width=(1, 9), names=True):
    """One curved line per route. Width shows volume and colour shows direction."""
    fig, shown = go.Figure(), set()
    low, high = df[value].min(), df[value].max()
    for r in df.sort_values(value).itertuples():
        size = getattr(r, value)
        w = width[0] + (width[1] - width[0]) * ((size - low) / (high - low) if high > low else 1)
        lat, lon = _arc((r.origin_lat, r.origin_lon), (r.destination_lat, r.destination_lon))
        text = f"{r.origin_hub} → {r.destination_hub}<br>{label}: {size:,.0f}<br>{r.distance_km:,} km"
        fig.add_scattermap(lat=lat, lon=lon, mode="lines", line=dict(width=w, color=DIRECTION_COLOURS[r.direction]),
                           opacity=0.75, name=r.direction, legendgroup=r.direction, showlegend=False,
                           text=[text] * len(lat), hovertemplate="%{text}<extra></extra>")
        shown.add(r.direction)
    for d in DIRECTION_COLOURS:   # one legend entry per direction, with a fixed width
        if d in shown:
            fig.add_scattermap(lat=[None], lon=[None], mode="lines", line=dict(width=4, color=DIRECTION_COLOURS[d]),
                               name=d, legendgroup=d)
    ends = pd.concat([df[[f"{s}_hub", f"{s}_lat", f"{s}_lon"]].set_axis(["hub", "lat", "lon"], axis=1)
                      for s in ("origin", "destination")]).drop_duplicates("hub")
    fig.add_scattermap(lat=ends.lat, lon=ends.lon, text=ends.hub, mode="markers+text" if names else "markers",
                       marker=dict(size=9, color="#191919"), textposition="top right", textfont=dict(size=11),
                       hovertemplate="%{text}<extra></extra>", showlegend=False)
    # Zoom to fit the hubs shown
    span = max((ends.lat.max() - ends.lat.min()) * 1.05, (ends.lon.max() - ends.lon.min()) * 0.8, 0.1)
    fig.update_layout(height=600, margin=dict(l=0, r=0, t=36, b=0), hovermode="closest",
                      legend=dict(orientation="h", y=1.07, x=0),
                      map=dict(style="carto-positron", zoom=float(np.log2(600 / 512 * 360 / span) - 0.5),
                               center=dict(lat=(ends.lat.max() + ends.lat.min()) / 2,
                                           lon=(ends.lon.max() + ends.lon.min()) / 2)))
    return fig


def bubbles(df, target):
    """One bubble per route: occupancy, parcels per day, and trips as the size."""
    fig = go.Figure()
    biggest = df["trips"].max()
    label = set(df[df.occupancy < target].nsmallest(1, "occupancy").route_id)   # name the emptiest route
    for name, part, colour in ((f"At or above {target:g}%", df[df.occupancy >= target], BLUE),
                               (f"Below {target:g}%", df[df.occupancy < target], ORANGE)):
        if part.empty:
            continue
        info = part.route_id + " (" + part.origin_hub + " → " + part.destination_hub + ")"
        fig.add_scatter(x=part.occupancy, y=part.parcels_per_day, name=name, mode="markers+text",
                        text=[r if r in label else "" for r in part.route_id], textposition="top center",
                        marker=dict(color=colour, size=part.trips, sizemode="area", sizemin=5,
                                    sizeref=2 * biggest / 38 ** 2, opacity=0.75, line=dict(color="white", width=1.5)),
                        customdata=list(zip(info, part.trips)),
                        hovertemplate="%{customdata[0]}<br>Occupancy: %{x:.1f}%<br>Parcels per day: %{y:,.0f}"
                                      "<br>Trips: %{customdata[1]:,}<extra></extra>")
    fig.add_vline(x=target, line=dict(color=GRAY, width=1, dash="dash"))
    style(fig, height=430)
    fig.update_layout(hovermode="closest", xaxis_title="Occupancy", yaxis_title="Parcels per day")
    fig.update_xaxes(ticksuffix="%")
    return fig
