# Household Energy Usage Advisor

## Problem and Dataset Source
Households struggle to understand their electricity bill. This app analyses daily meter readings and suggests ways to cut usage.
Dataset: synthetic `data/energy_usage.csv` created by `generate_data.py` (no real personal data).

## AI Workflow and Prompts
1. Pandas computes all usage statistics (daily, weekly, monthly, peak days, correlations).
2. `calculate_bill()` computes the bill with a sample slab tariff. The AI never computes money.
3. Only the computed summary is sent to Groq: usage explanation, 5 tips (JSON), what-if parameters (JSON).
4. Python validates the AI output, then recomputes the what-if bill with the same `calculate_bill()`.
All prompts are in `prompts/prompts.md`.

## Model Used
openai/gpt-oss-20b via Groq API

## Test Results (pass / fail)
See `test-log.md`. Summary: _fill in after testing_

## Improvement and Re-test
_Describe the one prompt change, the re-test and whether it helped._

## Responsible AI Checks
- The tariff is a sample, not an official rate.
- Money values in AI text are blocked by a regex check.
- Tips are checked for relevance to the computed patterns.
- Synthetic data only; no secrets committed.

## How to Run Locally
1. `pip install -r requirements.txt`
2. `python generate_data.py` (creates `data/energy_usage.csv`; a copy is already included)
3. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add your real `GROQ_API_KEY`
4. `streamlit run app.py`, then tick "Use sample data"

## Live App Link
_Add your Streamlit Community Cloud link here._
