import math
import os
import random
from datetime import date, timedelta

import pandas as pd

random.seed(42)


def build(house, start, days, occupants, base, per_occ, per_ac):
    rows = []
    for i in range(days):
        d = start + timedelta(days=i)
        temp = 31 + 4 * math.sin(i / 9) + random.gauss(0, 1.5)
        ac = min(max((temp - 25) * 1.0 + random.gauss(0, 0.8), 0), 12)
        occ = occupants + (1 if d.weekday() >= 5 and random.random() < 0.4 else 0)
        kwh = base + per_occ * occ + per_ac * ac + random.gauss(0, 0.6)
        if random.random() < 0.05:
            kwh += 5  # occasional spike (guests, heavy appliance use)
        rows.append({"date": d.isoformat(), "house_id": house, "kwh_used": round(max(kwh, 0.5), 2),
                     "ac_hours": round(ac, 1), "occupants": occ, "avg_temp_c": round(temp, 1)})
    return rows


def scale_month(rows, month_prefix, target):
    idx = [i for i, r in enumerate(rows) if r["date"].startswith(month_prefix)]
    total = sum(rows[i]["kwh_used"] for i in idx)
    for i in idx:
        rows[i]["kwh_used"] = round(rows[i]["kwh_used"] * target / total, 2)
    diff = round(target - sum(rows[i]["kwh_used"] for i in idx), 2)
    rows[idx[-1]]["kwh_used"] = round(rows[idx[-1]]["kwh_used"] + diff, 2)


# H001: full 122 days (Jun-Sep 2026); H002: starts mid-June so June and October are partial months
h1 = build("H001", date(2026, 6, 1), 122, 4, 4.0, 0.35, 1.1)
h2 = build("H002", date(2026, 6, 15), 118, 2, 2.0, 0.25, 0.7)

# one zero-usage day (family away)
for r in h1:
    if r["date"] == "2026-06-10":
        r["kwh_used"], r["ac_hours"] = 0.0, 0.0

# July totals land just across slab boundaries (400 kWh for H001, 200 kWh for H002)
scale_month(h1, "2026-07", 405.0)
scale_month(h2, "2026-07", 203.0)

os.makedirs("data", exist_ok=True)
df = pd.DataFrame(h1 + h2)
df.to_csv("data/energy_usage.csv", index=False)
print(f"Wrote data/energy_usage.csv with {len(df)} rows")
