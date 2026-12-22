"""python test_analyze.py  (synthetic data only)"""
import csv, os, tempfile
from datetime import date, timedelta
from analyze import analyze, load, number, day

HEAD = ["التاريخ", "المنتج", "الكمية", "سعر البيع", "تكلفة الوحدة"]
END = date(2026, 12, 20)


def shop(honey=lambda w: (100, 80), oil=lambda w, d: (60, 40), tea=lambda w: 10, weeks=8, head=HEAD, extra=None):
    rows = []
    for w in range(weeks - 1, -1, -1):
        for d in range(6, -1, -2):
            when = (END - timedelta(days=7 * w + d)).strftime("%d/%m/%Y")
            rows += [[when, "عسل", 3, *honey(w)], [when, "زيت", 5, *oil(w, d)], [when, "شاي", tea(w), 20, 12]]
    if extra:
        rows = [extra(r) for r in rows]
    return [head] + rows


def run(table, overrides=None, **kw):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="")
    with f:
        csv.writer(f).writerows(table)
    try:
        return analyze(*load(f.name, overrides or {}), **kw)
    finally:
        os.unlink(f.name)


def test_cost_rose():
    h = run(shop(honey=lambda w: (100, 120) if w < 4 else (100, 80)))["headline"]
    assert (h["product"], h["kind"], h["cause"]) == ("عسل", "below_cost", "cost_rose")
    assert h["lost_per_unit"] == 20 and h["weekly_impact"] == 240 and h["weeks_in_a_row"] == 4   # 12 jars x 20
    assert h["break_even_price"] == 120 and h["price_to_restore"] == 140                          # keeps the old 20
    assert h["since"] == "2026-11-23"

def test_price_fell():
    assert run(shop(honey=lambda w: (70, 80) if w < 2 else (100, 80)))["headline"]["cause"] == "price_fell"

def test_no_history():
    assert run(shop(honey=lambda w: (100, 120), weeks=4))["headline"]["cause"] == "unknown"

def test_loss_beats_bigger_leak():
    r = run(shop(honey=lambda w: (100, 101) if w < 4 else (100, 80), oil=lambda w, d: (60, 55) if w < 4 else (60, 40)))
    assert r["headline"]["kind"] == "below_cost" and r["next"][0]["kind"] == "cost_not_passed_on"
    assert r["next"][0]["weekly_impact"] == 300 > r["headline"]["weekly_impact"]                 # 20 units x 15

def test_healthy_shop_has_no_problem():
    r = run(shop())
    assert r["status"] == "ok" and r["headline"] is None

def test_solved_loss_is_not_reported():
    assert run(shop(honey=lambda w: (100, 120) if 1 <= w < 4 else (100, 80)))["headline"] is None

def test_fees_reveal_loss():
    t = shop(honey=lambda w: (100, 90))
    assert run(t)["headline"] is None
    assert run(t, variable=0.15)["headline"]["kind"] == "below_cost"

def test_discount_leak():
    h = run(shop(oil=lambda w, d: (45, 40) if d == 0 else (60, 40)))["headline"]
    assert h["kind"] == "discount_leak" and h["weekly_impact"] == 75                              # 5 units x 15

def test_slowing_down():
    assert run(shop(tea=lambda w: 2 if w == 0 else 10))["headline"]["kind"] == "slowing_down"

def test_steady_decline():
    h = run(shop(tea=lambda w: 5 + w, weeks=12))["headline"]                                      # 16 a day down to 5
    assert h["kind"] == "steady_decline" and h["weekly_units_before"] == 58 and h["weekly_units_now"] == 26

def test_ways_for_a_loss():
    w = run(shop(honey=lambda w: (100, 120) if w < 4 else (100, 80)))["headline"]["ways"]
    assert w["volume"]["works_now"] is False
    assert w["cost"] == {"stop_losing_at": 100, "back_to_before_at": 80}
    assert [s["price"] for s in w["price"]["steps"]] == [120, 132, 140]                            # break-even, +10%, target
    assert w["price"]["steps"][0]["units_per_week_needed"] is None
    assert w["price"]["steps"][1]["units_per_week_needed"] == 20                                   # 240 a week / 12
    assert w["price"]["steps"][2]["units_per_week_needed"] == 12 == w["price"]["units_per_week_now"]

def test_ways_for_a_decline_start_with_volume():
    w = run(shop(tea=lambda w: 5 + w, weeks=12))["headline"]["ways"]
    assert w["volume"]["works_now"] and w["volume"]["goal_units_per_week"] == 58
    assert w["price"]["needed_without_volume"] == 29.85                                           # 8 x 58 / 26 + 12
    assert w["discount_10pct"] == {"left_per_unit": 6, "extra_units_pct_to_break_even": 33.33}

def test_volume_can_replace_price():
    w = run(shop(oil=lambda w, d: (60, 50) if w < 4 else (60, 40)))["headline"]["ways"]
    assert w["volume"]["units_per_week_now"] == 20 and w["volume"]["units_per_week_needed"] == 40  # half the margin, twice the units

def test_contribution_is_the_goal():
    t = shop(honey=lambda w: (100, 120) if w < 4 else (100, 80))
    c = run(t)["contribution"]                                    # oil 400 + tea 320 a week, honey 240 before and -240 now
    assert (c["per_week_now"], c["per_week_before"], c["goal_per_week"], c["gap_per_week"]) == (480, 960, 960, 480)
    assert c["by_product"][-1] == {"product": "عسل", "per_week_now": -240, "per_week_before": 240}

def test_contribution_goal_with_fixed_costs():
    r = run(shop(), fixed_monthly=5200, profit=0.10)
    c = r["contribution"]
    assert c["break_even_per_week"] == 1200 and c["per_week_now"] == 960
    assert c["goal_per_week"] == 1200 + 0.15 * r["data"]["weekly_revenue"]

def test_more_revenue_can_mean_less_money():
    c = run(shop(oil=lambda w, d: (90, 85) if w < 4 else (60, 40)))["contribution"]
    assert c["per_week_now"] < c["per_week_before"]               # 90 sells for more than 60, but leaves 5 instead of 20

def test_best_action_earns_instead_of_breaking_even():
    b = run(shop(honey=lambda w: (100, 120) if w < 4 else (100, 80)))["headline"]["best_action"]
    assert (b["do"], b["to"], b["next_price"], b["also_ask_supplier_for_cost"]) == ("raise_price", 132, 140, 80)
    assert b["left_per_week_now"] == -240 and b["left_per_week_if_sales_stay"] == 144            # 12 jars x 12
    assert b["still_better_than_today_if_sales_fall_by_pct"] == 100
    assert b["if_it_does_not_sell"]["ask_first"]                                                  # never an order to drop it

def test_best_action_without_history():
    b = run(shop(honey=lambda w: (100, 120), weeks=4))["headline"]["best_action"]
    assert b["to"] == 132 and b["next_price"] is None

def test_best_action_shows_how_many_sales_can_be_lost():
    b = run(shop(oil=lambda w, d: (60, 50) if w < 4 else (60, 40)))["headline"]["best_action"]
    assert b["to"] == 66 and b["still_better_than_today_if_sales_fall_by_pct"] == 37              # 10 left becomes 16

def test_best_action_for_falling_sales_keeps_the_price():
    b = run(shop(tea=lambda w: 5 + w, weeks=12))["headline"]["best_action"]
    assert b["do"] == "sell_more" and b["keep_price"] and b["first_goal"] == 33 and b["units_goal"] == 58

def test_bait_is_respected():
    r = run(shop(honey=lambda w: (100, 120)), bait=["عسل"])
    assert r["headline"] is None and "on purpose" in r["limits"][0]

def test_missing_cost():
    r = run(shop(extra=lambda r: r[:4] + ["" if r[1] == "زيت" else r[4]]))
    assert r["status"] == "needs_costs" and r["products_without_cost"][0]["product"] == "زيت"

def test_line_total_in_cost_column():
    assert run(shop(extra=lambda r: r[:4] + [r[2] * r[4]]))["status"] == "needs_confirmation"

def test_revenue_cost_profit_columns():
    head = ["التاريخ", "المنتج", "الكمية", "الإيرادات", "التكلفة", "الربح"]
    t = shop(honey=lambda w: (100, 120) if w < 4 else (100, 80), head=head,
             extra=lambda r: r[:3] + [r[2] * r[3], r[2] * r[4], r[2] * (r[3] - r[4])])
    h = run(t)["headline"]
    assert h["unit_cost"] == 120 and h["lost_per_unit"] == 20 and h["weekly_impact"] == 240

def test_unknown_header_and_map():
    t = shop(honey=lambda w: (100, 120), head=HEAD[:4] + ["دفعت كام"])
    assert run(t)["status"] == "needs_costs"
    assert run(t, {"cost": "دفعت كام"})["headline"]["product"] == "عسل"

def test_many_unreadable_rows():
    assert run(shop(extra=lambda r: ["?"] + r[1:] if r[1] == "زيت" else r))["status"] == "needs_confirmation"

def test_markup():
    # revenue 6000 a week = 26000 a month... fixed is set to exactly 25% of it
    t = shop()
    weekly = run(t)["data"]["weekly_revenue"]
    r = run(t, variable=0.15, fixed_monthly=weekly * 52 / 12 * 0.25, profit=0.20)
    assert r["pricing"] == {"fixed_pct": 25.0, "markup": 2.5}

def test_idle_stock():
    t = [r + ([500] if i else ["المخزون"]) for i, r in enumerate(shop())]
    r = run(t)
    assert r["headline"]["kind"] == "idle_stock" and r["headline"]["best_action"]["ask_first"]

def test_numbers_and_dates():
    assert number("١٬٢٥٠٫٥") == 1250.5 and number("1.250,50 ج.م") == 1250.5 and number("EGP 1,250") == 1250
    assert number("-3") == -3 and number("12,5") == 12.5 and number("abc") is None
    assert day("٢٠/١٢/٢٠٢٦") == END and day("2026-12-20 10:30") == END


if __name__ == "__main__":
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("ok  ", name)
            except Exception as e:
                bad += 1; print("FAIL", name, type(e).__name__, e)
    raise SystemExit(bad)
