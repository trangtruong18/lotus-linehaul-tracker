import pandas as pd
import streamlit as st

from tracker import data, ui

f = ui.sidebar_filters()
kpi, targets = ui.filtered_kpi(f["types"], f["owners"], f["routes"]), ui.table("kpi_targets")
regions = f["regions"]
region = regions[0] if len(regions) == 1 else None   # one region uses its own target
scope_name = region or ("all regions" if f["all_regions"] else f"{len(regions)} regions")
scope = kpi[kpi.region.isin(regions)]
now = data.between(scope, f["start"], f["end"])
prev, versus = ui.previous(f, kpi["date"].min())
before = data.between(scope, *prev) if prev else None

st.title("KPI Overview")
st.caption(f"{f['start']:%d/%m/%Y} to {f['end']:%d/%m/%Y}, {scope_name}, {data.value(now, 'trips'):,.0f} completed trips")

# KPI tiles
for row in (data.KPIS[:3], data.KPIS[3:]):
    for col, m in zip(st.columns(3), row):
        val, tgt = data.value(now, m), data.target(targets, m, region)
        label, unit, better = data.METRICS[m][0], data.METRICS[m][4], data.METRICS[m][5]
        ok, delta = data.on_target(m, val, tgt), None
        if ok is not None and before is not None and not pd.isna(data.value(before, m)):
            delta = f"{val - data.value(before, m):+.1f}{' pts' if unit else ''} vs {versus}"
        with col.container(border=True):
            st.metric(label, "–" if ok is None else data.fmt(m, val), delta,
                      delta_color="normal" if better == "Higher" else "inverse")
            if ok is None:
                st.caption(ui.why_missing(m, f))
            else:
                st.caption(f"{'✅ On target' if ok else '⚠️ Off target'} ({'≥' if better == 'Higher' else '≤'} {tgt:g}{unit})")

# Biggest misses: gap to target relative to the target, by region
misses = []
for r in regions:
    part = now[now.region == r]
    for m in data.KPIS:
        v, t = data.value(part, m), data.target(targets, m, r)
        if data.on_target(m, v, t) is False:
            misses.append((abs(v - t) / t, r, m, v, t))
st.subheader("Biggest gaps to target")
if misses:
    for _, r, m, v, t in sorted(misses, reverse=True)[:3]:
        st.markdown(f"- **{r}, {data.METRICS[m][0].lower()}:** {data.fmt(m, v)} against a target of {t:g}{data.METRICS[m][4]}")
else:
    st.write("Nothing is off target for these filters.")

st.subheader("Trend and regions")
metric = st.selectbox("KPI", data.KPIS, format_func=lambda m: data.METRICS[m][0])
name, unit = data.METRICS[metric][0], data.METRICS[metric][4]
trend = data.weekly(scope, metric).set_axis(["x", "y"], axis=1)
by_region = data.grouped(now, metric, "region").dropna().sort_values("value", ascending=False)
if by_region.empty:
    st.info(f"{name}: {ui.why_missing(metric, f).lower()}.")
else:
    left, right = st.columns(2)
    with left:
        st.markdown(f"**{name} by week, {scope_name}** (selected period shaded)")
        ui.show(ui.line([(scope_name, trend, ui.BLUE)], unit, data.target(targets, metric, region),
                        shade=(f["start"], f["end"])), "trend")
    with right:
        st.markdown(f"**{name} by region, selected period**")
        ui.show(ui.bars(by_region["group"], by_region["value"], unit), "regions")

st.subheader("Scorecard")
card = {}
for r in regions:
    part = now[now.region == r]
    card[r] = {}
    for m in data.KPIS:
        v = data.value(part, m)
        ok = data.on_target(m, v, data.target(targets, m, r))
        card[r][data.METRICS[m][0]] = "–" if ok is None else f"{'✅' if ok else '⚠️'} {data.fmt(m, v)}"
st.dataframe(pd.DataFrame(card).T.rename_axis("Region"), width="stretch")
