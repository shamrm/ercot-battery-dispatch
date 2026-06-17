# ERCOT Battery Storage Dispatch Optimization

An end-to-end analytics project modeling how a grid-scale battery should optimally charge and discharge in the ERCOT wholesale electricity market. Built as a portfolio project targeting energy storage and market analytics roles.

---

## Project Structure

```
ercot-battery-dispatch/
├── data/
│   └── raw/              # ERCOT source files (not included — see below)
│       ├── dam/          # Day-Ahead Market settlement point prices
│       ├── rtm/          # Real-Time Market settlement point prices
│       ├── load/         # Native load by zone
│       └── fuel_mix/     # Generation by fuel type (15-min intervals)
├── notebooks/
│   ├── 01_market_analysis.ipynb              # Price patterns, load analysis, arbitrage opportunity
│   ├── 02_dispatch_simulation.ipynb          # Battery model, LP optimization, strategy comparison
│   └── 03_price_prediction_v2_alljans.ipynb  # XGBoost spike predictor, SHAP, 5-year dispatch panel
├── src/
│   └── data_loader.py    # ETL pipeline — cleans and loads all data into SQLite
└── outputs/
    ├── figures/          # Generated charts (reproduced by running notebooks)
    └── reports/
        └── ercot_battery_dispatch_full_report.pdf  # Full project walkthrough
```

---

## Full Report

A complete narrative walkthrough of the project — methodology, results, and takeaways — is available as a PDF:

**[`outputs/reports/ercot_battery_dispatch_full_report.pdf`](outputs/reports/ercot_battery_dispatch_full_report.pdf)**

---

## What This Project Does

**Notebook 1 — Market Analysis**  
Five years of January ERCOT prices (2022–2026) analysed across price distribution, load shape, fuel mix evolution, and arbitrage spread. Identifies optimal charge hours (12–15:00, midday solar) and discharge hours (06–07:00 and 17–18:00, demand peaks). January price volatility has increased ~2.6× from 2022 to 2026 driven by cold snaps and tighter supply margins.

**Notebook 2 — Dispatch Simulation**  
Physical battery model (2 MWh capacity, 1 MW power, 87% round-trip efficiency, $5/MWh degradation cost) with three dispatch strategies benchmarked against a linear programming perfect-foresight upper bound:
- LP Perfect Foresight — theoretical maximum revenue (scipy HiGHS solver)
- Rule-Based — discharge when price ≥ P80, charge when ≤ P20
- Time-of-Day — fixed charge/discharge hours based on market structure

Key finding: the rule-based strategy failed during the January 2024 cold snap because it discharged at the P80 threshold ($34/MWh) and had an empty battery when prices hit $675/MWh.

**Notebook 3 — Price Spike Prediction (v2 — All Januaries)**  
XGBoost classifier trained on January 2022 + 2023 (1,474 hours), tested on January 2024 (737 hours). Test AUC-ROC: **0.924**. SHAP explainability identifies 3-hour rolling price momentum and DAM–RTM spread as the strongest spike predictors. Includes a 5-year dispatch revenue panel (2022–2026).

---

## Key Results (1 MW / 2 MWh battery)

### January 2024 Strategy Comparison

| Strategy | Revenue | Capture Rate |
|----------|---------|-------------|
| Perfect Foresight (LP) | $4,187/MW-month | 100% — theoretical ceiling |
| Time-of-Day | $2,245/MW-month | 53.6% |
| Rule-Based | $599/MW-month | 14.3% |
| Model-Informed (XGBoost) | $280/MW-month | 6.7% |

January 2024 included a cold snap with prices reaching $675/MWh. Time-of-Day outperformed ML-informed dispatch because the model's 40% false-alarm rate caused unnecessary HOLD decisions — the battery withheld during $35–80/MWh hours that the rule-based strategy captured. High AUC (0.924) does not automatically translate to better dispatch revenue when false positives have a direct cost.

### 5-Year January Dispatch Panel

| Year | Perfect Foresight | Time-of-Day | Rule-Based | Model-Informed |
|------|-------------------|-------------|------------|----------------|
| 2022 | $2,285 | $943 | $685 | — |
| 2023 | $2,498 | $1,080 | $921 | — |
| 2024 | $4,194 | $2,255 | $599 | $280 |
| 2025 | $4,366 | $2,970 | $645 | — |
| 2026 | $5,952 | $3,046 | $716 | — |

Perfect Foresight revenue has grown ~2.6× from 2022 to 2026 — January price volatility has structurally increased. Time-of-Day scales with this volatility (fixed schedule catches evening/morning peaks). Rule-Based does not scale — the P80 threshold rises with the market, so fewer hours qualify for discharge each year.

### XGBoost Model — Top SHAP Features (January 2024 test set)

| Rank | Feature | Interpretation |
|------|---------|----------------|
| 1 | `rtm_roll3` | 3-hour rolling price average — momentum is the dominant spike signal |
| 2 | `price_spread_north` | DAM minus RTM spread — large spread signals forecast error |
| 3 | `hour` | Time-of-day structure (morning ramp, evening peak) |
| 4 | `dam_hb_north` | Day-ahead price — the market's own forward tightness signal |
| 5 | `total_gen_mwh` | Total system generation — proxy for supply/demand balance |

---

## Data Sources

Raw data is not included in this repository due to file size (179 MB). Download directly from ERCOT's public market data portal:

| Dataset | Source |
|---------|--------|
| DAM Settlement Point Prices | [ERCOT MIS — DAM LZ/HB SPP](https://www.ercot.com/mp/data-products/data-product-details?id=NP4-183-CD) |
| RTM Settlement Point Prices | [ERCOT MIS — RTM LZ/HB SPP](https://www.ercot.com/mp/data-products/data-product-details?id=NP6-785-ER) |
| Native Load | [ERCOT MIS — Native Load](https://www.ercot.com/mp/data-products/data-product-details?id=NP6-346-CD) |
| Fuel Mix | [ERCOT Generation Fuel Mix](https://www.ercot.com/gridinfo/generation) |

Place downloaded files in `data/raw/` following the folder structure above, then run `src/data_loader.py` to build the SQLite database.

---

## Setup

```bash
# Install dependencies
pip install pandas numpy matplotlib seaborn scipy sqlalchemy openpyxl xlrd xgboost shap scikit-learn ipykernel

# Build the database
python src/data_loader.py

# Open notebooks in order
jupyter notebook
```

---

## Stack

Python · SQLite · XGBoost · SHAP · scipy (HiGHS LP solver) · pandas · matplotlib · seaborn
