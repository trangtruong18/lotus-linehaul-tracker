"""Generate a synthetic linehaul dataset for a FICTIONAL company ("Lotus Linehaul").

No real company data, routes, rules or targets are used. Every number comes from
the random generator and the assumptions below.

Run:     python generate_data.py
Needs:   pip install pandas numpy
Output:  data/*.csv and data/tracker.db (SQLite)
"""
from pathlib import Path
import math
import sqlite3

import numpy as np
import pandas as pd

SEED = 42
START, END = "2026-07-01", "2026-12-20"
ONTIME_GRACE_MIN = 15
OUT = Path(__file__).parent / "data"
rng = np.random.default_rng(SEED)

# region: hubs, routes, distance range (km), mean parcels/route/day, plan fill, base on-time chance
REGIONS = {
    "North Metro":    (5, 9, (15, 60), 5200, 0.84, 0.95),
    "North Province": (5, 9, (80, 280), 4300, 0.80, 0.93),
    "Central":        (5, 8, (90, 380), 3900, 0.78, 0.92),
    "South Metro":    (5, 10, (15, 65), 6100, 0.85, 0.94),
    "South Province": (5, 9, (80, 260), 4500, 0.64, 0.93),  # over-planned until the fix
    "Cross Region":   (0, 6, (780, 1700), 8200, 0.88, 0.89),
}
CODE = {"North Metro": "NM", "North Province": "NP", "Central": "CT",
        "South Metro": "SM", "South Province": "SP", "Cross Region": "CR"}
CAPACITY = {"5T": 2200, "8T": 3500, "15T": 6500}          # parcels
COST_PER_KM = {"5T": 9000, "8T": 12000, "15T": 17000}     # VND, invented
FIXED_COST = {"5T": 350000, "8T": 480000, "15T": 750000}  # VND, invented

# Invented map positions (latitude, longitude), chosen by a script to fit the route distances.
# They don't mark real depots.
HUB_LOCATIONS = {
    "NM-H01": (20.919, 105.678), "NM-H02": (21.126, 105.588), "NM-H03": (21.053, 105.795),
    "NM-H04": (21.136, 105.919), "NM-H05": (20.919, 105.857),
    "NP-H01": (20.998, 104.815), "NP-H02": (21.678, 105.675), "NP-H03": (20.697, 105.873),
    "NP-H04": (22.121, 104.507), "NP-H05": (21.976, 105.059),
    "CT-H01": (15.239, 107.761), "CT-H02": (14.504, 108.671), "CT-H03": (15.518, 108.22),
    "CT-H04": (12.623, 108.057), "CT-H05": (13.477, 107.993),
    "SM-H01": (11.035, 106.607), "SM-H02": (11.023, 106.478), "SM-H03": (10.928, 106.759),
    "SM-H04": (10.744, 106.615), "SM-H05": (10.835, 106.548),
    "SP-H01": (10.807, 106.366), "SP-H02": (10.091, 105.604), "SP-H03": (10.716, 105.396),
    "SP-H04": (11.28, 105.941), "SP-H05": (10.421, 105.501),
}

# Built-in stories, so that the dashboard has something to find
SALE_DAYS = {"2026-09-09": 1.7, "2026-10-10": 1.8, "2026-11-11": 2.2, "2026-12-12": 2.0}
STORM = ("2026-10-12", "2026-11-08")    # Central: heavy rain, more delays
SP_FIX = "2026-10-01"                   # South Province: truck plan corrected


def build_dimensions():
    hubs = [dict(hub_id=f"{CODE[r]}-H{i:02d}", region=r,
                 hub_type="Sorting centre" if i == 1 else "Hub")
            for r, cfg in REGIONS.items() for i in range(1, cfg[0] + 1)]
    hubs = pd.DataFrame(hubs)
    hubs["lat"] = hubs.hub_id.map(lambda h: HUB_LOCATIONS[h][0])
    hubs["lon"] = hubs.hub_id.map(lambda h: HUB_LOCATIONS[h][1])

    routes = []
    centres = [f"{CODE[r]}-H01" for r in ("North Metro", "Central", "South Metro")]
    cross = [(a, b) for a in centres for b in centres if a != b]
    for region, (_, n, (lo, hi), mean, _, _) in REGIONS.items():
        ids = hubs.loc[hubs.region == region, "hub_id"].tolist()
        pairs = cross if region == "Cross Region" else [(a, b) for a in ids for b in ids if a != b]
        if region != "Cross Region":
            pairs = [pairs[i] for i in rng.permutation(len(pairs))]
        for i, (a, b) in enumerate(pairs[:n], 1):
            if region == "Cross Region":   # same distance in both directions
                km = {"CTNM": 780, "CTSM": 930, "NMSM": 1700}["".join(sorted([a[:2], b[:2]]))]
                truck = "15T"
            else:
                km = int(rng.integers(lo, hi))
                truck = str(rng.choice(["5T", "8T"], p=[0.45, 0.55]))
            speed = 28 if "Metro" in region else 45
            routes.append(dict(
                route_id=f"{CODE[region]}-R{i:02d}", region=region, origin_hub=a,
                destination_hub=b, distance_km=km, truck_type=truck,
                planned_duration_min=int(round((km / speed * 60 + 20) / 5) * 5),
                base_departure_hour=int(rng.choice([6, 8, 13, 18, 20])),
                base_daily_parcels=int(mean * rng.uniform(0.75, 1.25))))
    return hubs, pd.DataFrame(routes)


def build_trucks(routes):
    """Size each in-house pool from its expected workload, plus vendor trucks for peaks."""
    rows = []
    for (region, ttype), g in routes.groupby(["region", "truck_type"], sort=False):
        fill = REGIONS[region][4]
        load = sum(math.ceil(r.base_daily_parcels / (CAPACITY[ttype] * fill))
                   * max(0.55, (2 * r.planned_duration_min + 120) / 1440) for r in g.itertuples())
        n_in = max(2, math.ceil(load * 1.6))
        for owner, count in (("In-house", n_in), ("Vendor", max(1, round(n_in * 0.25)))):
            for _ in range(count):
                rows.append(dict(truck_id=f"TRK-{len(rows) + 1:03d}", region=region,
                                 truck_type=ttype, capacity_parcels=CAPACITY[ttype], ownership=owner))
    return pd.DataFrame(rows)


def simulate(routes, trucks):
    days = pd.date_range(START, END)
    pools = {k: g.truck_id.tolist() for k, g in trucks.groupby(["region", "truck_type", "ownership"])}
    in_house = trucks.loc[trucks.ownership == "In-house", "truck_id"].tolist()
    free_at = {t: pd.Timestamp(START) for t in trucks.truck_id}
    blocked, operated, backlog = {}, set(), dict.fromkeys(routes.route_id, 0)
    trips, demand_rows, incidents = [], [], []

    for t in in_house:   # planned maintenance and driver leave
        for reason, p, max_len in (("Maintenance", 0.012, 3), ("Driver leave", 0.018, 2)):
            for d in days[rng.random(len(days)) < p]:
                for k in range(int(rng.integers(1, max_len + 1))):
                    blocked.setdefault((t, d + pd.Timedelta(days=k)), reason)

    for d in days:
        key = d.strftime("%Y-%m-%d")
        season = 1 + 0.12 * (d - days[0]).days / len(days)            # slow growth
        weekday = [1.08, 1.04, 1.0, 1.0, 1.02, 0.96, 0.86][d.weekday()]
        sale = SALE_DAYS.get(key, 1.0)
        yesterday = SALE_DAYS.get((d - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
        if yesterday:
            sale = 1 + (yesterday - 1) * 0.5
        storm_day = STORM[0] <= key <= STORM[1]

        for r in routes.itertuples():
            fill, base_ok = REGIONS[r.region][4], REGIONS[r.region][5]
            if r.region == "South Province" and key >= SP_FIX:
                fill = 0.82
            cap = CAPACITY[r.truck_type]
            expected = r.base_daily_parcels * season * weekday
            forecast = int(expected * (1 + (sale - 1) * 0.8) * rng.normal(1, 0.03))
            new = int(expected * sale * max(0.6, rng.normal(1, 0.09)))
            carried = backlog[r.route_id]
            remaining = new + carried
            planned = max(1, math.ceil(forecast / (cap * fill)))
            loaded_total = 0

            for k in range(planned):
                dep = d + pd.Timedelta(hours=r.base_departure_hour) + pd.Timedelta(minutes=45 * k)
                truck = None
                for owner in ("In-house", "Vendor"):
                    pool = pools[(r.region, r.truck_type, owner)]
                    ready = [t for t in pool if free_at[t] <= dep
                             and (t, dep.normalize()) not in blocked]
                    if ready:
                        truck = ready[int(rng.integers(len(ready)))]
                        break
                row = dict(trip_id=f"T{len(trips) + 1:06d}", trip_date=key, route_id=r.route_id,
                           region=r.region, truck_id=truck, truck_type=r.truck_type,
                           trip_status="Completed" if truck else "Cancelled",
                           planned_departure=dep,
                           planned_arrival=dep + pd.Timedelta(minutes=r.planned_duration_min))
                if truck is None:
                    trips.append(row)
                    continue

                share = remaining / (planned - k) * rng.normal(1, 0.05)
                load = int(min(cap * rng.uniform(0.95, 1.0), max(0, share), remaining))
                remaining -= load
                loaded_total += load

                ok = base_ok - (0.05 if sale > 1.3 else 0)
                if storm_day and r.region == "Central":
                    ok -= 0.20
                incident = rng.random() < 0.0025 + r.distance_km * 0.000004
                late = incident or rng.random() > ok
                if incident:
                    delay, reason = int(rng.integers(90, 420)), "Incident"
                elif late:
                    delay = int(ONTIME_GRACE_MIN + 5 + rng.gamma(2, 28))
                    if storm_day and r.region == "Central" and rng.random() < 0.75:
                        reason = "Weather"
                    else:
                        reason = str(rng.choice(["Late loading", "Traffic", "Late departure", "Hub congestion"],
                                                p=[0.36, 0.28, 0.2, 0.16]))
                else:
                    delay, reason = int(rng.integers(-15, ONTIME_GRACE_MIN + 1)), None
                before = reason in ("Late loading", "Late departure")
                dep_delay = int(delay * 0.8) if before else int(rng.integers(-5, 11))
                act_dep = dep + pd.Timedelta(minutes=dep_delay)
                act_arr = row["planned_arrival"] + pd.Timedelta(minutes=delay)
                geo = 0.93 if owner == "In-house" else 0.82
                row.update(actual_departure=act_dep, actual_arrival=act_arr,
                           capacity_parcels=cap, loaded_parcels=load, delay_min=delay,
                           is_ontime=int(delay <= ONTIME_GRACE_MIN), delay_reason=reason,
                           geofence_origin=int(rng.random() < geo),
                           geofence_destination=int(rng.random() < geo),
                           cost_vnd=int((FIXED_COST[r.truck_type] + COST_PER_KM[r.truck_type] * r.distance_km)
                                        * (1.18 if owner == "Vendor" else 1)))
                trips.append(row)

                # The empty return leg is not a trip row, but it keeps the truck busy
                free = act_arr + pd.Timedelta(minutes=r.planned_duration_min + 60)
                free_at[truck] = free
                for x in pd.date_range(act_dep.normalize(), free.normalize()):
                    operated.add((truck, x))
                if incident:
                    sev = str(rng.choice(["Minor", "Moderate", "Major"], p=[0.65, 0.27, 0.08]))
                    down = {"Minor": 0, "Moderate": 2, "Major": 6}[sev]
                    incidents.append(dict(incident_id=f"INC{len(incidents) + 1:04d}", trip_id=row["trip_id"],
                                          incident_date=key, region=r.region, truck_id=truck,
                                          incident_type=str(rng.choice(["Breakdown", "Collision", "Tyre failure"],
                                                                       p=[0.5, 0.2, 0.3])),
                                          severity=sev, downtime_days=down))
                    for j in range(1, down + 1):
                        blocked[(truck, free.normalize() + pd.Timedelta(days=j))] = "Incident"

            backlog[r.route_id] = remaining
            demand_rows.append(dict(date=key, route_id=r.route_id, region=r.region,
                                    forecast_parcels=forecast, new_parcels=new, carried_in_parcels=carried,
                                    loaded_parcels=loaded_total, left_behind_parcels=remaining,
                                    planned_trips=planned))

    region_of = trucks.set_index("truck_id").region
    status = [dict(date=d.strftime("%Y-%m-%d"), truck_id=t, region=region_of[t],
                   status="Operating" if (t, d) in operated else "Idle",
                   idle_reason=None if (t, d) in operated else blocked.get((t, d), "No trip assigned"))
              for d in days for t in in_house]
    trips = pd.DataFrame(trips)
    for c in ("loaded_parcels", "capacity_parcels", "delay_min", "is_ontime",
              "geofence_origin", "geofence_destination", "cost_vnd"):
        trips[c] = trips[c].astype("Int64")
    return trips, pd.DataFrame(demand_rows), pd.DataFrame(status), pd.DataFrame(incidents)


KPI = [
    ("ontime_rate", "On-time rate", "Tỷ lệ đúng giờ",
     "Completed trips arriving no more than 15 min after planned arrival / completed trips", "Higher"),
    ("occupancy_rate", "Occupancy", "Tỷ lệ lấp đầy",
     "Loaded parcels / truck capacity, over completed trips", "Higher"),
    ("left_behind_rate", "Left-behind rate", "Tỷ lệ hàng rớt lại",
     "Parcels not loaded that day / (new parcels + parcels carried in)", "Lower"),
    ("truck_utilization", "Truck utilization", "Tỷ lệ sử dụng xe",
     "In-house truck-days operating / all in-house truck-days", "Higher"),
    ("geofence_rate", "Geofence compliance", "Tỷ lệ check-in đúng vị trí",
     "Completed trips checked in at both origin and destination / completed trips", "Higher"),
    ("incident_rate", "Incidents per 1,000 trips", "Số sự cố trên 1.000 chuyến",
     "Incidents / completed trips x 1,000", "Lower"),
]
TARGET = dict(ontime_rate=.92, occupancy_rate=.66, left_behind_rate=.01,
              truck_utilization=.88, geofence_rate=.85, incident_rate=4.0)

# Store counts, not percentages, so any period or region can be added up correctly.
KPI_VIEW = """
CREATE VIEW kpi_daily AS
WITH t AS (
  SELECT trip_date AS date, region, COUNT(*) AS trips, SUM(is_ontime) AS ontime_trips,
         SUM(loaded_parcels) AS loaded_parcels, SUM(capacity_parcels) AS capacity_parcels,
         SUM(geofence_origin * geofence_destination) AS geofence_trips, SUM(cost_vnd) AS cost_vnd
  FROM trips WHERE trip_status = 'Completed' GROUP BY 1, 2),
d AS (
  SELECT date, region, SUM(left_behind_parcels) AS left_behind_parcels,
         SUM(new_parcels + carried_in_parcels) AS available_parcels
  FROM route_demand GROUP BY 1, 2),
s AS (
  SELECT date, region, SUM(status = 'Operating') AS operating_trucks, COUNT(*) AS inhouse_trucks
  FROM truck_status GROUP BY 1, 2),
i AS (SELECT incident_date AS date, region, COUNT(*) AS incidents FROM incidents GROUP BY 1, 2)
SELECT d.date, d.region, COALESCE(trips, 0) AS trips, COALESCE(ontime_trips, 0) AS ontime_trips,
       COALESCE(loaded_parcels, 0) AS loaded_parcels, COALESCE(capacity_parcels, 0) AS capacity_parcels,
       left_behind_parcels, available_parcels, operating_trucks, inhouse_trucks,
       COALESCE(geofence_trips, 0) AS geofence_trips, COALESCE(incidents, 0) AS incidents,
       COALESCE(cost_vnd, 0) AS cost_vnd
FROM d LEFT JOIN t USING (date, region) LEFT JOIN s USING (date, region) LEFT JOIN i USING (date, region)
"""

OT = "ROUND(100.0*SUM(ontime_trips)/SUM(trips),1)"
OC = "ROUND(100.0*SUM(loaded_parcels)/SUM(capacity_parcels),1)"
LB = "ROUND(100.0*SUM(left_behind_parcels)/SUM(available_parcels),1)"
UT = "ROUND(100.0*SUM(operating_trucks)/SUM(inhouse_trucks),1)"
GF = "ROUND(100.0*SUM(geofence_trips)/SUM(trips),1)"
NOV, OCT = "date LIKE '2026-11%'", "date LIKE '2026-10%'"
QUESTIONS = [
    ("en", "What was the on-time rate in November 2026?", f"SELECT {OT} FROM kpi_daily WHERE {NOV}"),
    ("vi", "Tỷ lệ đúng giờ của Central tháng 10/2026 là bao nhiêu?",
     f"SELECT {OT} FROM kpi_daily WHERE region='Central' AND {OCT}"),
    ("en", "Which region had the lowest occupancy in September 2026?",
     f"SELECT region, {OC} AS v FROM kpi_daily WHERE date LIKE '2026-09%' GROUP BY 1 ORDER BY v LIMIT 1"),
    ("vi", "So sánh tỷ lệ lấp đầy của South Province tháng 9 và tháng 10/2026",
     f"SELECT substr(date,1,7) m, {OC} FROM kpi_daily WHERE region='South Province' "
     f"AND date BETWEEN '2026-09-01' AND '2026-10-31' GROUP BY 1 ORDER BY 1"),
    ("en", "How many trips were completed on 11 November 2026?",
     "SELECT SUM(trips) FROM kpi_daily WHERE date='2026-11-11'"),
    ("vi", "Tỷ lệ hàng rớt lại ngày 11/11/2026 là bao nhiêu?",
     f"SELECT {LB} FROM kpi_daily WHERE date='2026-11-11'"),
    ("en", "What was the main delay reason in Central in October 2026?",
     "SELECT delay_reason, COUNT(*) n FROM trips WHERE region='Central' AND trip_date LIKE '2026-10%' "
     "AND is_ontime=0 GROUP BY 1 ORDER BY n DESC LIMIT 1"),
    ("vi", "Tỷ lệ sử dụng xe của từng khu vực trong tháng 11/2026?",
     f"SELECT region, {UT} FROM kpi_daily WHERE {NOV} GROUP BY 1 ORDER BY 1"),
    ("en", "Which regions missed the on-time target in October 2026?",
     f"SELECT k.region, {OT} AS v FROM kpi_daily k WHERE {OCT} GROUP BY 1 "
     "HAVING v < 100*(SELECT target FROM kpi_targets t WHERE t.kpi='ontime_rate' AND t.region=k.region) ORDER BY v"),
    ("en", "What is the most common idle reason in November 2026?",
     "SELECT idle_reason, COUNT(*) n FROM truck_status WHERE status='Idle' AND date LIKE '2026-11%' "
     "GROUP BY 1 ORDER BY n DESC LIMIT 1"),
    ("vi", "Có bao nhiêu sự cố trong tháng 12/2026?",
     "SELECT COUNT(*) FROM incidents WHERE incident_date LIKE '2026-12%'"),
    ("en", "What was geofence compliance for Cross Region in August 2026?",
     f"SELECT {GF} FROM kpi_daily WHERE region='Cross Region' AND date LIKE '2026-08%'"),
    ("en", "How is occupancy calculated?", None),
    ("vi", "Tỷ lệ đúng giờ được tính như thế nào?", None),
    ("en", "What was the on-time rate in March 2026?", "NO_DATA"),
    ("vi", "Doanh thu tháng 11/2026 là bao nhiêu?", "NO_FIELD"),
]


def main():
    OUT.mkdir(exist_ok=True)
    hubs, routes = build_dimensions()
    trucks = build_trucks(routes)
    trips, demand, status, incidents = simulate(routes, trucks)
    definitions = pd.DataFrame(KPI, columns=["kpi", "name_en", "name_vi", "formula", "better"])
    targets = pd.DataFrame([dict(kpi=k, region=r, target=round(v - 0.03, 2) if (k, r) == ("ontime_rate", "Cross Region") else v)
                            for k, v in TARGET.items() for r in REGIONS])
    tables = dict(hubs=hubs, routes=routes, trucks=trucks, trips=trips, route_demand=demand,
                  truck_status=status, incidents=incidents, kpi_definitions=definitions, kpi_targets=targets)

    db = OUT / "tracker.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    for name, df in tables.items():
        df = df.copy()
        for c in df.select_dtypes("datetime"):
            df[c] = df[c].dt.strftime("%Y-%m-%d %H:%M:%S")
        df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
        df.to_sql(name, con, index=False)
    con.execute(KPI_VIEW)
    pd.read_sql("SELECT * FROM kpi_daily ORDER BY date, region", con).to_csv(
        OUT / "kpi_daily.csv", index=False, encoding="utf-8-sig")

    tests = []
    for i, (lang, q, sql) in enumerate(QUESTIONS, 1):
        if sql is None:
            kpi = KPI[1] if "occupancy" in q else KPI[0]
            kind, answer, sql = "definition", kpi[3], ""
        elif sql in ("NO_DATA", "NO_FIELD"):
            kind, sql, answer = "refuse", "", ("Should say data starts on 2026-07-01" if sql == "NO_DATA"
                                                else "Should say revenue is not in the data")
        else:
            kind = "lookup"
            answer = "; ".join(" | ".join(map(str, row)) for row in con.execute(sql))
        tests.append(dict(id=i, language=lang, type=kind, question=q, expected_answer=answer, check_sql=sql))
    pd.DataFrame(tests).to_csv(OUT / "assistant_test_questions.csv", index=False, encoding="utf-8-sig")
    con.commit()
    con.close()
    for name, df in tables.items():
        print(f"{name:16s}{len(df):>8,} rows")


if __name__ == "__main__":
    main()
