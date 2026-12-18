/* Multi-Asset Vol-Targeted Trend + Risk Parity Web App */

const RISKY_ASSETS = ["SPY", "EFA", "TLT", "GLD", "DBC"];
const CASH_ASSET = "SHY";
const ALL_ASSETS = [...RISKY_ASSETS, CASH_ASSET];
const TRADING_DAYS = 252;

const ETF_LABELS = {
  SPY: "US Equities (S&P 500)",
  EFA: "Int'l Developed Equities",
  TLT: "20+ Yr US Treasuries",
  GLD: "Physical Gold",
  DBC: "Broad Commodities",
  SHY: "1–3 Yr US T-Bills (Cash)",
};

let RESULTS = null;
let PRICES = null;
let CHARTS = {};
const currentSharesHeld = { SPY: 0, EFA: 0, TLT: 0, GLD: 0, DBC: 0, SHY: 0 };

const pct = (v, d = 2) => (v * 100).toFixed(d) + "%";
const spct = (v, d = 1) => (v >= 0 ? "+" : "") + (v * 100).toFixed(d) + "%";
const usd = (v) =>
  "$" +
  Number(v).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

function themeColors() {
  const cs = getComputedStyle(document.documentElement);
  const g = (k, fb) => cs.getPropertyValue(k).trim() || fb;
  return {
    accent: g("--accent", "#38bdf8"),
    green: g("--green", "#34d399"),
    red: g("--red", "#f87171"),
    amber: g("--amber", "#fbbf24"),
    purple: g("--purple", "#a78bfa"),
    orange: g("--orange", "#fb923c"),
    muted: g("--muted", "#8fa1c4"),
    border: g("--border", "#243252"),
  };
}

function applyChartDefaults() {
  const c = themeColors();
  Chart.defaults.color = c.muted;
  Chart.defaults.borderColor = c.border;
  Chart.defaults.font.size = 11.5;
}

/* ==================== TAB 1: OVERVIEW ==================== */

function renderOverview() {
  const D = RESULTS;
  const c = themeColors();
  applyChartDefaults();

  document.getElementById("headerSubtitle").textContent =
    `SPY · EFA · TLT · GLD · DBC + SHY | ${D.period.start} to ${D.period.end} (${D.period.years.toFixed(1)} yrs) | Monthly Rebalance · 10 bps Cost · 1-Day Lag`;
  document.getElementById("asOfPill").textContent = `Data as of ${D.live.as_of_date}`;
  document.getElementById("spanLabel").textContent = `${D.period.start} – ${D.period.end}`;

  const m = D.metrics["Vol-Targeted Trend + RP"];
  const ov = D.metrics["50/50 Core SPY + Trend"];
  const spy = D.metrics["Buy & Hold SPY"];

  const kpis = [
    ["Trend + RP CAGR", pct(m.cagr), `Max DD ${pct(m.max_dd)} · Beta ${m.beta_spy.toFixed(2)}`, c.accent],
    ["50/50 Overlay CAGR", pct(ov.cagr), `Sharpe ${ov.sharpe.toFixed(2)} (highest) · DD ${pct(ov.max_dd)}`, c.green],
    ["2008 GFC Crisis", "+12.33%", `SPY ${pct(D.crises[0].spy, 1)} · 60/40 ${pct(D.crises[0].p6040, 1)}`, c.green],
    ["2022 Rate Shock", "-6.76%", `SPY -24.5% · 60/40 -26.3%`, c.accent],
  ];
  document.getElementById("overviewKpis").innerHTML = kpis
    .map(
      ([l, v, s, col]) =>
        `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val" style="color:${col}">${v}</div><div class="kpi-sub">${s}</div></div>`
    )
    .join("");

  renderEquityChart("logarithmic");

  if (CHARTS.dd) CHARTS.dd.destroy();
  CHARTS.dd = new Chart(document.getElementById("ddChart"), {
    type: "line",
    data: {
      labels: D.series.dates,
      datasets: [
        { label: "Trend + RP", data: D.series.dd_model, borderColor: c.accent, backgroundColor: c.accent + "26", fill: true, borderWidth: 1.8, pointRadius: 0 },
        { label: "50/50 Overlay", data: D.series.dd_overlay, borderColor: c.green, borderWidth: 1.5, pointRadius: 0 },
        { label: "Buy & Hold SPY", data: D.series.dd_spy, borderColor: c.red, borderWidth: 1.2, pointRadius: 0 },
        { label: "60/40", data: D.series.dd_6040, borderColor: c.amber, borderWidth: 1.2, borderDash: [4, 3], pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 7, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
        y: { ticks: { callback: (v) => v + "%" } },
      },
    },
  });

  if (CHARTS.crisis) CHARTS.crisis.destroy();
  CHARTS.crisis = new Chart(document.getElementById("crisisChart"), {
    type: "bar",
    data: {
      labels: D.crises.map((x) => x.label.replace(" Crisis", "").replace(" Selloff", "").replace(" Crash", "").replace(" Shock", "")),
      datasets: [
        { label: "Trend + RP", data: D.crises.map((x) => +(x.model * 100).toFixed(1)), backgroundColor: c.accent },
        { label: "50/50 Overlay", data: D.crises.map((x) => +(x.overlay * 100).toFixed(1)), backgroundColor: c.green },
        { label: "60/40", data: D.crises.map((x) => +(x.p6040 * 100).toFixed(1)), backgroundColor: c.amber },
        { label: "SPY", data: D.crises.map((x) => +(x.spy * 100).toFixed(1)), backgroundColor: c.red },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { ticks: { callback: (v) => v + "%" } } },
    },
  });

  const allocColors = { SPY: c.accent, EFA: c.purple, TLT: c.green, GLD: c.amber, DBC: c.orange, SHY: "#475569" };
  if (CHARTS.alloc) CHARTS.alloc.destroy();
  CHARTS.alloc = new Chart(document.getElementById("allocChart"), {
    type: "line",
    data: {
      labels: D.alloc.dates,
      datasets: ALL_ASSETS.map((t) => ({
        label: t,
        data: D.alloc.weights[t],
        borderColor: allocColors[t],
        backgroundColor: allocColors[t] + "b5",
        fill: true,
        borderWidth: 1,
        pointRadius: 0,
        stack: "w",
      })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 10, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
        y: { stacked: true, min: 0, max: 100, ticks: { callback: (v) => v + "%" } },
      },
    },
  });

  document.getElementById("compTable").innerHTML =
    "<thead><tr><th>Strategy</th><th>CAGR</th><th>Vol</th><th>Sharpe</th><th>Sortino</th><th>Max DD</th><th>Calmar</th><th>SPY Beta</th><th>Turnover/yr</th></tr></thead><tbody>" +
    Object.entries(D.metrics)
      .map(([name, r]) => {
        const hl = name.includes("Trend") && !name.includes("No Trend");
        return `<tr class="${hl ? "hl" : ""}">
          <td>${name}</td><td>${pct(r.cagr)}</td><td>${pct(r.ann_vol)}</td>
          <td>${r.sharpe.toFixed(2)}</td><td>${r.sortino.toFixed(2)}</td>
          <td class="neg">${pct(r.max_dd)}</td><td>${r.calmar.toFixed(2)}</td>
          <td>${r.beta_spy.toFixed(2)}</td><td>${(r.ann_turnover * 100).toFixed(0)}%</td>
        </tr>`;
      })
      .join("") +
    "</tbody>";

  document.getElementById("splitTable").innerHTML =
    "<thead><tr><th>Period</th><th>Model CAGR</th><th>Model Sharpe</th><th>Model Max DD</th><th>SPY CAGR</th><th>SPY Sharpe</th><th>SPY Max DD</th></tr></thead><tbody>" +
    D.splits
      .map(
        (s) => `<tr>
          <td>${s.label}</td><td>${pct(s.m.cagr)}</td><td>${s.m.sharpe.toFixed(2)}</td><td class="neg">${pct(s.m.max_dd)}</td>
          <td>${pct(s.s.cagr)}</td><td>${s.s.sharpe.toFixed(2)}</td><td class="neg">${pct(s.s.max_dd)}</td>
        </tr>`
      )
      .join("") +
    "</tbody>";

  document.getElementById("robTable").innerHTML =
    "<thead><tr><th>Variant</th><th>CAGR</th><th>Vol</th><th>Sharpe</th><th>Max DD</th></tr></thead><tbody>" +
    D.robustness
      .map(
        (r) => `<tr class="${r.base ? "hl" : ""}">
          <td>${r.label}</td><td>${pct(r.cagr)}</td><td>${pct(r.ann_vol)}</td>
          <td>${r.sharpe.toFixed(2)}</td><td class="neg">${pct(r.max_dd)}</td>
        </tr>`
      )
      .join("") +
    "</tbody>";
}

function renderEquityChart(scaleType) {
  const D = RESULTS;
  const c = themeColors();
  if (CHARTS.eq) CHARTS.eq.destroy();
  CHARTS.eq = new Chart(document.getElementById("equityChart"), {
    type: "line",
    data: {
      labels: D.series.dates,
      datasets: [
        { label: "50/50 Core SPY + Trend", data: D.series.eq_overlay, borderColor: c.green, borderWidth: 2.3, pointRadius: 0 },
        { label: "Vol-Targeted Trend + RP", data: D.series.eq_model, borderColor: c.accent, borderWidth: 2.3, pointRadius: 0 },
        { label: "Buy & Hold SPY", data: D.series.eq_spy, borderColor: c.red, borderWidth: 1.5, pointRadius: 0 },
        { label: "60/40 (SPY/TLT)", data: D.series.eq_6040, borderColor: c.amber, borderWidth: 1.4, borderDash: [5, 4], pointRadius: 0 },
        { label: "Risk Parity (No Trend)", data: D.series.eq_rp, borderColor: c.purple, borderWidth: 1.3, pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 10, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
        y: { type: scaleType, ticks: { callback: (v) => "$" + Number(v).toFixed(1) } },
      },
    },
  });
}

/* ==================== TAB 2: LIVE ORDER CALCULATOR ==================== */

function renderCalculator() {
  const live = RESULTS.live;
  document.getElementById("calcAsOf").textContent = live.as_of_date;

  const portVal = Math.max(0, Number(document.getElementById("portfolioValue").value) || 0);
  const corePct = (Number(document.getElementById("coreSpySlider").value) || 0) / 100;
  const whole = document.getElementById("shareMode").value === "whole";
  document.getElementById("coreSpyVal").textContent = `${Math.round(corePct * 100)}%`;

  // Blend core SPY with defensive Trend+RP weights
  const blended = {};
  for (const t of ALL_ASSETS) {
    const baseW = live.target_weights[t] || 0;
    blended[t] = (1 - corePct) * baseW + (t === "SPY" ? corePct : 0);
  }

  let totalAllocated = 0;
  let totalTradeNotional = 0;

  const rowsHtml = ALL_ASSETS.map((t) => {
    const info = live.details[t];
    const w = blended[t];
    const targetDollars = portVal * w;
    const rawShares = info.last_price > 0 ? targetDollars / info.last_price : 0;
    const targetShares = whole ? Math.floor(rawShares) : Math.round(rawShares * 100) / 100;
    const actualDollars = targetShares * info.last_price;
    totalAllocated += actualDollars;

    const held = Number(currentSharesHeld[t]) || 0;
    const deltaShares = whole ? targetShares - Math.round(held) : Math.round((targetShares - held) * 100) / 100;
    const deltaDollars = deltaShares * info.last_price;
    totalTradeNotional += Math.abs(deltaDollars);

    let actionHtml = `<span class="badge b-neutral">HOLD</span>`;
    if (deltaShares > 0.009) {
      actionHtml = `<span class="badge b-up">BUY +${whole ? deltaShares : deltaShares.toFixed(2)}</span>`;
    } else if (deltaShares < -0.009) {
      actionHtml = `<span class="badge b-dn">SELL ${whole ? deltaShares : deltaShares.toFixed(2)}</span>`;
    }

    const sc = info.trend_score;
    const scCls = sc === "3/3" ? "b-up" : sc === "0/3" ? "b-dn" : sc === "Cash Reserve" ? "b-neutral" : "b-mid";

    return `<tr>
      <td><strong>${t}</strong> <span class="muted" style="font-size:11.5px">${ETF_LABELS[t]}</span></td>
      <td>${usd(info.last_price)}</td>
      <td><span class="badge ${scCls}">${sc}</span></td>
      <td><strong>${pct(w, 1)}</strong></td>
      <td>${usd(targetDollars)}</td>
      <td><strong>${whole ? targetShares : targetShares.toFixed(2)}</strong></td>
      <td><input type="number" class="share-input" data-ticker="${t}" min="0" step="${whole ? 1 : 0.1}" value="${held}" /></td>
      <td>${actionHtml}</td>
      <td class="${deltaDollars > 0 ? "pos" : deltaDollars < 0 ? "neg" : "muted"}">${deltaDollars >= 0 ? "+" : ""}${usd(deltaDollars)}</td>
    </tr>`;
  }).join("");

  document.getElementById("calcTable").innerHTML =
    "<thead><tr><th>ETF</th><th>Price</th><th>Trend</th><th>Target %</th><th>Target $</th><th>Target Shares</th><th>Held Shares</th><th>Order</th><th>Trade $</th></tr></thead><tbody>" +
    rowsHtml +
    "</tbody>";

  document.querySelectorAll(".share-input").forEach((inp) => {
    inp.addEventListener("change", (e) => {
      currentSharesHeld[e.target.dataset.ticker] = Math.max(0, Number(e.target.value) || 0);
      renderCalculator();
    });
  });

  const leftoverCash = Math.max(0, portVal - totalAllocated);
  const estSlippage = totalTradeNotional * 0.001;
  document.getElementById("calcSummary").innerHTML = `
    <div>Invested Value: <strong>${usd(totalAllocated)}</strong></div>
    <div>Unallocated Cash Remainder: <strong>${usd(leftoverCash)}</strong></div>
    <div>Total Trade Volume: <strong>${usd(totalTradeNotional)}</strong></div>
    <div>Est. Friction @ 10 bps: <strong>${usd(estSlippage)}</strong></div>
  `;

  // Multi-horizon detail table
  const tRows = RISKY_ASSETS.map((t) => {
    const info = live.details[t];
    const h = info.horizons;
    const fmtH = (obj) =>
      `<span class="${obj.trend_up ? "pos" : "neg"}">${spct(obj.asset_ret, 1)}</span> <span class="muted" style="font-size:11px">(${spct(obj.excess_vs_cash, 1)} vs SHY)</span>`;
    return `<tr>
      <td><strong>${t}</strong> <span class="muted">${ETF_LABELS[t]}</span></td>
      <td>${pct(info.vol_60d, 1)}</td>
      <td>${fmtH(h["3M"])}</td>
      <td>${fmtH(h["6M"])}</td>
      <td>${fmtH(h["12M"])}</td>
      <td><span class="badge ${info.trend_score === "3/3" ? "b-up" : info.trend_score === "0/3" ? "b-dn" : "b-mid"}">${info.trend_score}</span></td>
    </tr>`;
  }).join("");

  document.getElementById("trendDetailTable").innerHTML =
    "<thead><tr><th>ETF</th><th>60d Ann. Vol</th><th>3M Return (Excess)</th><th>6M Return (Excess)</th><th>12M Return (Excess)</th><th>Trend Score</th></tr></thead><tbody>" +
    tRows +
    "</tbody>";
}

/* ==================== TAB 3: CLIENT-SIDE BACKTEST SIMULATOR ==================== */

function getRebalIndices(dates, freq) {
  const rebal = new Set();
  if (freq === "monthly") {
    for (let i = 0; i < dates.length - 1; i++) {
      if (dates[i].slice(0, 7) !== dates[i + 1].slice(0, 7)) rebal.add(i);
    }
    rebal.add(dates.length - 1);
  } else {
    // Weekly: last trading day of each ISO week (detect gap >= 2 days or weekday decrease)
    for (let i = 0; i < dates.length - 1; i++) {
      const d1 = new Date(dates[i] + "T00:00:00Z");
      const d2 = new Date(dates[i + 1] + "T00:00:00Z");
      const dow1 = d1.getUTCDay();
      const dow2 = d2.getUTCDay();
      const diffDays = (d2 - d1) / 86400000;
      if (dow2 <= dow1 || diffDays >= 4) rebal.add(i);
    }
  }
  return rebal;
}

function runClientSimulation() {
  if (!PRICES) return;
  const t0 = performance.now();

  const targetVol = Number(document.getElementById("simTargetVol").value) / 100;
  const coreSpy = Number(document.getElementById("simCoreSpy").value) / 100;
  const volWin = Number(document.getElementById("simVolWin").value);
  const costBps = Number(document.getElementById("simCost").value);
  const deadband = Number(document.getElementById("simDeadband").value) / 100;
  const freq = document.getElementById("simFreq").value;

  document.getElementById("simTargetVolVal").textContent = `${Math.round(targetVol * 100)}%`;
  document.getElementById("simCoreSpyVal").textContent = `${Math.round(coreSpy * 100)}%`;
  document.getElementById("simVolWinVal").textContent = `${volWin} days`;
  document.getElementById("simCostVal").textContent = `${costBps} bps`;
  document.getElementById("simDeadbandVal").textContent = `${Math.round(deadband * 100)}%`;

  const dates = PRICES.dates;
  const n = dates.length;
  const px = ALL_ASSETS.map((t) => PRICES.close[t]);
  const rets = ALL_ASSETS.map((_, a) => {
    const arr = new Float64Array(n);
    for (let i = 1; i < n; i++) arr[i] = px[a][i] / px[a][i - 1] - 1;
    return arr;
  });

  const lookbacks = [63, 126, 252];
  const warmup = Math.max(252, volWin) + 3;
  const rebalSet = getRebalIndices(dates, freq);
  const costRate = costBps / 10000;

  let curW = [0, 0, 0, 0, 0, 1];
  const simRets = new Float64Array(n - warmup);
  const spyRets = new Float64Array(n - warmup);
  const cashRets = new Float64Array(n - warmup);
  const b6040Rets = new Float64Array(n - warmup);
  let totalTurn = 0;

  const meanBuf = new Float64Array(5);

  for (let i = warmup; i < n; i++) {
    let gross = 0;
    for (let a = 0; a < 6; a++) gross += curW[a] * rets[a][i];

    // Drift weights
    let sumD = 0;
    for (let a = 0; a < 6; a++) {
      curW[a] *= 1 + rets[a][i];
      sumD += curW[a];
    }
    for (let a = 0; a < 6; a++) curW[a] /= sumD;

    let txCost = 0;
    if (i === warmup || rebalSet.has(i)) {
      const sIdx = i - 1; // 1-day execution lag

      // 1. Trend scores
      const tScore = [0, 0, 0, 0, 0];
      for (const lb of lookbacks) {
        const cRet = px[5][sIdx] / px[5][sIdx - lb] - 1;
        for (let a = 0; a < 5; a++) {
          const aRet = px[a][sIdx] / px[a][sIdx - lb] - 1;
          if (aRet > cRet) tScore[a] += 1 / lookbacks.length;
        }
      }

      // 2. Trailing window means & vols
      const startW = sIdx - volWin + 1;
      for (let a = 0; a < 5; a++) {
        let s = 0;
        for (let k = startW; k <= sIdx; k++) s += rets[a][k];
        meanBuf[a] = s / volWin;
      }

      const vols = [0, 0, 0, 0, 0];
      let invSum = 0;
      for (let a = 0; a < 5; a++) {
        let ss = 0;
        const m = meanBuf[a];
        for (let k = startW; k <= sIdx; k++) {
          const d = rets[a][k] - m;
          ss += d * d;
        }
        const v = Math.sqrt((ss / (volWin - 1)) * TRADING_DAYS) || 0.15;
        vols[a] = v;
        invSum += 1 / v;
      }

      const rawW = [0, 0, 0, 0, 0];
      let grossRaw = 0;
      for (let a = 0; a < 5; a++) {
        rawW[a] = (1 / vols[a] / invSum) * tScore[a];
        grossRaw += rawW[a];
      }

      const scaled = [0, 0, 0, 0, 0];
      if (grossRaw > 1e-8) {
        // Ex-ante portfolio variance via sample covariance
        let pVar = 0;
        for (let a = 0; a < 5; a++) {
          if (rawW[a] === 0) continue;
          for (let b = a; b < 5; b++) {
            if (rawW[b] === 0) continue;
            let cov = 0;
            const ma = meanBuf[a];
            const mb = meanBuf[b];
            for (let k = startW; k <= sIdx; k++) cov += (rets[a][k] - ma) * (rets[b][k] - mb);
            cov = (cov / (volWin - 1)) * TRADING_DAYS;
            pVar += (a === b ? 1 : 2) * rawW[a] * rawW[b] * cov;
          }
        }
        const pVol = Math.sqrt(Math.max(pVar, 1e-12));
        const scale = Math.min(targetVol / pVol, 1.0 / grossRaw);
        for (let a = 0; a < 5; a++) scaled[a] = Math.min(0.45, rawW[a] * scale);
      }

      const target = [0, 0, 0, 0, 0, 0];
      let sumR = 0;
      for (let a = 0; a < 5; a++) {
        target[a] = scaled[a];
        sumR += scaled[a];
      }
      target[5] = Math.max(0, 1 - sumR);

      // Blend with core SPY overlay if selected
      if (coreSpy > 0) {
        for (let a = 0; a < 6; a++) target[a] *= 1 - coreSpy;
        target[0] += coreSpy;
      }

      let doTrade = i === warmup;
      if (!doTrade) {
        for (let a = 0; a < 5; a++) {
          if (Math.abs(target[a] - curW[a]) >= deadband) {
            doTrade = true;
            break;
          }
        }
      }

      if (doTrade) {
        const newW = [...curW];
        let rSum = 0;
        for (let a = 0; a < 5; a++) {
          if (i === warmup || Math.abs(target[a] - curW[a]) >= deadband) newW[a] = target[a];
          rSum += newW[a];
        }
        if (rSum > 1) {
          for (let a = 0; a < 5; a++) newW[a] /= rSum;
          rSum = 1;
        }
        newW[5] = Math.max(0, 1 - rSum);

        let l1 = 0;
        for (let a = 0; a < 6; a++) l1 += Math.abs(newW[a] - curW[a]);
        totalTurn += 0.5 * l1;
        txCost = l1 * costRate;
        curW = newW;
      }
    }

    const idx = i - warmup;
    simRets[idx] = (1 + gross) * (1 - txCost) - 1;
    spyRets[idx] = rets[0][i];
    cashRets[idx] = rets[5][i];
    b6040Rets[idx] = 0.6 * rets[0][i] + 0.4 * rets[2][i];
  }

  // Metrics & weekly downsampled series
  const mLen = simRets.length;
  const years = mLen / TRADING_DAYS;

  let eq = 1, eqPeak = 1, maxDD = 0;
  let spyEq = 1, spyPeak = 1;
  let bEq = 1;

  let sumEx = 0, sumR = 0, sumSpy = 0, sumR2 = 0, sumSpy2 = 0, sumRSpy = 0;
  const labels = [], sEqArr = [], spyEqArr = [], bEqArr = [], sDdArr = [], spyDdArr = [];

  for (let i = 0; i < mLen; i++) {
    const r = simRets[i];
    const sr = spyRets[i];
    eq *= 1 + r;
    if (eq > eqPeak) eqPeak = eq;
    const dd = eq / eqPeak - 1;
    if (dd < maxDD) maxDD = dd;

    spyEq *= 1 + sr;
    if (spyEq > spyPeak) spyPeak = spyEq;
    const spyDd = spyEq / spyPeak - 1;

    bEq *= 1 + b6040Rets[i];

    sumEx += r - cashRets[i];
    sumR += r;
    sumSpy += sr;
    sumR2 += r * r;
    sumSpy2 += sr * sr;
    sumRSpy += r * sr;

    if (i % 5 === 0 || i === mLen - 1) {
      labels.push(dates[i + warmup]);
      sEqArr.push(+eq.toFixed(4));
      spyEqArr.push(+spyEq.toFixed(4));
      bEqArr.push(+bEq.toFixed(4));
      sDdArr.push(+(dd * 100).toFixed(2));
      spyDdArr.push(+(spyDd * 100).toFixed(2));
    }
  }

  const cagr = Math.pow(eq, 1 / years) - 1;
  const meanR = sumR / mLen;
  const meanSpy = sumSpy / mLen;
  const varR = (sumR2 - mLen * meanR * meanR) / (mLen - 1);
  const varSpy = (sumSpy2 - mLen * meanSpy * meanSpy) / (mLen - 1);
  const covRS = (sumRSpy - mLen * meanR * meanSpy) / (mLen - 1);
  const annVol = Math.sqrt(Math.max(varR, 0) * TRADING_DAYS);
  const sharpe = annVol > 0 ? ((sumEx / mLen) / Math.sqrt(varR)) * Math.sqrt(TRADING_DAYS) : 0;
  const calmar = maxDD < 0 ? cagr / Math.abs(maxDD) : 0;
  const beta = varSpy > 0 ? covRS / varSpy : 0;
  const annTurn = totalTurn / years;

  const c = themeColors();
  document.getElementById("simKpis").innerHTML = [
    ["Simulated CAGR", pct(cagr), `Final $1 → $${eq.toFixed(2)}`, c.accent],
    ["Sharpe / Calmar", `${sharpe.toFixed(2)} / ${calmar.toFixed(2)}`, `Ann. Vol: ${pct(annVol)}`, c.green],
    ["Max Drawdown", pct(maxDD), `SPY Max DD: -55.19%`, c.amber],
    ["Beta / Turnover", `${beta.toFixed(2)} / ${(annTurn * 100).toFixed(0)}%`, `Cost: ${costBps} bps · ${freq}`, c.purple],
  ]
    .map(
      ([l, v, s, col]) =>
        `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val" style="color:${col}">${v}</div><div class="kpi-sub">${s}</div></div>`
    )
    .join("");

  const ms = (performance.now() - t0).toFixed(0);
  document.getElementById("simTimingNote").textContent =
    `Computed ${mLen.toLocaleString()} trading days in ${ms} ms (${dates[warmup]} → ${dates[n - 1]})`;

  if (CHARTS.simEq) CHARTS.simEq.destroy();
  CHARTS.simEq = new Chart(document.getElementById("simEquityChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "Your Custom Config", data: sEqArr, borderColor: c.accent, borderWidth: 2.4, pointRadius: 0 },
        { label: "Buy & Hold SPY", data: spyEqArr, borderColor: c.red, borderWidth: 1.4, pointRadius: 0 },
        { label: "60/40 (SPY/TLT)", data: bEqArr, borderColor: c.amber, borderWidth: 1.4, borderDash: [4, 3], pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 10, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
        y: { type: "logarithmic", ticks: { callback: (v) => "$" + Number(v).toFixed(1) } },
      },
    },
  });

  if (CHARTS.simDd) CHARTS.simDd.destroy();
  CHARTS.simDd = new Chart(document.getElementById("simDdChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "Your Custom Config", data: sDdArr, borderColor: c.accent, backgroundColor: c.accent + "28", fill: true, borderWidth: 1.8, pointRadius: 0 },
        { label: "Buy & Hold SPY", data: spyDdArr, borderColor: c.red, borderWidth: 1.2, pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 10, callback: function (v) { return this.getLabelForValue(v).slice(0, 4); } } },
        y: { ticks: { callback: (v) => v + "%" } },
      },
    },
  });
}

/* ==================== WIRING & BOOTSTRAP ==================== */

function bindEvents() {
  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
      if (btn.dataset.tab === "simulator" && !CHARTS.simEq) runClientSimulation();
      if (btn.dataset.tab === "stocks" && typeof window.renderStocksTab === "function") window.renderStocksTab();
      if (btn.dataset.tab === "dcf" && typeof window.runMonteCarloDCF === "function") window.runMonteCarloDCF();
      if (btn.dataset.tab === "bsmc" && typeof window.runBSMCLab === "function") window.runBSMCLab();
    });
  });

  // Log / linear scale toggle
  document.querySelectorAll("#scaleToggle .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#scaleToggle .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderEquityChart(btn.dataset.scale);
    });
  });

  // Calculator presets & inputs
  document.querySelectorAll("#modePresets .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#modePresets .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("coreSpySlider").value = btn.dataset.core;
      renderCalculator();
    });
  });

  ["portfolioValue", "coreSpySlider", "shareMode"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      if (id === "coreSpySlider") {
        const val = document.getElementById("coreSpySlider").value;
        document.querySelectorAll("#modePresets .seg-btn").forEach((b) => {
          b.classList.toggle("active", b.dataset.core === val);
        });
      }
      renderCalculator();
    });
  });

  document.getElementById("resetCurrentShares").addEventListener("click", () => {
    for (const t of ALL_ASSETS) currentSharesHeld[t] = 0;
    renderCalculator();
  });

  // Simulator controls
  ["simTargetVol", "simCoreSpy", "simVolWin", "simCost", "simDeadband", "simFreq"].forEach((id) => {
    document.getElementById(id).addEventListener("input", runClientSimulation);
  });

  document.getElementById("simReset").addEventListener("click", () => {
    document.getElementById("simTargetVol").value = 10;
    document.getElementById("simCoreSpy").value = 0;
    document.getElementById("simVolWin").value = 60;
    document.getElementById("simCost").value = 10;
    document.getElementById("simDeadband").value = 2;
    document.getElementById("simFreq").value = "monthly";
    runClientSimulation();
  });

  // Theme toggle
  const themeBtn = document.getElementById("themeToggle");
  themeBtn.addEventListener("click", () => {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    document.documentElement.setAttribute("data-theme", isLight ? "dark" : "light");
    themeBtn.textContent = isLight ? "☀ Light" : "🌙 Dark";
    renderOverview();
    if (CHARTS.simEq) runClientSimulation();
    if (document.getElementById("tab-bsmc")?.classList.contains("active") && typeof window.runBSMCLab === "function") {
      window.runBSMCLab();
    }
    if (document.getElementById("tab-stocks")?.classList.contains("active") && typeof window.renderStocksTab === "function") {
      window.renderStocksTab();
    }
    if (document.getElementById("tab-dcf")?.classList.contains("active") && typeof window.runMonteCarloDCF === "function") {
      window.runMonteCarloDCF();
    }
  });
}

async function init() {
  bindEvents();
  if (typeof window.bindBSLab === "function") window.bindBSLab();
  if (typeof window.initStocksTab === "function") window.initStocksTab();
  if (typeof window.initDcfTab === "function") window.initDcfTab();
  try {
    const [resR, pxR] = await Promise.all([
      fetch("data/results.json"),
      fetch("data/prices.json"),
    ]);
    RESULTS = await resR.json();
    PRICES = await pxR.json();
    renderOverview();
    renderCalculator();
  } catch (err) {
    document.getElementById("headerSubtitle").textContent =
      "Failed to load data files. Serve via HTTP or GitHub Pages (" + err.message + ")";
  }
}

init();
