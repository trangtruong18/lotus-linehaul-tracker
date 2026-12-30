# Lotus Linehaul: synthetic transportation dataset

**Independent portfolio project. All data is synthetic.** Lotus Linehaul is a fictional company. The hubs, routes, volumes, costs and targets are invented and don't come from any employer or client.

- Period: 1 Jul to 20 Dec 2026 (December is a partial month)
- 6 regions, 25 hubs, 51 routes, 209 trucks, 24,697 trips
- Reproducible: `python generate_data.py` (needs pandas and numpy, seed 42)

## Files in `data/`

| Table | One row is | Use it for |
|---|---|---|
| `kpi_daily` | region, day | Dashboard and AI assistant. Start here |
| `trips` | trip | On-time, occupancy, delay reasons, cost |
| `route_demand` | route, day | Forecast vs actual, left-behind parcels |
| `truck_status` | in-house truck, day | Utilization, idle reasons |
| `incidents` | incident | Type, severity, downtime |
| `routes`, `hubs`, `trucks` | route, hub, truck | Lookup tables |
| `kpi_definitions` | KPI | Assistant's knowledge (English and Vietnamese names) |
| `kpi_targets` | KPI, region | Target lines and status colours |
| `assistant_test_questions` | question | 16 questions with expected answers |

This repo keeps only `tracker.db` (all tables) and the test questions. Run `python generate_data.py` from the main folder to also create a CSV for each table.

## KPIs from `kpi_daily`

Always sum the counts first, then divide. Don't average daily percentages.

| KPI | Formula |
|---|---|
| On-time rate | `SUM(ontime_trips) / SUM(trips)` |
| Occupancy | `SUM(loaded_parcels) / SUM(capacity_parcels)` |
| Left-behind rate | `SUM(left_behind_parcels) / SUM(available_parcels)` |
| Truck utilization | `SUM(operating_trucks) / SUM(inhouse_trucks)` |
| Geofence compliance | `SUM(geofence_trips) / SUM(trips)` |
| Incidents per 1,000 trips | `1000 * SUM(incidents) / SUM(trips)` |

## Patterns built into the data

1. **Central, Oct to early Nov:** heavy rain. On-time falls from 91.4% in September to 79.4% in October.
2. **South Province:** too many trucks planned until 1 Oct. Occupancy rises from 55.5% in September to 66.3% in October after the plan is corrected.
3. **11 Nov sale:** trucks run short. Left-behind rate goes from 0.9% the day before to 11.0%, and is still 14.9% on 13 Nov.

These were put there on purpose, so present them as a demonstration of analysis, not as real business results.

## Simplifications

- The empty return leg keeps a truck busy but is not recorded as a trip.
- A truck's location between trips is not tracked.
- Hub positions on the map are invented to fit the route distances. They are not real depots.
- Parcels are all one size, so occupancy is by parcel count.
- `truck_status` covers in-house trucks only.
