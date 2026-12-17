"""Multi-Asset Volatility-Targeted Trend + Risk-Parity ETF Model.

Design principles (zero curve-fitting, strictly causal):
1. All signals on rebalance day t are computed from closes strictly up to t-1,
   then executed at t's close (1-day execution lag, zero lookahead).
2. Unlevered & retail-friendly: long-only weights summing to 1.0, with unallocated
   capital earning short-term T-bill yield via SHY (no shorting or margin needed).
3. Multi-horizon time-series momentum (3M / 6M / 12M excess return over cash)
   combined with 60-day inverse-volatility risk parity and ex-ante covariance
   volatility targeting (default 10% annualized vol).
4. Weekly rebalancing (Fridays) with a 2% weight deadband + explicit transaction
   cost and slippage modeling.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

RISKY_ASSETS = ["SPY", "EFA", "TLT", "GLD", "DBC"]
CASH_ASSET = "SHY"
TRADING_DAYS = 252


@dataclass(frozen=True)
class StrategyConfig:
    risky_assets: tuple[str, ...] = tuple(RISKY_ASSETS)
    cash_asset: str = CASH_ASSET
    trend_lookbacks: tuple[int, ...] = (63, 126, 252)  # ~3M, 6M, 12M
    vol_window: int = 60                                # ~3M trailing vol & cov
    target_vol: float = 0.10                            # 10% annualized target vol
    max_risky_weight: float = 1.00                      # unlevered long-only cap
    max_single_weight: float = 0.45                     # prevent single-asset concentration
    rebalance_freq: str = "ME"                          # monthly rebalance (cuts whipsaw & turnover)
    deadband: float = 0.02                              # ignore trades < 2% weight drift
    cost_bps: float = 10.0                              # 10 bps one-way cost + slippage
    execution_lag_days: int = 1                         # signal at t-1 -> execute at t


@dataclass
class BacktestResult:
    name: str
    equity: pd.Series
    returns: pd.Series
    weights: pd.DataFrame
    turnover: pd.Series
    metrics: dict[str, float]


def compute_target_weights_on_date(
    prices: pd.DataFrame,
    returns: pd.DataFrame,
    idx: int,
    cfg: StrategyConfig,
) -> pd.Series:
    """Compute strictly causal target portfolio weights using data up to index `idx`."""
    assets = list(cfg.risky_assets)
    cash = cfg.cash_asset
    all_assets = assets + [cash]

    # 1. Multi-horizon excess-return time-series momentum score in [0, 1]
    trend_scores = pd.Series(0.0, index=assets)
    for lb in cfg.trend_lookbacks:
        asset_ret = prices[assets].iloc[idx] / prices[assets].iloc[idx - lb] - 1.0
        cash_ret = prices[cash].iloc[idx] / prices[cash].iloc[idx - lb] - 1.0
        trend_scores += (asset_ret > cash_ret).astype(float)
    trend_scores /= len(cfg.trend_lookbacks)

    # 2. Trailing annualized volatility & covariance (strictly past `vol_window` days)
    window_rets = returns[assets].iloc[idx - cfg.vol_window + 1 : idx + 1]
    vols = window_rets.std(ddof=1) * np.sqrt(TRADING_DAYS)
    vols = vols.replace(0.0, np.nan).ffill().fillna(0.15)
    cov_ann = window_rets.cov() * TRADING_DAYS

    # 3. Inverse-volatility risk parity base weights, gated by trend score
    inv_vol = 1.0 / vols
    rp_weights = inv_vol / inv_vol.sum()
    raw_weights = rp_weights * trend_scores

    # 4. Ex-ante portfolio volatility targeting (strictly capped at max_risky_weight)
    gross_raw = float(raw_weights.sum())
    if gross_raw > 1e-8:
        w_vec = raw_weights.to_numpy(dtype=float)
        port_var = float(w_vec @ cov_ann.to_numpy(dtype=float) @ w_vec)
        port_vol = np.sqrt(max(port_var, 1e-12))
        vol_scale = cfg.target_vol / port_vol
        # Cap so we never use leverage (gross risky <= max_risky_weight)
        scale = min(vol_scale, cfg.max_risky_weight / gross_raw)
        scaled = raw_weights * scale
        # Cap individual asset concentration; excess flows to cash
        scaled = scaled.clip(upper=cfg.max_single_weight)
    else:
        scaled = pd.Series(0.0, index=assets)

    target = pd.Series(0.0, index=all_assets)
    target[assets] = scaled
    target[cash] = max(0.0, 1.0 - float(scaled.sum()))
    return target


def run_strategy(
    prices: pd.DataFrame,
    cfg: StrategyConfig = StrategyConfig(),
    name: str = "Vol-Targeted Trend + Risk Parity",
) -> BacktestResult:
    """Run strictly causal walk-forward backtest with realistic drift, deadband & costs."""
    all_assets = list(cfg.risky_assets) + [cfg.cash_asset]
    px = prices[all_assets].dropna()
    rets = px.pct_change().fillna(0.0)

    warmup = max(max(cfg.trend_lookbacks), cfg.vol_window) + cfg.execution_lag_days + 2
    dates = px.index

    # Map calendar periods to the actual last trading date in each rebalance period
    period_freq = "M" if cfg.rebalance_freq in ("M", "ME") else cfg.rebalance_freq
    actual_rebal_dates = set(
        px.groupby(px.index.to_period(period_freq)).apply(lambda df: df.index[-1]).values
    )

    n = len(dates)
    weights_hist = np.zeros((n, len(all_assets)), dtype=float)
    port_rets = np.zeros(n, dtype=float)
    turnover_hist = np.zeros(n, dtype=float)

    # Start 100% in cash until warmup finishes
    cur_w = np.zeros(len(all_assets), dtype=float)
    cur_w[-1] = 1.0  # SHY
    cost_rate = cfg.cost_bps / 10_000.0

    for i in range(warmup, n):
        # 1. Earn day i's return on weights held from yesterday's close
        day_r = rets.iloc[i].to_numpy(dtype=float)
        gross_ret = float(np.dot(cur_w, day_r))

        # Drift weights due to day i's price moves
        drifted = cur_w * (1.0 + day_r)
        denom = float(drifted.sum())
        cur_w = drifted / denom if denom > 0 else cur_w

        # 2. Check if today is a rebalance day; signal uses strictly i - execution_lag_days
        tx_cost = 0.0
        traded = 0.0
        if dates[i] in actual_rebal_dates or i == warmup:
            sig_idx = i - cfg.execution_lag_days
            target = compute_target_weights_on_date(px, rets, sig_idx, cfg).to_numpy(dtype=float)

            # Apply deadband to risky assets; cash absorbs residual so weights sum to 1
            new_w = cur_w.copy()
            diffs = np.abs(target[:-1] - cur_w[:-1])
            trade_mask = diffs >= cfg.deadband
            if i == warmup:
                trade_mask[:] = True
            if np.any(trade_mask):
                new_w[:-1] = np.where(trade_mask, target[:-1], cur_w[:-1])
                # Ensure total risky weight stays <= max_risky_weight
                if new_w[:-1].sum() > cfg.max_risky_weight:
                    new_w[:-1] *= cfg.max_risky_weight / new_w[:-1].sum()
                new_w[-1] = max(0.0, 1.0 - new_w[:-1].sum())

                # One-way turnover = 0.5 * sum(|delta w|) or full L1?
                # Applying cost_bps per dollar bought + sold = L1 * cost_rate (conservative: pays on both buy & sell)
                l1_trade = float(np.abs(new_w - cur_w).sum())
                traded = 0.5 * l1_trade  # standard one-way turnover
                tx_cost = l1_trade * cost_rate
                cur_w = new_w

        net_ret = (1.0 + gross_ret) * (1.0 - tx_cost) - 1.0
        port_rets[i] = net_ret
        weights_hist[i] = cur_w
        turnover_hist[i] = traded

    ret_series = pd.Series(port_rets[warmup:], index=dates[warmup:], name=name)
    equity = (1.0 + ret_series).cumprod()
    weights_df = pd.DataFrame(weights_hist[warmup:], index=dates[warmup:], columns=all_assets)
    turnover_series = pd.Series(turnover_hist[warmup:], index=dates[warmup:], name="turnover")

    spy_rets = rets["SPY"].iloc[warmup:]
    cash_rets = rets[cfg.cash_asset].iloc[warmup:]
    metrics = compute_metrics(ret_series, spy_rets, cash_rets, turnover_series)

    return BacktestResult(
        name=name,
        equity=equity,
        returns=ret_series,
        weights=weights_df,
        turnover=turnover_series,
        metrics=metrics,
    )


def run_static_benchmark(
    prices: pd.DataFrame,
    weights_map: dict[str, float],
    start_date: pd.Timestamp,
    name: str,
    cost_bps: float = 10.0,
    rebalance_monthly: bool = True,
) -> BacktestResult:
    """Run a clean static-weight benchmark (e.g. SPY buy-and-hold or 60/40)."""
    cols = list(weights_map.keys())
    px = prices.loc[start_date:].copy()
    rets = px.pct_change().fillna(0.0)
    target = np.array([weights_map[c] for c in cols], dtype=float)
    cost_rate = cost_bps / 10_000.0

    rebal_dates = set(
        px.groupby(px.index.to_period("M")).apply(lambda df: df.index[-1]).values
    ) if rebalance_monthly else set()

    cur_w = target.copy()
    port_rets = np.zeros(len(px), dtype=float)
    turnover_hist = np.zeros(len(px), dtype=float)
    weights_hist = np.zeros((len(px), len(cols)), dtype=float)

    for i in range(len(px)):
        day_r = rets[cols].iloc[i].to_numpy(dtype=float) if i > 0 else np.zeros(len(cols))
        gross_ret = float(np.dot(cur_w, day_r))
        drifted = cur_w * (1.0 + day_r)
        cur_w = drifted / float(drifted.sum())

        tx_cost = 0.0
        traded = 0.0
        if rebalance_monthly and px.index[i] in rebal_dates and i > 0:
            l1 = float(np.abs(target - cur_w).sum())
            traded = 0.5 * l1
            tx_cost = l1 * cost_rate
            cur_w = target.copy()

        port_rets[i] = (1.0 + gross_ret) * (1.0 - tx_cost) - 1.0
        turnover_hist[i] = traded
        weights_hist[i] = cur_w

    ret_series = pd.Series(port_rets, index=px.index, name=name)
    equity = (1.0 + ret_series).cumprod()
    weights_df = pd.DataFrame(weights_hist, index=px.index, columns=cols)
    turnover_series = pd.Series(turnover_hist, index=px.index, name="turnover")
    metrics = compute_metrics(ret_series, rets["SPY"], rets[CASH_ASSET], turnover_series)

    return BacktestResult(
        name=name,
        equity=equity,
        returns=ret_series,
        weights=weights_df,
        turnover=turnover_series,
        metrics=metrics,
    )


def compute_metrics(
    returns: pd.Series,
    market_returns: pd.Series,
    cash_returns: pd.Series,
    turnover: pd.Series | None = None,
) -> dict[str, float]:
    """Compute institutional performance & risk diagnostics."""
    n = len(returns)
    years = n / TRADING_DAYS
    equity = (1.0 + returns).cumprod()
    cagr = float(equity.iloc[-1] ** (1.0 / years) - 1.0)
    ann_vol = float(returns.std(ddof=1) * np.sqrt(TRADING_DAYS))

    excess = returns - cash_returns.reindex(returns.index).fillna(0.0)
    sharpe = float((excess.mean() / returns.std(ddof=1)) * np.sqrt(TRADING_DAYS)) if ann_vol > 0 else 0.0

    downside = returns[returns < 0.0]
    down_vol = float(np.sqrt((downside**2).mean()) * np.sqrt(TRADING_DAYS)) if len(downside) > 0 else 0.0
    sortino = float((excess.mean() * TRADING_DAYS) / down_vol) if down_vol > 0 else 0.0

    running_max = equity.cummax()
    dd = equity / running_max - 1.0
    max_dd = float(dd.min())
    calmar = float(cagr / abs(max_dd)) if max_dd < 0 else 0.0

    # CAPM Beta & Annualized Alpha vs SPY
    mkt = market_returns.reindex(returns.index).fillna(0.0)
    cov_rm = float(np.cov(returns, mkt)[0, 1])
    var_m = float(np.var(mkt, ddof=1))
    beta = cov_rm / var_m if var_m > 0 else 0.0
    mkt_excess = mkt - cash_returns.reindex(returns.index).fillna(0.0)
    alpha_ann = float((excess.mean() - beta * mkt_excess.mean()) * TRADING_DAYS)

    # Worst calendar year & rolling 12M
    yearly = (1.0 + returns).resample("YE").prod() - 1.0
    worst_year = float(yearly.min())
    best_year = float(yearly.max())
    pct_pos_years = float((yearly > 0).mean())

    ann_turnover = float(turnover.sum() / years) if turnover is not None else 0.0

    return {
        "cagr": cagr,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_dd": max_dd,
        "calmar": calmar,
        "beta_spy": beta,
        "alpha_ann": alpha_ann,
        "worst_year": worst_year,
        "best_year": best_year,
        "pct_pos_years": pct_pos_years,
        "ann_turnover": ann_turnover,
        "final_multiple": float(equity.iloc[-1]),
    }


def generate_live_signal(prices: pd.DataFrame, cfg: StrategyConfig = StrategyConfig()) -> dict:
    """Compute today's live target weights & trend diagnostics for paper-trading/execution."""
    all_assets = list(cfg.risky_assets) + [cfg.cash_asset]
    px = prices[all_assets].dropna()
    rets = px.pct_change().fillna(0.0)
    idx = len(px) - 1

    target = compute_target_weights_on_date(px, rets, idx, cfg)

    details = {}
    for asset in cfg.risky_assets:
        vols_60d = float(rets[asset].iloc[-cfg.vol_window :].std(ddof=1) * np.sqrt(TRADING_DAYS))
        horizons = {}
        score = 0
        for lb, label in zip(cfg.trend_lookbacks, ["3M", "6M", "12M"]):
            r_a = float(px[asset].iloc[idx] / px[asset].iloc[idx - lb] - 1.0)
            r_c = float(px[cfg.cash_asset].iloc[idx] / px[cfg.cash_asset].iloc[idx - lb] - 1.0)
            up = r_a > r_c
            score += int(up)
            horizons[label] = {"asset_ret": r_a, "excess_vs_cash": r_a - r_c, "trend_up": up}
        details[asset] = {
            "last_price": float(px[asset].iloc[idx]),
            "vol_60d": vols_60d,
            "trend_score": f"{score}/{len(cfg.trend_lookbacks)}",
            "target_weight": float(target[asset]),
            "horizons": horizons,
        }

    details[cfg.cash_asset] = {
        "last_price": float(px[cfg.cash_asset].iloc[idx]),
        "vol_60d": float(rets[cfg.cash_asset].iloc[-cfg.vol_window :].std(ddof=1) * np.sqrt(TRADING_DAYS)),
        "trend_score": "Cash Reserve",
        "target_weight": float(target[cfg.cash_asset]),
    }

    return {
        "as_of_date": str(px.index[idx].date()),
        "target_weights": {k: float(v) for k, v in target.items()},
        "details": details,
    }
