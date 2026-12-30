"""Ask the Data. Two ways to understand a question, one way to calculate the answer.

1. AI mode (needs an API key): Claude picks a tool and its inputs.
2. Rule-based mode (free): simple keyword matching picks the same tool.

Either way, Python does the maths in run_tool(). The AI never writes SQL.
"""
import calendar
import json
import re
import unicodedata

import pandas as pd

from tracker import data

MODEL = "claude-haiku-5-5"
FIRST, LAST = pd.Timestamp("2026-07-01"), pd.Timestamp("2026-12-20")
REGIONS = ["Central", "Cross Region", "North Metro", "North Province", "South Metro", "South Province"]

PERIOD = {"type": "object", "properties": {"start": {"type": "string", "description": "YYYY-MM-DD"},
                                           "end": {"type": "string", "description": "YYYY-MM-DD"}},
          "required": ["start", "end"]}
REGION_LIST = {"type": "array", "items": {"type": "string", "enum": REGIONS},
               "description": "Leave out for all regions"}
TOOLS = [
    {"name": "get_kpi",
     "description": "Get a KPI or count for one or more periods. Use two periods to compare. "
                    "Set by_region to rank regions or check which ones missed target.",
     "input_schema": {"type": "object", "properties": {
         "metric": {"type": "string", "enum": list(data.METRICS)},
         "periods": {"type": "array", "items": PERIOD, "minItems": 1},
         "regions": REGION_LIST, "by_region": {"type": "boolean"}},
         "required": ["metric", "periods"]}},
    {"name": "get_reasons",
     "description": "Count the reasons for late trips (delay) or idle in-house trucks (idle), most common first.",
     "input_schema": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["delay", "idle"]}, "period": PERIOD, "regions": REGION_LIST},
         "required": ["kind", "period"]}},
    {"name": "get_definition", "description": "Get the formula of a KPI.",
     "input_schema": {"type": "object", "properties": {"metric": {"type": "string", "enum": data.KPIS}},
                      "required": ["metric"]}},
]
SYSTEM = f"""You answer questions about Lotus Linehaul, a fictional company with synthetic data.
Data covers {FIRST.date()} to {LAST.date()}. "Today" is {LAST.date()}.
Reply in the language of the question, in 1-3 short sentences.
Every number must come from a tool result. Never estimate or calculate a missing one.
Dates written like 11/10/2026 are day/month/year.
If the period is outside the data, or the topic (such as revenue) is not in the tools, say so plainly.
Only answer questions about this dataset."""


# ---------- Calculation, shared by both modes ----------

def _clip(period):
    start, end = pd.Timestamp(period["start"]), pd.Timestamp(period["end"])
    if start > end:
        raise ValueError("The start date is after the end date.")
    if end < FIRST or start > LAST:
        raise ValueError(f"No data for that period. Data covers {FIRST.date()} to {LAST.date()}.")
    return max(start, FIRST), min(end, LAST)


def run_tool(name, args, load=data.load):
    regions = args.get("regions") or None
    if regions and set(regions) - set(REGIONS):
        raise ValueError(f"Unknown region. Choose from: {', '.join(REGIONS)}.")

    if name == "get_definition":
        d = load("kpi_definitions").set_index("kpi").loc[args["metric"]]
        return {"kpi": d.name_en, "kpi_vi": d.name_vi, "formula": d.formula, "better": d.better}

    if name == "get_reasons":
        start, end = _clip(args["period"])
        if args["kind"] == "delay":
            df = data.between(load("trips"), start, end, regions, "trip_date")
            counts = df.loc[df.is_ontime == 0, "delay_reason"].value_counts()
        else:
            df = data.between(load("truck_status"), start, end, regions)
            counts = df.loc[df.status == "Idle", "idle_reason"].value_counts()
        return {"start": str(start.date()), "end": str(end.date()),
                "unit": "late trips" if args["kind"] == "delay" else "truck-days",
                "rows": [{"reason": k, "count": int(v)} for k, v in counts.items()]}

    if name == "get_kpi":
        metric = args["metric"]
        if metric not in data.METRICS:
            raise ValueError("Unknown metric.")
        kpi, targets, rows = load("kpi_daily"), load("kpi_targets"), []
        for p in args["periods"]:
            start, end = _clip(p)
            groups = (regions or REGIONS) if args.get("by_region") or (regions and len(regions) > 1) else [None]
            for g in groups:
                only = [g] if g else regions
                val = round(data.value(data.between(kpi, start, end, only), metric), 1)
                row = {"start": str(start.date()), "end": str(end.date()),
                       "region": g or (regions[0] if regions else "All regions"), "value": val}
                tgt = data.target(targets, metric, None if row["region"] == "All regions" else row["region"])
                if tgt is not None:
                    row |= {"target": round(tgt, 1), "on_target": bool(data.on_target(metric, val, tgt))}
                rows.append(row)
        return {"metric": data.METRICS[metric][0], "unit": data.METRICS[metric][4], "rows": rows}

    raise ValueError(f"Unknown tool: {name}")


# ---------- Mode 1: AI ----------

def ask_ai(question, client, load=data.load):
    """Returns (answer, list of tool calls with their results)."""
    messages, calls = [{"role": "user", "content": question}], []
    for _ in range(4):
        reply = client.messages.create(model=MODEL, max_tokens=1500, system=SYSTEM, tools=TOOLS, messages=messages)
        if reply.stop_reason != "tool_use":
            text = "".join(b.text for b in reply.content if b.type == "text").strip()
            return text or "I couldn't answer that. Please try rephrasing.", calls
        messages.append({"role": "assistant", "content": reply.content})
        results = []
        for block in reply.content:
            if block.type != "tool_use":
                continue
            try:
                out, failed = run_tool(block.name, block.input, load), False
            except (ValueError, KeyError) as e:
                out, failed = {"error": str(e)}, True
            calls.append({"tool": block.name, "input": block.input, "result": out})
            results.append({"type": "tool_result", "tool_use_id": block.id, "is_error": failed,
                            "content": json.dumps(out, ensure_ascii=False)})
        messages.append({"role": "user", "content": results})
    return "That question needed too many steps. Please try a simpler one.", calls


# ---------- Mode 2: rule-based ----------

def _plain(text):
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


KEYWORDS = [  # checked in order, so specific phrases come first
    ("left_behind_rate", r"left.?behind|rot lai|hang rot"),
    ("ontime_rate", r"on.?time|dung gio|punctual"),
    ("occupancy_rate", r"occupancy|lap day|fill rate"),
    ("truck_utilization", r"utili[sz]ation|su dung xe"),
    ("geofence_rate", r"geofence|check.?in"),
    ("incident_rate", r"incident rate|incidents per|ty le su co"),
    ("incidents", r"incident|su co|accident|tai nan"),
    ("cost_vnd", r"\bcost|chi phi"),
    ("trips", r"\btrips?\b|chuyen"),
]
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS |= {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


def _month(y, m):
    return {"start": f"{y}-{m:02d}-01", "end": f"{y}-{m:02d}-{calendar.monthrange(y, m)[1]}"}


def _periods(q):
    """Find exact dates first, then months. Raises ValueError for an impossible date."""
    names, days = "|".join(sorted(MONTHS, key=len, reverse=True)), []
    for d, m, y in re.findall(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d\d)\b", q):
        days.append((int(y), int(m), int(d)))
    for y, m, d in re.findall(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", q):
        days.append((int(y), int(m), int(d)))
    for d, m, y in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? ({names})\b,? ?(20\d\d)?", q):
        days.append((int(y or 2026), MONTHS[m], int(d)))
    for m, d, y in re.findall(rf"\b({names}) (\d{{1,2}})(?:st|nd|rd|th)?\b,? ?(20\d\d)?", q):
        days.append((int(y or 2026), MONTHS[m], int(d)))
    if days:
        dates = [str(pd.Timestamp(*d).date()) for d in days]
        if len(dates) == 2 and re.search(r"\b(from|between|tu)\b", q):
            return [{"start": dates[0], "end": dates[1]}]
        return [{"start": d, "end": d} for d in dates]
    year = int((re.findall(r"\b(20\d\d)\b", q) or [2026])[-1])
    found = [(x.start(), int(x[1])) for x in re.finditer(r"thang (\d{1,2})\b", q)]
    found += [(x.start(), MONTHS[x[1]]) for x in re.finditer(rf"\b({names})\b", q)
              if x[1] != "may" or re.search(r"\b(in|for|and|of) may\b|\bmay 20", q)]
    if any(not 1 <= m <= 12 for _, m in found):
        raise ValueError("month must be 1 to 12")
    if found:
        return [_month(year, m) for _, m in sorted(found)]
    if year != 2026:
        return [{"start": f"{year}-01-01", "end": f"{year}-12-31"}]
    return []


def _when(row):
    s, e = pd.Timestamp(row["start"]), pd.Timestamp(row["end"])
    if s == e:
        return s.strftime("%d/%m/%Y")
    if s.day == 1 and e == s + pd.offsets.MonthEnd(0):
        return s.strftime("%m/%Y")
    return f"{s:%d/%m/%Y} - {e:%d/%m/%Y}"


def ask_rules(question, load=data.load):
    q = _plain(question)
    vi = bool(re.search(r"\b(bao nhieu|thang|ty le|nhu the nao|khu vuc|so sanh|cua|ngay|tai sao|vi sao|ly do|nao)\b", q))
    say = lambda en, viet: viet if vi else en
    help_text = say(
        "That isn't something I can find in this data. I can answer about on-time rate, occupancy, left-behind rate, "
        "truck utilization, geofence compliance, incidents, trips, cost, and delay or idle reasons.",
        "Mình không tìm thấy thông tin này trong dữ liệu. Mình trả lời được về tỷ lệ đúng giờ, lấp đầy, hàng rớt lại, "
        "sử dụng xe, check-in, sự cố, số chuyến, chi phí, và lý do trễ hoặc xe nằm không.")
    regions = [r for r in REGIONS if r.lower() in q]
    if not regions and "mien trung" in q:
        regions = ["Central"]
    metric = next((m for m, pattern in KEYWORDS if re.search(pattern, q)), None)
    try:
        periods = _periods(q)
    except ValueError:
        return say("That date doesn't look right. Please check it.", "Ngày tháng chưa đúng, bạn kiểm tra lại nhé."), []
    assumed = not periods
    periods = periods or [{"start": str(FIRST.date()), "end": str(LAST.date())}]

    # Choose the tool
    if re.search(r"calculat|formula|defin|what does .* mean|tinh nhu the nao|cong thuc|dinh nghia|nghia la gi", q) \
            and metric in data.KPIS:
        name, args = "get_definition", {"metric": metric}
    elif re.search(r"\bidle\b|nam khong|xe trong", q):
        name, args = "get_reasons", {"kind": "idle", "period": periods[0], "regions": regions}
    elif re.search(r"\bdelay|\blate\b|\bwhy\b|bi tre|tre gio|giao tre|tre chuyen|chuyen tre|ly do|tai sao|vi sao", q) \
            and metric in (None, "ontime_rate", "trips"):
        name, args = "get_reasons", {"kind": "delay", "period": periods[0], "regions": regions}
    elif metric is None:
        return help_text, []
    else:
        ranking = re.search(r"which region|each region|by region|every region|tung khu vuc|khu vuc nao|vung nao|cac khu vuc", q)
        name, args = "get_kpi", {"metric": metric, "periods": periods, "regions": regions, "by_region": bool(ranking)}

    try:
        res = run_tool(name, args, load)
    except ValueError:
        return say(f"There's no data for that period. The data runs from {FIRST:%d/%m/%Y} to {LAST:%d/%m/%Y}.",
                   f"Không có dữ liệu cho thời gian này. Dữ liệu có từ {FIRST:%d/%m/%Y} đến {LAST:%d/%m/%Y}."), []
    calls = [{"tool": name, "input": args, "result": res}]

    # Write the answer
    if name == "get_definition":
        return say(f"**{res['kpi']}** = {res['formula']}.", f"**{res['kpi_vi']}** = {res['formula']}."), calls
    if name == "get_reasons":
        if not res["rows"]:
            return say("None in that period.", "Không có trường hợp nào trong thời gian này."), calls
        top = ", ".join(f"{r['reason']} ({r['count']:,})" for r in res["rows"][1:4])
        first, where = res["rows"][0], ", ".join(regions) or say("all regions", "tất cả khu vực")
        text = say(f"Main reason: **{first['reason']}** ({first['count']:,} {res['unit']}), {where}, {_when(res)}.",
                   f"Lý do chính: **{first['reason']}** ({first['count']:,} {'chuyến' if args['kind'] == 'delay' else 'ngày xe'}), {where}, {_when(res)}.")
        return text + (say(f" Next: {top}.", f" Tiếp theo: {top}.") if top else ""), calls

    rows = res["rows"]
    if args["by_region"]:
        low = re.search(r"lowest|worst|least|thap nhat|te nhat|kem nhat|it nhat", q)
        high = re.search(r"highest|best|most|cao nhat|tot nhat|nhieu nhat", q)
        if low or high:
            worst_best = re.search(r"worst|best|te nhat|kem nhat|tot nhat", q)
            pick_max = bool(high)
            if worst_best and data.METRICS[metric][5] == "Lower":
                pick_max = not pick_max
            rows = [(max if pick_max else min)(rows, key=lambda r: r["value"])]
        elif re.search(r"miss|below target|off target|not meet|khong dat|chua dat|duoi target|duoi muc tieu", q) \
                and metric in data.KPIS:
            rows = [r for r in rows if not r["on_target"]]
            if not rows:
                return say("Every region met its target.", "Tất cả khu vực đều đạt mục tiêu."), calls
    label = res["metric"]
    if vi and metric in data.KPIS:
        label = load("kpi_definitions").set_index("kpi").loc[metric, "name_vi"]

    def describe(r):
        t = ""
        if "target" in r:
            t = say(" (target ", " (mục tiêu ") + f"{r['target']:g}{res['unit']}, " + \
                (say("on target", "đạt") if r["on_target"] else say("off target", "chưa đạt")) + ")"
        return f"{r['region'] if r['region'] != 'All regions' else say('All regions', 'Tất cả khu vực')}, " \
               f"{_when(r)}: **{data.fmt(metric, r['value'])}**{t}"

    if len(rows) == 1:
        text = f"{label}, {describe(rows[0])}."
    else:
        text = f"{label}:\n\n" + "\n".join(f"- {describe(r)}" for r in rows)
        if len(rows) == 2 and rows[0]["region"] == rows[1]["region"]:
            diff = rows[1]["value"] - rows[0]["value"]
            size = f"{diff:+,.1f}" + (say(" points", " điểm %") if res["unit"] else "") if metric in data.KPIS else f"{diff:+,.0f}"
            text += say(f"\n\nChange: {size}.", f"\n\nThay đổi: {size}.")
    if assumed:
        text += say("\n\nNo period given, so this covers all the data.", "\n\nBạn chưa nêu thời gian, nên đây là toàn bộ dữ liệu.")
    return text, calls
