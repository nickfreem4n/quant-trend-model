"""Run full walk-forward backtest, stress tests, robustness checks & HTML dashboard."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from data_loader import load_prices
from model import (
    CASH_ASSET,
    RISKY_ASSETS,
    StrategyConfig,
    compute_metrics,
    generate_live_signal,
    run_static_benchmark,
    run_strategy,
)

OUT_DIR = Path(__file__).resolve().parent


def run_unfiltered_risk_parity(prices: pd.DataFrame, start_date: pd.Timestamp, cost_bps: float = 10.0):
    """Inverse-volatility risk parity across the 5 risky assets with NO trend filter."""
    cfg_rp = StrategyConfig(
        trend_lookbacks=(1,),  # placeholder overridden below
        cost_bps=cost_bps,
    )
    all_assets = list(RISKY_ASSETS) + [CASH_ASSET]
    px = prices[all_assets].dropna()
    rets = px.pct_change().fillna(0.0)
    rebal_dates = set(
        px.groupby(px.index.to_period("W-FRI")).apply(lambda df: df.index[-1]).values
    )

    start_idx = px.index.get_loc(start_date)
    n = len(px)
    cur_w = np.zeros(len(all_assets), dtype=float)
    cur_w[-1] = 1.0
    cost_rate = cost_bps / 10_000.0
    port_rets = np.zeros(n, dtype=float)
    turnover = np.zeros(n, dtype=float)

    for i in range(start_idx, n):
        day_r = rets.iloc[i].to_numpy(dtype=float) if i > start_idx else np.zeros(len(all_assets))
        gross_ret = float(np.dot(cur_w, day_r))
        drifted = cur_w * (1.0 + day_r)
        cur_w = drifted / float(drifted.sum())

        tx_cost = 0.0
        traded = 0.0
        if px.index[i] in rebal_dates or i == start_idx:
            sig_idx = i - 1
            win = rets[RISKY_ASSETS].iloc[sig_idx - 59 : sig_idx + 1]
            vols = (win.std(ddof=1) * np.sqrt(252)).replace(0.0, np.nan).ffill().fillna(0.15)
            inv = 1.0 / vols
            w_risky = (inv / inv.sum()).to_numpy(dtype=float)
            target = np.append(w_risky, 0.0)
            l1 = float(np.abs(target - cur_w).sum())
            if i == start_idx or np.any(np.abs(target[:-1] - cur_w[:-1]) >= 0.02):
                traded = 0.5 * l1
                tx_cost = l1 * cost_rate
                cur_w = target

        port_rets[i] = (1.0 + gross_ret) * (1.0 - tx_cost) - 1.0
        turnover[i] = traded

    ret_s = pd.Series(port_rets[start_idx:], index=px.index[start_idx:], name="Risk Parity (No Trend)")
    eq = (1.0 + ret_s).cumprod()
    turn_s = pd.Series(turnover[start_idx:], index=px.index[start_idx:])
    m = compute_metrics(ret_s, rets["SPY"].iloc[start_idx:], rets[CASH_ASSET].iloc[start_idx:], turn_s)
    return ret_s, eq, m


def crisis_return(eq: pd.Series, start: str, end: str) -> float | None:
    sub = eq.loc[start:end]
    if len(sub) < 5:
        return None
    return float(sub.iloc[-1] / sub.iloc[0] - 1.0)


def crisis_max_dd(eq: pd.Series, start: str, end: str) -> float | None:
    sub = eq.loc[start:end]
    if len(sub) < 5:
        return None
    return float((sub / sub.cummax() - 1.0).min())


def format_pct(x: float) -> str:
    return f"{x * 100:+.2f}%"


def build_dashboard_html(summary: dict) -> str:
    data_json = json.dumps(summary)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Multi-Asset Vol-Targeted Trend + Risk Parity Backtest</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"></script>
<style>
  :root {{
    --bg: #0b1020; --card: #121a30; --border: #233055;
    --text: #e6ecf8; --muted: #93a3c7;
    --accent: #38bdf8; --green: #34d399; --amber: #fbbf24; --red: #f87171; --purple: #a78bfa;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 20px; background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.45;
  }}
  .wrap {{ max-width: 1220px; margin: 0 auto; }}
  h1 {{ margin: 0 0 4px; font-size: 22px; }}
  .subtitle {{ color: var(--muted); font-size: 13px; margin-bottom: 18px; }}
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-bottom: 18px;
  }}
  .kpi {{
    background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px;
  }}
  .kpi-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }}
  .kpi-val {{ font-size: 22px; font-weight: 700; margin-top: 4px; }}
  .kpi-sub {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
  .card {{
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px; margin-bottom: 16px;
  }}
  .card h2 {{ margin: 0 0 10px; font-size: 15px; font-weight: 600; }}
  .chart-box {{ position: relative; height: 290px; }}
  .chart-box-sm {{ position: relative; height: 230px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th, td {{ padding: 8px 10px; text-align: right; border-bottom: 1px solid var(--border); }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ color: var(--muted); font-weight: 600; font-size: 11.5px; text-transform: uppercase; }}
  tr.highlight td {{ background: rgba(56, 189, 248, 0.08); font-weight: 600; }}
  .pos {{ color: var(--green); }}
  .neg {{ color: var(--red); }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600;
  }}
  .b-up {{ background: rgba(52, 211, 153, 0.16); color: var(--green); }}
  .b-mid {{ background: rgba(251, 191, 36, 0.16); color: var(--amber); }}
  .b-dn {{ background: rgba(248, 113, 113, 0.16); color: var(--red); }}
  .note {{ font-size: 11.5px; color: var(--muted); margin-top: 8px; }}
  @media (max-width: 900px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} .grid-2 {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Multi-Asset Vol-Targeted Trend + Risk Parity ETF Model</h1>
  <div class="subtitle" id="subtitle"></div>

  <div class="kpi-grid" id="kpis"></div>

  <div class="card">
    <h2>Growth of $1 (Log Scale · Net of 10 bps Costs &amp; 1-Day Execution Lag)</h2>
    <div class="chart-box"><canvas id="equityChart"></canvas></div>
  </div>

  <div class="grid-2">
    <div class="card" style="margin-bottom:0">
      <h2>Underwater Drawdowns (%)</h2>
      <div class="chart-box-sm"><canvas id="ddChart"></canvas></div>
    </div>
    <div class="card" style="margin-bottom:0">
      <h2>Major Crisis Stress Tests (Total Return %)</h2>
      <div class="chart-box-sm"><canvas id="crisisChart"></canvas></div>
    </div>
  </div>

  <div class="card" style="margin-top:16px">
    <h2>Strategy Allocation Over Time (Monthly Snapshots, %)</h2>
    <div class="chart-box-sm"><canvas id="allocChart"></canvas></div>
  </div>

  <div class="grid-2">
    <div class="card" style="margin-bottom:0">
      <h2>Full-Sample Comparison (<span id="dateSpan"></span>)</h2>
      <table id="compTable"></table>
      <div class="note">Sharpe &amp; Alpha computed over SHY (1–3Y Treasury) excess returns. All strategies net of 10 bps per dollar traded.</div>
    </div>
    <div class="card" style="margin-bottom:0">
      <h2>Live Model Target Weights (As of <span id="liveDate"></span>)</h2>
      <table id="liveTable"></table>
      <div class="note">Unlevered long-only. Rebalance monthly at month-end when any risky ETF drifts &ge; 2% from target.</div>
    </div>
  </div>

  <div class="grid-2" style="margin-top:16px">
    <div class="card" style="margin-bottom:0">
      <h2>Sub-Period Split (Out-of-Sample Check)</h2>
      <table id="splitTable"></table>
    </div>
    <div class="card" style="margin-bottom:0">
      <h2>Parameter &amp; Cost Robustness (Sharpe / Max DD)</h2>
      <table id="robTable"></table>
    </div>
  </div>
</div>

<script>
const D = {data_json};
const pct = (v, d=2) => (v*100).toFixed(d) + '%';
const spct = (v, d=1) => (v>=0?'+':'') + (v*100).toFixed(d) + '%';

document.getElementById('subtitle').textContent =
  `Universe: SPY · EFA · TLT · GLD · DBC + SHY (Cash) | Period: ${{D.period.start}} to ${{D.period.end}} (${{D.period.years.toFixed(1)}} yrs) | Monthly Rebalance · 2% Deadband · 10 bps Cost · 1-Day Lag`;
document.getElementById('dateSpan').textContent = `${{D.period.start}} – ${{D.period.end}}`;
document.getElementById('liveDate').textContent = D.live.as_of_date;

const m = D.metrics['Vol-Targeted Trend + RP'];
const spy = D.metrics['Buy & Hold SPY'];
const kpis = [
  ['Net CAGR', pct(m.cagr), `SPY: ${{pct(spy.cagr)}}`, 'var(--accent)'],
  ['Sharpe Ratio', m.sharpe.toFixed(2), `SPY: ${{spy.sharpe.toFixed(2)}}`, 'var(--green)'],
  ['Max Drawdown', pct(m.max_dd), `SPY: ${{pct(spy.max_dd)}}`, 'var(--amber)'],
  ['Realized Vol', pct(m.ann_vol), `Target: 10.0% · SPY: ${{pct(spy.ann_vol)}}`, 'var(--purple)'],
  ['SPY Beta / Turnover', `${{m.beta_spy.toFixed(2)}} / ${{(m.ann_turnover*100).toFixed(0)}}%`, `Calmar: ${{m.calmar.toFixed(2)}} vs SPY ${{spy.calmar.toFixed(2)}}`, 'var(--text)'],
];
document.getElementById('kpis').innerHTML = kpis.map(([l,v,s,c]) =>
  `<div class="kpi"><div class="kpi-label">${{l}}</div><div class="kpi-val" style="color:${{c}}">${{v}}</div><div class="kpi-sub">${{s}}</div></div>`
).join('');

Chart.defaults.color = '#93a3c7';
Chart.defaults.borderColor = '#233055';

new Chart(document.getElementById('equityChart'), {{
  type: 'line',
  data: {{
    labels: D.series.dates,
    datasets: [
      {{ label: 'Vol-Targeted Trend + RP', data: D.series.eq_model, borderColor: '#38bdf8', borderWidth: 2.3, pointRadius: 0 }},
      {{ label: '50/50 Core SPY + Trend', data: D.series.eq_overlay, borderColor: '#34d399', borderWidth: 2.3, pointRadius: 0 }},
      {{ label: 'Buy & Hold SPY', data: D.series.eq_spy, borderColor: '#f87171', borderWidth: 1.5, pointRadius: 0 }},
      {{ label: '60/40 (SPY/TLT)', data: D.series.eq_6040, borderColor: '#fbbf24', borderWidth: 1.4, borderDash: [5,4], pointRadius: 0 }},
      {{ label: 'Risk Parity (No Trend)', data: D.series.eq_rp, borderColor: '#a78bfa', borderWidth: 1.3, pointRadius: 0 }},
    ]
  }},
  options: {{
    responsive: true, maintainAspectRatio: false,
    interaction: {{ mode: 'index', intersect: false }},
    scales: {{
      x: {{ ticks: {{ maxTicksLimit: 10 }} }},
      y: {{ type: 'logarithmic', ticks: {{ callback: v => '$' + Number(v).toFixed(1) }} }}
    }},
    plugins: {{ legend: {{ position: 'top' }} }}
  }}
}});

new Chart(document.getElementById('ddChart'), {{
  type: 'line',
  data: {{
    labels: D.series.dates,
    datasets: [
      {{ label: 'Vol-Targeted Trend + RP', data: D.series.dd_model, borderColor: '#38bdf8', backgroundColor: 'rgba(56,189,248,0.18)', fill: true, borderWidth: 1.8, pointRadius: 0 }},
      {{ label: '50/50 Core SPY + Trend', data: D.series.dd_overlay, borderColor: '#34d399', borderWidth: 1.6, pointRadius: 0 }},
      {{ label: 'Buy & Hold SPY', data: D.series.dd_spy, borderColor: '#f87171', borderWidth: 1.2, pointRadius: 0 }},
      {{ label: '60/40 (SPY/TLT)', data: D.series.dd_6040, borderColor: '#fbbf24', borderWidth: 1.2, borderDash: [4,3], pointRadius: 0 }},
    ]
  }},
  options: {{
    responsive: true, maintainAspectRatio: false,
    interaction: {{ mode: 'index', intersect: false }},
    scales: {{ x: {{ ticks: {{ maxTicksLimit: 7 }} }}, y: {{ ticks: {{ callback: v => v + '%' }} }} }}
  }}
}});

new Chart(document.getElementById('crisisChart'), {{
  type: 'bar',
  data: {{
    labels: D.crises.map(c => c.label),
    datasets: [
      {{ label: 'Trend + RP', data: D.crises.map(c => +(c.model*100).toFixed(1)), backgroundColor: '#38bdf8' }},
      {{ label: '50/50 Overlay', data: D.crises.map(c => +(c.overlay*100).toFixed(1)), backgroundColor: '#34d399' }},
      {{ label: 'SPY', data: D.crises.map(c => +(c.spy*100).toFixed(1)), backgroundColor: '#f87171' }},
      {{ label: '60/40', data: D.crises.map(c => +(c.p6040*100).toFixed(1)), backgroundColor: '#fbbf24' }},
    ]
  }},
  options: {{
    responsive: true, maintainAspectRatio: false,
    scales: {{ y: {{ ticks: {{ callback: v => v + '%' }} }} }}
  }}
}});

const colors = {{ SPY: '#38bdf8', EFA: '#818cf8', TLT: '#34d399', GLD: '#fbbf24', DBC: '#fb923c', SHY: '#475569' }};
new Chart(document.getElementById('allocChart'), {{
  type: 'line',
  data: {{
    labels: D.alloc.dates,
    datasets: Object.keys(colors).map(k => ({{
      label: k, data: D.alloc.weights[k], borderColor: colors[k], backgroundColor: colors[k] + 'aa',
      fill: true, borderWidth: 1, pointRadius: 0, stack: 'w'
    }}))
  }},
  options: {{
    responsive: true, maintainAspectRatio: false,
    interaction: {{ mode: 'index', intersect: false }},
    scales: {{
      x: {{ ticks: {{ maxTicksLimit: 10 }} }},
      y: {{ stacked: true, min: 0, max: 100, ticks: {{ callback: v => v + '%' }} }}
    }}
  }}
}});

// Comparison table
const rows = Object.entries(D.metrics);
document.getElementById('compTable').innerHTML =
  '<thead><tr><th>Strategy</th><th>CAGR</th><th>Vol</th><th>Sharpe</th><th>Sortino</th><th>Max DD</th><th>Calmar</th><th>Beta</th></tr></thead><tbody>' +
  rows.map(([name, r]) => `<tr class="${{name.includes('Trend')?'highlight':''}}">
    <td>${{name}}</td><td>${{pct(r.cagr)}}</td><td>${{pct(r.ann_vol)}}</td>
    <td>${{r.sharpe.toFixed(2)}}</td><td>${{r.sortino.toFixed(2)}}</td>
    <td class="neg">${{pct(r.max_dd)}}</td><td>${{r.calmar.toFixed(2)}}</td><td>${{r.beta_spy.toFixed(2)}}</td>
  </tr>`).join('') + '</tbody>';

// Live table
document.getElementById('liveTable').innerHTML =
  '<thead><tr><th>ETF</th><th>Last Price</th><th>60d Vol</th><th>Trend</th><th>Target Weight</th></tr></thead><tbody>' +
  Object.entries(D.live.details).map(([t, info]) => {{
    const sc = info.trend_score;
    const cls = sc === '3/3' ? 'b-up' : (sc === '0/3' ? 'b-dn' : 'b-mid');
    return `<tr><td><strong>${{t}}</strong></td><td>$${{info.last_price.toFixed(2)}}</td><td>${{pct(info.vol_60d,1)}}</td>
      <td><span class="badge ${{cls}}">${{sc}}</span></td><td><strong>${{pct(info.target_weight,1)}}</strong></td></tr>`;
  }}).join('') + '</tbody>';

// Sub-period split table
document.getElementById('splitTable').innerHTML =
  '<thead><tr><th>Period</th><th>Model CAGR</th><th>Model Sharpe</th><th>Model Max DD</th><th>SPY CAGR</th><th>SPY Sharpe</th><th>SPY Max DD</th></tr></thead><tbody>' +
  D.splits.map(s => `<tr><td>${{s.label}}</td><td>${{pct(s.m.cagr)}}</td><td>${{s.m.sharpe.toFixed(2)}}</td><td class="neg">${{pct(s.m.max_dd)}}</td>
    <td>${{pct(s.s.cagr)}}</td><td>${{s.s.sharpe.toFixed(2)}}</td><td class="neg">${{pct(s.s.max_dd)}}</td></tr>`).join('') + '</tbody>';

// Robustness table
document.getElementById('robTable').innerHTML =
  '<thead><tr><th>Config Variant</th><th>CAGR</th><th>Vol</th><th>Sharpe</th><th>Max DD</th></tr></thead><tbody>' +
  D.robustness.map(r => `<tr class="${{r.base?'highlight':''}}"><td>${{r.label}}</td><td>${{pct(r.cagr)}}</td><td>${{pct(r.ann_vol)}}</td>
    <td>${{r.sharpe.toFixed(2)}}</td><td class="neg">${{pct(r.max_dd)}}</td></tr>`).join('') + '</tbody>';
</script>
</body>
</html>
"""


def main():
    prices = load_prices(force_refresh=False)
    print(f"Loaded ETF data: {prices.index[0].date()} -> {prices.index[-1].date()} ({len(prices)} days)")

    cfg = StrategyConfig()
    res_model = run_strategy(prices, cfg=cfg, name="Vol-Targeted Trend + RP")
    start_dt = res_model.equity.index[0]

    res_spy = run_static_benchmark(prices, {"SPY": 1.0}, start_dt, "Buy & Hold SPY", cost_bps=10.0, rebalance_monthly=False)
    res_6040 = run_static_benchmark(prices, {"SPY": 0.60, "TLT": 0.40}, start_dt, "60/40 (SPY/TLT)", cost_bps=10.0, rebalance_monthly=True)
    rp_rets, rp_eq, rp_metrics = run_unfiltered_risk_parity(prices, start_dt, cost_bps=10.0)

    # Lecture 3.3 Core + Uncorrelated Overlay: 50% SPY + 50% Monthly Trend Sleeve (rebalanced monthly, net of costs)
    rets_all = prices.pct_change().fillna(0.0)
    overlay_rets = 0.50 * res_spy.returns + 0.50 * res_model.returns
    overlay_eq = (1.0 + overlay_rets).cumprod()
    overlay_metrics = compute_metrics(overlay_rets, res_spy.returns, rets_all[CASH_ASSET].reindex(overlay_rets.index).fillna(0.0), res_model.turnover * 0.50)

    print("\n=== FULL-SAMPLE RESULTS (Monthly Rebalance · Net of 10 bps Cost · 1-Day Lag) ===")
    all_metrics = {
        res_model.name: res_model.metrics,
        "50/50 Core SPY + Trend": overlay_metrics,
        res_spy.name: res_spy.metrics,
        res_6040.name: res_6040.metrics,
        "Risk Parity (No Trend)": rp_metrics,
    }
    for name, m in all_metrics.items():
        print(
            f"{name:26s} | CAGR {m['cagr']*100:6.2f}% | Vol {m['ann_vol']*100:5.2f}% | "
            f"Sharpe {m['sharpe']:4.2f} | MaxDD {m['max_dd']*100:6.2f}% | Calmar {m['calmar']:4.2f} | "
            f"Beta {m['beta_spy']:4.2f} | Turn {m['ann_turnover']*100:5.1f}%"
        )

    # Sub-period split (Out-of-Sample Check)
    splits = []
    for label, s, e in [
        ("First Half (2007–2015)", "2007-01-01", "2015-12-31"),
        ("Second Half (2016–Present)", "2016-01-01", "2030-01-01"),
    ]:
        rm = res_model.returns.loc[s:e]
        rs = res_spy.returns.loc[s:e]
        rc = rets_all[CASH_ASSET].reindex(rm.index).fillna(0.0)
        mm = compute_metrics(rm, rs, rc, res_model.turnover.loc[s:e])
        ms = compute_metrics(rs, rs, rc)
        splits.append({"label": label, "m": mm, "s": ms})
        print(f"\n[{label}] Model: CAGR {mm['cagr']*100:.2f}%, Sharpe {mm['sharpe']:.2f}, MaxDD {mm['max_dd']*100:.2f}% | SPY: CAGR {ms['cagr']*100:.2f}%, Sharpe {ms['sharpe']:.2f}, MaxDD {ms['max_dd']*100:.2f}%")

    # Crisis stress tests
    crisis_windows = [
        ("2008 GFC", "2007-10-09", "2009-03-09"),
        ("2011 Euro Crisis", "2011-04-29", "2011-10-03"),
        ("2018 Q4 Selloff", "2018-09-20", "2018-12-24"),
        ("2020 COVID Crash", "2020-02-19", "2020-03-23"),
        ("2022 Rate Shock", "2022-01-03", "2022-10-12"),
        ("2025 Tariff Shock", "2025-02-19", "2025-04-08"),
    ]
    crises = []
    print("\n=== CRISIS STRESS TESTS (Total Return) ===")
    for label, s, e in crisis_windows:
        cm = crisis_return(res_model.equity, s, e)
        co = crisis_return(overlay_eq, s, e)
        cs = crisis_return(res_spy.equity, s, e)
        c6 = crisis_return(res_6040.equity, s, e)
        if cm is not None and cs is not None and c6 is not None and co is not None:
            crises.append({"label": label, "model": cm, "overlay": co, "spy": cs, "p6040": c6})
            print(f"{label:18s} | Trend: {cm*100:+6.2f}% | 50/50 Overlay: {co*100:+6.2f}% | SPY: {cs*100:+6.2f}% | 60/40: {c6*100:+6.2f}%")

    # Parameter & cost robustness
    robustness = []
    variants = [
        ("Base (Monthly, 10% Vol, 60d)", StrategyConfig(target_vol=0.10, vol_window=60, rebalance_freq="ME", cost_bps=10.0), True),
        ("Lower Vol Target (8%)", StrategyConfig(target_vol=0.08, vol_window=60, rebalance_freq="ME", cost_bps=10.0), False),
        ("Higher Vol Target (12%)", StrategyConfig(target_vol=0.12, vol_window=60, rebalance_freq="ME", cost_bps=10.0), False),
        ("Shorter Vol Window (40d)", StrategyConfig(target_vol=0.10, vol_window=40, rebalance_freq="ME", cost_bps=10.0), False),
        ("Longer Vol Window (90d)", StrategyConfig(target_vol=0.10, vol_window=90, rebalance_freq="ME", cost_bps=10.0), False),
        ("Weekly Rebalance (Higher Churn)", StrategyConfig(target_vol=0.10, vol_window=60, rebalance_freq="W-FRI", cost_bps=10.0), False),
        ("High Cost Stress (30 bps)", StrategyConfig(target_vol=0.10, vol_window=60, rebalance_freq="ME", cost_bps=30.0), False),
        ("2-Day Execution Lag", StrategyConfig(target_vol=0.10, vol_window=60, rebalance_freq="ME", execution_lag_days=2, cost_bps=10.0), False),
    ]
    print("\n=== ROBUSTNESS & COST SENSITIVITY ===")
    for label, vcfg, is_base in variants:
        vr = run_strategy(prices, cfg=vcfg, name=label)
        robustness.append({
            "label": label, "base": is_base,
            "cagr": vr.metrics["cagr"], "ann_vol": vr.metrics["ann_vol"],
            "sharpe": vr.metrics["sharpe"], "max_dd": vr.metrics["max_dd"],
        })
        print(f"{label:28s} | CAGR {vr.metrics['cagr']*100:5.2f}% | Vol {vr.metrics['ann_vol']*100:5.2f}% | Sharpe {vr.metrics['sharpe']:.2f} | MaxDD {vr.metrics['max_dd']*100:6.2f}%")

    # Live signal
    live = generate_live_signal(prices, cfg)
    print(f"\n=== LIVE TARGET WEIGHTS (As of {live['as_of_date']}) ===")
    for t, info in live["details"].items():
        print(f"  {t:4s} | Price ${info['last_price']:7.2f} | 60d Vol {info['vol_60d']*100:5.1f}% | Trend {info['trend_score']:12s} | Target {info['target_weight']*100:5.1f}%")

    # Downsample daily series to weekly for compact, snappy chart rendering
    eq_df = pd.DataFrame({
        "model": res_model.equity,
        "overlay": overlay_eq,
        "spy": res_spy.equity,
        "p6040": res_6040.equity,
        "rp": rp_eq,
    }).resample("W-FRI").last().dropna()

    dd_df = (eq_df / eq_df.cummax() - 1.0) * 100.0
    w_monthly = (res_model.weights.resample("ME").last() * 100.0).round(1)

    summary = {
        "period": {
            "start": str(res_model.equity.index[0].date()),
            "end": str(res_model.equity.index[-1].date()),
            "years": len(res_model.equity) / 252.0,
        },
        "metrics": all_metrics,
        "splits": splits,
        "crises": crises,
        "robustness": robustness,
        "live": live,
        "series": {
            "dates": [str(d.date()) for d in eq_df.index],
            "eq_model": [round(float(x), 4) for x in eq_df["model"]],
            "eq_overlay": [round(float(x), 4) for x in eq_df["overlay"]],
            "eq_spy": [round(float(x), 4) for x in eq_df["spy"]],
            "eq_6040": [round(float(x), 4) for x in eq_df["p6040"]],
            "eq_rp": [round(float(x), 4) for x in eq_df["rp"]],
            "dd_model": [round(float(x), 2) for x in dd_df["model"]],
            "dd_overlay": [round(float(x), 2) for x in dd_df["overlay"]],
            "dd_spy": [round(float(x), 2) for x in dd_df["spy"]],
            "dd_6040": [round(float(x), 2) for x in dd_df["p6040"]],
        },
        "alloc": {
            "dates": [str(d.date()) for d in w_monthly.index],
            "weights": {c: [float(x) for x in w_monthly[c]] for c in w_monthly.columns},
        },
    }

    (OUT_DIR / "results.json").write_text(json.dumps(summary, indent=2))
    html = build_dashboard_html(summary)
    (OUT_DIR / "dashboard.html").write_text(html)
    print(f"\nSaved dashboard to {OUT_DIR / 'dashboard.html'}")


if __name__ == "__main__":
    main()
