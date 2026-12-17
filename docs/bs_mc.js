/* Interactive Black-Scholes, Greeks, Implied Vol & Monte Carlo Options Lab */

(function () {
  const BS_CHARTS = {};
  let mcSeed = 42;

  /* Fast high-precision erf approximation (Abramowitz & Stegun 7.1.26, max err 1.5e-7) */
  function erf(x) {
    const sign = x >= 0 ? 1 : -1;
    const ax = Math.abs(x);
    const t = 1 / (1 + 0.3275911 * ax);
    const y =
      1 -
      (((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
        t) *
        Math.exp(-ax * ax);
    return sign * y;
  }

  const normCdf = (x) => 0.5 * (1 + erf(x / Math.SQRT2));
  const normPdf = (x) => Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);

  /* Mulberry32 deterministic PRNG + Box-Muller standard normals */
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

  function blackScholes(S, K, T, r, sigma, type) {
    const isCall = type === "call";
    if (T <= 0 || sigma <= 0) {
      const intrinsic = isCall ? Math.max(S - K, 0) : Math.max(K - S, 0);
      const delta = isCall ? (S > K ? 1 : 0) : S < K ? -1 : 0;
      return { price: intrinsic, delta, gamma: 0, vega: 0, theta: 0, rho: 0, d1: 0, d2: 0 };
    }
    const sqrtT = Math.sqrt(T);
    const d1 = (Math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrtT);
    const d2 = d1 - sigma * sqrtT;
    const nd1 = normCdf(d1);
    const nd2 = normCdf(d2);
    const nmd1 = normCdf(-d1);
    const nmd2 = normCdf(-d2);
    const pdf1 = normPdf(d1);
    const disc = Math.exp(-r * T);

    let price, delta, thetaAnn, rhoAnn;
    if (isCall) {
      price = S * nd1 - K * disc * nd2;
      delta = nd1;
      thetaAnn = -(S * pdf1 * sigma) / (2 * sqrtT) - r * K * disc * nd2;
      rhoAnn = K * T * disc * nd2;
    } else {
      price = K * disc * nmd2 - S * nmd1;
      delta = nd1 - 1;
      thetaAnn = -(S * pdf1 * sigma) / (2 * sqrtT) + r * K * disc * nmd2;
      rhoAnn = -K * T * disc * nmd2;
    }
    const gamma = pdf1 / (S * sigma * sqrtT);
    const vegaAnn = S * pdf1 * sqrtT;

    return {
      price,
      delta,
      gamma,
      vega: vegaAnn * 0.01,
      theta: thetaAnn / 365,
      rho: rhoAnn * 0.01,
      d1,
      d2,
    };
  }

  function impliedVol(mktPrice, S, K, T, r, type) {
    const disc = Math.exp(-r * T);
    const intr = type === "call" ? Math.max(S - K * disc, 0) : Math.max(K * disc - S, 0);
    if (!Number.isFinite(mktPrice) || mktPrice <= intr + 1e-6 || T <= 0) return null;
    let lo = 1e-4,
      hi = 5.0,
      sig = 0.25;
    for (let i = 0; i < 80; i++) {
      const res = blackScholes(S, K, T, r, sig, type);
      const diff = res.price - mktPrice;
      if (Math.abs(diff) < 1e-6) return sig;
      if (diff > 0) hi = sig;
      else lo = sig;
      const vegaFull = res.vega * 100;
      if (vegaFull > 1e-8) {
        const cand = sig - diff / vegaFull;
        if (cand > lo && cand < hi) {
          sig = cand;
          continue;
        }
      }
      sig = 0.5 * (lo + hi);
    }
    return sig;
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

  function runBSMCLab() {
    const elS = document.getElementById("bsSpot");
    if (!elS) return;

    const S = Math.max(1, Number(elS.value) || 100);
    const K = Math.max(1, Number(document.getElementById("bsStrike").value) || 100);
    const sigma = Math.max(0.01, (Number(document.getElementById("bsVol").value) || 30) / 100);
    const r = (Number(document.getElementById("bsRate").value) || 5) / 100;
    const T = Math.max(0.02, Number(document.getElementById("bsTime").value) || 1.0);
    const type = document.getElementById("bsType").value;
    const nPaths = Number(document.getElementById("bsPaths").value) || 10000;
    const mktPrice = Number(document.getElementById("bsMarketPrice").value);
    const hedgeSteps = Number(document.getElementById("bsHedgeSteps").value) || 52;

    document.getElementById("bsVolVal").textContent = `${(sigma * 100).toFixed(0)}%`;
    document.getElementById("bsRateVal").textContent = `${(r * 100).toFixed(1)}%`;
    document.getElementById("bsTimeVal").textContent = `${T.toFixed(2)} yr`;
    document.getElementById("bsPathsVal").textContent = nPaths.toLocaleString();

    const t0 = performance.now();
    const bs = blackScholes(S, K, T, r, sigma, type);
    const iv = impliedVol(mktPrice, S, K, T, r, type);
    const edge = Number.isFinite(mktPrice) && mktPrice > 0 ? bs.price - mktPrice : 0;

    // 1. Monte Carlo European Pricing (antithetic variates) + convergence curve
    const rand = makeRng(mcSeed);
    const disc = Math.exp(-r * T);
    const driftT = (r - 0.5 * sigma * sigma) * T;
    const diffT = sigma * Math.sqrt(T);
    const isCall = type === "call";

    const half = Math.floor(nPaths / 2);
    let sumP = 0,
      sumP2 = 0;
    const convLabels = [];
    const convMean = [];
    const convHi = [];
    const convLo = [];
    const checkpoints = new Set();
    for (let k = 1; k <= 40; k++) {
      checkpoints.add(Math.max(10, Math.round(Math.pow(nPaths, k / 40))));
    }
    checkpoints.add(half * 2);

    let count = 0;
    for (let i = 0; i < half; i++) {
      const z = nextNormal(rand);
      const st1 = S * Math.exp(driftT + diffT * z);
      const st2 = S * Math.exp(driftT - diffT * z);
      const p1 = disc * (isCall ? Math.max(st1 - K, 0) : Math.max(K - st1, 0));
      const p2 = disc * (isCall ? Math.max(st2 - K, 0) : Math.max(K - st2, 0));
      sumP += p1 + p2;
      sumP2 += p1 * p1 + p2 * p2;
      count += 2;
      if (checkpoints.has(count)) {
        const mean = sumP / count;
        const v = Math.max(0, (sumP2 - count * mean * mean) / (count - 1));
        const se = Math.sqrt(v / count);
        convLabels.push(count);
        convMean.push(+mean.toFixed(4));
        convHi.push(+(mean + 1.96 * se).toFixed(4));
        convLo.push(+(mean - 1.96 * se).toFixed(4));
      }
    }

    const mcPrice = sumP / count;
    const mcVar = Math.max(0, (sumP2 - count * mcPrice * mcPrice) / (count - 1));
    const mcSe = Math.sqrt(mcVar / count);

    // 2. GBM Sample Paths (35 paths, 60 steps)
    const pathSteps = 60;
    const nSamplePaths = 35;
    const dtP = T / pathSteps;
    const driftStep = (r - 0.5 * sigma * sigma) * dtP;
    const volStep = sigma * Math.sqrt(dtP);
    const pathLabels = [];
    for (let s = 0; s <= pathSteps; s++) pathLabels.push(((s / pathSteps) * T).toFixed(2) + "y");

    const samplePaths = [];
    const avgPath = new Float64Array(pathSteps + 1);
    for (let p = 0; p < nSamplePaths; p++) {
      const arr = new Array(pathSteps + 1);
      let spot = S;
      arr[0] = spot;
      avgPath[0] += spot;
      for (let s = 1; s <= pathSteps; s++) {
        spot *= Math.exp(driftStep + volStep * nextNormal(rand));
        arr[s] = +spot.toFixed(2);
        avgPath[s] += spot;
      }
      samplePaths.push(arr);
    }
    const meanPathArr = Array.from(avgPath, (v) => +(v / nSamplePaths).toFixed(2));
    const strikeLine = new Array(pathSteps + 1).fill(K);

    // 3. Discrete Delta-Hedging Statistical Edge Sim (300 trades)
    const nTrades = 300;
    const dtH = T / hedgeSteps;
    const sqrtDtH = Math.sqrt(dtH);
    const driftH = (r - 0.5 * sigma * sigma) * dtH;
    const costRate = 0.0002; // 2 bps stock hedge cost
    const buyPrice = Number.isFinite(mktPrice) && mktPrice > 0 ? mktPrice : bs.price;
    const pnls = new Float64Array(nTrades);
    let sumH = 0,
      wins = 0;

    for (let j = 0; j < nTrades; j++) {
      let spot = S;
      let delta = bs.delta;
      let cash = -buyPrice + delta * spot - Math.abs(delta) * spot * costRate;
      for (let st = 1; st <= hedgeSteps; st++) {
        cash *= Math.exp(r * dtH);
        spot *= Math.exp(driftH + sigma * sqrtDtH * nextNormal(rand));
        const tau = Math.max(T - st * dtH, 0);
        if (st < hedgeSteps) {
          const nd = blackScholes(spot, K, tau, r, sigma, type).delta;
          const dd = nd - delta;
          cash += dd * spot - Math.abs(dd) * spot * costRate;
          delta = nd;
        }
      }
      const pay = isCall ? Math.max(spot - K, 0) : Math.max(K - spot, 0);
      const pnl = pay + cash - delta * spot;
      pnls[j] = pnl;
      sumH += pnl;
      if (pnl > 0) wins++;
    }
    const meanHedgePnl = sumH / nTrades;
    let varH = 0;
    for (let j = 0; j < nTrades; j++) {
      const d = pnls[j] - meanHedgePnl;
      varH += d * d;
    }
    const stdHedgePnl = Math.sqrt(varH / (nTrades - 1));

    // Build histogram for hedge P&L
    let minP = Infinity,
      maxP = -Infinity;
    for (let j = 0; j < nTrades; j++) {
      if (pnls[j] < minP) minP = pnls[j];
      if (pnls[j] > maxP) maxP = pnls[j];
    }
    const nBins = 22;
    const span = Math.max(maxP - minP, 0.5);
    const binW = span / nBins;
    const bins = new Array(nBins).fill(0);
    const binCenters = [];
    for (let b = 0; b < nBins; b++) binCenters.push(+(minP + (b + 0.5) * binW).toFixed(2));
    for (let j = 0; j < nTrades; j++) {
      let idx = Math.floor((pnls[j] - minP) / binW);
      if (idx >= nBins) idx = nBins - 1;
      if (idx < 0) idx = 0;
      bins[idx]++;
    }

    // 4. Payoff & BS Price Profile across Spot [0.5K .. 1.5K]
    const profSpots = [],
      profBS = [],
      profIntr = [],
      profDelta = [];
    for (let step = 0; step <= 40; step++) {
      const sp = K * (0.5 + (step / 40) * 1.0);
      const rSp = blackScholes(sp, K, T, r, sigma, type);
      profSpots.push("$" + sp.toFixed(0));
      profBS.push(+rSp.price.toFixed(3));
      profIntr.push(+(isCall ? Math.max(sp - K, 0) : Math.max(K - sp, 0)).toFixed(3));
      profDelta.push(+rSp.delta.toFixed(3));
    }

    // Render KPIs & Greeks
    const c = getTheme();
    const mcErr = mcPrice - bs.price;
    const edgeColor = edge > 0.005 ? c.green : edge < -0.005 ? c.red : c.muted;

    document.getElementById("bsKpis").innerHTML = [
      [
        `Black-Scholes ${isCall ? "Call" : "Put"}`,
        `$${bs.price.toFixed(4)}`,
        `d₁ = ${bs.d1.toFixed(3)} · d₂ = ${bs.d2.toFixed(3)}`,
        c.accent,
      ],
      [
        `Monte Carlo (${count.toLocaleString()})`,
        `$${mcPrice.toFixed(4)}`,
        `±$${(1.96 * mcSe).toFixed(3)} (95% CI) · err ${mcErr >= 0 ? "+" : ""}$${mcErr.toFixed(3)}`,
        c.purple,
      ],
      [
        "Implied Vol & Edge",
        iv !== null ? `${(iv * 100).toFixed(2)}%` : "N/A",
        `Edge vs $${buyPrice.toFixed(2)}: ${edge >= 0 ? "+" : ""}$${edge.toFixed(3)}/sh`,
        edgeColor,
      ],
      [
        `Delta-Hedge P&L (${nTrades}×)`,
        `${meanHedgePnl >= 0 ? "+" : ""}$${meanHedgePnl.toFixed(3)}`,
        `Std $${stdHedgePnl.toFixed(2)} · Win rate ${((wins / nTrades) * 100).toFixed(1)}%`,
        meanHedgePnl >= 0 ? c.green : c.red,
      ],
    ]
      .map(
        ([l, v, s, col]) =>
          `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val" style="color:${col}">${v}</div><div class="kpi-sub">${s}</div></div>`
      )
      .join("");

    document.getElementById("greeksBar").innerHTML = [
      ["Delta (Δ)", bs.delta.toFixed(4), "∂V / ∂S (hedge ratio)"],
      ["Gamma (Γ)", bs.gamma.toFixed(5), "∂²V / ∂S² (convexity)"],
      ["Vega (ν)", `$${bs.vega.toFixed(4)}`, "per +1% volatility"],
      ["Theta (Θ)", `$${bs.theta.toFixed(4)}`, "time decay / day"],
      ["Rho (ρ)", `$${bs.rho.toFixed(4)}`, "per +1% interest rate"],
    ]
      .map(
        ([name, val, sub]) =>
          `<div class="greek-pill"><span class="g-name">${name}</span><strong class="g-val">${val}</strong><span class="g-sub">${sub}</span></div>`
      )
      .join("");

    const ms = (performance.now() - t0).toFixed(0);
    document.getElementById("bsPerfNote").textContent =
      `Priced ${count.toLocaleString()} antithetic GBM paths + ${nTrades} discrete delta-hedged trades (${hedgeSteps} rehedges/yr) in ${ms} ms`;

    // Render Charts
    Chart.defaults.color = c.muted;
    Chart.defaults.borderColor = c.border;

    // Chart 1: GBM Paths
    if (BS_CHARTS.paths) BS_CHARTS.paths.destroy();
    const pathDatasets = samplePaths.map((arr) => ({
      data: arr,
      borderColor: c.accent + "38",
      borderWidth: 1,
      pointRadius: 0,
      fill: false,
      label: "",
    }));
    pathDatasets.push(
      { label: "Sample Mean Path", data: meanPathArr, borderColor: c.green, borderWidth: 2.3, pointRadius: 0 },
      { label: `Strike K ($${K})`, data: strikeLine, borderColor: c.amber, borderWidth: 1.6, borderDash: [5, 4], pointRadius: 0 }
    );
    BS_CHARTS.paths = new Chart(document.getElementById("bsPathsChart"), {
      type: "line",
      data: { labels: pathLabels, datasets: pathDatasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: {
          x: { ticks: { maxTicksLimit: 7 } },
          y: { ticks: { callback: (v) => "$" + Number(v).toFixed(0) } },
        },
        plugins: {
          legend: {
            labels: {
              filter: (item) => item.text !== "",
              boxWidth: 12,
            },
          },
          tooltip: { enabled: false },
        },
      },
    });

    // Chart 2: MC Convergence
    if (BS_CHARTS.conv) BS_CHARTS.conv.destroy();
    BS_CHARTS.conv = new Chart(document.getElementById("bsConvChart"), {
      type: "line",
      data: {
        labels: convLabels.map((n) => (n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n))),
        datasets: [
          { label: "95% CI Upper", data: convHi, borderColor: "transparent", backgroundColor: c.purple + "25", fill: "+1", pointRadius: 0 },
          { label: "95% CI Lower", data: convLo, borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "Monte Carlo Mean", data: convMean, borderColor: c.purple, borderWidth: 2.2, pointRadius: 0 },
          {
            label: `Exact Black-Scholes ($${bs.price.toFixed(2)})`,
            data: convLabels.map(() => +bs.price.toFixed(4)),
            borderColor: c.green,
            borderWidth: 1.8,
            borderDash: [5, 4],
            pointRadius: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: {
          x: { ticks: { maxTicksLimit: 8 } },
          y: { ticks: { callback: (v) => "$" + Number(v).toFixed(2) } },
        },
        plugins: {
          legend: {
            labels: {
              filter: (item) => !item.text.includes("Lower"),
              boxWidth: 12,
            },
          },
        },
      },
    });

    // Chart 3: Payoff & Price Profile
    if (BS_CHARTS.profile) BS_CHARTS.profile.destroy();
    BS_CHARTS.profile = new Chart(document.getElementById("bsProfileChart"), {
      type: "line",
      data: {
        labels: profSpots,
        datasets: [
          { label: "BS Fair Value Today", data: profBS, borderColor: c.accent, borderWidth: 2.3, pointRadius: 0, yAxisID: "y" },
          { label: "Payoff at Expiry", data: profIntr, borderColor: c.amber, borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0, yAxisID: "y" },
          { label: "Delta (Δ)", data: profDelta, borderColor: c.green, borderWidth: 1.6, pointRadius: 0, yAxisID: "y1" },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ticks: { maxTicksLimit: 9 } },
          y: { position: "left", ticks: { callback: (v) => "$" + Number(v).toFixed(0) } },
          y1: { position: "right", min: isCall ? 0 : -1, max: isCall ? 1 : 0, grid: { drawOnChartArea: false } },
        },
      },
    });

    // Chart 4: Delta-Hedging P&L Histogram
    if (BS_CHARTS.hedge) BS_CHARTS.hedge.destroy();
    BS_CHARTS.hedge = new Chart(document.getElementById("bsHedgeChart"), {
      type: "bar",
      data: {
        labels: binCenters.map((v) => (v >= 0 ? `+$${v.toFixed(1)}` : `-$${Math.abs(v).toFixed(1)}`)),
        datasets: [
          {
            label: "Trades in P&L Bin",
            data: bins,
            backgroundColor: binCenters.map((v) => (v >= 0 ? c.green + "bb" : c.red + "bb")),
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: {
          x: { ticks: { maxTicksLimit: 8 } },
          y: { title: { display: true, text: "Trades" } },
        },
        plugins: { legend: { display: false } },
      },
    });
  }

  function bindBSLab() {
    const ids = ["bsSpot", "bsStrike", "bsVol", "bsRate", "bsTime", "bsType", "bsPaths", "bsMarketPrice", "bsHedgeSteps"];
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", runBSMCLab);
    });

    const resim = document.getElementById("bsResim");
    if (resim) {
      resim.addEventListener("click", () => {
        mcSeed = (mcSeed + 7919) >>> 0;
        runBSMCLab();
      });
    }

    document.querySelectorAll("#bsPresets .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#bsPresets .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const p = btn.dataset.preset;
        if (p === "lec23") {
          document.getElementById("bsSpot").value = 100;
          document.getElementById("bsStrike").value = 100;
          document.getElementById("bsVol").value = 30;
          document.getElementById("bsRate").value = 5;
          document.getElementById("bsTime").value = 1.0;
          document.getElementById("bsType").value = "call";
          document.getElementById("bsMarketPrice").value = 14.1;
        } else if (p === "otm_call") {
          document.getElementById("bsSpot").value = 100;
          document.getElementById("bsStrike").value = 115;
          document.getElementById("bsVol").value = 25;
          document.getElementById("bsRate").value = 4.5;
          document.getElementById("bsTime").value = 0.5;
          document.getElementById("bsType").value = "call";
          document.getElementById("bsMarketPrice").value = 2.6;
        } else if (p === "prot_put") {
          document.getElementById("bsSpot").value = 100;
          document.getElementById("bsStrike").value = 95;
          document.getElementById("bsVol").value = 22;
          document.getElementById("bsRate").value = 4.5;
          document.getElementById("bsTime").value = 0.5;
          document.getElementById("bsType").value = "put";
          document.getElementById("bsMarketPrice").value = 3.2;
        }
        runBSMCLab();
      });
    });
  }

  window.runBSMCLab = runBSMCLab;
  window.bindBSLab = bindBSLab;
})();
