"""Fetch official SEC EDGAR 10-K/10-Q fundamentals and build DCF dataset for 30 US stocks.

Extracts Free Cash Flow (Operating Cash Flow - CapEx), Cash & Short-Term Investments,
Total Debt, Diluted Shares, multi-year FCF history, and CAPM WACC baseline from
official SEC XBRL Company Facts + Yahoo Finance adjusted prices.
"""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from stock_model import STOCK_UNIVERSE, TICKERS, load_stock_prices

SEC_HEADERS = {"User-Agent": "QuantTrendResearchBot research@quant-trend-model.local"}
ROOT = Path(__file__).resolve().parent
SEC_CACHE = ROOT / "data" / "sec_facts"
FINANCIAL_TICKERS = {"JPM", "GS", "BRK-B"}


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=SEC_HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_cik_map() -> dict[str, str]:
    """Map ticker -> 10-digit zero-padded SEC CIK string."""
    SEC_CACHE.mkdir(parents=True, exist_ok=True)
    cache_file = SEC_CACHE / "company_tickers.json"
    if cache_file.exists():
        raw = json.loads(cache_file.read_text())
    else:
        raw = _get_json("https://www.sec.gov/files/company_tickers.json")
        cache_file.write_text(json.dumps(raw))

    mapping: dict[str, str] = {}
    for entry in raw.values():
        t = str(entry["ticker"]).upper()
        cik = str(entry["cik_str"]).zfill(10)
        mapping[t] = cik
    return mapping


def fetch_company_facts(ticker: str, cik: str, force_refresh: bool = False) -> dict:
    SEC_CACHE.mkdir(parents=True, exist_ok=True)
    f = SEC_CACHE / f"{ticker}_{cik}.json"
    if f.exists() and not force_refresh:
        return json.loads(f.read_text())
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    data = _get_json(url)
    f.write_text(json.dumps(data))
    time.sleep(0.14)  # Stay politely below SEC 10 req/s limit
    return data


def _extract_annual_flow(facts: dict, tags: list[str]) -> dict[int, tuple[str, float]]:
    """Extract annual (~325-390 day) USD flow facts by fiscal end year across all fallback tags."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    by_year: dict[int, tuple[str, float]] = {}

    for priority, tag in enumerate(tags):
        node = us_gaap.get(tag)
        if not node:
            continue
        usd_items = node.get("units", {}).get("USD", [])
        for it in usd_items:
            form = it.get("form", "")
            if form not in ("10-K", "10-K/A"):
                continue
            start = it.get("start")
            end = it.get("end")
            val = it.get("val")
            if not start or not end or val is None:
                continue
            days = (pd.Timestamp(end) - pd.Timestamp(start)).days
            if not (325 <= days <= 390):
                continue
            yr = int(end[:4])
            filed = it.get("filed", "")
            if yr not in by_year or (priority == 0 and filed > by_year[yr][0]):
                by_year[yr] = (filed, float(val))

    # Fallback: if no 10-K annual flow exists (e.g. XOM), annualize latest 9M YTD 10-Q
    if not by_year:
        for tag in tags:
            node = us_gaap.get(tag)
            if not node:
                continue
            best = ("", 0, None)
            for it in node.get("units", {}).get("USD", []):
                if it.get("form") not in ("10-Q", "10-Q/A"):
                    continue
                start, end, val = it.get("start"), it.get("end"), it.get("val")
                if not start or not end or val is None:
                    continue
                days = (pd.Timestamp(end) - pd.Timestamp(start)).days
                if 250 <= days <= 285:
                    key = (end, it.get("filed", ""))
                    if key > (best[0], ""):
                        best = (end, int(end[:4]), float(val) * (4.0 / 3.0))
            if best[2] is not None:
                by_year[best[1]] = (best[0], best[2])
                break
    return by_year


def _extract_latest_instant(facts: dict, tags: list[str], unit: str = "USD", namespace: str = "us-gaap") -> tuple[str | None, float | None]:
    """Extract the most recent balance-sheet instant value across candidate XBRL tags."""
    ns = facts.get("facts", {}).get(namespace, {})
    best_end = ""
    best_filed = ""
    best_val = None

    for tag in tags:
        node = ns.get(tag)
        if not node:
            continue
        items = node.get("units", {}).get(unit, [])
        # Find latest valid 10-K/10-Q point for this tag
        t_end, t_filed, t_val = "", "", None
        for it in items:
            if it.get("form") not in ("10-K", "10-K/A", "10-Q", "10-Q/A"):
                continue
            end = it.get("end", "")
            filed = it.get("filed", "")
            val = it.get("val")
            if not end or val is None:
                continue
            if (end, filed) > (t_end, t_filed):
                t_end, t_filed, t_val = end, filed, float(val)
        if t_val is not None:
            # Prefer first matching tag with recent data (within 18 months of newest)
            if best_val is None or t_end > best_end:
                best_end, best_filed, best_val = t_end, t_filed, t_val
            if t_end >= "2025-06-01":
                return t_end, t_val
    return (best_end or None), best_val


def _extract_latest_shares(facts: dict, ticker: str = "") -> float | None:
    """Get latest total diluted shares outstanding (rejecting stale pre-2023 filings)."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})

    # 1. Prefer WeightedAverageNumberOfDilutedSharesOutstanding (covers multi-class stocks accurately)
    for tag in [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic",
    ]:
        node = us_gaap.get(tag, {})
        best_key = ("", "")
        best_val = None
        for it in node.get("units", {}).get("shares", []):
            end = it.get("end", "")
            if end >= "2023-01-01" and it.get("form") in ("10-K", "10-K/A", "10-Q", "10-Q/A") and it.get("val"):
                val = float(it["val"])
                if val > 1e6:
                    key = (end, it.get("filed", ""))
                    if key > best_key:
                        best_key = key
                        best_val = val
        if best_val:
            if ticker == "BRK-B" and best_val < 5e6:
                best_val *= 1500.0  # Convert Class A equivalent shares to Class B equivalent
            return best_val

    # 2. GAAP identity fallback: NetIncomeLoss / EarningsPerShareDiluted
    ni_map = _extract_annual_flow(facts, ["NetIncomeLoss"])
    eps_node = us_gaap.get("EarningsPerShareDiluted", {})
    eps_by_yr: dict[int, float] = {}
    for it in eps_node.get("units", {}).get("USD/shares", []):
        if it.get("form") in ("10-K", "10-K/A") and it.get("start") and it.get("end") and it.get("val"):
            days = (pd.Timestamp(it["end"]) - pd.Timestamp(it["start"])).days
            if 325 <= days <= 390 and float(it["val"]) > 0.1:
                eps_by_yr[int(it["end"][:4])] = float(it["val"])
    for yr in sorted(ni_map.keys(), reverse=True):
        if yr in eps_by_yr and ni_map[yr][1] > 0:
            implied_sh = ni_map[yr][1] / eps_by_yr[yr]
            if implied_sh > 1e6:
                return implied_sh

    # 3. Balance sheet common shares outstanding (must be recent >= 2023)
    dt1, sh = _extract_latest_instant(
        facts, ["CommonStockSharesOutstanding"], unit="shares", namespace="us-gaap"
    )
    if sh and sh > 1e6 and dt1 and dt1 >= "2023-01-01":
        return sh
    dt2, sh2 = _extract_latest_instant(
        facts, ["EntityCommonStockSharesOutstanding"], unit="shares", namespace="dei"
    )
    if sh2 and sh2 > 1e6 and dt2 and dt2 >= "2023-01-01":
        return sh2

    # 4. Dividend payout identity fallback (e.g. multi-class Visa where top-level share tags are dimensional)
    div_map = _extract_annual_flow(facts, ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"])
    dps_node = us_gaap.get("CommonStockDividendsPerShareDeclared", us_gaap.get("CommonStockDividendsPerShareCashPaid", {}))
    dps_by_yr: dict[int, float] = {}
    for it in dps_node.get("units", {}).get("USD/shares", []):
        if it.get("form") in ("10-K", "10-K/A") and it.get("start") and it.get("end") and it.get("val"):
            days = (pd.Timestamp(it["end"]) - pd.Timestamp(it["start"])).days
            if 325 <= days <= 390 and float(it["val"]) > 0.05:
                yr = int(it["end"][:4])
                dps_by_yr[yr] = max(dps_by_yr.get(yr, 0.0), float(it["val"]))
    for yr in sorted(div_map.keys(), reverse=True):
        if yr in dps_by_yr and div_map[yr][1] > 0:
            # If 10-K DPS entry is quarterly (~1/4 of annual), guard with reasonable annual payout
            dps = dps_by_yr[yr]
            sh_est = div_map[yr][1] / dps
            if ticker == "V" and sh_est > 3.5e9:
                sh_est /= 4.0
            return sh_est
    return None


def extract_fundamentals(ticker: str, cik: str, force_refresh: bool = False) -> dict:
    facts = fetch_company_facts(ticker, cik, force_refresh=force_refresh)

    ocf_by_yr = _extract_annual_flow(
        facts,
        [
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ],
    )
    capex_by_yr = _extract_annual_flow(
        facts,
        [
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
            "PaymentsForCapitalImprovements",
            "PaymentsToAcquireOilAndGasPropertyAndEquipment",
            "PaymentsToExploreAndDevelopOilAndGasProperties",
        ],
    )
    inv_cf_by_yr = _extract_annual_flow(facts, ["NetCashProvidedByUsedInInvestingActivities"])

    years = sorted(ocf_by_yr.keys())[-5:]
    fcf_history = []
    capex_estimated = False
    for yr in years:
        ocf = ocf_by_yr[yr][1]
        if yr in capex_by_yr:
            capex = abs(capex_by_yr[yr][1])
        elif yr in inv_cf_by_yr and inv_cf_by_yr[yr][1] < 0 and ticker not in FINANCIAL_TICKERS:
            # Some oil/utility filers use custom XBRL CapEx tags; proxy with investing outflow
            capex = abs(inv_cf_by_yr[yr][1])
            capex_estimated = True
        else:
            capex = 0.0
        fcf = ocf - capex
        fcf_history.append({
            "year": yr,
            "ocf_m": round(ocf / 1e6, 1),
            "capex_m": round(capex / 1e6, 1),
            "fcf_m": round(fcf / 1e6, 1),
        })

    # Cash & marketable securities
    bs_date, cash = _extract_latest_instant(
        facts,
        [
            "CashCashEquivalentsAndShortTermInvestments",
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ],
    )
    _, st_inv = _extract_latest_instant(
        facts,
        ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    )
    # Only add st_inv if we didn't already get combined CashCashEquivalentsAndShortTermInvestments
    cash_total = cash or 0.0
    if st_inv and "CashCashEquivalentsAndShortTermInvestments" not in facts.get("facts", {}).get("us-gaap", {}):
        cash_total += st_inv

    # Debt (noncurrent + current, fallback to total)
    _, lt_debt = _extract_latest_instant(
        facts,
        ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebt"],
    )
    _, st_debt = _extract_latest_instant(
        facts,
        ["LongTermDebtCurrent", "ShortTermBorrowings", "DebtCurrent", "CommercialPaper"],
    )
    total_debt = (lt_debt or 0.0) + (st_debt or 0.0)
    if total_debt == 0.0:
        _, td_alt = _extract_latest_instant(facts, ["DebtAndCapitalLeaseObligations"])
        total_debt = td_alt or 0.0

    shares = _extract_latest_shares(facts, ticker)

    # Compute 3-year historical FCF CAGR if positive endpoints exist
    hist_cagr = None
    if len(fcf_history) >= 3:
        first_pos = next((x for x in fcf_history[:-1] if x["fcf_m"] > 0), None)
        last = fcf_history[-1]
        if first_pos and last["fcf_m"] > 0 and last["year"] > first_pos["year"]:
            span = last["year"] - first_pos["year"]
            hist_cagr = (last["fcf_m"] / first_pos["fcf_m"]) ** (1.0 / span) - 1.0
            hist_cagr = float(np.clip(hist_cagr, -0.25, 0.45))

    return {
        "cik": cik,
        "bs_date": bs_date,
        "latest_fy": fcf_history[-1]["year"] if fcf_history else None,
        "fcf_m": fcf_history[-1]["fcf_m"] if fcf_history else 0.0,
        "ocf_m": fcf_history[-1]["ocf_m"] if fcf_history else 0.0,
        "capex_m": fcf_history[-1]["capex_m"] if fcf_history else 0.0,
        "cash_m": round(cash_total / 1e6, 1),
        "debt_m": round(total_debt / 1e6, 1),
        "shares_m": round(shares / 1e6, 2) if shares else 0.0,
        "hist_fcf_cagr": round(hist_cagr, 4) if hist_cagr is not None else None,
        "fcf_history": fcf_history,
        "is_financial": ticker in FINANCIAL_TICKERS,
        "capex_estimated": capex_estimated,
    }


def dcf_fair_value_per_share(
    fcf_m: float,
    cash_m: float,
    debt_m: float,
    shares_m: float,
    growth_5y: float,
    wacc: float,
    term_growth: float = 0.025,
    years: int = 10,
) -> float:
    """Two-stage DCF: 5 yrs at growth_5y, then linear fade to term_growth (if years=10) + Gordon terminal value."""
    if shares_m <= 0 or wacc <= term_growth + 0.002:
        return 0.0
    pv = 0.0
    cur_fcf = fcf_m
    for y in range(1, years + 1):
        if y <= 5:
            g = growth_5y
        else:
            frac = (y - 5) / max(years - 5, 1)
            g = growth_5y * (1.0 - frac) + term_growth * frac
        cur_fcf *= 1.0 + g
        pv += cur_fcf / ((1.0 + wacc) ** y)
    tv = cur_fcf * (1.0 + term_growth) / (wacc - term_growth)
    pv_tv = tv / ((1.0 + wacc) ** years)
    eq_val = pv + pv_tv + cash_m - debt_m
    return max(0.0, eq_val / shares_m)


def reverse_dcf_implied_growth(
    market_price: float,
    fcf_m: float,
    cash_m: float,
    debt_m: float,
    shares_m: float,
    wacc: float,
    term_growth: float = 0.025,
    years: int = 10,
) -> float | None:
    """Solve for the 5-year annual FCF growth rate implied by today's market price via bisection."""
    if fcf_m <= 0 or shares_m <= 0 or market_price <= 0:
        return None
    lo, hi = -0.35, 0.65
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        val = dcf_fair_value_per_share(fcf_m, cash_m, debt_m, shares_m, mid, wacc, term_growth, years)
        if val < market_price:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def build_dcf_dataset(force_refresh: bool = False) -> dict:
    prices = load_stock_prices(force_refresh=False)
    rets = prices.pct_change().dropna()
    spy_rets = rets["SPY"].iloc[-252:]
    var_spy = float(spy_rets.var(ddof=1))

    cik_map = fetch_cik_map()
    rf = 0.043   # ~10Y Treasury baseline
    erp = 0.050  # Equity Risk Premium

    companies = []
    for t in TICKERS:
        # SEC uses BRK-B as BRK-B or BRK.B
        cik = cik_map.get(t) or cik_map.get(t.replace("-", ".")) or cik_map.get(t.replace("-", ""))
        if not cik:
            print(f"Skipping {t}: CIK not found")
            continue

        fund = extract_fundamentals(t, cik, force_refresh=force_refresh)
        spot = float(prices[t].iloc[-1])
        r_stock = rets[t].iloc[-252:]
        vol60 = float(rets[t].iloc[-60:].std(ddof=1) * np.sqrt(252))
        cov = float(np.cov(r_stock, spy_rets)[0, 1])
        beta = float(np.clip(cov / var_spy if var_spy > 0 else 1.0, 0.35, 2.2))

        # CAPM Cost of Equity & simple WACC blend
        mkt_cap_m = spot * fund["shares_m"]
        cost_eq = rf + beta * erp
        cost_debt_after_tax = 0.050 * (1.0 - 0.21)
        total_cap = mkt_cap_m + fund["debt_m"]
        wacc = (
            (mkt_cap_m / total_cap) * cost_eq + (fund["debt_m"] / total_cap) * cost_debt_after_tax
            if total_cap > 0
            else cost_eq
        )
        wacc = float(np.clip(wacc, 0.065, 0.145))

        # Reasonable default 5Y growth estimate: dampened historical CAGR blended with 7% base
        if fund["hist_fcf_cagr"] is not None:
            default_g = float(np.clip(0.5 * fund["hist_fcf_cagr"] + 0.5 * 0.07, 0.02, 0.22))
        else:
            default_g = 0.08

        base_fv = dcf_fair_value_per_share(
            fund["fcf_m"], fund["cash_m"], fund["debt_m"], fund["shares_m"], default_g, wacc, 0.025, 10
        )
        implied_g = reverse_dcf_implied_growth(
            spot, fund["fcf_m"], fund["cash_m"], fund["debt_m"], fund["shares_m"], wacc, 0.025, 10
        )
        fcf_yield = (fund["fcf_m"] / mkt_cap_m) if mkt_cap_m > 0 else 0.0

        companies.append({
            "ticker": t,
            "name": STOCK_UNIVERSE[t][0],
            "sector": STOCK_UNIVERSE[t][1],
            "price": round(spot, 2),
            "mkt_cap_b": round(mkt_cap_m / 1000.0, 1),
            "beta": round(beta, 2),
            "vol_60d": round(vol60, 4),
            "suggested_wacc": round(wacc, 4),
            "suggested_growth": round(default_g, 4),
            "fcf_yield": round(fcf_yield, 4),
            "base_fair_value": round(base_fv, 2),
            "upside_pct": round((base_fv / spot - 1.0), 4) if spot > 0 and base_fv > 0 else None,
            "implied_growth": round(implied_g, 4) if implied_g is not None else None,
            **fund,
        })

    payload = {
        "as_of_date": str(prices.index[-1].date()),
        "source": "SEC EDGAR XBRL Company Facts + Yahoo Finance Prices",
        "rf": rf,
        "erp": erp,
        "companies": companies,
    }
    out = ROOT / "docs" / "data" / "dcf.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2))
    print(f"Wrote {out} ({out.stat().st_size:,} bytes, {len(companies)} companies)")
    return payload


if __name__ == "__main__":
    import sys
    data = build_dcf_dataset(force_refresh="--refresh" in sys.argv)
    print(f"\n{'Ticker':6s} {'Price':>8s} {'FY':>4s} {'FCF($B)':>8s} {'Cash($B)':>8s} {'Debt($B)':>8s} {'Sh(M)':>8s} {'WACC':>6s} {'ImpG':>7s} {'BaseFV':>8s}")
    for c in data["companies"]:
        ig = f"{c['implied_growth']*100:6.1f}%" if c["implied_growth"] is not None else "    N/A"
        print(
            f"{c['ticker']:6s} ${c['price']:7.2f} {str(c['latest_fy'] or '-'):>4s} "
            f"{c['fcf_m']/1000:8.2f} {c['cash_m']/1000:8.2f} {c['debt_m']/1000:8.2f} "
            f"{c['shares_m']:8.1f} {c['suggested_wacc']*100:5.1f}% {ig} ${c['base_fair_value']:7.2f}"
        )
