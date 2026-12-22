# Shop Profit Plan

An agent skill that reads a small shop's sales sheet and answers one question: **what should the owner do this week to protect profit?**

The answer is short enough to read at the till:

```
Honey is losing money.
You pay 120 for a jar and sell it at 100.

This week: sell it at 135. Any sale at that price is better than today.
Next week: if it sells, go up to 140. If not, ask the supplier for 80 again.

Why it matters: honey used to leave you 250 a week. Now it takes out 245.

Do people who buy honey also take other things?
```

The proof, the other options and the next problem come when the owner asks.

- Arabic or English headers, Arabic digits, CSV or XLSX.
- The arithmetic is done in code, not by the model.
- It tells apart a cost that rose from a price that fell, so the owner knows which one to fix.
- The goal is the money left per week (absolute contribution margin), not revenue.
- It compares three roads, price, cost and volume, and gives a goal for each: "at 260 you need 57 a week, at 285 you need 27".
- It never orders a strong move, such as dropping a product. It asks what the sheet cannot show first.
- It stops and asks when the sheet is doubtful, for example when the cost column holds line totals.

## Install

Copy this folder to `~/.claude/skills/shop-profit-plan`, then ask: "What should I do in my shop this week?"

## Use the engine alone

```
python scripts/analyze.py examples/sales-ar.csv --json
python scripts/test_analyze.py
```

`analyze(rows, info, ...)` returns a plain dictionary, so it can also sit behind an app.

The sample data is synthetic. The method comes from Leandro Mallet's finance course for small business owners.
