# Shop Profit Plan

An agent skill that reads a small shop's sales sheet and answers one question: **what should the owner do this week to protect profit?**

It leads with one action ("Honey is losing money: its cost rose from 80 to 120 and the price stayed at 100") and keeps the evidence underneath.

- Arabic or English headers, Arabic digits, CSV or XLSX.
- The arithmetic is done in code, not by the model.
- It tells apart a cost that rose from a price that fell, so the owner knows which one to fix.
- The goal is the money left per week (absolute contribution margin), not revenue.
- It compares three roads, price, cost and volume, and gives a goal for each: "at 258 you need 57 a week, at 284 you need 27".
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
