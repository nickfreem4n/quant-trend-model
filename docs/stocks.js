/* Single-Stock Cross-Sectional Risk-Adjusted 12-1M Momentum Screener & Backtest */

(function () {
  let STOCKS_DATA = null;
  const ST_CHARTS = {};

  const pct = (v, d = 1) => (v * 100).toFixed(d) + "%";
  const spct = (v, d = 1) => (v >= 0 ? "+" : "") + (v * 100).toFixed(d) + "%";
  const usd = (v) =>
    "$" +
    Number(v).toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });

  function getTheme() {
    const cs = getComputedStyle(document.documentElement);
    const g = (k, fb) => cs.getPropertyValue(k).trim() || fb;
    return {
      accent: g("--accent", "#38bdf8"),
      green: g("--green", "#34d399"),
      red: g("--red", "#f87171"),
      amber: g("--amber", "#fbbf24"),
      purple: g("--purple", "#a78bfa"),
      muted: g("--muted", "#8fa1c4"),
      border: g("--border", "#243252"),
    };
  }

  function renderStockCalculator() {
    if (!STOCKS_DATA) return;
    const portVal = Math.max(0, Number(document.getElementById("stockPortVal").value) || 0);
    const whole = document.getElementById("stockShareMode").value === "whole";
    const selected = STOCKS_DATA.rankings.filter((r) => r.selected);

    let invested = 0;
    const rows = selected
      .map((r) => {
        const tgtDollars = portVal * r.target_weight;
        const rawSh = r.price > 0 ? tgtDollars / r.price : 0;
        const sh = whole ? Math.floor(rawSh) : Math.round(rawSh * 100) / 100;
        const actual = sh * r.price;
        invested += actual;
        return `<tr>
          <td><strong>${r.ticker}</strong> <span class="muted" style="font-size:11.5px">${r.name}</span></td>
          <td><span class="badge b-neutral">${r.sector}</span></td>
          <td>${usd(r.price)}</td>
          <td class="pos">${spct(r.mom_12_1, 1)}</td>
          <td>${pct(r.vol_60d, 1)}</td>
          <td><strong>+${r.score.toFixed(2)}</strong></td>
          <td><strong>${pct(r.target_weight, 1)}</strong></td>
          <td>${usd(tgtDollars)}</td>
          <td><strong>${whole ? sh : sh.toFixed(2)}</strong></td>
        </tr>`;
      })
      .join("");

    document.getElementById("stockTopTable").innerHTML =
      "<thead><tr><th>Stock</th><th>Sector</th><th>Price</th><th>12-1M Mom</th><th>60d Vol</th><th>Score</th><th>Weight</th><th>Target $</th><th>Shares</th></tr></thead><tbody>" +
      rows +
      "</tbody>";

    const cashLeft = Math.max(0, portVal - invested);
    document.getElementById("stockCalcSummary").innerHTML = `
      <div>Selected Basket: <strong>${selected.length} Stocks</strong> (max 2/sector)</div>
      <div>Invested: <strong>${usd(invested)}</strong></div>
      <div>Cash Remainder: <strong>${usd(cashLeft)}</strong></div>
      <div>Model Cash Target: <strong>${pct(STOCKS_DATA.live_cash_weight, 1)}</strong></div>
    `;
  }

  function renderAllRankings() {
    if (!STOCKS_DATA) return;
    const filter = document.getElementById("stockSectorFilter").value;
    const list = STOCKS_DATA.rankings.filter((r) => filter === "ALL" || r.sector === filter);

    document.getElementById("stockAllTable").innerHTML =
      "<thead><tr><th>#</th><th>Ticker</th><th>Sector</th><th>Price</th><th>vs 200d SMA</th><th>12-1M Mom</th><th>3M Mom</th><th>60d Vol</th><th>Score</th><th>Status</th></tr></thead><tbody>" +
      list
        .map((r, i) => {
          let badge = `<span class="badge b-dn">Below 200d SMA</span>`;
          if (r.selected) badge = `<span class="badge b-up">BUY (${pct(r.target_weight, 1)})</span>`;
          else if (r.qualifies) badge = `<span class="badge b-mid">Qualified (Rank/Cap)</span>`;
          return `<tr class="${r.selected ? "hl" : ""}">
            <td>${i + 1}</td>
            <td><strong>${r.ticker}</strong> <span class="muted" style="font-size:11px">${r.name}</span></td>
            <td>${r.sector}</td>
            <td>${usd(r.price)}</td>
            <td class="${r.pct_vs_sma >= 0 ? "pos" : "neg"}">${spct(r.pct_vs_sma, 1)}</td>
            <td class="${r.mom_12_1 >= 0 ? "pos" : "neg"}">${spct(r.mom_12_1, 1)}</td>
            <td class="${r.mom_3m >= 0 ? "pos" : "neg"}">${spct(r.mom_3m, 1)}</td>
            <td>${pct(r.vol_60d, 1)}</td>
            <td>${r.score >= 0 ? "+" : ""}${r.score.toFixed(2)}</td>
            <td>${badge}</td>
          </tr>`;
        })
        .join("") +
      "</tbody>";
  }

  function renderStocksTab() {
    if (!STOCKS_DATA) return;
    const D = STOCKS_DATA;
    const c = getTheme();
    const m = D.metrics.stock_momentum;
    const s = D.metrics.spy;

    document.getElementById("stockAsOf").textContent = D.as_of_date;
    document.getElementById("stockKpis").innerHTML = [
      ["Top-8 Basket CAGR*", pct(m.cagr, 2), `SPY: ${pct(s.cagr, 2)} (${D.period.start.slice(0, 4)}–${D.period.end.slice(0, 4)})`, c.green],
      ["Sharpe / Calmar", `${m.sharpe.toFixed(2)} / ${m.calmar.toFixed(2)}`, `SPY Sharpe ${s.sharpe.toFixed(2)} · Vol ${pct(m.ann_vol, 1)}`, c.accent],
      ["Max Drawdown", pct(m.max_dd, 2), `SPY Max DD: ${pct(s.max_dd, 2)}`, c.amber],
      ["SPY Beta / Turnover", `${m.beta_spy.toFixed(2)} / ${(m.ann_turnover * 100).toFixed(0)}%`, `Monthly rebalance · 10 bps cost`, c.purple],
    ]
      .map(
        ([l, v, sub, col]) =>
          `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val" style="color:${col}">${v}</div><div class="kpi-sub">${sub}</div></div>`
      )
      .join("");

    // Populate sector filter once
    const sel = document.getElementById("stockSectorFilter");
    if (sel.options.length <= 1) {
      const sectors = [...new Set(D.rankings.map((r) => r.sector))].sort();
      sectors.forEach((sec) => {
        const opt = document.createElement("option");
        opt.value = sec;
        opt.textContent = sec;
        sel.appendChild(opt);
      });
    }

    renderStockCalculator();
    renderAllRankings();

    Chart.defaults.color = c.muted;
    Chart.defaults.borderColor = c.border;

    if (ST_CHARTS.eq) ST_CHARTS.eq.destroy();
    ST_CHARTS.eq = new Chart(document.getElementById("stockEqChart"), {
      type: "line",
      data: {
        labels: D.series.dates,
        datasets: [
          { label: "Top-8 Vol-Weighted Stock Momentum", data: D.series.eq_model, borderColor: c.green, borderWidth: 2.3, pointRadius: 0 },
          { label: "SPY Benchmark", data: D.series.eq_spy, borderColor: c.red, borderWidth: 1.5, pointRadius: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ticks: { maxTicksLimit: 8, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
          y: { type: "logarithmic", ticks: { callback: (v) => "$" + Number(v).toFixed(1) } },
        },
      },
    });

    if (ST_CHARTS.dd) ST_CHARTS.dd.destroy();
    ST_CHARTS.dd = new Chart(document.getElementById("stockDdChart"), {
      type: "line",
      data: {
        labels: D.series.dates,
        datasets: [
          { label: "Top-8 Stock Momentum", data: D.series.dd_model, borderColor: c.green, backgroundColor: c.green + "24", fill: true, borderWidth: 1.8, pointRadius: 0 },
          { label: "SPY Benchmark", data: D.series.dd_spy, borderColor: c.red, borderWidth: 1.2, pointRadius: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ticks: { maxTicksLimit: 8, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
          y: { ticks: { callback: (v) => v + "%" } },
        },
      },
    });
  }

  async function initStocksTab() {
    ["stockPortVal", "stockShareMode"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", renderStockCalculator);
    });
    const sf = document.getElementById("stockSectorFilter");
    if (sf) sf.addEventListener("change", renderAllRankings);

    try {
      const r = await fetch("data/stocks.json");
      STOCKS_DATA = await r.json();
      renderStocksTab();
    } catch (err) {
      console.error("Failed to load stocks.json:", err);
    }
  }

  window.initStocksTab = initStocksTab;
  window.renderStocksTab = renderStocksTab;
})();
