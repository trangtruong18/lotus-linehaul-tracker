# Lotus Linehaul Tracker

A transportation KPI dashboard with an assistant that answers questions in English and Vietnamese.

**Live demo:** _add your Streamlit link here_ | **Case study:** [trangtruong18.github.io](https://trangtruong18.github.io/tracker-case-study.html)

![Four screens from the app: KPI Overview, Region Deep Dive, Occupancy and Ask the Data](docs/screens.png)

> Independent portfolio project. Lotus Linehaul is a fictional company and all data is synthetic.

## Problem

Operations teams ask the same questions every week: what was on-time, which region missed target, and why? Answers come from several sheets, and the numbers don't always match.

## What it does

- **KPI Overview:** six KPIs against target, biggest gaps, weekly trend and regional scorecard
- **Region Deep Dive:** delay and idle reasons, forecast against actual volume, weakest routes
- **Volume and Network:** parcels by departure hour, route map, busiest hubs and lane detail
- **Occupancy:** heatmaps, route bubble chart and routes with the most unused space
- **Filters:** period or custom dates, region, truck type, truck owner and route, shared by all four dashboard pages
- **Ask the Data:** plain-language questions, with the calculation shown under each answer

## Design choices

- **One source of truth.** The dashboard and the assistant use the same calculation code in `tracker/data.py`.
- **The AI chooses, Python calculates.** The model picks a tool and its inputs. It never writes SQL.
- **Ratios are built from counts.** Daily percentages are never averaged.
- **It works without an API key.** A rule-based mode keeps the public demo free.

## Run it

```
python -m venv .venv
.venv\Scripts\activate            # Mac: source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Test the filters with `python tests/test_filters.py` and the assistant with `python tests/test_assistant.py` (16 questions, including two it should refuse).

## Limitations

- The data patterns are planted, so findings show the method, not real business results.
- Some KPIs can't be split by every filter. For example, left-behind parcels have no truck owner, so the app shows a dash and the reason.
- Rule-based mode matches keywords and can misread unusual wording.

Data dictionary: [`data/README.md`](data/README.md)
