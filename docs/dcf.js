/* Interactive Monte Carlo DCF & Reverse DCF Valuation Lab (SEC EDGAR + Custom Inputs) */

(function () {
  let DCF_DATA = null;
  const DCF_CHARTS = {};
  let dcfSeed = 1337;

  const pct = (v, d = 1) => (v * 100).toFixed(d) + "%";
  const spct = (v, d = 1) => (v >= 0 ? "+" : "") + (v * 100).toFixed(d) + "%";
  const usd = (v) =>
    "$" +
    Number(v).toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });

  function makeRng(seed) {
    let a = seed >>> 0;
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function nextNormal(rand) {
    let u = 0,
      v = 0;
    while (u <= 1e-12) u = rand();
    while (v <= 1e-12) v = rand();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  }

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

  /* Two-stage DCF: Years 1-5 at growth5y, Years 6-N fade linearly to termGrowth, then Gordon Terminal Value */
  function dcfPerShare(fcfM, cashM, debtM, sharesM, growth5y, wacc, termGrowth, years) {
    if (sharesM <= 0 || wacc <= termGrowth + 0.004) return 0;
    let pvFcf = 0;
    let cur = fcfM;
    for (let y = 1; y <= years; y++) {
      let g = growth5y;
      if (y > 5) {
        const frac = (y - 5) / Math.max(years - 5, 1);
        g = growth5y * (1 - frac) + termGrowth * frac;
      }
      cur *= 1 + g;
      pvFcf += cur / Math.pow(1 + wacc, y);
    }
    const tv = (cur * (1 + termGrowth)) / (wacc - termGrowth);
    const pvTv = tv / Math.pow(1 + wacc, years);
    const eqVal = pvFcf + pvTv + cashM - debtM;
    return Math.max(0, eqVal / sharesM);
  }

  function reverseDcfImpliedGrowth(mktPrice, fcfM, cashM, debtM, sharesM, wacc, termGrowth, years) {
    if (fcfM <= 0 || sharesM <= 0 || mktPrice <= 0 || wacc <= termGrowth + 0.004) return null;
    let lo = -0.35,
      hi = 0.7;
    for (let i = 0; i < 60; i++) {
      const mid = 0.5 * (lo + hi);
      const val = dcfPerShare(fcfM, cashM, debtM, sharesM, mid, wacc, termGrowth, years);
      if (val < mktPrice) lo = mid;
      else hi = mid;
    }
    return 0.5 * (lo + hi);
  }

  function percentile(sortedArr, p) {
    const idx = Math.min(sortedArr.length - 1, Math.max(0, Math.floor(p * sortedArr.length)));
    return sortedArr[idx];
  }

  function loadCompanyIntoInputs(ticker) {
    if (!DCF_DATA) return;
    const comp = DCF_DATA.companies.find((c) => c.ticker === ticker);
    if (!comp) return;

    document.getElementById("dcfTickerSelect").value = comp.ticker;
    document.getElementById("dcfPrice").value = comp.price.toFixed(2);
    document.getElementById("dcfFcf").value = Math.round(comp.fcf_m);
    document.getElementById("dcfCash").value = Math.round(comp.cash_m);
    document.getElementById("dcfDebt").value = Math.round(comp.debt_m);
    document.getElementById("dcfShares").value = comp.shares_m.toFixed(1);
    document.getElementById("dcfGrowth").value = (comp.suggested_growth * 100).toFixed(1);
    document.getElementById("dcfWacc").value = (comp.suggested_wacc * 100).toFixed(1);

    const warn = document.getElementById("dcfCompanyNote");
    const histTxt =
      comp.hist_fcf_cagr !== null ? `Historical FCF CAGR: ${spct(comp.hist_fcf_cagr, 1)}` : "Historical FCF CAGR: N/A";
    let extra = "";
    if (comp.is_financial) {
      extra =
        " · ⚠ Financial firm: GAAP Operating Cash Flow includes client/loan flows — override FCF with Owner Earnings or Net Income for meaningful valuation.";
    } else if (comp.capex_estimated) {
      extra = " · Note: CapEx approximated from SEC Investing Cash Outflows (editable above).";
    }
    warn.textContent = `${comp.ticker} (${comp.name} · ${comp.sector}) | SEC FY${comp.latest_fy || "—"} | CAPM Beta ${comp.beta} · 60d Vol ${pct(comp.vol_60d, 1)} | ${histTxt}${extra}`;

    runMonteCarloDCF();
  }

  function runMonteCarloDCF() {
    const elP = document.getElementById("dcfPrice");
    if (!elP) return;

    const mktPrice = Math.max(0.01, Number(elP.value) || 100);
    const fcfM = Number(document.getElementById("dcfFcf").value) || 0;
    const cashM = Number(document.getElementById("dcfCash").value) || 0;
    const debtM = Number(document.getElementById("dcfDebt").value) || 0;
    const sharesM = Math.max(0.1, Number(document.getElementById("dcfShares").value) || 100);

    const gMean = (Number(document.getElementById("dcfGrowth").value) || 8) / 100;
    const gStd = (Number(document.getElementById("dcfGrowthStd").value) || 3) / 100;
    const waccMean = (Number(document.getElementById("dcfWacc").value) || 8.5) / 100;
    const waccStd = (Number(document.getElementById("dcfWaccStd").value) || 1) / 100;
    const tgMean = (Number(document.getElementById("dcfTermG").value) || 2.5) / 100;
    const years = Number(document.getElementById("dcfYears").value) || 10;

    document.getElementById("dcfGrowthVal").textContent = `${(gMean * 100).toFixed(1)}%`;
    document.getElementById("dcfGrowthStdVal").textContent = `±${(gStd * 100).toFixed(1)}%`;
    document.getElementById("dcfWaccVal").textContent = `${(waccMean * 100).toFixed(1)}%`;
    document.getElementById("dcfWaccStdVal").textContent = `±${(waccStd * 100).toFixed(1)}%`;
    document.getElementById("dcfTermGVal").textContent = `${(tgMean * 100).toFixed(1)}%`;

    const t0 = performance.now();
    const baseFV = dcfPerShare(fcfM, cashM, debtM, sharesM, gMean, waccMean, tgMean, years);
    const impliedG = reverseDcfImpliedGrowth(mktPrice, fcfM, cashM, debtM, sharesM, waccMean, tgMean, years);

    // Run 10,000 Monte Carlo DCF trials
    const N = 10000;
    const rand = makeRng(dcfSeed);
    const vals = new Float64Array(N);
    let underValCount = 0;

    for (let i = 0; i < N; i++) {
      const g = Math.max(-0.25, Math.min(0.45, gMean + gStd * nextNormal(rand)));
      const tg = Math.max(0.0, Math.min(0.045, tgMean + 0.004 * nextNormal(rand)));
      const w = Math.max(tg + 0.012, Math.min(0.22, waccMean + waccStd * nextNormal(rand)));
      const fv = dcfPerShare(fcfM, cashM, debtM, sharesM, g, w, tg, years);
      vals[i] = fv;
      if (fv > mktPrice) underValCount++;
    }

    const sorted = Array.from(vals).sort((a, b) => a - b);
    const p10 = percentile(sorted, 0.1);
    const p25 = percentile(sorted, 0.25);
    const p50 = percentile(sorted, 0.5);
    const p75 = percentile(sorted, 0.75);
    const p90 = percentile(sorted, 0.9);
    const probUnder = underValCount / N;
    const upsideP50 = p50 / mktPrice - 1;
    const mosP25 = p25 / mktPrice - 1;

    const c = getTheme();
    document.getElementById("dcfKpis").innerHTML = [
      [
        "Median Intrinsic Value (P50)",
        usd(p50),
        `vs ${usd(mktPrice)}: ${spct(upsideP50, 1)} · Base Det: ${usd(baseFV)}`,
        upsideP50 >= 0 ? c.green : c.red,
      ],
      [
        "Conservative Buy Zone (P25)",
        usd(p25),
        `P10: ${usd(p10)} · P75: ${usd(p75)} (${spct(mosP25, 1)})`,
        p25 >= mktPrice ? c.green : c.amber,
      ],
      [
        "Prob. Undervalued P(V > Mkt)",
        pct(probUnder, 1),
        `${underValCount.toLocaleString()} / ${N.toLocaleString()} scenarios > ${usd(mktPrice)}`,
        probUnder >= 0.6 ? c.green : probUnder >= 0.4 ? c.amber : c.red,
      ],
      [
        "Reverse DCF (Implied 5Y Growth)",
        impliedG !== null ? spct(impliedG, 1) + "/yr" : "N/A",
        `Required @ ${(waccMean * 100).toFixed(1)}% WACC to justify ${usd(mktPrice)}`,
        c.accent,
      ],
    ]
      .map(
        ([l, v, s, col]) =>
          `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val" style="color:${col}">${v}</div><div class="kpi-sub">${s}</div></div>`
      )
      .join("");

    // 1. Histogram of 10,000 Intrinsic Values (clipped to P02..P98 so extreme tails don't squash bars)
    const loClip = percentile(sorted, 0.02);
    const hiClip = Math.max(percentile(sorted, 0.98), mktPrice * 1.15, loClip + 10);
    const nBins = 30;
    const binW = (hiClip - loClip) / nBins;
    const counts = new Array(nBins).fill(0);
    const centers = [];
    for (let b = 0; b < nBins; b++) centers.push(loClip + (b + 0.5) * binW);
    for (let i = 0; i < N; i++) {
      const v = vals[i];
      if (v < loClip || v > hiClip) continue;
      let idx = Math.floor((v - loClip) / binW);
      if (idx >= nBins) idx = nBins - 1;
      if (idx < 0) idx = 0;
      counts[idx]++;
    }

    Chart.defaults.color = c.muted;
    Chart.defaults.borderColor = c.border;

    if (DCF_CHARTS.hist) DCF_CHARTS.hist.destroy();
    DCF_CHARTS.hist = new Chart(document.getElementById("dcfHistChart"), {
      type: "bar",
      data: {
        labels: centers.map((v) => "$" + v.toFixed(0)),
        datasets: [
          {
            label: "Simulated Fair Values (Green > Market Price)",
            data: counts,
            backgroundColor: centers.map((v) => (v >= mktPrice ? c.green + "bf" : c.red + "ad")),
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: {
          x: { ticks: { maxTicksLimit: 9 } },
          y: { title: { display: true, text: "Simulations" } },
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              title: (items) => `Fair Value ≈ ${items[0].label} (Market: ${usd(mktPrice)})`,
              label: (it) => `${it.raw} scenarios (${((it.raw / N) * 100).toFixed(1)}%)`,
            },
          },
        },
      },
    });

    // 2. Projected Annual FCF vs Discounted PV Chart
    const yrLabels = [];
    const nomFcf = [];
    const pvFcfArr = [];
    let curF = fcfM;
    let sumPvFcf = 0;
    for (let y = 1; y <= years; y++) {
      let g = gMean;
      if (y > 5) {
        const frac = (y - 5) / Math.max(years - 5, 1);
        g = gMean * (1 - frac) + tgMean * frac;
      }
      curF *= 1 + g;
      const pv = curF / Math.pow(1 + waccMean, y);
      sumPvFcf += pv;
      yrLabels.push(`Yr ${y}`);
      nomFcf.push(+(curF / 1000).toFixed(2));
      pvFcfArr.push(+(pv / 1000).toFixed(2));
    }
    const pvTv =
      waccMean > tgMean + 0.004
        ? ((curF * (1 + tgMean)) / (waccMean - tgMean)) / Math.pow(1 + waccMean, years)
        : 0;
    const tvShare = sumPvFcf + pvTv > 0 ? pvTv / (sumPvFcf + pvTv) : 0;
    document.getElementById("dcfTvNote").textContent =
      `PV of Explicit FCF: $${(sumPvFcf / 1000).toFixed(1)}B (${pct(1 - tvShare, 0)}) · PV of Terminal Value: $${(pvTv / 1000).toFixed(1)}B (${pct(tvShare, 0)}) · Net Cash: $${((cashM - debtM) / 1000).toFixed(1)}B · Computed 10,000 trials in ${(performance.now() - t0).toFixed(0)} ms`;

    if (DCF_CHARTS.fcf) DCF_CHARTS.fcf.destroy();
    DCF_CHARTS.fcf = new Chart(document.getElementById("dcfFcfChart"), {
      type: "bar",
      data: {
        labels: yrLabels,
        datasets: [
          { label: "Projected Nominal FCF ($B)", data: nomFcf, backgroundColor: c.accent + "75", borderRadius: 4 },
          { label: "Discounted PV of FCF ($B)", data: pvFcfArr, backgroundColor: c.purple + "cc", borderRadius: 4 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: { y: { ticks: { callback: (v) => "$" + v + "B" } } },
      },
    });

    // 3. 5x5 Sensitivity Matrix (WACC x Terminal Growth)
    const wSteps = [-0.015, -0.0075, 0, 0.0075, 0.015].map((d) => Math.max(0.04, waccMean + d));
    const tgSteps = [-0.01, -0.005, 0, 0.005, 0.01].map((d) => Math.max(0.005, tgMean + d));

    let matHtml =
      `<thead><tr><th>WACC \\ Term. g</th>` +
      tgSteps.map((tg) => `<th>${(tg * 100).toFixed(1)}%</th>`).join("") +
      `</tr></thead><tbody>`;
    for (const w of wSteps) {
      const isCenterW = Math.abs(w - waccMean) < 1e-4;
      matHtml += `<tr><td><strong>${(w * 100).toFixed(2)}%</strong></td>`;
      for (const tg of tgSteps) {
        const isCenter = isCenterW && Math.abs(tg - tgMean) < 1e-4;
        const v = dcfPerShare(fcfM, cashM, debtM, sharesM, gMean, w, tg, years);
        const up = v / mktPrice - 1;
        const cls = up >= 0.15 ? "pos" : up <= -0.15 ? "neg" : "";
        const bg = isCenter ? "outline: 2px solid var(--accent); font-weight: 700;" : "";
        matHtml += `<td class="${cls}" style="${bg}">${usd(v)}<div style="font-size:10px;opacity:0.75">${spct(up, 0)}</div></td>`;
      }
      matHtml += `</tr>`;
    }
    matHtml += `</tbody>`;
    document.getElementById("dcfMatrixTable").innerHTML = matHtml;
  }

  function renderDcfScreener() {
    if (!DCF_DATA) return;
    const rows = DCF_DATA.companies
      .filter((c) => !c.is_financial && c.fcf_m > 0 && c.shares_m > 0)
      .sort((a, b) => (a.implied_growth ?? 99) - (b.implied_growth ?? 99));

    document.getElementById("dcfScreenerTable").innerHTML =
      "<thead><tr><th>Ticker</th><th>Sector</th><th>Price</th><th>SEC FCF ($B)</th><th>FCF Yield</th><th>CAPM WACC</th><th>Market-Implied Growth</th><th>Base DCF FV</th><th>Upside</th></tr></thead><tbody>" +
      rows
        .map((r) => {
          const up = r.upside_pct ?? 0;
          const ig = r.implied_growth !== null ? spct(r.implied_growth, 1) : "N/A";
          return `<tr class="dcf-row" data-ticker="${r.ticker}" style="cursor:pointer">
            <td><strong>${r.ticker}</strong> <span class="muted" style="font-size:11px">${r.name}</span></td>
            <td>${r.sector}</td>
            <td>${usd(r.price)}</td>
            <td>$${(r.fcf_m / 1000).toFixed(2)}B</td>
            <td>${pct(r.fcf_yield, 1)}</td>
            <td>${pct(r.suggested_wacc, 1)}</td>
            <td><strong>${ig}</strong></td>
            <td>${usd(r.base_fair_value)}</td>
            <td class="${up >= 0 ? "pos" : "neg"}"><strong>${spct(up, 1)}</strong></td>
          </tr>`;
        })
        .join("") +
      "</tbody>";

    document.querySelectorAll(".dcf-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        loadCompanyIntoInputs(tr.dataset.ticker);
        document.getElementById("tab-dcf").scrollIntoView({ behavior: "smooth" });
      });
    });
  }

  async function initDcfTab() {
    const inputs = [
      "dcfPrice",
      "dcfFcf",
      "dcfCash",
      "dcfDebt",
      "dcfShares",
      "dcfGrowth",
      "dcfGrowthStd",
      "dcfWacc",
      "dcfWaccStd",
      "dcfTermG",
      "dcfYears",
    ];
    inputs.forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", runMonteCarloDCF);
    });

    const sel = document.getElementById("dcfTickerSelect");
    if (sel) sel.addEventListener("change", (e) => loadCompanyIntoInputs(e.target.value));

    const resim = document.getElementById("dcfResim");
    if (resim) {
      resim.addEventListener("click", () => {
        dcfSeed = (dcfSeed + 4999) >>> 0;
        runMonteCarloDCF();
      });
    }

    try {
      const r = await fetch("data/dcf.json");
      DCF_DATA = await r.json();
      if (sel) {
        sel.innerHTML = DCF_DATA.companies
          .map((c) => `<option value="${c.ticker}">${c.ticker} — ${c.name} ($${c.price.toFixed(2)})</option>`)
          .join("");
      }
      renderDcfScreener();
      loadCompanyIntoInputs("AAPL");
    } catch (err) {
      console.error("Failed to load dcf.json:", err);
    }
  }

  window.initDcfTab = initDcfTab;
  window.runMonteCarloDCF = runMonteCarloDCF;
})();
