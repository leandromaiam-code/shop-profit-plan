#!/usr/bin/env python3
"""Find the one thing a small shop should fix this week, from its sales sheet.

python analyze.py sales.csv [--json] [--variable-pct 12] [--fixed-monthly 30000]
                  [--target-profit-pct 15] [--bait "Bread"] [--map cost="Buying price"]

CSV needs only the standard library. XLSX needs openpyxl.
"""
import argparse, csv, io, json, math, re, sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

ALIASES = {
    "date": ["date", "sale date", "order date", "day", "التاريخ", "تاريخ", "تاريخ البيع", "اليوم"],
    "product": ["product", "item", "product name", "item name", "المنتج", "اسم المنتج", "الصنف", "اسم الصنف", "السلعة"],
    "qty": ["qty", "quantity", "units", "الكمية", "كمية", "العدد"],
    "price": ["price", "unit price", "sale price", "selling price", "السعر", "سعر البيع", "سعر الوحدة", "سعر"],
    "total": ["total", "amount", "line total", "revenue", "sales", "الإجمالي", "اجمالي", "المبلغ", "إجمالي البيع", "قيمة البيع", "الإيرادات", "الإيراد", "المبيعات"],
    "cost": ["cost", "unit cost", "cost price", "purchase price", "التكلفة", "تكلفة", "سعر التكلفة", "تكلفة الوحدة", "سعر الشراء"],
    "total_cost": ["total cost", "cost total", "إجمالي التكلفة", "اجمالي التكلفة"],
    "profit": ["profit", "gross profit", "الربح", "ربح", "صافي الربح"],
    "stock": ["stock", "stock left", "inventory", "المخزون", "الرصيد", "الكمية المتبقية"],
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
WINDOW_WEEKS = 4
CHANGE = 0.05          # a cost or price move smaller than 5% is noise
MATERIAL = 0.01        # leaks below 1% of weekly revenue are not worth the owner's week
STEP = 0.10            # raise a price 5% to 10% at a time
SAFETY = 0.05          # safety factor in the contribution goal, as a share of sales
TIERS = {"loss": 1, "leak": 2, "opportunity": 3, "cash": 4}


def norm(text):
    text = str(text or "").strip().lower().translate(DIGITS)
    text = re.sub(r"[\u064b-\u0652\u0640\u200e\u200f\ufeff]", "", text)
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"[\s_\-]+", " ", re.sub(r"\(.*?\)", "", text)).strip()


def number(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value else None
    text = str(value).translate(DIGITS).strip()
    negative = text.startswith("(") and text.endswith(")")
    found = re.search(r"-?\d[\d.,]*", text)
    if not found:
        return None
    text = found.group().rstrip(".,")
    if "," in text and "." in text:
        text = text.replace(",", "") if text.rfind(".") > text.rfind(",") else text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", text) else text.replace(",", ".")
    try:
        return -float(text) if negative else float(text)
    except ValueError:
        return None


def day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = re.split(r"[ T]", str(value or "").translate(DIGITS).strip())[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def read_table(path):
    if path.lower().endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError:
            sys.exit("XLSX needs openpyxl (pip install openpyxl), or save the sheet as CSV.")
        sheet = openpyxl.load_workbook(path, data_only=True).worksheets[0]
        return [list(r) for r in sheet.iter_rows(values_only=True)]
    raw = open(path, "rb").read()
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        sys.exit("Could not read the file. Save it as CSV UTF-8.")
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t|", key=first.count)
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def find_columns(table, overrides):
    lookup = {norm(a): field for field, names in ALIASES.items() for a in names}
    best = (0, {})
    for i, row in enumerate(table[:15]):
        columns = {}
        for j, cell in enumerate(row):
            field = lookup.get(norm(cell))
            if field and field not in columns:
                columns[field] = j
        for field, name in overrides.items():
            for j, cell in enumerate(row):
                if norm(cell) == norm(name):
                    columns = {k: v for k, v in columns.items() if v != j}
                    columns[field] = j
        if len(columns) > len(best[1]):
            best = (i, columns)
    return best


def load(path, overrides):
    table = read_table(path)
    head, col = find_columns(table, overrides)
    missing = [f for f in ("date", "product", "qty") if f not in col]
    if "price" not in col and "total" not in col:
        missing.append("price")
    if missing:
        headers = [str(c) for c in (table[head] if table else []) if c not in (None, "")]
        return [], {"missing_columns": missing, "headers_found": headers}
    # When revenue - cost = profit on the rows, the cost column holds line totals, not unit costs.
    cost_is_total = False
    if "cost" in col and "total_cost" not in col and "total" in col and "profit" in col:
        checks = [[number(r[col[f]]) if col[f] < len(r) else None for f in ("qty", "total", "cost", "profit")]
                  for r in table[head + 1:]]
        checks = [c for c in checks if None not in c and c[0] > 1]
        line = lambda q, t, c, p: abs(t - c - p) <= max(0.02, abs(t) * 0.001)
        if checks:
            cost_is_total = sum(line(*c) for c in checks) > 0.9 * len(checks)
    rows, skipped = [], []
    for n, raw in enumerate(table[head + 1:], head + 2):
        if not any(c not in (None, "") for c in raw):
            continue
        get = lambda f: raw[col[f]] if f in col and col[f] < len(raw) else None
        when, name, qty = day(get("date")), str(get("product") or "").strip(), number(get("qty"))
        price, total = number(get("price")), number(get("total"))
        if price is None and total is not None and qty:
            price = total / qty
        if not when or not name or not qty or price is None:
            skipped.append(n)
            continue
        cost, total_cost = number(get("cost")), number(get("total_cost"))
        if cost_is_total and cost is not None:
            total_cost, cost = cost, None
        if cost is None and total_cost is not None:
            cost = total_cost / qty
        rows.append({"row": n, "date": when, "key": norm(name), "product": name, "qty": qty, "price": price,
                     "cost": cost if cost and cost > 0 else None, "stock": number(get("stock"))})
    return rows, {"skipped_rows": skipped, "cost_column": "line total, divided by quantity" if cost_is_total else "as given"}


def avg(rows, field):
    rows = [r for r in rows if r[field] is not None and r["qty"] > 0]
    units = sum(r["qty"] for r in rows)
    return sum(r[field] * r["qty"] for r in rows) / units if units else None


def r2(x):
    return None if x is None else round(x, 2)


def price_path(price, target, cost, variable, weekly_goal, floor=None):
    """Price steps up to target, and the weekly units each step needs to reach the contribution goal."""
    steps, p = [], price
    while p < target - 0.005 and len(steps) < 12:
        p = floor if floor and p < floor else min(p * (1 + STEP), target)
        left = p * (1 - variable) - cost
        steps.append({"price": r2(p), "left_per_unit": r2(left),
                      "units_per_week_needed": math.ceil(weekly_goal / left - 1e-6) if left > 0.01 else None})
    return steps


def best_action(f, variable):
    """The first move the owner controls today that leaves more money than now, and how wrong it can go."""
    kind, ways = f["kind"], f.get("ways", {})
    if kind in ("below_cost", "cost_not_passed_on", "below_minimum_price"):
        cost, now_left = f["unit_cost"], f["unit_price"] * (1 - variable) - f["unit_cost"]
        steps = [s["price"] for s in ways.get("price", {}).get("steps", [])]
        if kind == "below_cost":
            # The break-even price leaves nothing, so any sale at the next step beats it.
            earning = [p for p in steps if p * (1 - variable) - cost > 0.01]
            price = earning[0] if earning else f["break_even_price"] * (1 + STEP)
        else:
            price = steps[0] if steps else None
        if not price:
            return None
        left, units = price * (1 - variable) - cost, f["units_per_week"]
        after = [p for p in steps if p > price]
        keep = max(0.0, now_left / left)
        out = {"do": "raise_price", "from": f["unit_price"], "to": r2(price), "left_per_unit": r2(left),
               "left_per_week_now": r2(now_left * units), "left_per_week_if_sales_stay": r2(left * units),
               "still_better_than_today_if_sales_fall_by_pct": math.floor(100 * (1 - keep)),
               "next_price": after[0] if after else None,
               "also_ask_supplier_for_cost": ways.get("cost", {}).get("back_to_before_at") or ways.get("cost", {}).get("right_at")}
        if kind == "below_cost":
            out["if_it_does_not_sell"] = {
                "decide_with_owner": "whether to keep the product, and at what price",
                "ask_first": ["Do people who buy it also buy other things?", "Is there another supplier, size or brand?",
                              "How much is already in stock and paid for?", "Is the cost increase temporary?"]}
        return out
    if kind in ("steady_decline", "slowing_down"):
        v = ways["volume"]
        return {"do": "sell_more", "keep_price": True, "units_now": v["units_per_week_now"], "units_goal": v["goal_units_per_week"],
                "first_goal": math.ceil(min(v["goal_units_per_week"], max(v["units_per_week_now"] * 1.25, v["units_per_week_now"] + 1))),
                "left_per_week_now": ways["contribution"]["per_week_now"], "left_per_week_at_goal": ways["contribution"]["goal_per_week"]}
    if kind == "discount_leak":
        paid = ways["volume"]["discount_paid_off"]
        return {"do": "keep_discount_for_bigger_baskets" if paid else "stop_discount", "sell_at": f["usual_price"],
                "gain_per_week_if_sales_stay": 0 if paid else f["weekly_impact"]}
    if kind == "idle_stock":
        return {"do": "check_before_next_order", "days_of_stock": f["days_of_stock"], "cash_stuck": f["cash_stuck"],
                "ask_first": ["Is it seasonal, or bought for a date that is coming?", "Did the supplier require a minimum order?"]}


def contribution(rows, weeks, weeks_available, variable, fixed_monthly, profit, weekly_revenue):
    """The money left after variable costs, per week: (price - variable costs) x units, summed over the shop."""
    compare = weeks_available >= 2 * weeks
    totals = {}
    for r in rows:
        if r["cost"] and r["week"] < 2 * weeks:
            t = totals.setdefault(r["key"], {"product": r["product"], "now": 0.0, "before": 0.0})
            t["now" if r["week"] < weeks else "before"] += (r["price"] * (1 - variable) - r["cost"]) * r["qty"] / weeks
    now, before = sum(t["now"] for t in totals.values()), sum(t["before"] for t in totals.values())
    products = sorted(totals.values(), key=lambda t: -t["now"])
    out = {"per_week_now": r2(now), "per_week_before": r2(before) if compare else None,
           "by_product": [{"product": t["product"], "per_week_now": r2(t["now"]),
                           "per_week_before": r2(t["before"]) if compare else None} for t in products]}
    if fixed_monthly is not None:
        month = 52 / 12
        out["break_even_per_week"] = r2(fixed_monthly / month)
        if profit is not None:
            out["goal_per_week"] = r2(fixed_monthly / month + (profit + SAFETY) * weekly_revenue)
            out["goal_parts"] = {"bills": r2(fixed_monthly / month), "profit_wanted": r2(profit * weekly_revenue),
                                 "safety_5pct_of_sales": r2(SAFETY * weekly_revenue)}
            out["gap_per_week"] = r2(max(0, out["goal_per_week"] - now))
    elif compare and before > now:
        out["goal_per_week"], out["gap_per_week"] = r2(before), r2(before - now)
    return out


def analyze(rows, info, variable=0.0, fixed_monthly=None, profit=None, bait=()):
    out = {"status": "ok", "headline": None, "next": [], "limits": [], "data": {}}
    if info.get("missing_columns"):
        out.update(status="needs_confirmation", question="Which columns hold: " + ", ".join(info["missing_columns"]) + "?",
                   headers_found=info["headers_found"])
        return out
    skipped = info.get("skipped_rows", [])
    if not rows:
        out.update(status="needs_confirmation", question="No row could be read. Is this the sales sheet?")
        return out
    total_rows = len(rows) + len(skipped)
    last = max(r["date"] for r in rows)
    first = min(r["date"] for r in rows)
    weeks_available = (last - first).days // 7 + 1
    weeks = min(WINDOW_WEEKS, weeks_available)
    for r in rows:
        r["week"] = (last - r["date"]).days // 7       # 0 is the latest seven days
    recent = [r for r in rows if r["week"] < weeks]
    revenue = sum(r["qty"] * r["price"] for r in recent)
    weekly_revenue = revenue / weeks
    out["data"] = {"from": str(first), "to": str(last), "rows_read": len(rows), "rows_skipped": skipped, "cost_column": info.get("cost_column"),
                   "window_weeks": weeks, "weekly_revenue": r2(weekly_revenue)}
    if len(skipped) > 0.1 * total_rows:
        out.update(status="needs_confirmation",
                   question=f"{len(skipped)} of {total_rows} rows could not be read. Can you check them first?")
        return out

    # A line total typed in the cost column makes every product look like a loss.
    multi = [r for r in rows if r["cost"] and r["qty"] > 1]
    if len(multi) >= 5:
        above = sum(r["cost"] > r["price"] for r in multi) / len(multi)
        fits = sum(r["cost"] / r["qty"] < r["price"] for r in multi) / len(multi)
        if above > 0.5 and fits > 0.9:
            out.update(status="needs_confirmation",
                       question="Is the cost column the cost of one unit, or of the whole line?")
            return out

    fixed_pct = None
    if fixed_monthly is not None and weekly_revenue > 0:
        fixed_pct = fixed_monthly / (weekly_revenue * 52 / 12)
    markup = None
    if fixed_pct is not None and profit is not None:
        share = variable + fixed_pct + profit
        if share < 1:
            markup = 1 / (1 - share)
        else:
            out["limits"].append("Fixed costs, fees and target profit take the whole sale at today's revenue. No minimum price is possible.")

    baits = {norm(b) for b in bait}
    products = defaultdict(list)
    for r in rows:
        products[r["key"]].append(r)
    findings, no_cost = [], []

    def volume_first(price, cost, now_units, goal_units):
        """The unit still earns, so the goal is units. Shows what the other two roads would take."""
        left = price * (1 - variable) - cost
        cheaper = price * (1 - STEP) * (1 - variable) - cost
        return {"contribution": {"per_week_now": r2(left * now_units), "goal_per_week": r2(left * goal_units)},
                "volume": {"works_now": True, "units_per_week_now": r2(now_units), "goal_units_per_week": r2(goal_units),
                           "left_per_unit": r2(left)},
                "price": {"needed_without_volume": r2((left * goal_units / now_units + cost) / (1 - variable)) if now_units > 0 else None},
                "discount_10pct": {"left_per_unit": r2(cheaper),
                                   "extra_units_pct_to_break_even": r2(100 * (left / cheaper - 1)) if cheaper > 0.01 else None}}

    for key, all_rows in products.items():
        now = [r for r in all_rows if r["week"] < weeks]
        sold = [r for r in now if r["qty"] > 0]
        if not sold:
            continue
        name = all_rows[-1]["product"]
        rev = sum(r["qty"] * r["price"] for r in now)
        costed = [r for r in sold if r["cost"]]
        if not costed:
            no_cost.append({"product": name, "weekly_revenue": r2(rev / weeks), "_rev": rev})
            continue
        left = lambda r: r["price"] * (1 - variable) - r["cost"]

        def add(kind, tier, impact, used, **extra):
            findings.append({"kind": kind, "tier": tier, "product": name, "weekly_impact": r2(impact), "units_per_week": r2(units_week), **extra,
                             "evidence": {"sales": len(used), "units": r2(sum(r["qty"] for r in used)),
                                          "from": str(min(r["date"] for r in used)), "to": str(max(r["date"] for r in used)),
                                          "rows": sorted(r["row"] for r in used)}})

        by_week = defaultdict(list)
        for r in all_rows:
            if r["qty"] > 0 and r["cost"]:
                by_week[r["week"]].append(r)
        order = sorted(by_week)
        run = []
        for w in order:
            if sum(left(r) * r["qty"] for r in by_week[w]) < 0:
                run.append(w)
            else:
                break
        intentional = key in baits
        units_week = sum(r["qty"] for r in costed) / weeks

        if run and run[0] < weeks:
            bad = [r for w in run for r in by_week[w]]
            before = [r for w in order if w not in run for r in by_week[w]]
            price, cost = avg(bad, "price"), avg(bad, "cost")
            old_price, old_cost = avg(before, "price"), avg(before, "cost")
            cause = "unknown"
            if before:
                cost_up, price_down = cost > old_cost * (1 + CHANGE), price < old_price * (1 - CHANGE)
                cause = ("cost_rose_and_price_fell" if cost_up and price_down else
                         "cost_rose" if cost_up else "price_fell" if price_down else "small_moves")
            span = max(run) - min(run) + 1
            restore = (cost + old_price * (1 - variable) - old_cost) / (1 - variable) if before else None
            if intentional:
                out["limits"].append(f"{name} is sold below cost on purpose. It costs {r2(-sum(left(r) * r['qty'] for r in bad) / span)} a week.")
                continue
            ways = {"cost": {"stop_losing_at": r2(price * (1 - variable))},
                    "volume": {"works_now": False, "why": "each extra sale adds to the loss until price or cost is fixed"}}
            if before:
                weeks_before = [w for w in order if w not in run][:WINDOW_WEEKS]
                units_before = sum(r["qty"] for w in weeks_before for r in by_week[w]) / len(weeks_before)
                old_left = old_price * (1 - variable) - old_cost
                goal = max(0, old_left * units_before)
                ways["cost"]["back_to_before_at"] = r2(price * (1 - variable) - old_left)
                ways["contribution"] = {"per_week_now": r2(sum(left(r) * r["qty"] for r in bad) / span), "goal_per_week": r2(goal)}
                ways["price"] = {"units_per_week_now": r2(sum(r["qty"] for r in bad) / span),
                                 "steps": price_path(price, max(restore, cost / (1 - variable)), cost, variable, goal, cost / (1 - variable))}
            add("below_cost", "loss", -sum(left(r) * r["qty"] for r in bad) / span, bad,
                cause=cause, unit_price=r2(price), unit_cost=r2(cost), lost_per_unit=r2(cost - price * (1 - variable)),
                previous_price=r2(old_price), previous_cost=r2(old_cost), weeks_in_a_row=len(run), since=str(min(r["date"] for r in bad)),
                break_even_price=r2(cost / (1 - variable)), price_to_restore=r2(restore), minimum_price=r2(cost * markup) if markup else None,
                few_sales=len(bad) < 3, ways=ways)
            continue
        if intentional:
            continue

        price, cost = avg(costed, "price"), avg(costed, "cost")
        latest = by_week[order[0]]
        older = [r for w in order if w >= max(1, weeks) for r in by_week[w]] or [r for w in order[1:] for r in by_week[w]]
        if older:
            c1, c0, p1, p0 = avg(latest, "cost"), avg(older, "cost"), avg(latest, "price"), avg(older, "price")
            squeeze = (c1 - c0) - max(0, p1 - p0)
            if c1 > c0 * (1 + CHANGE) and squeeze > 0 and squeeze * units_week >= MATERIAL * weekly_revenue:
                old_left, new_left = p0 * (1 - variable) - c0, p1 * (1 - variable) - c1
                target, goal = p1 + squeeze / (1 - variable), old_left * units_week
                ways = {"contribution": {"per_week_now": r2(new_left * units_week), "goal_per_week": r2(goal)},
                        "cost": {"back_to_before_at": r2(c1 - squeeze)},
                        "price": {"units_per_week_now": r2(units_week), "steps": price_path(p1, target, c1, variable, goal)},
                        "volume": {"works_now": True, "units_per_week_now": r2(units_week),
                                   "units_per_week_needed": math.ceil(goal / new_left - 1e-6) if new_left > 0.01 else None}}
                add("cost_not_passed_on", "leak", squeeze * units_week, latest, unit_price=r2(p1), unit_cost=r2(c1),
                    previous_price=r2(p0), previous_cost=r2(c0), price_to_recover=r2(target), ways=ways)
                continue
        usual = median([r["price"] for r in costed])
        cut = [r for r in costed if r["price"] < usual * (1 - CHANGE)]
        leak = sum((usual - r["price"]) * r["qty"] for r in cut) / weeks
        if cut and leak >= MATERIAL * weekly_revenue:
            full = [r for r in costed if r["price"] >= usual * (1 - CHANGE)]
            per_sale = lambda rs: sum(left(r) * r["qty"] for r in rs) / len(rs) if rs else None
            add("discount_leak", "leak", leak, cut, usual_price=r2(usual), average_discounted_price=r2(avg(cut, "price")),
                sales_discounted_pct=r2(100 * len(cut) / len(costed)),
                ways={"volume": {"left_per_sale_discounted": r2(per_sale(cut)), "left_per_sale_full_price": r2(per_sale(full)),
                                 "discount_paid_off": bool(full) and per_sale(cut) >= per_sale(full)}})
            continue
        if markup and price < cost * markup * (1 - CHANGE):
            goal, now_left = (cost * markup * (1 - variable) - cost) * units_week, price * (1 - variable) - cost
            ways = {"contribution": {"per_week_now": r2(now_left * units_week), "goal_per_week": r2(goal)},
                    "cost": {"right_at": r2(price / markup)},
                    "price": {"units_per_week_now": r2(units_week), "steps": price_path(price, cost * markup, cost, variable, goal)},
                    "volume": {"works_now": True, "units_per_week_now": r2(units_week),
                               "units_per_week_needed": math.ceil(goal / now_left - 1e-6) if now_left > 0.01 else None}}
            add("below_minimum_price", "opportunity", (cost * markup - price) * units_week * (1 - variable), costed,
                unit_price=r2(price), unit_cost=r2(cost), minimum_price=r2(cost * markup), ways=ways)
            continue
        if weeks == WINDOW_WEEKS:
            this = sum(r["qty"] for r in now if r["week"] == 0)
            usual_units = sum(r["qty"] for r in now if r["week"] > 0) / (weeks - 1)
            lost = (usual_units - this) * (price * (1 - variable) - cost)
            if usual_units >= 5 and this < 0.6 * usual_units and lost >= MATERIAL * weekly_revenue:
                add("slowing_down", "opportunity", lost, now, units_this_week=r2(this), usual_weekly_units=r2(usual_units),
                    ways=volume_first(price, cost, this, usual_units))
                continue
        if weeks_available >= 2 * WINDOW_WEEKS:
            start = min(weeks_available, 3 * WINDOW_WEEKS) - WINDOW_WEEKS      # a month, two months ago at most
            base = [r for r in all_rows if start <= r["week"] < start + WINDOW_WEEKS]
            before_units = sum(r["qty"] for r in base) / WINDOW_WEEKS
            now_units = sum(r["qty"] for r in now) / weeks
            lost = (before_units - now_units) * (price * (1 - variable) - cost)
            if before_units >= 5 and now_units < 0.7 * before_units and lost >= MATERIAL * weekly_revenue:
                add("steady_decline", "opportunity", lost, now, weekly_units_now=r2(now_units), weekly_units_before=r2(before_units),
                    compared_with=f"{min(r['date'] for r in base)} to {max(r['date'] for r in base)}",
                    ways=volume_first(price, cost, now_units, before_units))
                continue
        stocked = [r for r in all_rows if r["stock"] is not None]
        if stocked and units_week > 0:
            stock = max(stocked, key=lambda r: (r["date"], r["row"]))["stock"]
            cover = stock / units_week * 7
            if cover > 90:
                add("idle_stock", "cash", 0, now, stock=r2(stock), days_of_stock=round(cover),
                    cash_stuck=r2((stock - units_week * 30 / 7) * cost))

    findings.sort(key=lambda f: (TIERS[f["tier"]], -f["weekly_impact"], -f.get("cash_stuck", 0)))
    blind = sum(p["_rev"] for p in no_cost) / revenue if revenue > 0 else 0
    no_cost.sort(key=lambda p: -p["_rev"])
    names = [{k: v for k, v in p.items() if k != "_rev"} for p in no_cost[:5]]
    if no_cost:
        out["limits"].append(f"No cost for {len(no_cost)} product(s), {round(100 * blind)}% of recent sales.")
    if blind > 0.2 and not any(f["tier"] == "loss" for f in findings):
        out.update(status="needs_costs", products_without_cost=names)
    if skipped:
        out["limits"].append(f"{len(skipped)} row(s) could not be read: {skipped[:10]}.")
    if not variable:
        out["limits"].append("Taxes, card fees, commission and delivery were not informed, so what is left per sale is smaller than shown.")
    if fixed_monthly is None:
        out["limits"].append("Rent and salaries were not informed, so this is not the shop's final profit.")
    else:
        out["limits"].append("The goal is only right if the fixed costs include everything: rent, salaries, the owner's own salary, energy, internet, accounting.")
    if weeks_available < 5:
        out["limits"].append(f"Only {weeks_available} week(s) of sales, so older prices and costs may be unknown.")
    for f in findings:
        f["best_action"] = best_action(f, variable)
    out["headline"] = findings[0] if findings else None
    out["next"] = findings[1:4]
    out["other_findings"] = max(0, len(findings) - 4)
    out["contribution"] = contribution(rows, weeks, weeks_available, variable, fixed_monthly, profit, weekly_revenue)
    if markup:
        out["pricing"] = {"fixed_pct": r2(100 * fixed_pct), "markup": r2(markup)}
    return out


def pct(text):
    value = float(text)
    if not 0 <= value < 100:
        raise argparse.ArgumentTypeError("use a percentage from 0 to 99")
    return value / 100


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file")
    p.add_argument("--json", action="store_true", help="full result as JSON")
    p.add_argument("--variable-pct", type=pct, default=0.0)
    p.add_argument("--fixed-monthly", type=float)
    p.add_argument("--target-profit-pct", type=pct)
    p.add_argument("--bait", action="append", default=[])
    p.add_argument("--map", action="append", default=[], metavar="FIELD=HEADER")
    a = p.parse_args()
    overrides = dict(m.split("=", 1) for m in a.map if "=" in m)
    unknown = set(overrides) - set(ALIASES)
    if unknown:
        p.error(f"unknown field(s): {', '.join(unknown)}. Use: {', '.join(ALIASES)}")
    rows, info = load(a.file, overrides)
    result = analyze(rows, info, a.variable_pct, a.fixed_monthly, a.target_profit_pct, a.bait)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print("status:", result["status"], "|", result.get("question", ""))
    for f in [result["headline"], *result["next"]]:
        if f:
            print(f"- {f['product']}: {f['kind']} | {f['weekly_impact']} per week | {f.get('cause', '')}")
    for limit in result["limits"]:
        print("  !", limit)


if __name__ == "__main__":
    main()
