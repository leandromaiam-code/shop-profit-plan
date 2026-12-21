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
    assert r["headline"]["kind"] == "idle_stock"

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
