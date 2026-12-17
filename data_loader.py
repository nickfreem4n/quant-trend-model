"""Fetch and cache adjusted daily ETF prices from Yahoo Finance."""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

DEFAULT_TICKERS = ["SPY", "EFA", "TLT", "GLD", "DBC", "SHY"]
CACHE_DIR = Path(__file__).resolve().parent / "data"


def fetch_yahoo_adjclose(ticker: str, start: str = "2004-01-01") -> pd.Series:
    """Download split- and dividend-adjusted daily close prices for a single ticker."""
    period1 = int(pd.Timestamp(start, tz="UTC").timestamp())
    period2 = int(time.time()) + 86400
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        f"?period1={period1}&period2={period2}&interval=1d&events=div,splits"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    adjclose = result["indicators"]["adjclose"][0]["adjclose"]

    dates = pd.to_datetime(timestamps, unit="s", utc=True).tz_convert("America/New_York").normalize().tz_localize(None)
    series = pd.Series(adjclose, index=dates, name=ticker, dtype="float64")
    # Deduplicate same-day timestamps (occasionally Yahoo appends an intraday bar)
    series = series[~series.index.duplicated(keep="last")].dropna()
    return series


def load_prices(
    tickers: list[str] = DEFAULT_TICKERS,
    start: str = "2004-01-01",
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load adjusted close prices for all tickers with local CSV caching."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / "etf_adjclose.csv"

    if cache_file.exists() and not force_refresh:
        df = pd.read_csv(cache_file, index_col=0, parse_dates=True)
        if all(t in df.columns for t in tickers):
            return df[tickers].dropna()

    frames = []
    for ticker in tickers:
        frames.append(fetch_yahoo_adjclose(ticker, start=start))
        time.sleep(0.15)

    df = pd.concat(frames, axis=1).sort_index().dropna()
    df.to_csv(cache_file)
    return df


if __name__ == "__main__":
    prices = load_prices(force_refresh=True)
    print(f"Loaded {len(prices)} trading days: {prices.index[0].date()} -> {prices.index[-1].date()}")
    print(prices.tail(3))
