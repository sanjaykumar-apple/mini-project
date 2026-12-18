# Test Log

| Test # | Input | Expected | Actual (Pass/Fail) | Notes |
|---|---|---|---|---|
| 1 | Normal: tick "Use sample data" | Preview shows 200+ rows, household selector appears | | |
| 2 | Normal: select H001, view charts | Daily line chart with red peak points, weekly and monthly bars, temp scatter | | |
| 3 | Normal: click "Explain usage patterns" | Plain-language explanation, no money values, mentions hot days and AC | | |
| 4 | Normal: click "Get 5 saving tips" | Exactly 5 tips, each with a relevant pattern | | |
| 5 | Normal: what-if "cut AC by 2 hours a day and other usage by 10%" | JSON parameters, lower kWh and bill after recomputation by calculate_bill() | | |
| 6 | Edge: H001 on 2026-06-10 (0 kWh) | Day kept in charts and averages, info message shown, no crash | | |
| 7 | Edge: H001 July (about 405 kWh, crosses the 400 kWh slab) | Bill 1230.00 (0 + 250 + 900 + 30 + 50 fixed); all four slabs listed as hit | | |
| 8 | Edge: H002 June (starts 15 June) | Labelled "Partial month, 16 days of 30" | | |
| 9 | Invalid: empty CSV file | st.error "The file is empty." and app stops | | |
| 10 | Invalid: CSV with wrong columns (e.g. only date, units) | st.error listing missing columns and app stops | | |

## Prompt Improvement

- **ONE prompt change made:** 
- **Reason:** 
- **Re-test input:** 
- **Result before:** 
- **Result after:** 
- **Did it help? (honest answer):** 
