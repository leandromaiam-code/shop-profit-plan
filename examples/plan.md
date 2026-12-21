# Example

Sheet: `sales-ar.csv` (synthetic). Owner asks: "What should I do this week?" No fees, rent or salaries informed.

```
THIS WEEK
Honey is losing money: you lose 20 on every jar.
Do this: raise the price from 100 to 120 now, so it stops losing. Then 132, then 140.
Or: get the supplier back to 80. At 100 you only stop losing.
Goal: honey should leave 250 a week, as before. Today it takes 245 out of the shop.
Shop goal: 4,098 left per week today. The goal is to get back to 4,803.

WHY
- You sell a jar for 100 and it costs you 120.
- Since 22/11 your cost went from 80 to 120. The price stayed at 100.
- Selling more does not help yet: each extra jar adds 20 to the loss.
- After that, price and volume work together. To earn what you used to: at 132 you need 21 jars a week, at 140 you need 13. You sell 12 today.
- Based on 24 sales from 22/11 to 19/12. Rows in the sheet: 146, 152, 158 and 21 more.

NEXT
- Olive oil: 1 in 4 sales went out at 150 instead of 180, and people did not buy more because of it. That is 187 a week. Keep the discount only for a bigger basket.

WHAT I COULD NOT SEE
- Card fees, commission and delivery, so what is left per sale is a little less.
- Rent and salaries, so this is not your final profit.

Do you sell the honey cheap on purpose, to bring people in?
```

Where the numbers come from: `break_even_price` (120), `ways.price.steps` (120, 132, 140 and the units each one needs), `ways.cost` (100 and 80) , `ways.volume` and `contribution`. The goal is money left per week, not revenue.

## When volume is the answer

Green tea still leaves 27 per unit, but sales fell from 51 to 22 a week. The action is a volume goal, not a new price:

```
Do this: bring green tea back towards 51 a week. This week, write to the customers who stopped buying it and ask why.
Or: none on price. To earn the same with 22 a week, the price would have to go from 60 to 96.
Careful: a 10% discount only pays for itself if you sell 29% more.
```
