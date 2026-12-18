"""Systematic Single-Stock Quant Screener & Walk-Forward Backtest.

Methodology (textbook quantitative equity factors, zero curve-fitting):
1. Universe: 30 liquid US large-cap stocks across 8 GICS sectors (plus SHY/cash benchmark).
2. Factor Score: Risk-adjusted 12-1 Month Momentum (Jegadeesh-Titman 1993 + Barroso-Santa-Clara 2015):
     score_i = (P_{t-21} / P_{t-252} - 1) / sigma_{60d}
   Skipping the last 21 trading days avoids short-term mean-reversion noise.
3. Absolute Trend Filter: Stock must trade above its 200-day SMA AND have positive 12-1M return.
4. Diversification Constraints: Select top K=8 qualifying stocks with a hard cap of max 2 stocks
   per sector, weighted by inverse 60-day volatility (single stock capped at 20%).
   Any unfilled slots (when fewer than 8 pass the trend filter) stay in cash.
5. Execution Hygiene: Monthly rebalance, 1-day execution lag, 10 bps cost + slippage per dollar traded.

IMPORTANT CAVEAT: Running a backtest on *today's* 30 mega-cap stocks introduces survivorship bias
(companies that went bankrupt or dropped out of the S&P 100 over the past decade aren't in this static
list). Treat historical CAGR/Sharpe as an upper-bound illustration, not guaranteed live returns.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from data_loader import CACHE_DIR, fetch_yahoo_adjclose

STOCK_UNIVERSE: dict[str, tuple[str, str]] = {
    # Technology
    "AAPL": ("Apple", "Tech"),
    "MSFT": ("Microsoft", "Tech"),
    "NVDA": ("NVIDIA", "Tech"),
    "GOOGL": ("Alphabet", "Tech"),
    "AMZN": ("Amazon", "Tech"),
    "META": ("Meta Platforms", "Tech"),
    "AVGO": ("Broadcom", "Tech"),
    # Financials
    "JPM": ("JPMorgan Chase", "Financials"),
    "GS": ("Goldman Sachs", "Financials"),
    "BRK-B": ("Berkshire Hathaway", "Financials"),
    "V": ("Visa", "Financials"),
    # Healthcare
    "LLY": ("Eli Lilly", "Healthcare"),
    "JNJ": ("Johnson & Johnson", "Healthcare"),
    "UNH": ("UnitedHealth", "Healthcare"),
    "ABBV": ("AbbVie", "Healthcare"),
    # Energy
    "XOM": ("Exxon Mobil", "Energy"),
    "CVX": ("Chevron", "Energy"),
    "COP": ("ConocoPhillips", "Energy"),
    # Industrials & Defense
    "CAT": ("Caterpillar", "Industrials"),
    "GE": ("GE Aerospace", "Industrials"),
    "HON": ("Honeywell", "Industrials"),
    "LMT": ("Lockheed Martin", "Industrials"),
    # Consumer Staples
    "WMT": ("Walmart", "Staples"),
    "COST": ("Costco", "Staples"),
    "PG": ("Procter & Gamble", "Staples"),
    "KO": ("Coca-Cola", "Staples"),
    # Consumer Discretionary
    "HD": ("Home Depot", "Discretionary"),
    "MCD": ("McDonald's", "Discretionary"),
    # Utilities & Materials
    "NEE": ("NextEra Energy", "Utilities/Mat"),
    "LIN": ("Linde", "Utilities/Mat"),
}

TICKERS = list(STOCK_UNIVERSE.keys())
TRADING_DAYS = 252


@dataclass(frozen=True)
class StockConfig:
    top_k: int = 8
    max_per_sector: int = 2
    max_single_weight: float = 0.20
    mom_long: int = 252
    mom_skip: int = 21
    sma_window: int = 200
    vol_window: int = 60
    cost_bps: float = 10.0
    execution_lag: int = 1


def load_stock_prices(start: str = "2014-01-01", force_refresh: bool = False) -> pd.DataFrame:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / "stocks_adjclose.csv"
    need_tickers = TICKERS + ["SPY", "SHY"]

    if cache.exists() and not force_refresh:
        df = pd.read_csv(cache, index_col=0, parse_dates=True)
        if all(t in df.columns for t in need_tickers):
            return df[need_tickers].dropna()

    series_list = []
    for t in need_tickers:
        try:
            s = fetch_yahoo_adjclose(t, start=start)
            series_list.append(s)
        except Exception as exc:
            print(f"Warning: failed to fetch {t}: {exc}")
        time.sleep(0.08)

    df = pd.concat(series_list, axis=1).sort_index().dropna()
    df.to_csv(cache)
    return df


def score_universe_on_idx(
    prices: pd.DataFrame,
    rets: pd.DataFrame,
    idx: int,
    cfg: StockConfig,
) -> tuple[dict[str, float], list[dict]]:
    """Compute strictly causal factor rankings and target weights using data up to `idx`."""
    rows = []
    for t in TICKERS:
        p_now = float(prices[t].iloc[idx])
        p_skip = float(prices[t].iloc[idx - cfg.mom_skip])
        p_long = float(prices[t].iloc[idx - cfg.mom_long])
        sma200 = float(prices[t].iloc[idx - cfg.sma_window + 1 : idx + 1].mean())
        vol60 = float(rets[t].iloc[idx - cfg.vol_window + 1 : idx + 1].std(ddof=1) * np.sqrt(TRADING_DAYS))
        vol60 = max(vol60, 0.08)

        mom_12_1 = p_skip / p_long - 1.0
        mom_3m = p_now / float(prices[t].iloc[idx - 63]) - 1.0
        above_sma = p_now > sma200
        score = mom_12_1 / vol60
        qualifies = bool(above_sma and mom_12_1 > 0)

        rows.append({
            "ticker": t,
            "name": STOCK_UNIVERSE[t][0],
            "sector": STOCK_UNIVERSE[t][1],
            "price": p_now,
            "sma200": sma200,
            "pct_vs_sma": p_now / sma200 - 1.0,
            "mom_12_1": mom_12_1,
            "mom_3m": mom_3m,
            "vol_60d": vol60,
            "score": score,
            "qualifies": qualifies,
            "selected": False,
            "target_weight": 0.0,
        })

    rows.sort(key=lambda r: r["score"], reverse=True)

    # Select top K qualifying stocks obeying max_per_sector cap
    selected = []
    sector_counts: dict[str, int] = {}
    for r in rows:
        if not r["qualifies"]:
            continue
        sec = r["sector"]
        if sector_counts.get(sec, 0) >= cfg.max_per_sector:
            continue
        selected.append(r)
        sector_counts[sec] = sector_counts.get(sec, 0) + 1
        if len(selected) >= cfg.top_k:
            break

    weights: dict[str, float] = {t: 0.0 for t in TICKERS}
    if selected:
        # Scale gross equity weight proportionally if fewer than top_k stocks qualify
        gross_budget = len(selected) / cfg.top_k
        inv_vols = np.array([1.0 / r["vol_60d"] for r in selected], dtype=float)
        raw_w = gross_budget * (inv_vols / inv_vols.sum())
        capped_w = np.minimum(raw_w, cfg.max_single_weight)
        # Re-distribute any excess above cap among uncapped slots if still <= gross_budget
        for _ in range(3):
            excess = gross_budget - capped_w.sum()
            if excess <= 1e-6:
                break
            room = np.maximum(0.0, cfg.max_single_weight - capped_w)
            if room.sum() <= 1e-6:
                break
            capped_w += excess * (room / room.sum())

        for r, w in zip(selected, capped_w):
            r["selected"] = True
            r["target_weight"] = float(w)
            weights[r["ticker"]] = float(w)

    cash_weight = max(0.0, 1.0 - sum(weights.values()))
    weights["CASH"] = cash_weight
    return weights, rows


def run_stock_backtest(prices: pd.DataFrame, cfg: StockConfig = StockConfig()) -> dict:
    rets = prices.pct_change().fillna(0.0)
    warmup = max(cfg.mom_long, cfg.sma_window, cfg.vol_window) + cfg.execution_lag + 2
    dates = prices.index
    n = len(dates)

    rebal_dates = set(
        prices.groupby(prices.index.to_period("M")).apply(lambda df: df.index[-1]).values
    )

    cols = TICKERS + ["SHY"]
    cur_w = np.zeros(len(cols), dtype=float)
    cur_w[-1] = 1.0  # start in cash/SHY
    cost_rate = cfg.cost_bps / 10_000.0

    port_rets = np.zeros(n, dtype=float)
    turnover = np.zeros(n, dtype=float)

    for i in range(warmup, n):
        day_r = rets[cols].iloc[i].to_numpy(dtype=float)
        gross = float(np.dot(cur_w, day_r))
        drifted = cur_w * (1.0 + day_r)
        cur_w = drifted / float(drifted.sum())

        tx_cost = 0.0
        traded = 0.0
        if dates[i] in rebal_dates or i == warmup:
            w_map, _ = score_universe_on_idx(prices, rets, i - cfg.execution_lag, cfg)
            target = np.array([w_map[t] for t in TICKERS] + [w_map["CASH"]], dtype=float)
            l1 = float(np.abs(target - cur_w).sum())
            traded = 0.5 * l1
            tx_cost = l1 * cost_rate
            cur_w = target

        port_rets[i] = (1.0 + gross) * (1.0 - tx_cost) - 1.0
        turnover[i] = traded

    ret_s = pd.Series(port_rets[warmup:], index=dates[warmup:])
    spy_s = rets["SPY"].iloc[warmup:]
    cash_s = rets["SHY"].iloc[warmup:]
    turn_s = pd.Series(turnover[warmup:], index=dates[warmup:])

    def _stats(r: pd.Series, turn: pd.Series | None = None) -> dict:
        eq = (1.0 + r).cumprod()
        yrs = len(r) / TRADING_DAYS
        cagr = float(eq.iloc[-1] ** (1.0 / yrs) - 1.0)
        vol = float(r.std(ddof=1) * np.sqrt(TRADING_DAYS))
        ex = r - cash_s.reindex(r.index).fillna(0.0)
        sharpe = float((ex.mean() / r.std(ddof=1)) * np.sqrt(TRADING_DAYS)) if vol > 0 else 0.0
        dd = float((eq / eq.cummax() - 1.0).min())
        calmar = float(cagr / abs(dd)) if dd < 0 else 0.0
        cov = float(np.cov(r, spy_s.reindex(r.index))[0, 1])
        v_m = float(np.var(spy_s.reindex(r.index), ddof=1))
        beta = cov / v_m if v_m > 0 else 0.0
        ann_t = float(turn.sum() / yrs) if turn is not None else 0.0
        return {
            "cagr": cagr, "ann_vol": vol, "sharpe": sharpe, "max_dd": dd,
            "calmar": calmar, "beta_spy": beta, "ann_turnover": ann_t,
        }

    eq_model = (1.0 + ret_s).cumprod()
    eq_spy = (1.0 + spy_s).cumprod()
    eq_df = pd.DataFrame({"model": eq_model, "spy": eq_spy}).resample("W-FRI").last().dropna()
    dd_df = (eq_df / eq_df.cummax() - 1.0) * 100.0

    # Live rankings on latest available close
    live_w, live_rows = score_universe_on_idx(prices, rets, n - 1, cfg)

    return {
        "as_of_date": str(dates[-1].date()),
        "period": {
            "start": str(ret_s.index[0].date()),
            "end": str(ret_s.index[-1].date()),
            "years": len(ret_s) / TRADING_DAYS,
        },
        "metrics": {
            "stock_momentum": _stats(ret_s, turn_s),
            "spy": _stats(spy_s),
        },
        "live_cash_weight": float(live_w["CASH"]),
        "rankings": live_rows,
        "series": {
            "dates": [str(d.date()) for d in eq_df.index],
            "eq_model": [round(float(x), 4) for x in eq_df["model"]],
            "eq_spy": [round(float(x), 4) for x in eq_df["spy"]],
            "dd_model": [round(float(x), 2) for x in dd_df["model"]],
            "dd_spy": [round(float(x), 2) for x in dd_df["spy"]],
        },
    }


def main(force_refresh: bool = False) -> None:
    prices = load_stock_prices(force_refresh=force_refresh)
    res = run_stock_backtest(prices)

    out = Path(__file__).resolve().parent / "docs" / "data" / "stocks.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2))

    m = res["metrics"]["stock_momentum"]
    s = res["metrics"]["spy"]
    print(f"Loaded {len(prices)} days ({prices.index[0].date()} -> {prices.index[-1].date()})")
    print(f"Top-8 Stock Momentum | CAGR {m['cagr']*100:5.2f}% | Vol {m['ann_vol']*100:5.2f}% | Sharpe {m['sharpe']:.2f} | MaxDD {m['max_dd']*100:6.2f}% | Beta {m['beta_spy']:.2f} | Turn {m['ann_turnover']*100:.0f}%")
    print(f"SPY Benchmark        | CAGR {s['cagr']*100:5.2f}% | Vol {s['ann_vol']*100:5.2f}% | Sharpe {s['sharpe']:.2f} | MaxDD {s['max_dd']*100:6.2f}% | Beta 1.00")
    print(f"\n=== TOP 8 SELECTED STOCKS (As of {res['as_of_date']}) ===")
    for r in res["rankings"]:
        if r["selected"]:
            print(f"  {r['ticker']:5s} ({r['sector']:13s}) | ${r['price']:7.2f} | 12-1M {r['mom_12_1']*100:+6.1f}% | 3M {r['mom_3m']*100:+5.1f}% | Vol {r['vol_60d']*100:4.1f}% | Score {r['score']:+.2f} | Weight {r['target_weight']*100:5.1f}%")
    print(f"  Cash Reserve: {res['live_cash_weight']*100:.1f}%")
    print(f"Saved {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    import sys
    main(force_refresh="--refresh" in sys.argv)
