# Multi-Asset Vol-Targeted Trend + Risk Parity ETF Model

Live interactive dashboard, order calculator, and in-browser backtest simulator:
**https://nickfreem4n.github.io/quant-trend-model/**

## Overview

An unlevered, retail-friendly systematic ETF model built around well-documented risk premia (multi-horizon time-series momentum + inverse-volatility risk parity + covariance volatility targeting) across 6 liquid ETFs:

- `SPY` — US Equities
- `EFA` — International Developed Equities
- `TLT` — 20+ Year US Treasuries
- `GLD` — Physical Gold
- `DBC` — Broad Commodities
- `SHY` — 1–3 Year US Treasury Bills (Cash Reserve)

All backtests are strictly causal (1-day execution lag, zero lookahead), net of 10 bps transaction cost + slippage per dollar traded, with a 2% drift deadband and monthly rebalancing.

## Daily Auto-Refresh

A GitHub Actions workflow (`.github/workflows/update-data.yml`) refreshes adjusted ETF close prices from Yahoo Finance every weekday at 21:30 UTC and commits updated `docs/data/results.json` and `docs/data/prices.json`, automatically updating the live GitHub Pages site.

## Run Locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python export_site_data.py --refresh
```

> **Disclaimer:** For research and educational purposes only—not financial advice. Past simulated performance does not guarantee future results.
