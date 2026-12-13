/* BankLens — tableau de bord. Données : data/dashboard.json (produit par `python -m banklens run`). */
(() => {
  "use strict";

  // ---------- palette (validée daltonisme sur la surface #101726) ----------
  const C = { s1: "#338ced", s2: "#e76624", s3: "#00a888", s4: "#d28e05", s5: "#e24d8b", s6: "#0aac23", s7: "#9887ef", s8: "#eb6263",
    text: "#e8edf7", text2: "#a3aec4", text3: "#6f7b93", line: "rgba(148,163,200,0.10)", surface: "#101726",
    good: "#22c55e", warn: "#f5a524", bad: "#f2555a" };
  const SERIES = [C.s1, C.s2, C.s3, C.s4, C.s5, C.s6, C.s7, C.s8];
  const SEQ = ["#14213a", "#0f4a96", "#1b64be", "#257de0", "#519ced", "#84b9f3", "#cce3fd"];

  // ---------- formatage français ----------
  const nf = (d = 0) => new Intl.NumberFormat("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const num = (v, d = 0) => (v == null || isNaN(v) ? "—" : nf(d).format(v));
  const pct = (v, d = 1) => (v == null ? "—" : `${num(v, d)} %`);
  const eur = (v, d) => {
    if (v == null) return "—";
    const a = Math.abs(v);
    if (a >= 1e9) return `${num(v / 1e9, d ?? 2)} Md€`;
    if (a >= 1e6) return `${num(v / 1e6, d ?? 1)} M€`;
    if (a >= 1e4) return `${num(v / 1e3, d ?? 0)} k€`;
    return `${num(v, d ?? 0)} €`;
  };
  const monthLabel = (ym) => { const [y, m] = ym.split("-"); return ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."][+m - 1] + " " + y.slice(2); };
  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  const ICON = {
    ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
    warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M12 7v6M12 17v.5"/></svg>',
    bad: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M7 7l10 10M17 7 7 17"/></svg>',
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M12 11v6M12 7v.5"/></svg>',
  };
  const status = (kind, label) => `<span class="status ${kind}">${ICON[kind] || ""}${esc(label)}</span>`;

  // ---------- ECharts : thème commun ----------
  const charts = [];
  const base = () => ({
    backgroundColor: "transparent",
    textStyle: { fontFamily: "Inter, system-ui, sans-serif", color: C.text2 },
    animationDuration: 700,
    grid: { left: 8, right: 16, top: 34, bottom: 8, containLabel: true },
    tooltip: {
      backgroundColor: "rgba(10,15,28,0.96)", borderColor: "rgba(148,163,200,0.22)", borderWidth: 1, padding: [10, 12],
      textStyle: { color: C.text, fontSize: 12.5 }, extraCssText: "border-radius:10px;box-shadow:0 12px 30px rgba(0,0,0,.45);",
    },
    legend: { top: 0, left: 0, icon: "roundRect", itemWidth: 10, itemHeight: 10, itemGap: 16, textStyle: { color: C.text2, fontSize: 12 } },
  });
  const axisCat = (data, extra = {}) => ({ type: "category", data, axisLine: { lineStyle: { color: "rgba(148,163,200,0.2)" } }, axisTick: { show: false },
    axisLabel: { color: C.text3, fontSize: 11 }, ...extra });
  const axisVal = (fmt, extra = {}) => ({ type: "value", splitLine: { lineStyle: { color: C.line, type: "dashed" } }, axisLabel: { color: C.text3, fontSize: 11, formatter: fmt },
    axisLine: { show: false }, ...extra });
  const pending = {};
  function chart(id, option) {
    const node = document.getElementById(id);
    if (!node) return;
    const draw = () => {
      const c = echarts.init(node, null, { renderer: "canvas" });
      const b = base();
      if (!option.legend) b.legend = { show: false };
      for (const [k, v] of Object.entries(option)) {
        b[k] = v && typeof v === "object" && !Array.isArray(v) && b[k] && typeof b[k] === "object" && !Array.isArray(b[k]) ? { ...b[k], ...v } : v;
      }
      c.setOption(b);
      charts.push(c);
    };
    if (node.offsetParent === null) { (pending[node.closest(".page").id] ||= []).push(draw); } else draw();
  }
  window.addEventListener("resize", () => charts.forEach((c) => c.resize()));

  function spark(values, color) {
    const w = 200, h = 34, min = Math.min(...values), max = Math.max(...values), r = max - min || 1;
    const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 3 - ((v - min) / r) * (h - 6)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const id = "g" + Math.random().toString(36).slice(2, 8);
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".35"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs><path d="${d} L${w} ${h} L0 ${h}Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
  }
  function kpi({ label, value, unit, delta, deltaGoodWhenUp = true, note, series, color = C.s1, tag }) {
    let d = "";
    if (delta != null && isFinite(delta)) {
      const up = delta > 0, good = up === deltaGoodWhenUp, cls = Math.abs(delta) < 0.05 ? "flat" : good ? "up" : "down";
      d = `<span class="delta ${cls}">${up ? "▲" : "▼"} ${num(Math.abs(delta), 1)} %</span>`;
    }
    return `<div class="card kpi"><div class="kpi-l">${esc(label)}${tag ? ` <span class="tag ${tag[0]}" style="margin-left:auto">${tag[1]}</span>` : ""}</div>
      <div class="kpi-v">${value}${unit ? `<small>${unit}</small>` : ""}</div><div class="kpi-d">${d}<span>${note || ""}</span></div>${series ? spark(series, color) : ""}</div>`;
  }
  const hbar = (items, { color = C.s1, fmt = (v) => num(v), labelW = 130 } = {}) => ({
    grid: { left: 8, right: 64, top: 6, bottom: 4, containLabel: true },
    tooltip: { trigger: "item", formatter: (p) => `<b>${esc(p.name)}</b><br>${fmt(p.value)}` },
    xAxis: axisVal(null, { show: false }),
    yAxis: axisCat(items.map((d) => d.name), { inverse: true, axisLine: { show: false }, axisLabel: { color: C.text2, fontSize: 12, width: labelW, overflow: "truncate" } }),
    series: [{ type: "bar", data: items.map((d) => ({ value: d.value, itemStyle: { color: d.color || color } })), barWidth: 12,
      itemStyle: { borderRadius: [0, 4, 4, 0] }, label: { show: true, position: "right", color: C.text2, fontSize: 11.5, formatter: (p) => fmt(p.value) } }],
  });

  // ---------- navigation ----------
  const PAGES = {
    overview: ["Banque de détail · direction", "Vue d'<em>ensemble</em>"],
    clients: ["Analyse client · data science", "Clients &amp; <em>attrition</em>"],
    fraud: ["Monétique · data science", "Fraude <em>carte</em>"],
    credit: ["Risque · data science", "Risque de <em>crédit</em>"],
    platform: ["Data engineering", "Plateforme <em>data</em>"],
    mlops: ["Industrialisation", "Modèles &amp; <em>MLOps</em>"],
  };
  function show(page) {
    if (!PAGES[page]) page = "overview";
    document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
    document.querySelectorAll(".nav a[data-page]").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
    $("#kicker").textContent = PAGES[page][0].replace("&amp;", "&");
    $("#title").innerHTML = PAGES[page][1];
    const todo = pending["page-" + page];
    if (todo) { delete pending["page-" + page]; requestAnimationFrame(() => todo.forEach((f) => f())); }
    requestAnimationFrame(() => charts.forEach((c) => c.resize()));
    window.scrollTo({ top: 0 });
  }
  window.addEventListener("hashchange", () => show(location.hash.slice(1)));

  // ======================================================================
  fetch("data/dashboard.json").then((r) => r.json()).then(render).catch((e) => {
    document.querySelector(".main").insertAdjacentHTML("afterbegin", `<div class="callout">Impossible de charger data/dashboard.json (${esc(e.message)}). Lancez <b>make run</b> puis servez le dossier site/ (<b>make site</b>).</div>`);
  });

  function render(D) {
    show(location.hash.slice(1) || "overview");
    const K = D.kpis, M = D.monthly, ML = D.ml, P = D.platform;
    const months = M.map((m) => monthLabel(m.year_month));
    const last12 = M.slice(-12);
    $("#asof").textContent = `Arrêté au ${new Date(D.meta.period_end).toLocaleDateString("fr-FR", { month: "long", year: "numeric" })}.`;
    const lr = P.last_run || {};
    const nTasks = (lr.tasks || []).length;
    $("#run-chip").innerHTML = `<span class="dot" style="${lr.status === "success" ? "" : "background:var(--bad);box-shadow:0 0 0 4px rgba(242,85,90,.15)"}"></span>Pipeline ${lr.status === "success" ? "OK" : "en échec"} · ${nTasks} tâches · ${num((lr.seconds || 0) / 60, 1)} min`;
    $("#nav-tests").textContent = `${P.tests.pass + P.tests.warn}/${P.tests.total}`;

    // ---------------- VUE D'ENSEMBLE ----------------
    const layerRows = (s) => P.tables.filter((t) => t.schema === s).reduce((a, t) => a + (t.rows || 0), 0);
    const files = P.manifest.reduce((a, m) => a + m.files, 0);
    const li = (arr) => arr.map((x) => `<li>${x}</li>`).join("");
    $("#p-de").innerHTML = li([`${P.manifest.length} sources · ${num(files)} fichiers (CSV, JSON, Parquet, API)`, `${num(layerRows("bronze"))} lignes brutes → bronze / silver / gold`,
      `${P.models_built} modèles dbt · ${P.tests.total} tests · SCD2 · incrémental`, `Contrats de données, quarantaine, orchestrateur DAG, CI`]);
    $("#p-da").innerHTML = li([`PNB, dépôts, conquête et attrition mensuels`, `Cohortes de rétention · segmentation RFM`, `Millésimes de crédit · taux BCE réels`, `Vue client 360° en un clic`]);
    $("#p-ds").innerHTML = li([`Fraude : PR-AUC ${num(ML.fraud.test_metrics.pr_auc, 2)} · ${pct(100 * ML.fraud.model_ops.recall, 0)} détectées`,
      `Crédit : grille de score, AUC ${num(ML.credit.oot_metrics.roc_auc, 2)} hors période`, `Attrition : lift ×${num(ML.churn.lift_top10, 1)} sur le top 10 %`,
      `Segmentation K-means · surveillance PSI · API`]);

    const d12 = (a, b) => (b ? (100 * (a - b)) / Math.abs(b) : null);
    $("#kpis").innerHTML = [
      kpi({ label: "Clients actifs", value: num(K.customers_active), delta: d12(K.active_users_month, K.active_users_month - K.active_users_delta), note: "vs il y a 12 mois", series: M.map((m) => m.active_customers) }),
      kpi({ label: "Encours de dépôts", value: eur(K.deposits), delta: d12(K.deposits, K.deposits_prev12), note: "sur 12 mois", series: M.map((m) => m.deposits), color: C.s3 }),
      kpi({ label: "PNB estimé", value: eur(K.nbi_12m), note: "12 mois glissants", series: M.map((m) => m.net_banking_income), color: C.s7 }),
      kpi({ label: "Paiements carte", value: eur(K.card_volume_12m), note: `${num(last12.reduce((a, m) => a + m.card_transactions, 0) / 1e6, 2)} M d'opérations / an`, series: M.map((m) => m.card_volume), color: C.s1 }),
      kpi({ label: "Attrition annuelle", value: pct(K.churn_rate_12m_pct), note: "clients partis / portefeuille", series: M.map((m) => m.churn_rate_pct), color: C.s2 }),
      kpi({ label: "Pertes de fraude", value: num(K.fraud_loss_bps, 1), unit: " pb", note: `${eur(K.fraud_losses_12m)} sur 12 mois`, series: M.map((m) => m.fraud_losses), color: C.s8 }),
    ].join("");

    const nbiParts = [["Frais de tenue de compte", "fee_income", C.s1], ["Agios (découverts)", "overdraft_income", C.s2], ["Interchange carte", "interchange_income", C.s3], ["Marge d'intérêt crédits", "interest_margin", C.s4]];
    chart("c-nbi", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => eur(v) },
      legend: { data: nbiParts.map((p) => p[0]) }, grid: { left: 8, right: 8, top: 40, bottom: 4, containLabel: true },
      xAxis: axisCat(months), yAxis: axisVal((v) => eur(v)),
      series: nbiParts.map(([n, k, c], i) => ({ name: n, type: "bar", stack: "nbi", data: M.map((m) => m[k]), barWidth: "58%",
        itemStyle: { color: c, borderColor: C.surface, borderWidth: 1, borderRadius: i === nbiParts.length - 1 ? [4, 4, 0, 0] : 0 } })),
    });
    chart("c-deposits", {
      tooltip: { trigger: "axis", valueFormatter: (v) => eur(v) }, grid: { left: 8, right: 12, top: 16, bottom: 4, containLabel: true },
      xAxis: axisCat(months, { boundaryGap: false }), yAxis: axisVal((v) => eur(v), { scale: true }),
      series: [{ name: "Dépôts", type: "line", data: M.map((m) => m.deposits), smooth: 0.3, showSymbol: false, symbolSize: 8, lineStyle: { width: 2, color: C.s3 }, itemStyle: { color: C.s3 },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(0,168,136,0.35)" }, { offset: 1, color: "rgba(0,168,136,0)" }]) } }],
    });
    chart("c-categories", hbar(D.categories.map((c) => ({ name: c.category, value: c.volume })), { fmt: (v) => eur(v) }));
    chart("c-flows", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } }, legend: { data: ["Nouveaux clients", "Départs"] },
      grid: { left: 8, right: 8, top: 40, bottom: 4, containLabel: true }, xAxis: axisCat(months), yAxis: axisVal(),
      series: [
        { name: "Nouveaux clients", type: "bar", data: M.map((m) => m.new_customers), itemStyle: { color: C.s3, borderRadius: [4, 4, 0, 0] }, barGap: "12%" },
        { name: "Départs", type: "bar", data: M.map((m) => m.churned_customers), itemStyle: { color: C.s2, borderRadius: [4, 4, 0, 0] } },
      ],
    });
    const maxDep = Math.max(...D.regions.map((r) => r.deposits));
    $("#t-regions").innerHTML = `<thead><tr><th>Région</th><th class="n">Clients</th><th class="n">Dépôts</th><th class="n">Revenu moyen</th><th class="n">Dépense / mois</th><th class="n">Attrition</th><th class="n">Emprunteurs en défaut</th></tr></thead><tbody>` +
      D.regions.map((r) => `<tr><td><strong>${esc(r.region)}</strong> <span class="muted mono">${r.insee_code ?? ""}</span></td><td class="n">${num(r.customers)}</td>
        <td class="n"><div class="bar-cell">${eur(r.deposits)}<span class="b" style="width:${(80 * r.deposits) / maxDep}px"></span></div></td>
        <td class="n">${eur(r.avg_income)}</td><td class="n">${eur(r.avg_monthly_spend)}</td><td class="n">${pct(r.churn_rate_pct)}</td><td class="n">${pct(r.borrowers_in_default_pct)}</td></tr>`).join("") + "</tbody>";

    // ---------------- CLIENTS ----------------
    const CH = ML.churn;
    $("#kpis-clients").innerHTML = [
      kpi({ label: "Attrition annuelle", value: pct(K.churn_rate_12m_pct), note: "12 mois glissants", series: M.map((m) => m.churned_customers), color: C.s2 }),
      kpi({ label: "AUC du modèle d'attrition", value: num(CH.test_metrics.roc_auc, 3), note: `test sur photos ≥ ${CH.test_from.slice(0, 7)}`, tag: ["ds", "ML"] }),
      kpi({ label: "Partants captés (top 10 %)", value: pct(CH.capture_top10_pct, 0), note: `lift ×${num(CH.lift_top10, 1)} contre le hasard`, tag: ["ds", "ML"] }),
      kpi({ label: "Clients à risque élevé", value: num(CH.risk_distribution["Élevé"] || 0), note: `sur ${num(CH.scored_customers)} clients actifs scorés` }),
    ].join("");
    const cohorts = [...new Set(D.cohorts.map((c) => c.cohort))];
    const maxM = Math.max(...D.cohorts.map((c) => c.m));
    const minRet = Math.floor(Math.min(...D.cohorts.map((c) => c.retention_pct)) / 5) * 5;
    chart("c-cohorts", {
      tooltip: { formatter: (p) => `Cohorte <b>${p.value[3]}</b><br>Mois ${p.value[0] + 1} : <b>${pct(p.value[2])}</b> actifs` },
      grid: { left: 8, right: 8, top: 8, bottom: 52, containLabel: true },
      xAxis: axisCat([...Array(maxM).keys()].map((m) => "M" + (m + 1)), { splitArea: { show: false } }),
      yAxis: axisCat(cohorts, { inverse: true, axisLabel: { color: C.text2, fontSize: 11.5 } }),
      visualMap: { dimension: 2, min: minRet, max: 100, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemWidth: 12, itemHeight: 180, text: ["100 %", `${minRet} %`], textStyle: { color: C.text3, fontSize: 11 }, inRange: { color: SEQ.slice(1) } },
      series: [{ type: "heatmap", data: D.cohorts.map((c) => ({ value: [c.m - 1, cohorts.indexOf(c.cohort), c.retention_pct, c.cohort], label: { color: c.retention_pct > minRet + 0.55 * (100 - minRet) ? "#0b1220" : "#e8edf7" } })),
        itemStyle: { borderColor: C.surface, borderWidth: 2, borderRadius: 4 }, label: { show: true, fontSize: 10.5, formatter: (p) => Math.round(p.value[2]) },
        emphasis: { itemStyle: { borderColor: "#e8edf7", borderWidth: 1 } } }],
    });
    chart("c-rfm", Object.assign(hbar(D.rfm.map((r) => ({ name: r.rfm_segment, value: r.customers })), { color: C.s4 }), {
      tooltip: { trigger: "item", formatter: (p) => { const r = D.rfm[p.dataIndex]; return `<b>${esc(r.rfm_segment)}</b><br>${num(r.customers)} clients<br>Panier 90 j : ${eur(r.avg_monetary)}<br>${num(r.avg_frequency, 1)} paiements · dernier il y a ${num(r.avg_recency, 0)} j`; } },
    }));
    const seg = ML.segments;
    $("#personas-sub").textContent = `K-means (k = ${seg.k}, choisi par silhouette) sur 11 variables de comportement, clients actifs`;
    $("#personas").innerHTML = seg.personas.map((p, i) => `<div class="persona" style="border-top:3px solid ${SERIES[i]}">
      <div class="persona-h"><span class="persona-n">${esc(p.persona)}</span><span class="persona-p">${pct(p.share_pct, 0)}</span></div>
      <dl><dt>Clients</dt><dd>${num(p.customers)}</dd><dt>Âge moyen</dt><dd>${num(p.age)} ans</dd><dt>Revenu mensuel</dt><dd>${eur(p.monthly_income)}</dd>
      <dt>Dépense carte / mois</dt><dd>${eur(p.avg_monthly_spend_3m)}</dd><dt>Épargne</dt><dd>${eur(p.savings_balance)}</dd><dt>Part e-commerce</dt><dd>${pct(100 * p.ecom_share_3m, 0)}</dd></dl></div>`).join("");
    chart("c-gains", {
      tooltip: { trigger: "axis", formatter: (ps) => `Top <b>${pct(100 * ps[0].data[0], 0)}</b> des clients<br>${ps.map((p) => `${p.marker}${p.seriesName} : <b>${pct(100 * p.data[1], 0)}</b>`).join("<br>")}` },
      legend: { data: ["Modèle", "Hasard"] }, grid: { left: 8, right: 16, top: 36, bottom: 4, containLabel: true },
      xAxis: axisVal((v) => pct(100 * v, 0), { max: 1, splitLine: { show: false } }), yAxis: axisVal((v) => pct(100 * v, 0), { max: 1 }),
      series: [
        { name: "Modèle", type: "line", data: CH.gains, smooth: 0.2, showSymbol: false, lineStyle: { width: 2, color: C.s1 }, itemStyle: { color: C.s1 }, areaStyle: { color: "rgba(51,140,237,0.12)" },
          markPoint: { symbol: "circle", symbolSize: 9, itemStyle: { color: C.s1, borderColor: C.surface, borderWidth: 2 }, label: { show: true, position: "right", color: C.text, fontSize: 11.5, formatter: `${pct(CH.capture_top10_pct, 0)} des partants` }, data: [{ coord: [0.1, CH.capture_top10_pct / 100] }] } },
        { name: "Hasard", type: "line", data: [[0, 0], [1, 1]], showSymbol: false, lineStyle: { width: 1.5, type: "dashed", color: C.text3 }, itemStyle: { color: C.text3 } },
      ],
    });
    chart("c-churn-imp", hbar(CH.feature_importance.slice(0, 8).map((f) => ({ name: f.label, value: f.importance })), { color: C.s7, fmt: (v) => num(v, 3), labelW: 190 }));
    const cp = CH.campaign;
    $("#campaign").innerHTML = `<div class="kv" style="margin-top:2px">
      <div>Profondeur optimale</div><div>top ${num(cp.optimal_depth_pct)} % · ${num(cp.customers_called)} clients</div>
      <div>Partants attendus parmi eux</div><div>${num(cp.expected_churners_reached, 0)} <span class="muted" style="font-weight:400">(hasard : ${num(cp.random_expected, 0)})</span></div>
      <div>Valeur préservée (3 ans)</div><div>${eur(cp.value_saved_eur)}</div>
      <div>Coût des contacts</div><div>${eur(cp.campaign_cost_eur)}</div></div>
      <div class="chart" id="c-campaign" style="height:120px;margin-top:6px"></div>
      <div class="card-foot"><span class="big-num" style="color:#4ade80">+${eur(cp.net_gain_eur)}</span> de gain net estimé. <span class="muted">${esc(cp.assumptions)}. Au-delà, chaque contact coûte plus qu'il ne rapporte.</span></div>`;
    chart("c-campaign", {
      tooltip: { trigger: "axis", formatter: (ps) => `Top ${pct(100 * ps[0].data[0], 0)} contactés<br>Gain net : <b>${eur(ps[0].data[1])}</b>` },
      grid: { left: 4, right: 22, top: 8, bottom: 4, containLabel: true },
      xAxis: axisVal((v) => pct(100 * v, 0), { splitLine: { show: false } }), yAxis: axisVal((v) => eur(v), { splitNumber: 2 }),
      series: [{ type: "line", data: cp.curve, showSymbol: false, lineStyle: { width: 2, color: C.s3 }, itemStyle: { color: C.s3 }, areaStyle: { color: "rgba(0,168,136,0.12)" },
        markPoint: { symbol: "circle", symbolSize: 9, itemStyle: { color: C.s3, borderColor: C.surface, borderWidth: 2 }, label: { show: false }, data: [{ coord: [cp.optimal_depth_pct / 100, cp.net_gain_eur] }] } }],
    });
    const risky = D.customers.filter((c) => c.churn_probability != null).sort((a, b) => b.churn_probability - a.churn_probability).slice(0, 25);
    $("#t-atrisk").innerHTML = `<thead><tr><th>Client</th><th>Segment</th><th>Persona</th><th>Région</th><th class="n">Ancienneté</th><th class="n">Réclamations 3 m</th><th class="n">Paiements / mois</th><th class="n">Risque de départ</th></tr></thead><tbody>` +
      risky.map((c) => `<tr class="click" data-id="${c.customer_id}"><td><span class="mono">${c.customer_id}</span></td><td>${esc(c.segment)}</td><td>${esc(c.persona || "—")}</td><td>${esc(c.region)}</td>
        <td class="n">${num(c.tenure_months)} mois</td><td class="n">${num(c.complaints_3m)}</td><td class="n">${num(c.avg_monthly_tx_3m, 1)}</td>
        <td class="n"><div class="bar-cell"><strong>${pct(100 * c.churn_probability, 0)}</strong><span class="b" style="width:${70 * c.churn_probability}px;background:${C.s2}"></span></div></td></tr>`).join("") + "</tbody>";

    // ---------------- FRAUDE ----------------
    const F = ML.fraud, fo = F.model_ops, ro = F.rule_ops;
    const fTot = D.fraud_weekly.reduce((a, w) => a + w.fraud_cases, 0), tTot = D.fraud_weekly.reduce((a, w) => a + w.transactions, 0);
    $("#kpis-fraud").innerHTML = [
      kpi({ label: "Taux de fraude", value: pct((100 * fTot) / tTot, 3), note: `${num(fTot)} cas sur ${num(tTot / 1e6, 2)} M d'autorisations` }),
      kpi({ label: "Pertes 12 mois", value: eur(K.fraud_losses_12m), note: `${num(K.fraud_loss_bps, 1)} pb du volume carte`, series: M.map((m) => m.fraud_losses), color: C.s8 }),
      kpi({ label: "PR-AUC (test)", value: num(F.test_metrics.pr_auc, 3), note: `ROC-AUC ${num(F.test_metrics.roc_auc, 3)}`, tag: ["ds", "ML"] }),
      kpi({ label: "Fraudes détectées", value: pct(100 * fo.recall, 0), note: `${pct(fo.fraud_amount_caught_pct, 0)} du montant fraudé`, tag: ["ds", "ML"] }),
      kpi({ label: "Précision des alertes", value: pct(100 * fo.precision, 0), note: `règle métier : ${pct(100 * ro.precision, 1)}` }),
      kpi({ label: "Alertes par jour", value: num(fo.alerts_per_day, 1), note: `règle métier : ${num(ro.alerts_per_day, 0)} / jour` }),
    ].join("");
    chart("c-fraud-weekly", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const w = D.fraud_weekly[ps[0].dataIndex]; return `Semaine du <b>${new Date(w.week).toLocaleDateString("fr-FR")}</b><br>${num(w.fraud_cases)} fraudes · ${eur(w.fraud_amount)}<br><span style="color:${C.text3}">${num(w.transactions)} autorisations</span>`; } },
      grid: { left: 8, right: 8, top: 16, bottom: 4, containLabel: true },
      xAxis: axisCat(D.fraud_weekly.map((w) => new Date(w.week).toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "2-digit" }))), yAxis: axisVal(),
      series: [{ type: "bar", data: D.fraud_weekly.map((w) => w.fraud_cases), itemStyle: { color: C.s2, borderRadius: [3, 3, 0, 0] }, barCategoryGap: "25%" }],
    });
    chart("c-delay", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => `${ps[0].name} jours : <b>${num(ps[0].value)}</b> fraudes` },
      grid: { left: 8, right: 8, top: 16, bottom: 4, containLabel: true },
      xAxis: axisCat(D.label_delay.map((d) => (d.days >= 40 ? "40+" : d.days))), yAxis: axisVal(),
      series: [{ type: "bar", data: D.label_delay.map((d) => d.n), itemStyle: { color: C.s7, borderRadius: [3, 3, 0, 0] } }],
    });
    const prof = (dim) => D.fraud_profile.filter((p) => p.dimension === dim);
    const hours = prof("heure").sort((a, b) => a.value.localeCompare(b.value));
    chart("c-fraud-hour", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const h = hours[ps[0].dataIndex]; return `<b>${h.value}</b><br>Taux : <b>${pct(h.fraud_rate_pct, 3)}</b><br>${num(h.fraud_cases)} fraudes / ${num(h.transactions)} autorisations`; } },
      grid: { left: 8, right: 8, top: 16, bottom: 4, containLabel: true },
      xAxis: axisCat(hours.map((h) => h.value)), yAxis: axisVal((v) => pct(v, 2)),
      series: [{ type: "bar", data: hours.map((h) => h.fraud_rate_pct), itemStyle: { color: C.s2, borderRadius: [3, 3, 0, 0] } }],
    });
    chart("c-fraud-cat", hbar(prof("categorie").sort((a, b) => b.fraud_rate_pct - a.fraud_rate_pct).map((c) => ({ name: c.value, value: c.fraud_rate_pct })), { color: C.s2, fmt: (v) => pct(v, 3) }));
    chart("c-pr", {
      tooltip: { trigger: "item", formatter: (p) => p.seriesName === "Courbe" ? `Rappel ${pct(100 * p.data[0], 0)} · précision ${pct(100 * p.data[1], 0)}` : `<b>${p.seriesName}</b><br>Rappel ${pct(100 * p.data[0], 0)} · précision ${pct(100 * p.data[1], 1)}` },
      legend: { data: ["Modèle (seuil retenu)", "Règle métier"] }, grid: { left: 8, right: 16, top: 36, bottom: 24, containLabel: true },
      xAxis: axisVal((v) => pct(100 * v, 0), { max: 1, name: "Rappel", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: C.text3 } }), yAxis: axisVal((v) => pct(100 * v, 0), { max: 1 }),
      series: [
        { name: "Courbe", type: "line", data: F.pr_curve, showSymbol: false, smooth: 0.2, lineStyle: { width: 2, color: C.s1 }, itemStyle: { color: C.s1 }, areaStyle: { color: "rgba(51,140,237,0.10)" } },
        { name: "Modèle (seuil retenu)", type: "scatter", data: [[fo.recall, fo.precision]], symbolSize: 12, itemStyle: { color: C.s1, borderColor: "#fff", borderWidth: 2 } },
        { name: "Règle métier", type: "scatter", data: [[ro.recall, ro.precision]], symbolSize: 12, symbol: "diamond", itemStyle: { color: C.s2, borderColor: "#fff", borderWidth: 2 } },
      ],
    });
    const win = (a, b, higher = true) => ((higher ? a > b : a < b) ? "win" : "");
    $("#fraud-compare").innerHTML = `<div class="compare">
      <div class="h">Indicateur</div><div class="h">Modèle</div><div class="h">Règle</div>
      <div>Fraudes détectées</div><div class="${win(fo.recall, ro.recall)}">${pct(100 * fo.recall, 0)}</div><div>${pct(100 * ro.recall, 0)}</div>
      <div>Montant fraudé détecté</div><div class="${win(fo.fraud_amount_caught_pct, ro.fraud_amount_caught_pct)}">${pct(fo.fraud_amount_caught_pct, 0)}</div><div>${pct(ro.fraud_amount_caught_pct, 0)}</div>
      <div>Précision des alertes</div><div class="${win(fo.precision, ro.precision)}">${pct(100 * fo.precision, 1)}</div><div>${pct(100 * ro.precision, 1)}</div>
      <div>Alertes par jour</div><div class="${win(fo.alerts_per_day, ro.alerts_per_day, false)}">${num(fo.alerts_per_day, 1)}</div><div>${num(ro.alerts_per_day, 0)}</div>
      <div>Coût total (pertes + revue)</div><div class="${win(fo.cost_eur, ro.cost_eur, false)}">${eur(fo.cost_eur)}</div><div>${eur(ro.cost_eur)}</div></div>
      <div class="card-foot">Sur 3 mois de test, le modèle économise <b>${eur(F.savings_vs_rule_eur)}</b> par rapport à la règle et <b>${eur(F.savings_vs_nothing_eur)}</b> par rapport à l'absence de détection. Une alerte coûte 5 € de traitement ; une fraude manquée coûte son montant.</div>`;
    const FL = { amount_ratio_90d: "Montant / moyenne 90 j", merchant_high_risk: "Commerçant à risque", is_new_country: "Nouveau pays", is_new_merchant: "Nouveau commerçant", n_tx_1h: "Paiements dans l'heure", n_tx_24h: "Paiements sur 24 h",
      amount_prev_24h: "Montant cumulé 24 h", n_foreign_prev_24h: "Paiements étrangers 24 h", is_foreign: "Paiement à l'étranger", hour: "Heure", is_night: "Nuit (0 h-6 h)", amount: "Montant", log_amount: "Montant (log)",
      secs_since_prev: "Délai depuis le précédent", avg_amount_90d: "Panier moyen 90 j", n_tx_90d: "Paiements 90 j", is_ecom: "E-commerce", category: "Catégorie", dow: "Jour de la semaine", is_atm: "Retrait DAB" };
    chart("c-fraud-imp", hbar(F.feature_importance.slice(0, 8).map((f) => ({ name: FL[f.feature] || f.feature, value: f.importance })), { color: C.s7, fmt: (v) => num(v, 3), labelW: 160 }));

    // ---------------- CRÉDIT ----------------
    const CR = ML.credit, oot = CR.oot_metrics;
    $("#kpis-credit").innerHTML = [
      kpi({ label: "Prêts accordés", value: num(K.loans), note: `${eur(K.loan_production)} produits`, series: M.map((m) => m.new_loans), color: C.s4 }),
      kpi({ label: "Encours de crédit", value: eur(K.loan_outstanding), note: "capital restant dû" }),
      kpi({ label: "Défaut à 9 mois", value: pct(CR.default_rate_pct, 1), note: `${num(CR.n_observable)} prêts observables` }),
      kpi({ label: "AUC hors période", value: num(oot.roc_auc, 3), note: `note historique : ${num(CR.legacy_grade_oot.roc_auc, 3)}`, tag: ["ds", "ML"] }),
      kpi({ label: "Gini · KS", value: `${num(oot.gini, 2)} · ${num(oot.ks, 2)}`, note: `validation croisée ${num(CR.cv_auc_mean, 3)} ± ${num(CR.cv_auc_std, 3)}` }),
      kpi({ label: "Challenger (boosting)", value: num(CR.challenger_gbm_oot.roc_auc, 3), note: "la grille, explicable, reste en place" }),
    ].join("");
    const rates = D.rates;
    const rateSeries = [["Euribor 3 mois (BCE)", "euribor_3m_pct", C.s1], ["Crédit immobilier", "rate_mortgage", C.s3], ["Crédit auto", "rate_auto", C.s4], ["Crédit conso", "rate_consumer", C.s2]];
    chart("c-rates", {
      tooltip: { trigger: "axis", valueFormatter: (v) => (v == null ? "—" : pct(v, 2)) }, legend: { data: rateSeries.map((r) => r[0]) },
      grid: { left: 8, right: 16, top: 40, bottom: 4, containLabel: true }, xAxis: axisCat(rates.map((r) => monthLabel(r.month)), { boundaryGap: false }), yAxis: axisVal((v) => pct(v, 1)),
      series: rateSeries.map(([n, k, c], i) => ({ name: n, type: "line", data: rates.map((r) => r[k]), connectNulls: true, showSymbol: false, symbolSize: 8, smooth: 0.2,
        lineStyle: { width: i === 0 ? 2.5 : 2, color: c }, itemStyle: { color: c } })),
    });
    const vint = [...new Set(D.vintages.map((v) => v.vintage))];
    chart("c-vintage", {
      tooltip: { trigger: "axis", valueFormatter: (v) => (v == null ? "—" : pct(v, 1)) }, legend: { data: vint },
      grid: { left: 8, right: 16, top: vint.length > 6 ? 62 : 40, bottom: 24, containLabel: true },
      xAxis: axisCat([...Array(20).keys()].map((i) => i + 1), { boundaryGap: false, name: "Mois depuis l'octroi", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: C.text3 } }),
      yAxis: axisVal((v) => pct(v, 0)),
      series: vint.map((v, i) => ({ name: v, type: "line", showSymbol: false, symbolSize: 8, lineStyle: { width: 2, color: SERIES[i % 8] }, itemStyle: { color: SERIES[i % 8] },
        data: [...Array(20).keys()].map((m) => { const r = D.vintages.find((x) => x.vintage === v && x.months_on_book === m + 1); return r ? r.cumulative_default_pct : null; }) })),
    });
    const grades = CR.by_grade;
    chart("c-grades", {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const g = grades[ps[0].dataIndex]; return `Classe <b>${g.grade}</b><br>Défaut observé : <b>${pct(g.default_rate_pct, 1)}</b><br>PD moyenne prédite : ${pct(g.avg_pd_pct, 1)}<br>${num(g.loans)} prêts, ${num(g.defaults)} défauts`; } },
      grid: { left: 8, right: 8, top: 24, bottom: 4, containLabel: true }, xAxis: axisCat(grades.map((g) => "Classe " + g.grade), { axisLabel: { interval: 0 } }), yAxis: axisVal((v) => pct(v, 0)),
      series: [{ type: "bar", data: grades.map((g) => g.default_rate_pct), barWidth: "46%", itemStyle: { color: C.s1, borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: "top", color: C.text2, fontSize: 11.5, formatter: (p) => pct(p.value, 1) } }],
    });
    chart("c-roc", {
      tooltip: { trigger: "item", formatter: (p) => `<b>${p.seriesName}</b><br>Faux positifs ${pct(100 * p.data[0], 0)} · vrais positifs ${pct(100 * p.data[1], 0)}` },
      legend: { data: [`Grille (AUC ${num(oot.roc_auc, 2)})`, `Note historique (AUC ${num(CR.legacy_grade_oot.roc_auc, 2)})`] },
      grid: { left: 8, right: 16, top: 36, bottom: 4, containLabel: true }, xAxis: axisVal((v) => pct(100 * v, 0), { max: 1, splitLine: { show: false } }), yAxis: axisVal((v) => pct(100 * v, 0), { max: 1 }),
      series: [
        { name: `Grille (AUC ${num(oot.roc_auc, 2)})`, type: "line", data: CR.roc, showSymbol: false, lineStyle: { width: 2, color: C.s1 }, itemStyle: { color: C.s1 }, areaStyle: { color: "rgba(51,140,237,0.10)" } },
        { name: `Note historique (AUC ${num(CR.legacy_grade_oot.roc_auc, 2)})`, type: "line", data: CR.roc_legacy, showSymbol: false, lineStyle: { width: 2, color: C.s2 }, itemStyle: { color: C.s2 } },
        { name: "Hasard", type: "line", data: [[0, 0], [1, 1]], showSymbol: false, lineStyle: { width: 1.2, type: "dashed", color: C.text3 }, silent: true },
      ],
    });
    const cmax = Math.max(...CR.calibration.map((c) => Math.max(c.predicted_pct, c.observed_pct))) * 1.1;
    chart("c-calib", {
      tooltip: { trigger: "item", formatter: (p) => p.seriesName === "Déciles" ? `Décile ${CR.calibration[p.dataIndex].decile}<br>Prédit ${pct(p.data[0], 1)} · observé <b>${pct(p.data[1], 1)}</b>` : "" },
      grid: { left: 8, right: 16, top: 16, bottom: 24, containLabel: true },
      xAxis: axisVal((v) => pct(v, 0), { max: cmax, name: "PD prédite", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: C.text3 } }), yAxis: axisVal((v) => pct(v, 0), { max: cmax }),
      series: [
        { name: "Parfait", type: "line", data: [[0, 0], [cmax, cmax]], showSymbol: false, lineStyle: { width: 1.2, type: "dashed", color: C.text3 }, silent: true },
        { name: "Déciles", type: "line", data: CR.calibration.map((c) => [c.predicted_pct, c.observed_pct]), symbolSize: 9, lineStyle: { width: 2, color: C.s3 }, itemStyle: { color: C.s3, borderColor: C.surface, borderWidth: 2 } },
      ],
    });
    chart("c-iv", hbar(CR.information_value.map((v) => ({ name: v.label.replace(" (mensualité / revenu)", ""), value: v.iv, color: v.selected ? C.s7 : "rgba(148,163,200,0.35)" })), { fmt: (v) => num(v, 3), labelW: 240 }));
    const sc = CR.scorecard;
    const maxPts = Math.max(...sc.map((r) => Math.abs(r.points)));
    let prevVar = null;
    $("#t-scorecard").innerHTML = `<thead><tr><th>Variable</th><th>Tranche</th><th class="n">WoE</th><th class="n">Points</th></tr></thead><tbody>` +
      sc.map((r) => { const first = r.variable !== prevVar; prevVar = r.variable;
        return `<tr><td>${first ? `<strong>${esc(r.label)}</strong> <span class="muted">IV ${num(r.iv, 2)}</span>` : ""}</td><td class="mono">${esc(r.bin)}</td><td class="n">${num(r.woe, 2)}</td>
          <td class="n"><div class="bar-cell"><strong>${r.points > 0 ? "+" : ""}${r.points}</strong><span class="b" style="width:${(60 * Math.abs(r.points)) / maxPts}px;background:${C.s7}"></span></div></td></tr>`; }).join("") + "</tbody>";

    // ---------------- PLATEFORME ----------------
    const sumRows = (s) => P.tables.filter((t) => t.schema === s).reduce((a, t) => a + (t.rows || 0), 0);
    const nT = (s) => P.tables.filter((t) => t.schema === s).length;
    const mb = P.manifest.reduce((a, m) => a + m.mb, 0);
    $("#flow").innerHTML = [
      ["Sources", `${P.manifest.length} systèmes · CSV, JSON Lines, Parquet, API paginée, API BCE`, `${num(files)} fichiers`, `${num(mb, 0)} Mo`],
      ["Bronze", "Brut, en texte, traçable (fichier, lot, horodatage)", `${num(sumRows("bronze"))}`, `lignes · ${nT("bronze")} tables`],
      ["Silver", "Typé, dédoublonné, pseudonymisé, quarantaine", `${num(sumRows("silver"))}`, `lignes · ${nT("silver")} tables`],
      ["Gold", "Étoile : dimensions, faits, SCD2, marts", `${num(sumRows("gold"))}`, `lignes · ${nT("gold")} tables`],
      ["ML", "Feature store, scores réécrits", `${num(sumRows("ml"))}`, `lignes · ${nT("ml")} tables`],
    ].map(([t, s, big, u]) => `<div class="flow-step"><b>${t}</b><span>${s}</span><span class="big">${big}</span><span>${u}</span></div>`).join("");

    const tasks = lr.tasks || [];
    const depth = {};
    const byName = Object.fromEntries(tasks.map((t) => [t.task, t]));
    const dfn = (n) => (depth[n] ??= byName[n] && (byName[n].deps || []).length ? 1 + Math.max(...byName[n].deps.map(dfn)) : 0);
    tasks.forEach((t) => dfn(t.task));
    const cols = [];
    tasks.forEach((t) => (cols[depth[t.task]] ||= []).push(t));
    $("#dag-sub").textContent = `Exécution ${lr.run_id || ""} · ${tasks.filter((t) => t.status === "success").length}/${tasks.length} tâches réussies · ${num((lr.seconds || 0) / 60, 1)} min · reprises automatiques sur les tâches réseau`;
    $("#dag").innerHTML = cols.map((col) => `<div class="dag-col"><div class="dag-col-t">${esc(col[0].layer)}</div>${col.map((t) => `<div class="task ${t.status === "success" ? "" : "failed"}" title="${esc(t.description || "")}"><div class="task-n">${esc(t.task)}</div><div class="task-m"><span>${t.status === "success" ? "✓ succès" : esc(t.status)}</span><span>${num(t.seconds, 1)} s</span></div></div>`).join("")}</div>`).join("");

    const SRC = { card_authorizations: "Autorisations carte", movements: "Écritures core banking", accounts: "Comptes (photos)", crm_interactions: "CRM (API paginée)", loan_payments: "Échéances de prêt",
      customers: "Clients (photo + deltas)", merchants: "Référentiel commerçants", card_disputes: "Contestations carte", loans: "Prêts (Parquet)" };
    $("#t-manifest").innerHTML = `<thead><tr><th>Source</th><th class="n">Fichiers</th><th class="n">Lignes</th><th class="n">Mo</th><th class="n">Rejets</th></tr></thead><tbody>` +
      P.manifest.map((m) => `<tr><td><strong>${esc(SRC[m.source] || m.source)}</strong></td><td class="n">${num(m.files)}</td><td class="n">${num(m.rows)}</td><td class="n">${num(m.mb, 1)}</td><td class="n">${m.rejected ? status("bad", m.rejected) : status("ok", "0")}</td></tr>`).join("") + "</tbody>";
    const LV = { fixed: ["ok", "corrigé"], quarantine: ["warn", "quarantaine"], warning: ["warn", "à suivre"], info: ["info", "info"] };
    $("#t-dq").innerHTML = `<thead><tr><th>Domaine</th><th>Contrôle</th><th class="n">Lignes</th><th class="n">Statut</th></tr></thead><tbody>` +
      P.dq.map((r) => `<tr><td>${esc(r.domain)}</td><td><strong>${esc(r.check_name)}</strong></td><td class="n">${num(r.rows)}</td><td class="n">${status(...(LV[r.level] || ["info", r.level]))}</td></tr>`).join("") + "</tbody>";
    $("#tests-sub").textContent = `${P.tests.total} tests exécutés à chaque build : unicité, non-nullité, intégrité référentielle, valeurs admises et contrôles métier`;
    const tnode = document.getElementById("c-tests");
    tnode.style.height = "auto";
    tnode.innerHTML = `<div class="grid g-3" style="margin:4px 0 12px">
      <div class="c360-box"><div class="l">Réussis</div><div class="v" style="color:#4ade80">${P.tests.pass}</div></div>
      <div class="c360-box"><div class="l">Avertissements</div><div class="v" style="color:#fbbf24">${P.tests.warn}</div></div>
      <div class="c360-box"><div class="l">Échecs (bloquants)</div><div class="v" style="color:${P.tests.fail ? "#fb7185" : C.text}">${P.tests.fail}</div></div></div>`;
    const prettyTest = (n) => n.replace(/^assert_/, "contrôle : ").replace(/_/g, " ");
    $("#t-tests").innerHTML = `<tbody>${P.tests.list.sort((a, b) => (a.status === "pass") - (b.status === "pass")).map((t) => `<tr><td class="mono">${esc(prettyTest(t.name)).slice(0, 90)}</td><td class="n">${t.status === "pass" ? status("ok", "réussi") : t.status === "warn" ? status("warn", "avertissement") : status("bad", t.status)}</td></tr>`).join("")}</tbody>`;
    $("#t-tables").innerHTML = `<thead><tr><th>Couche</th><th>Table</th><th class="n">Lignes</th></tr></thead><tbody>` +
      ["bronze", "silver", "gold", "ml", "ops", "reference"].flatMap((s) => P.tables.filter((t) => t.schema === s)).map((t) => `<tr><td><span class="tag ${t.schema === "ml" ? "ds" : t.schema === "gold" ? "da" : "de"}">${t.schema}</span></td><td class="mono">${esc(t.name)}</td><td class="n">${num(t.rows)}</td></tr>`).join("") + "</tbody>";

    // ---------------- MLOPS ----------------
    const RN = { fraud: "Fraude carte", credit: "Score de crédit", churn: "Attrition 90 j", segments: "Segmentation" };
    $("#registry").innerHTML = Object.entries(P.registry).map(([k, r]) => `<div class="reg-card"><div class="card-t">${RN[k] || k}</div><div class="head">${esc((r.headline || "").replace(/(\d)\.(\d)/g, "$1,$2"))}</div>
      <div class="muted" style="font-size:12px;margin-top:4px">entraîné le ${new Date(r.trained_at).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })} · ${r.previous_versions} version(s) précédente(s)</div>
      <span class="mono">v${esc(r.version)} · sha256 ${esc(r.sha256_12)}</span></div>`).join("");
    const MO = ML.monitoring;
    $("#psi-sub").textContent = `Référence ${MO.reference} contre ${MO.current} · PSI du score : ${num(MO.score_psi, 3)} (${MO.score_status})`;
    const feats = MO.features.slice(0, 12);
    const sc_ = (s) => (s === "stable" ? C.good : s === "à surveiller" ? C.warn : C.bad);
    chart("c-psi", Object.assign(hbar(feats.map((f) => ({ name: FL[f.feature] || f.feature, value: f.psi, color: sc_(f.status) })), { fmt: (v) => num(v, 3), labelW: 160 }), {
      tooltip: { trigger: "item", formatter: (p) => `<b>${esc(p.name)}</b><br>PSI ${num(p.value, 3)} · ${feats[p.dataIndex].status}` },
    }));
    const tr = MO.ecom_trend;
    chart("c-ecom", {
      tooltip: { trigger: "axis", formatter: (ps) => { const t = tr[ps[0].dataIndex]; return `<b>${monthLabel(t.month)}</b><br>Part e-commerce : <b>${pct(t.ecom_share_pct, 1)}</b><br>PSI vs entraînement : ${num(t.psi, 3)}`; } },
      grid: { left: 8, right: 16, top: 16, bottom: 4, containLabel: true }, xAxis: axisCat(tr.map((t) => monthLabel(t.month)), { boundaryGap: false }), yAxis: axisVal((v) => pct(v, 0), { scale: true }),
      series: [{ type: "line", data: tr.map((t) => t.ecom_share_pct), showSymbol: false, symbolSize: 8, smooth: 0.2, lineStyle: { width: 2, color: C.s1 }, itemStyle: { color: C.s1 },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(51,140,237,0.3)" }, { offset: 1, color: "rgba(51,140,237,0)" }]) } }],
    });
    const lastT = tr[tr.length - 1], firstT = tr[0];
    $("#ecom-foot").innerHTML = `La part e-commerce passe de <b>${pct(firstT.ecom_share_pct, 1)}</b> à <b>${pct(lastT.ecom_share_pct, 1)}</b>. Seuils PSI : < 0,10 stable · 0,10–0,25 à surveiller · > 0,25 réentraînement. Le score reste stable (${num(MO.score_psi, 3)}) : le modèle absorbe ce glissement.`;

    // ---------------- CLIENT 360 ----------------
    setupSearch(D.customers);
    document.querySelectorAll("#t-atrisk tr.click").forEach((tr) => tr.addEventListener("click", () => open360(D.customers.find((c) => c.customer_id === tr.dataset.id))));
  }

  // ---------- recherche & fiche client ----------
  function setupSearch(customers) {
    const pal = $("#palette"), ov = $("#overlay"), input = $("#search"), list = $("#results");
    let sel = 0, shown = [];
    const riskTag = (c) => c.churn_risk === "Élevé" ? status("bad", "départ : élevé") : c.churn_risk === "Modéré" ? status("warn", "départ : modéré") : status("ok", "départ : faible");
    const draw = () => {
      const q = input.value.trim().toLowerCase();
      shown = customers.filter((c) => !q || [c.customer_id, c.segment, c.region, c.persona, c.employment, c.rfm_segment].join(" ").toLowerCase().includes(q)).slice(0, 40);
      sel = Math.min(sel, Math.max(shown.length - 1, 0));
      list.innerHTML = shown.map((c, i) => `<li class="${i === sel ? "sel" : ""}" data-i="${i}"><span class="mono">${c.customer_id}</span><span class="meta">${esc(c.segment)} · ${esc(c.region)} · ${esc(c.persona || "—")}</span><span class="r">${riskTag(c)}</span></li>`).join("") || `<li class="meta">Aucun client</li>`;
    };
    const openP = () => { pal.classList.add("open"); ov.classList.add("open"); input.value = ""; sel = 0; draw(); input.focus(); };
    const closeAll = () => { pal.classList.remove("open"); ov.classList.remove("open"); $("#drawer").classList.remove("open"); };
    $("#open-search").addEventListener("click", openP);
    ov.addEventListener("click", closeAll);
    $("#drawer-close").addEventListener("click", closeAll);
    input.addEventListener("input", () => { sel = 0; draw(); });
    list.addEventListener("click", (e) => { const li = e.target.closest("li[data-i]"); if (li) { pal.classList.remove("open"); open360(shown[+li.dataset.i]); } });
    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openP(); }
      if (e.key === "Escape") closeAll();
      if (pal.classList.contains("open")) {
        if (e.key === "ArrowDown") { sel = Math.min(sel + 1, shown.length - 1); draw(); e.preventDefault(); }
        if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); draw(); e.preventDefault(); }
        if (e.key === "Enter" && shown[sel]) { pal.classList.remove("open"); open360(shown[sel]); }
      }
    });
  }
  const PROD = { COURANT: "Compte courant", LIVRET_A: "Livret A", PEL: "PEL", ASSURANCE_VIE: "Assurance vie" };
  function open360(c) {
    if (!c) return;
    $("#overlay").classList.add("open");
    const p = c.churn_probability ?? 0;
    const pc = p >= 0.3 ? C.bad : p >= 0.1 ? C.warn : C.good;
    const gradeColor = { A: C.good, B: "#86efac", C: C.warn, D: "#fb923c", E: C.bad }[c.credit_grade] || C.text3;
    $("#c360").innerHTML = `
      <div class="c360-id">${c.customer_id} · client depuis ${new Date(c.signup_date).toLocaleDateString("fr-FR", { month: "long", year: "numeric" })}</div>
      <div class="c360-name">${esc(c.persona || c.segment)}</div>
      <div class="muted">${esc(c.segment.toLowerCase())} · ${esc(c.employment.toLowerCase().replace("_", " "))} · ${num(c.age)} ans · ${esc(c.region)}</div>
      <div class="chips">${(c.products || []).map((x) => `<span>${PROD[x] || x}</span>`).join("")}${c.n_loans ? `<span>${c.n_loans} prêt(s)</span>` : ""}<span>RFM : ${esc(c.rfm_segment || "—")}</span></div>
      <div class="section-t">Scores des modèles</div>
      <div class="c360-grid">
        <div class="c360-box"><div class="l">Risque de départ à 90 jours</div><div class="v" style="color:${pc}">${pct(100 * p, 1)}</div><div class="meter"><span style="width:${Math.min(100, 100 * p * 2)}%;background:${pc}"></span></div></div>
        <div class="c360-box"><div class="l">Score de crédit</div><div class="v">${c.credit_score != null ? `${num(c.credit_score)} <span style="color:${gradeColor};font-size:14px">classe ${c.credit_grade}</span>` : '<span class="muted" style="font-size:14px">aucun prêt</span>'}</div></div>
      </div>
      <div class="section-t">Situation financière</div>
      <div class="c360-grid">
        <div class="c360-box"><div class="l">Revenu mensuel</div><div class="v">${eur(c.monthly_income)}</div></div>
        <div class="c360-box"><div class="l">Solde compte courant</div><div class="v" style="color:${c.current_balance < 0 ? C.bad : C.text}">${eur(c.current_balance)}</div></div>
        <div class="c360-box"><div class="l">Épargne</div><div class="v">${eur(c.savings_balance)}</div></div>
        <div class="c360-box"><div class="l">Crédit restant dû</div><div class="v">${eur(c.loans_outstanding)}</div></div>
      </div>
      <div class="section-t">Comportement (3 derniers mois)</div>
      <div class="kv">
        <div>Paiements carte par mois</div><div>${num(c.avg_monthly_tx_3m, 1)}</div>
        <div>Dépense carte mensuelle</div><div>${eur(c.avg_monthly_spend_3m)}</div>
        <div>Catégorie principale</div><div>${esc(c.top_category || "—")}</div>
        <div>Part e-commerce</div><div>${pct(100 * (c.ecom_share_3m || 0), 0)}</div>
        <div>Jours à découvert</div><div>${num(c.days_negative_3m)}</div>
        <div>Frais et agios</div><div>${eur(c.fees_3m, 2)}</div>
        <div>Réclamations</div><div>${num(c.complaints_3m)}</div>
        <div>Satisfaction moyenne</div><div>${c.avg_satisfaction != null ? num(c.avg_satisfaction, 1) + " / 5" : "—"}</div>
        <div>Versions de la fiche (SCD2)</div><div>${num(c.n_versions)}</div>
      </div>
      <div class="card-foot" style="margin-top:18px">Données pseudonymisées : aucun nom, e-mail ni téléphone ne quitte la couche bronze.</div>`;
    $("#drawer").classList.add("open");
  }
})();
