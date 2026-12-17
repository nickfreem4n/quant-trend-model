# Multi-Asset Vol-Targeted Trend + Risk Parity & Black-Scholes / Monte Carlo Lab

Live interactive dashboard, order calculator, in-browser backtest simulator, and Black-Scholes / Monte Carlo options lab:
**https://nickfreem4n.github.io/quant-trend-model/**

## Modules Included

1. **Buy Side — Multi-Asset Vol-Targeted Trend + Risk Parity ETF Model (`model.py`, `run_backtest.py`):**
   - Orthogonal 6-ETF universe: `SPY`, `EFA`, `TLT`, `GLD`, `DBC` + `SHY` (Cash Reserve)
   - Multi-horizon time-series momentum (3M/6M/12M excess return vs. `SHY`) + 60-day inverse-volatility risk parity + 10% ex-ante covariance volatility targeting (unlevered, monthly rebalance, 2% deadband, 10 bps cost, 1-day execution lag)
2. **Sell Side — Black-Scholes & Monte Carlo Options Engine (`black_scholes.py`, `docs/bs_mc.js`):**
   - Exact closed-form European Call/Put pricing & analytical Greeks ($\Delta, \Gamma, \mathcal{V}, \Theta, \rho$)
   - Newton-Raphson / bisection Implied Volatility solver & theoretical edge calculator
   - Antithetic GBM risk-neutral Monte Carlo pricer with 95% confidence convergence bands
   - Discrete delta-hedging P&L distribution simulator (with transaction costs)

## Daily Auto-Refresh

A GitHub Actions workflow (`.github/workflows/update-data.yml`) refreshes adjusted ETF close prices from Yahoo Finance every weekday at 21:30 UTC and commits updated `docs/data/results.json` and `docs/data/prices.json`, automatically updating the live GitHub Pages site.

## Run Locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python export_site_data.py --refresh
```

> **Disclaimer:** For research and educational purposes only—not financial advice. Past simulated performance does not guarantee future results.
