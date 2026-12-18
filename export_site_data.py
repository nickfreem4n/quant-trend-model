"""Export compact JSON payloads for the static GitHub Pages interactive web app."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from data_loader import DEFAULT_TICKERS, load_prices
import run_backtest
import stock_model
import dcf_data

ROOT = Path(__file__).resolve().parent
SITE_DATA = ROOT / "docs" / "data"


def main() -> None:
    force = "--refresh" in sys.argv
    prices = load_prices(force_refresh=force)

    # Re-run full ETF backtest + Single-Stock Momentum Screener + SEC EDGAR DCF Dataset
    run_backtest.main()
    stock_model.main(force_refresh=force)
    dcf_data.build_dcf_dataset(force_refresh=False)

    SITE_DATA.mkdir(parents=True, exist_ok=True)
    results_src = ROOT / "results.json"
    results_dst = SITE_DATA / "results.json"
    results_dst.write_text(results_src.read_text())

    # Export compact daily adjusted prices for the in-browser interactive simulator
    px = prices[DEFAULT_TICKERS].dropna()
    prices_payload = {
        "tickers": DEFAULT_TICKERS,
        "dates": [d.strftime("%Y-%m-%d") for d in px.index],
        "close": {
            t: [round(float(v), 4) for v in px[t].to_numpy()]
            for t in DEFAULT_TICKERS
        },
    }
    prices_dst = SITE_DATA / "prices.json"
    prices_dst.write_text(json.dumps(prices_payload, separators=(",", ":")))

    print(f"Exported {results_dst} ({results_dst.stat().st_size:,} bytes)")
    print(f"Exported {prices_dst} ({prices_dst.stat().st_size:,} bytes, {len(px)} days)")


if __name__ == "__main__":
    main()
