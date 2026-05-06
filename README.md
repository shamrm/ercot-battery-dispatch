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
│   ├── 01_market_analysis.ipynb       # Price patterns, load analysis, arbitrage opportunity
│   ├── 02_dispatch_simulation.ipynb   # Battery model, LP optimization, strategy comparison
│   └── 03_price_prediction.ipynb      # XGBoost spike predictor, SHAP, model-informed dispatch
├── src/
│   └── data_loader.py    # ETL pipeline — cleans and loads all data into SQLite
└── outputs/
    ├── figures/          # Generated charts (reproduced by running notebooks)
    └── reports/          # Walkthrough notes
```

---

## What This Project Does

**Notebook 1 — Market Analysis**
Five years of January ERCOT prices (2022–2026) analysed across price distribution, load shape, fuel mix evolution, and arbitrage spread. Identifies optimal charge hours (12–15:00, midday solar) and discharge hours (06–07:00 and 17–18:00, demand peaks).

**Notebook 2 — Dispatch Simulation**
Physical battery model (2 MWh capacity, 1 MW power, 87% round-trip efficiency, $5/MWh degradation cost) with three dispatch strategies benchmarked against a linear programming perfect-foresight upper bound:
- LP Perfect Foresight — theoretical maximum revenue
- Rule-Based — discharge when price ≥ P80, charge when ≤ P20
- Time-of-Day — fixed charge/discharge hours based on market structure

**Notebook 3 — Price Spike Prediction**
XGBoost classifier trained on January 2023, tested on January 2024 (AUC 0.884). SHAP explainability identifies price spread and wind penetration as the strongest spike predictors. Diagnoses why ML-informed dispatch underperformed rule-based (false-alarm overhead) and proposes a hybrid architecture.

---

## Key Results (January 2024, 1 MW / 2 MWh battery)

| Strategy | Revenue | Capture Rate |
|----------|---------|-------------|
| Perfect Foresight (LP) | $4,203/MW-month | 100% — theoretical ceiling |
| Time-of-Day | $2,254/MW-month | 53.6% |
| Rule-Based | $599/MW-month | 14.2% |
| Model-Informed (XGBoost) | $199/MW-month | 4.7% |

January 2024 included a cold snap with prices reaching $675/MWh. The time-of-day strategy outperformed ML-informed dispatch because false-alarm overhead (134 incorrect spike predictions) eroded more revenue than the correctly-caught spikes recovered.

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
