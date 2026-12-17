"""Black-Scholes Closed-Form Pricer, Greeks, Implied Volatility & Monte Carlo Engine."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


@dataclass(frozen=True)
class BSResult:
    price: float
    delta: float
    gamma: float
    vega: float   # per +1% vol move (0.01)
    theta: float  # per calendar day (1/365)
    rho: float    # per +1% rate move (0.01)
    d1: float
    d2: float


def black_scholes(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: str = "call",
) -> BSResult:
    """Exact Black-Scholes European option price and analytical Greeks."""
    is_call = option_type.lower() == "call"
    if T <= 0 or sigma <= 0:
        intrinsic = max(S - K, 0.0) if is_call else max(K - S, 0.0)
        delta = (1.0 if S > K else 0.0) if is_call else (-1.0 if S < K else 0.0)
        return BSResult(intrinsic, delta, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T

    nd1 = _norm_cdf(d1)
    nd2 = _norm_cdf(d2)
    nmd1 = _norm_cdf(-d1)
    nmd2 = _norm_cdf(-d2)
    pdf_d1 = _norm_pdf(d1)
    disc = math.exp(-r * T)

    if is_call:
        price = S * nd1 - K * disc * nd2
        delta = nd1
        theta_ann = -(S * pdf_d1 * sigma) / (2.0 * sqrt_T) - r * K * disc * nd2
        rho_ann = K * T * disc * nd2
    else:
        price = K * disc * nmd2 - S * nmd1
        delta = nd1 - 1.0
        theta_ann = -(S * pdf_d1 * sigma) / (2.0 * sqrt_T) + r * K * disc * nmd2
        rho_ann = -K * T * disc * nmd2

    gamma = pdf_d1 / (S * sigma * sqrt_T)
    vega_ann = S * pdf_d1 * sqrt_T

    return BSResult(
        price=price,
        delta=delta,
        gamma=gamma,
        vega=vega_ann * 0.01,
        theta=theta_ann / 365.0,
        rho=rho_ann * 0.01,
        d1=d1,
        d2=d2,
    )


def implied_volatility(
    market_price: float,
    S: float,
    K: float,
    T: float,
    r: float,
    option_type: str = "call",
    tol: float = 1e-6,
    max_iter: int = 100,
) -> float | None:
    """Solve for Black-Scholes implied volatility using Newton-Raphson with bisection fallback."""
    disc = math.exp(-r * T)
    intrinsic = max(S - K * disc, 0.0) if option_type.lower() == "call" else max(K * disc - S, 0.0)
    if market_price <= intrinsic + 1e-9 or T <= 0:
        return None

    lo, hi = 1e-4, 5.0
    sigma = 0.25
    for _ in range(max_iter):
        res = black_scholes(S, K, T, r, sigma, option_type)
        diff = res.price - market_price
        if abs(diff) < tol:
            return sigma
        if diff > 0:
            hi = sigma
        else:
            lo = sigma
        vega_full = res.vega * 100.0
        if vega_full > 1e-8:
            cand = sigma - diff / vega_full
            if lo < cand < hi:
                sigma = cand
                continue
        sigma = 0.5 * (lo + hi)
    return sigma


def monte_carlo_european(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: str = "call",
    n_paths: int = 50_000,
    antithetic: bool = True,
    seed: int = 42,
) -> dict[str, float]:
    """Risk-neutral GBM Monte Carlo European option pricer with 95% confidence interval."""
    rng = np.random.default_rng(seed)
    half = n_paths // 2 if antithetic else n_paths
    z = rng.standard_normal(half)
    if antithetic:
        z = np.concatenate([z, -z])

    drift = (r - 0.5 * sigma * sigma) * T
    diff = sigma * math.sqrt(T) * z
    S_T = S * np.exp(drift + diff)

    if option_type.lower() == "call":
        payoffs = np.maximum(S_T - K, 0.0)
    else:
        payoffs = np.maximum(K - S_T, 0.0)

    disc_payoffs = math.exp(-r * T) * payoffs
    mean_price = float(disc_payoffs.mean())
    std_err = float(disc_payoffs.std(ddof=1) / math.sqrt(len(disc_payoffs)))

    return {
        "mc_price": mean_price,
        "std_err": std_err,
        "ci_low": mean_price - 1.96 * std_err,
        "ci_high": mean_price + 1.96 * std_err,
        "n_paths": len(disc_payoffs),
    }


def simulate_delta_hedge_pnl(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    market_price: float,
    option_type: str = "call",
    n_trades: int = 500,
    n_steps: int = 52,
    hedge_cost_bps: float = 2.0,
    seed: int = 42,
) -> dict[str, float]:
    """Simulate buying an option at `market_price` and discretely delta-hedging to expiry."""
    rng = np.random.default_rng(seed)
    dt = T / n_steps
    sqrt_dt = math.sqrt(dt)
    cost_rate = hedge_cost_bps / 10_000.0
    is_call = option_type.lower() == "call"

    z = rng.standard_normal((n_trades, n_steps))
    pnls = np.zeros(n_trades, dtype=float)

    for j in range(n_trades):
        spot = S
        delta = black_scholes(spot, K, T, r, sigma, option_type).delta
        # Long 1 option at market_price, short `delta` shares of stock
        cash = -market_price + delta * spot - abs(delta) * spot * cost_rate
        for step in range(1, n_steps + 1):
            cash *= math.exp(r * dt)
            spot *= math.exp((r - 0.5 * sigma * sigma) * dt + sigma * sqrt_dt * z[j, step - 1])
            tau = max(T - step * dt, 0.0)
            if step < n_steps:
                new_delta = black_scholes(spot, K, tau, r, sigma, option_type).delta
                d_delta = new_delta - delta
                cash += d_delta * spot - abs(d_delta) * spot * cost_rate
                delta = new_delta
        payoff = max(spot - K, 0.0) if is_call else max(K - spot, 0.0)
        # Close stock hedge at expiry
        pnls[j] = payoff + cash - delta * spot

    return {
        "mean_pnl": float(pnls.mean()),
        "std_pnl": float(pnls.std(ddof=1)),
        "win_rate": float((pnls > 0).mean()),
        "p05_pnl": float(np.percentile(pnls, 5)),
        "p95_pnl": float(np.percentile(pnls, 95)),
    }


if __name__ == "__main__":
    # Roman's Lecture 2.3 worked example: S=100, K=100, T=1, r=5%, sigma=30%, Ask=14.10
    bs = black_scholes(100, 100, 1.0, 0.05, 0.30, "call")
    mc = monte_carlo_european(100, 100, 1.0, 0.05, 0.30, "call", n_paths=50_000)
    iv = implied_volatility(14.10, 100, 100, 1.0, 0.05, "call")
    hedge = simulate_delta_hedge_pnl(100, 100, 1.0, 0.05, 0.30, market_price=14.10, option_type="call")
    print(f"Black-Scholes Call: ${bs.price:.4f} | Delta {bs.delta:.4f} | Gamma {bs.gamma:.4f} | Vega {bs.vega:.4f} | Theta {bs.theta:.4f}")
    print(f"Monte Carlo (50k):  ${mc['mc_price']:.4f} +/- ${1.96*mc['std_err']:.4f} (95% CI)")
    print(f"Market Ask $14.10 -> Implied Vol: {iv*100:.2f}% | Theoretical Edge: ${bs.price - 14.10:+.4f}")
    print(f"Delta-Hedge 500 trades: Mean P&L ${hedge['mean_pnl']:+.3f} | Std ${hedge['std_pnl']:.3f} | Win rate {hedge['win_rate']*100:.1f}%")
