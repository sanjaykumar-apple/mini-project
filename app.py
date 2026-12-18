import json
import os
import re

import altair as alt
import pandas as pd
import streamlit as st
from groq import Groq

# ---------------- Constants ----------------
MODEL = "openai/gpt-oss-20b"
REQUIRED_COLS = ["date", "house_id", "kwh_used", "ac_hours", "occupants", "avg_temp_c"]
NUM_COLS = ["kwh_used", "ac_hours", "occupants", "avg_temp_c"]

# SAMPLE tariff (INR per unit), progressive: (upper limit of slab in kWh, rate)
TARIFF_SLABS = [(100, 0.0), (200, 2.5), (400, 4.5), (float("inf"), 6.0)]
FIXED_CHARGE = 50.0
AC_KWH_PER_HOUR = 1.5  # assumed AC consumption used only for what-if

PATTERN_PROMPT = """You are an energy usage analyst for a household.
Use ONLY the numbers in the JSON summary provided by the user. Never calculate, estimate or mention
money, prices, bills or currency. Never invent data. If a value is null, say there is not enough data.
Write one plain-language explanation (maximum 150 words) of the usage patterns: hot days vs cooler days,
AC use, peak days, monthly/weekly trend and occupants. Plain text only, no markdown."""

TIPS_PROMPT = """You are an energy saving advisor for a household.
Use ONLY the numbers in the JSON summary provided by the user. Never calculate, estimate or mention
money, prices, bills or currency. Never invent data.
Return EXACTLY 5 saving tips as strict raw JSON: a list of 5 objects, each with the keys "pattern" and "tip".
"pattern" must name a pattern that exists in the summary (for example: AC use, hot days, peak days,
monthly trend, weekly trend, occupants). "tip" is one short, specific, actionable sentence linked to that pattern.
Output ONLY the JSON list. No code fences, no extra text."""

WHATIF_PROMPT = """You convert a household's what-if scenario into parameters.
Return ONLY strict raw JSON with exactly these two keys and numeric values:
{"ac_hours_reduction_per_day": <number of AC hours saved per day>, "other_usage_reduction_percent": <percent 0-50 cut in non-AC usage>}
Use 0 for anything the scenario does not mention. Never calculate or mention money, bills or savings amounts.
Never invent data. No code fences, no extra text."""

MONEY_RE = re.compile(r"(₹|\bRs\b\.?|\bINR\b|\bUSD\b|\$\s*\d|\d\s*(?:rupees?|dollars?)\b)", re.I)
PATTERN_KEYWORDS = ["ac", "hot", "temperature", "peak", "month", "week", "occupant", "cool", "daily", "zero"]


# ---------------- Helpers ----------------
def get_api_key():
    # st.secrets raises if no secrets file exists, so wrap it
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:
        key = None
    return key or os.getenv("GROQ_API_KEY")


def calculate_bill(monthly_kwh):
    """Progressive slab billing. Returns (total, breakdown DataFrame)."""
    kwh = max(float(monthly_kwh), 0.0)
    rows, total, lower = [], 0.0, 0.0
    for upper, rate in TARIFF_SLABS:
        units = max(min(kwh, upper) - lower, 0.0)
        label = f"{lower:g}+" if upper == float("inf") else f"{lower:g}-{upper:g}"
        rows.append({"Slab (kWh)": label, "Units in slab": round(units, 2),
                     "Rate (INR/unit)": rate, "Amount (INR)": round(units * rate, 2)})
        total += units * rate
        lower = upper
    total += FIXED_CHARGE
    return round(total, 2), pd.DataFrame(rows)


def num(x, d=2):
    return None if pd.isna(x) else round(float(x), d)


def strip_fences(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_json(text):
    try:
        return json.loads(strip_fences(text))
    except Exception:
        return None


def call_groq(system_prompt, user_content):
    key = get_api_key()
    if not key:
        st.error("GROQ_API_KEY is missing. Add it to .streamlit/secrets.toml or set it as an environment variable.")
        return None
    try:
        client = Groq(api_key=key)
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": user_content}],
            temperature=0.2,
            max_tokens=2000,
        )
        text = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        st.error(f"Groq API error: {e}")
        return None
    if not text:
        st.warning("The AI returned an empty response. Please try again.")
        return None
    if MONEY_RE.search(text):
        st.warning("AI output contained a money value and was blocked.")
        return None
    return text


def validate_tips(tips):
    if not isinstance(tips, list) or len(tips) != 5:
        return False, "Expected exactly 5 tips in a JSON list."
    for t in tips:
        if not isinstance(t, dict) or set(t.keys()) != {"pattern", "tip"}:
            return False, "Each tip must have exactly the keys 'pattern' and 'tip'."
        if not all(isinstance(t[k], str) and t[k].strip() for k in ("pattern", "tip")):
            return False, "Tip fields must be non-empty text."
    return True, ""


def validate_whatif(obj):
    keys = {"ac_hours_reduction_per_day", "other_usage_reduction_percent"}
    if not isinstance(obj, dict) or set(obj.keys()) != keys:
        return None, "AI output must contain exactly the two required keys."
    for k in keys:
        v = obj[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None, f"'{k}' must be a number."
    return obj, ""


# ---------------- Page ----------------
st.set_page_config(page_title="Household Energy Usage Advisor", layout="wide")
st.title("Household Energy Usage Advisor")
st.caption("Upload daily meter readings, estimate the bill with a coded slab tariff, and get AI-written tips.")

api_ok = bool(get_api_key())
if not api_ok:
    st.error("GROQ_API_KEY not found. Data analysis still works, but the AI buttons are disabled.")

# ---------------- Upload ----------------
uploaded = st.file_uploader("Upload energy_usage.csv", type=["csv"])
use_sample = st.checkbox("Use sample data")

if use_sample:
    sample_path = os.path.join("data", "energy_usage.csv")
    if not os.path.exists(sample_path):
        st.error("data/energy_usage.csv not found. Run generate_data.py first.")
        st.stop()
    source = sample_path
elif uploaded is not None:
    source = uploaded
else:
    st.info("Upload a CSV or tick 'Use sample data' to begin.")
    st.stop()

try:
    raw = pd.read_csv(source)
except pd.errors.EmptyDataError:
    st.error("The file is empty.")
    st.stop()
except Exception as e:
    st.error(f"The file could not be read as CSV: {e}")
    st.stop()

if raw.empty:
    st.error("The file has no data rows.")
    st.stop()

raw.columns = raw.columns.astype(str).str.strip().str.lower()
missing = [c for c in REQUIRED_COLS if c not in raw.columns]
if missing:
    st.error(f"Missing required column(s): {', '.join(missing)}. Required: {', '.join(REQUIRED_COLS)}")
    st.stop()

# ---------------- Clean ----------------
df = raw[REQUIRED_COLS].copy()
df["date"] = pd.to_datetime(df["date"], errors="coerce")
for c in NUM_COLS:
    df[c] = pd.to_numeric(df[c], errors="coerce")
df["house_id"] = df["house_id"].astype(str).str.strip()

bad = df[REQUIRED_COLS].isna().any(axis=1) | df["house_id"].isin(["", "nan"])
neg = (df[["kwh_used", "ac_hours", "occupants"]] < 0).any(axis=1)
if bad.sum() > 0:
    st.warning(f"{int(bad.sum())} row(s) had unparseable or missing values and were dropped.")
if (neg & ~bad).sum() > 0:
    st.warning(f"{int((neg & ~bad).sum())} row(s) had negative values and were dropped.")
df = df[~(bad | neg)]
if df.empty:
    st.error("No valid rows remain after cleaning.")
    st.stop()

st.subheader("Data preview")
st.dataframe(df.head(50), use_container_width=True)

houses = sorted(df["house_id"].unique())
house = st.selectbox("Select household", houses) if len(houses) > 1 else houses[0]
hdf = df[df["house_id"] == house].copy()

dups = hdf.duplicated(subset=["date"], keep="first")
if dups.sum() > 0:
    st.warning(f"{int(dups.sum())} duplicate date(s) found for {house}; the first entry was kept.")
    hdf = hdf[~dups]

daily = (hdf.groupby("date")
         .agg(kwh_used=("kwh_used", "sum"), ac_hours=("ac_hours", "mean"),
              occupants=("occupants", "mean"), avg_temp_c=("avg_temp_c", "mean"))
         .reset_index().sort_values("date"))
if daily.empty:
    st.error("No data available for this household.")
    st.stop()

# ---------------- Pandas analysis ----------------
mean_kwh, std_kwh = daily["kwh_used"].mean(), daily["kwh_used"].std()
threshold = mean_kwh + std_kwh if pd.notna(std_kwh) else float("inf")
daily["is_peak"] = daily["kwh_used"] > threshold
peaks = daily[daily["is_peak"]].sort_values("kwh_used", ascending=False)

median_temp = daily["avg_temp_c"].median()
hot_mask = daily["avg_temp_c"] > median_temp
hot_avg = daily.loc[hot_mask, "kwh_used"].mean()
cool_avg = daily.loc[~hot_mask, "kwh_used"].mean()
ac_corr = daily["ac_hours"].corr(daily["kwh_used"])

daily["month"] = daily["date"].dt.to_period("M")
monthly = (daily.groupby("month").agg(kwh=("kwh_used", "sum"), days=("kwh_used", "count"))
           .reset_index())
monthly["days_in_month"] = [p.days_in_month for p in monthly["month"]]
monthly["partial"] = monthly["days"] < monthly["days_in_month"]
monthly["label"] = monthly["month"].astype(str)

weekly = None
if len(daily) >= 7:
    weekly = (daily.assign(week=daily["date"].dt.to_period("W").apply(lambda p: p.start_time.date()))
              .groupby("week")["kwh_used"].sum().reset_index())

# ---------------- Metrics ----------------
st.subheader(f"Usage analysis for {house}")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total kWh", f"{daily['kwh_used'].sum():.1f}")
c2.metric("Average daily kWh", f"{mean_kwh:.2f}")
c3.metric("Avg kWh on hot days", "N/A" if pd.isna(hot_avg) else f"{hot_avg:.2f}")
c4.metric("Avg kWh on cooler days", "N/A" if pd.isna(cool_avg) else f"{cool_avg:.2f}")
st.write(f"Correlation between AC hours and kWh: **{'N/A' if pd.isna(ac_corr) else round(ac_corr, 2)}**")
st.caption(f"Peak day rule: a day is a peak when kWh > mean + 1 standard deviation "
           f"({'N/A' if threshold == float('inf') else round(threshold, 2)} kWh). "
           f"Hot day = average temperature above the median ({median_temp:.1f} C).")
zero_days = int((daily["kwh_used"] == 0).sum())
if zero_days:
    st.info(f"{zero_days} day(s) with zero usage were kept in charts and averages.")

st.markdown("**Top 5 peak days**")
if peaks.empty:
    st.write("No peak days found.")
else:
    st.dataframe(peaks.head(5)[["date", "kwh_used", "ac_hours", "avg_temp_c"]], use_container_width=True)

# ---------------- Charts ----------------
st.subheader("Charts")
line = alt.Chart(daily).mark_line().encode(
    x=alt.X("date:T", title="Date"), y=alt.Y("kwh_used:Q", title="kWh"))
pts = alt.Chart(daily[daily["is_peak"]]).mark_circle(color="red", size=70).encode(
    x="date:T", y="kwh_used:Q", tooltip=["date:T", "kwh_used:Q"])
st.markdown("**Daily usage (peak days in red)**")
st.altair_chart(line + pts, use_container_width=True)

ca, cb = st.columns(2)
with ca:
    st.markdown("**Weekly usage (kWh)**")
    if weekly is None:
        st.warning("Fewer than 7 days of data: weekly view skipped.")
    else:
        st.bar_chart(weekly.set_index("week")["kwh_used"])
with cb:
    st.markdown("**Monthly usage (kWh)**")
    st.bar_chart(monthly.set_index("label")["kwh"])

st.markdown("**Temperature vs usage**")
st.altair_chart(alt.Chart(daily).mark_circle(size=60).encode(
    x=alt.X("avg_temp_c:Q", title="Avg temperature (C)", scale=alt.Scale(zero=False)),
    y=alt.Y("kwh_used:Q", title="kWh"),
    tooltip=["date:T", "kwh_used:Q", "avg_temp_c:Q", "ac_hours:Q"]), use_container_width=True)

# ---------------- Bill ----------------
st.subheader("Bill estimate (slab tariff)")
st.caption("This tariff is a sample, not an official rate.")
tariff_table = pd.DataFrame(
    [{"Slab (kWh)": (f"{lo:g}+" if up == float('inf') else f"{lo:g}-{up:g}"), "Rate (INR/unit)": r}
     for (lo, (up, r)) in zip([0] + [s[0] for s in TARIFF_SLABS[:-1]], TARIFF_SLABS)])
st.table(tariff_table)
st.write(f"Fixed charge: INR {FIXED_CHARGE:.2f}")

month_options = list(monthly["label"])
bill_month = st.selectbox("Bill month", month_options, index=len(month_options) - 1)
mrow = monthly[monthly["label"] == bill_month].iloc[0]
bill, breakdown = calculate_bill(mrow["kwh"])
b1, b2 = st.columns(2)
b1.metric("Units in month (kWh)", f"{mrow['kwh']:.1f}")
b2.metric("Estimated bill", f"INR {bill:,.2f}")
if mrow["partial"]:
    st.info(f"Partial month, {int(mrow['days'])} days of {int(mrow['days_in_month'])}: "
            f"the bill is based on the units recorded so far.")
hit = breakdown[breakdown["Units in slab"] > 0]["Slab (kWh)"].tolist()
st.write(f"Slabs hit: {', '.join(hit) if hit else 'none'}")
st.dataframe(breakdown, use_container_width=True)

# ---------------- AI summary (computed values only) ----------------
summary = {
    "household": house,
    "days_of_data": int(len(daily)),
    "total_kwh": num(daily["kwh_used"].sum()),
    "average_daily_kwh": num(mean_kwh),
    "average_daily_ac_hours": num(daily["ac_hours"].mean()),
    "average_occupants": num(daily["occupants"].mean(), 1),
    "hot_day_avg_kwh": num(hot_avg),
    "cool_day_avg_kwh": num(cool_avg),
    "ac_hours_vs_kwh_correlation": num(ac_corr),
    "zero_usage_days": zero_days,
    "monthly_kwh": [{"month": r["label"], "kwh": num(r["kwh"]), "days_of_data": int(r["days"]),
                     "partial_month": bool(r["partial"])} for _, r in monthly.iterrows()],
    "weekly_kwh_last_8": ([] if weekly is None else
                          [{"week_start": str(r["week"]), "kwh": num(r["kwh_used"])}
                           for _, r in weekly.tail(8).iterrows()]),
    "peak_days_top5": [{"date": str(r["date"].date()), "kwh": num(r["kwh_used"]),
                        "ac_hours": num(r["ac_hours"], 1), "avg_temp_c": num(r["avg_temp_c"], 1)}
                       for _, r in peaks.head(5).iterrows()],
}

# ---------------- AI features ----------------
st.subheader("AI advisor (Groq)")
ekey, tkey = f"explanation_{house}", f"tips_{house}"

if st.button("Explain usage patterns", disabled=not api_ok):
    with st.spinner("Asking the AI..."):
        text = call_groq(PATTERN_PROMPT, json.dumps(summary))
    if text:
        st.session_state[ekey] = text
if st.session_state.get(ekey):
    st.markdown("**Usage pattern explanation**")
    st.write(st.session_state[ekey])

if st.button("Get 5 saving tips", disabled=not api_ok):
    with st.spinner("Asking the AI..."):
        text = call_groq(TIPS_PROMPT, json.dumps(summary))
    if text:
        tips = parse_json(text)
        ok, msg = validate_tips(tips)
        if not ok:
            st.warning(f"Invalid AI output: {msg}")
        else:
            st.session_state[tkey] = tips
if st.session_state.get(tkey):
    st.markdown("**Saving tips**")
    for i, t in enumerate(st.session_state[tkey], 1):
        relevant = any(k in t["pattern"].lower() for k in PATTERN_KEYWORDS)
        st.write(f"{i}. **{t['pattern']}**: {t['tip']}")
        if not relevant:
            st.warning(f"Tip {i} does not clearly match a pattern in the summary. Review it before use.")

st.markdown("**What-if scenario**")
scenario = st.text_input("Describe a scenario",
                         "What if I cut AC use by 2 hours a day and reduce other usage by 10%?")
if st.button("Run what-if", disabled=not api_ok):
    avg_ac = float(daily["ac_hours"].mean())
    with st.spinner("Asking the AI..."):
        text = call_groq(WHATIF_PROMPT, json.dumps({"scenario": scenario,
                                                    "average_daily_ac_hours": round(avg_ac, 2)}))
    if text:
        params, msg = validate_whatif(parse_json(text))
        if params is None:
            st.warning(f"Invalid AI output: {msg}")
        else:
            ac_red, pct = float(params["ac_hours_reduction_per_day"]), float(params["other_usage_reduction_percent"])
            ac_red_c = min(max(ac_red, 0.0), avg_ac)
            pct_c = min(max(pct, 0.0), 50.0)
            if ac_red_c != ac_red or pct_c != pct:
                st.warning(f"Parameters were out of range and adjusted: AC reduction {ac_red_c:.2f} h/day, "
                           f"other usage cut {pct_c:.1f}%.")
            md = daily[daily["month"].astype(str) == bill_month].copy()
            ac_est = (md["ac_hours"] * AC_KWH_PER_HOUR).clip(upper=md["kwh_used"])
            other = md["kwh_used"] - ac_est
            ac_saved = (md["ac_hours"].clip(upper=ac_red_c) * AC_KWH_PER_HOUR).clip(upper=ac_est)
            new_kwh = max((md["kwh_used"] - ac_saved - other * pct_c / 100).sum(), 0.0)
            before_kwh = md["kwh_used"].sum()
            before_bill, _ = calculate_bill(before_kwh)
            after_bill, _ = calculate_bill(new_kwh)
            st.write(f"Scenario applied to {bill_month}: AC reduction {ac_red_c:.2f} h/day, other usage cut {pct_c:.1f}%.")
            comp = pd.DataFrame({
                "Metric": ["Units (kWh)", "Bill (INR)"],
                "Before": [round(before_kwh, 2), before_bill],
                "After": [round(new_kwh, 2), after_bill],
                "Difference": [round(new_kwh - before_kwh, 2), round(after_bill - before_bill, 2)]})
            st.dataframe(comp, use_container_width=True)
            st.bar_chart(pd.DataFrame({"Bill (INR)": [before_bill, after_bill]}, index=["Before", "After"]))

# ---------------- Download ----------------
report = ["HOUSEHOLD ENERGY USAGE REPORT", f"Household: {house}", ""]
if st.session_state.get(ekey):
    report += ["USAGE PATTERNS", st.session_state[ekey], ""]
if st.session_state.get(tkey):
    report.append("SAVING TIPS")
    report += [f"{i}. {t['pattern']}: {t['tip']}" for i, t in enumerate(st.session_state[tkey], 1)]
has_report = bool(st.session_state.get(ekey) or st.session_state.get(tkey))
st.download_button("Download report (txt)", "\n".join(report), file_name="energy_report.txt",
                   disabled=not has_report)

# ---------------- Responsible AI ----------------
st.divider()
st.info("**Responsible AI note:** The tariff is a sample, not an official rate. Bills are calculated only by the "
        "coded slab calculator. AI writes text and what-if parameters only. Review all AI output before use. "
        "Use synthetic data only; do not upload real personal or confidential data.")
