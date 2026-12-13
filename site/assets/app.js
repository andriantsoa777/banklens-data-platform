/* BankLens : interface narrative. Données : data/dashboard.json (produit par `python -m banklens run`). */
(() => {
  "use strict";

  // ------------------------------------------------------------------ formats (français)
  const nf = (v, d = 0) => new Intl.NumberFormat("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
  const eur = (v, d) => {
    const a = Math.abs(v);
    if (a >= 1e6) return `${nf(v / 1e6, d ?? 1)} M€`;
    if (a >= 1e4) return `${nf(v / 1e3, d ?? 0)} k€`;
    return `${nf(v, d ?? 0)} €`;
  };
  const big = (v) => (v >= 1e6 ? `${nf(v / 1e6, 1)} M` : v >= 1e4 ? `${nf(v / 1e3, 0)} k` : nf(v));
  const pct = (v, d = 0) => `${nf(v, d)} %`;
  const monthFmt = new Intl.DateTimeFormat("fr-FR", { month: "short", year: "2-digit" });
  const month = (s) => monthFmt.format(new Date(s + "T00:00:00"));
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  const C = { blue: "#257de0", violet: "#6a4ce2", aqua: "#00b894", orange: "#f47230", gray: "#b8c0cc", ink: "#0b1220", ink2: "#4a5568", ink3: "#8a94a6", line: "#eef0f4" };
  const GRADE = { A: "#12b76a", B: "#5bb450", C: "#e0a100", D: "#f47230", E: "#e5484d" };
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ------------------------------------------------------------------ outils
  const tip = $("#tip");
  const bindTip = (el, html) => {
    el.addEventListener("mouseenter", () => { tip.innerHTML = html; tip.classList.add("show"); });
    el.addEventListener("mousemove", (e) => {
      const w = tip.offsetWidth;
      tip.style.left = Math.min(e.clientX + 14, innerWidth - w - 8) + "px";
      tip.style.top = e.clientY + 16 + "px";
    });
    el.addEventListener("mouseleave", () => tip.classList.remove("show"));
  };

  const countUp = (el, to, fmt, ms = 1400) => {
    if (reduce) { el.textContent = fmt(to); return; }
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 4);
      el.textContent = fmt(to * e);
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  const onVisible = (el, fn, threshold = 0.25) => {
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { fn(e.target); io.unobserve(e.target); } }), { threshold });
    io.observe(el);
  };

  const charts = [];
  const chart = (el, opt) => {
    const c = echarts.getInstanceByDom(el) || echarts.init(el, null, { renderer: "svg" });
    c.setOption(Object.assign({ animationDuration: 900, animationEasing: "cubicOut", textStyle: { fontFamily: "Inter, system-ui, sans-serif" } }, opt), true);
    if (!charts.includes(c)) charts.push(c);
    return c;
  };
  addEventListener("resize", () => charts.forEach((c) => c.resize()));
  const axisBase = { axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { lineStyle: { color: C.line } } };
  const tooltipBase = { backgroundColor: C.ink, borderWidth: 0, padding: [9, 12], textStyle: { color: "#fff", fontSize: 13 }, extraCssText: "border-radius:10px;box-shadow:0 10px 24px -8px rgba(0,0,0,.4);" };

  // ------------------------------------------------------------------ chargement
  fetch("data/dashboard.json").then((r) => r.json()).then(render).catch((e) => {
    console.error(e);
    document.querySelector("main").insertAdjacentHTML("afterbegin", '<p style="padding:120px 28px;text-align:center">Données indisponibles : lancez <code>python -m banklens run</code>.</p>');
  });

  function render(D) {
    const P = D.platform, K = D.kpis, ML = D.ml, M = D.monthly;
    const F = ML.fraud, CR = ML.credit, CH = ML.churn, SEG = ML.segments, MO = ML.monitoring;
    const rawRows = P.manifest.reduce((a, m) => a + m.rows, 0);
    const files = P.manifest.reduce((a, m) => a + m.files, 0);
    const nTables = (s) => P.tables.filter((t) => t.schema === s).length;
    const nModels = Object.keys(P.registry).length;
    const nTasks = (P.last_run.tasks || []).length;

    $("#foot-note").textContent = `Banque simulée (secret bancaire) · Euribor réel de la BCE · données au ${new Date(K.as_of).toLocaleDateString("fr-FR")}`;

    // ================================================================ HÉROS
    const nodes = [
      { k: "Sources", c: "#7fb2ff", v: "6", s: "core banking, cartes, crédit, CRM, BCE", to: "#donnees" },
      { k: "Bronze", c: "#d9a24a", v: big(rawRows), s: `lignes brutes, ${nf(files)} fichiers`, to: "#donnees" },
      { k: "Silver", c: "#b8c0cc", v: String(nTables("silver")), s: "tables nettoyées et testées", to: "#donnees" },
      { k: "Gold", c: "#f2c14e", v: String(nTables("gold")), s: "tables métier pour l'analyse", to: "#analyse" },
      { k: "Modèles", c: "#3ee0bd", v: String(nModels), s: "fraude, crédit, départ, profils", to: "#modeles" },
    ];
    $("#flow").innerHTML = nodes.map((n, i) => `${i ? '<div class="link" aria-hidden="true"></div>' : ""}
      <a class="node" href="${n.to}"><span class="n-label"><i style="background:${n.c}"></i>${n.k}</span><span class="n-val">${n.v}</span><span class="n-sub">${n.s}</span></a>`).join("");

    const hs = [
      { v: rawRows, f: big, l: "lignes traitées" },
      { v: P.tests.total, f: (x) => nf(x), l: "tests de qualité" },
      { v: nModels, f: (x) => nf(x), l: "modèles en production" },
      { v: 3, f: (x) => `< ${nf(x)} min`, l: "de la source au tableau de bord" },
    ];
    $("#hero-stats").innerHTML = hs.map((h, i) => `<div class="hs"><b data-i="${i}">0</b><span>${h.l}</span></div>`).join("");
    onVisible($("#hero-stats"), () => hs.forEach((h, i) => countUp($(`#hero-stats b[data-i="${i}"]`), h.v, (x) => h.f(Math.round(x)))), 0.1);

    // ================================================================ 01 DATA ENGINEERING
    const HOW = {
      "Arrivées tardives": "Paiements reçus après leur jour, remis à la bonne date.",
      "Doublons de rejeu": "Le processeur carte renvoie parfois la même transaction.",
      "Mises en quarantaine": "Lignes invalides isolées avec leur cause, sans bloquer le reste.",
      "Régions normalisées": "Saisies hétérogènes ramenées au référentiel officiel.",
      "Doublons exacts": "Clients envoyés deux fois par le core banking.",
      "Revenus manquants": "Valeur vide complétée par la dernière valeur connue.",
      "Contestations orphelines": "Litige sur une transaction écartée : signalé, non bloquant.",
    };
    const groups = {};
    P.dq.filter((r) => r.level !== "info").forEach((r) => {
      const key = Object.keys(HOW).find((k) => r.check_name.startsWith(k)) || r.check_name;
      groups[key] = (groups[key] || 0) + r.rows;
    });
    const fixes = Object.entries(groups).sort((a, b) => b[1] - a[1]);
    const totalFix = fixes.reduce((a, f) => a + f[1], 0);
    const topFix = fixes.slice(0, 4), maxFix = topFix[0]?.[1] || 1;
    $("#de-fixes").innerHTML = topFix.map(([k, v]) => `<div class="fix"><span class="fix-name">${esc(k)}</span><span class="fix-n">${nf(v)}</span>
      <span class="fix-how">${esc(HOW[k] || "")}</span><span class="fix-bar"><i data-w="${(100 * v) / maxFix}"></i></span></div>`).join("");
    onVisible($("#de-total"), (el) => {
      countUp(el, totalFix, (x) => nf(Math.round(x)));
      document.querySelectorAll(".fix-bar i").forEach((i) => (i.style.width = i.dataset.w + "%"));
    });

    const icon = (paths) => `<svg viewBox="0 0 24 24">${paths}</svg>`;
    const mini = (sel, bg, fg, ic, title, text) => ($(sel).innerHTML = `<div class="ic" style="background:${bg};color:${fg}">${icon(ic)}</div><div><h3>${title}</h3><p>${text}</p></div>`);
    mini("#de-tests", "#e8f1fc", C.blue, '<path d="M9 12l2 2 4-4"/><circle cx="12" cy="12" r="9"/>',
      `${P.tests.pass + P.tests.warn} tests sur ${P.tests.total}, 0 échec`, "Unicité, intégrité, rapprochements comptables au centime. Un échec arrête la chaîne avant les modèles.");
    mini("#de-rgpd", "#efeafd", C.violet, '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
      "Données personnelles protégées", "Nom et téléphone restent en zone brute, l'e-mail est pseudonymisé. Un test automatique le vérifie.");
    mini("#de-incr", "#e6f8f3", "#00896e", '<path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 21v-5h5"/>',
      "Seuls les nouveaux fichiers sont lus", "Chaque fichier est identifié par son empreinte : relancer ne recharge rien, un fichier modifié est détecté.");

    // ================================================================ 02 DATA ANALYSIS
    const last = M[M.length - 1], yearAgo = M[M.length - 13] || M[0];
    const sum12 = (k) => M.slice(-12).reduce((a, m) => a + (m[k] || 0), 0);
    const delta = (k) => (100 * (last[k] - yearAgo[k])) / yearAgo[k];
    const nbiShare = (100 * sum12("interest_margin")) / sum12("net_banking_income");
    const KPIS = [
      { name: "Clients actifs", key: "active_customers", val: nf(last.active_customers), sub: `<b>+${nf(delta("active_customers"), 1)} %</b> en un an`, fmt: (v) => nf(v),
        insight: `<b>${nf(last.active_customers)}</b> clients actifs en ${new Intl.DateTimeFormat("fr-FR", { month: "long", year: "numeric" }).format(new Date(last.month_start + "T00:00:00"))}, soit <b>${nf(delta("active_customers"), 1)} %</b> de plus qu'il y a un an.` },
      { name: "Encours de dépôts", key: "deposits", val: eur(last.deposits), sub: `<b>+${nf(delta("deposits"), 1)} %</b> en un an`, fmt: (v) => eur(v),
        insight: `Les clients confient <b>${eur(last.deposits)}</b> à la banque, comptes courants et épargne réunis.` },
      { name: "Produit net bancaire", key: "net_banking_income", val: eur(sum12("net_banking_income")), sub: "sur 12 mois", fmt: (v) => eur(v),
        insight: `<b>${eur(sum12("net_banking_income"))}</b> de revenus sur un an, dont <b>${pct(nbiShare)}</b> de marge d'intérêt sur les crédits.` },
      { name: "Paiements carte", key: "card_volume", val: eur(sum12("card_volume")), sub: "sur 12 mois", fmt: (v) => eur(v),
        insight: `<b>${nf(last.card_transactions)}</b> paiements carte en un mois, pour un panier moyen de <b>${nf(last.avg_basket, 0)} €</b>.` },
    ];
    $("#kpi-tabs").innerHTML = KPIS.map((k, i) => `<button class="kpi-tab${i ? "" : " on"}" role="tab" aria-selected="${!i}" data-i="${i}">
      <span class="t-name">${k.name}</span><span class="t-val">${k.val}</span><span class="t-sub">${k.sub}</span></button>`).join("");
    const showKpi = (i) => {
      const k = KPIS[i];
      document.querySelectorAll(".kpi-tab").forEach((b, j) => { b.classList.toggle("on", i === j); b.setAttribute("aria-selected", i === j); });
      $("#kpi-insight").innerHTML = k.insight;
      chart($("#c-kpi"), {
        grid: { left: 4, right: 12, top: 24, bottom: 4, containLabel: true },
        tooltip: { ...tooltipBase, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: C.gray } }, formatter: (ps) => `${month(M[ps[0].dataIndex].month_start)}<br><b>${k.fmt(ps[0].value)}</b>` },
        xAxis: { type: "category", boundaryGap: false, data: M.map((m) => month(m.month_start)), ...axisBase, splitLine: { show: false }, axisLabel: { color: C.ink3, fontSize: 12, interval: 2 } },
        yAxis: { type: "value", scale: true, splitNumber: 4, ...axisBase, axisLabel: { color: C.ink3, fontSize: 12, formatter: (v) => k.fmt(v) } },
        series: [{ type: "line", data: M.map((m) => m[k.key]), smooth: 0.35, symbol: "circle", symbolSize: 8, showSymbol: false,
          lineStyle: { width: 2.5, color: C.blue }, itemStyle: { color: C.blue, borderColor: "#fff", borderWidth: 2 },
          areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(37,125,224,.22)" }, { offset: 1, color: "rgba(37,125,224,0)" }]) } }],
      });
    };
    document.querySelectorAll(".kpi-tab").forEach((b) => b.addEventListener("click", () => showKpi(+b.dataset.i)));
    onVisible($("#c-kpi"), () => showKpi(0), 0.2);

    // ================================================================ 03 DATA SCIENCE
    const fo = F.model_ops, ro = F.rule_ops, cp = CH.campaign;
    const gE = CR.by_grade.find((g) => g.grade === "E"), gA = CR.by_grade.find((g) => g.grade === "A");
    const cmpBlock = (rows) => `<div class="legend"><span><i style="background:${C.blue}"></i>Modèle BankLens</span><span><i style="background:${C.gray}"></i>Règle actuelle</span></div>
      <div class="cmp">${rows.map((r) => {
        const mx = Math.max(r.m, r.r);
        return `<div><div class="cmp-name">${r.name}</div>
          <div class="cmp-row"><div class="cmp-track"><i data-w="${(100 * r.m) / mx}" style="background:${C.blue}" data-tip="Modèle : ${esc(r.f(r.m))}"></i></div><span class="cmp-v">${r.f(r.m)}</span></div>
          <div class="cmp-row"><div class="cmp-track"><i data-w="${(100 * r.r) / mx}" style="background:${C.gray}" data-tip="Règle actuelle : ${esc(r.f(r.r))}"></i></div><span class="cmp-v" style="color:${C.ink3}">${r.f(r.r)}</span></div></div>`;
      }).join("")}</div>`;

    const TABS = [
      { id: "fraude", label: "Fraude carte", q: "Ce paiement est-il une fraude ?", big: pct(100 * fo.recall),
        say: `des fraudes détectées, contre <b>${pct(100 * ro.recall)}</b> pour la règle actuelle.`,
        facts: [`${nf(fo.alerts_per_day, 1)} alertes par jour au lieu de ${nf(ro.alerts_per_day)} : bien moins de clients dérangés pour rien.`,
          `${eur(F.savings_vs_rule_eur)} économisés sur les trois mois de test.`,
          "Seuil fixé par le coût : une fraude manquée coûte son montant, une alerte 5 €."],
        viz: () => cmpBlock([
          { name: "Fraudes détectées", m: 100 * fo.recall, r: 100 * ro.recall, f: (v) => pct(v) },
          { name: "Montant fraudé intercepté", m: fo.fraud_amount_caught_pct, r: ro.fraud_amount_caught_pct, f: (v) => pct(v) },
          { name: "Alertes par jour (moins = mieux)", m: fo.alerts_per_day, r: ro.alerts_per_day, f: (v) => nf(v, 1) },
          { name: "Coût sur 3 mois (moins = mieux)", m: fo.cost_eur, r: ro.cost_eur, f: (v) => eur(v) },
        ]),
        after: () => document.querySelectorAll(".cmp-track i").forEach((i) => { bindTip(i, i.dataset.tip); requestAnimationFrame(() => (i.style.width = i.dataset.w + "%")); }) },
      { id: "credit", label: "Score de crédit", q: "Faut-il accorder ce prêt ?", big: nf(CR.oot_metrics.roc_auc, 2),
        say: `d'AUC sur les dossiers les plus récents, contre <b>${nf(CR.legacy_grade_oot.roc_auc, 2)}</b> pour l'ancienne note interne.`,
        facts: ["Une grille de points lisible : chaque critère rapporte des points, la décision s'explique au client et au régulateur.",
          `Un modèle plus complexe (boosting) ne fait pas mieux (${nf(CR.challenger_gbm_oot.roc_auc, 2)}) : la grille reste en place.`,
          `Classe E : ${pct(gE.default_rate_pct, 1)} de défaut, classe A : ${pct(gA.default_rate_pct, 1)}.`],
        viz: () => '<p class="viz-title">Taux de défaut observé par classe de risque</p><div class="chart" id="c-ml" style="height:320px"></div>',
        after: () => chart($("#c-ml"), {
          grid: { left: 4, right: 4, top: 28, bottom: 4, containLabel: true },
          tooltip: { ...tooltipBase, trigger: "item", formatter: (p) => { const g = CR.by_grade[p.dataIndex]; return `Classe <b>${g.grade}</b><br>Défaut observé : <b>${pct(g.default_rate_pct, 1)}</b><br>${nf(g.loans)} prêts, ${nf(g.defaults)} défauts`; } },
          xAxis: { type: "category", data: CR.by_grade.map((g) => g.grade), ...axisBase, axisLabel: { color: C.ink2, fontSize: 14, fontWeight: 700 } },
          yAxis: { type: "value", ...axisBase, axisLabel: { show: false }, splitLine: { show: false } },
          series: [{ type: "bar", barWidth: "52%", data: CR.by_grade.map((g) => ({ value: g.default_rate_pct, itemStyle: { color: GRADE[g.grade], borderRadius: [6, 6, 0, 0] } })),
            label: { show: true, position: "top", color: C.ink, fontSize: 13, fontWeight: 700, formatter: (p) => pct(p.value, 1) } }],
        }) },
      { id: "attrition", label: "Départ client", q: "Quel client va partir ?", big: `×${nf(CH.lift_top10, 1)}`,
        say: `plus efficace que le hasard : en appelant <b>10 %</b> des clients, on touche <b>${pct(CH.capture_top10_pct)}</b> des départs.`,
        facts: [`Rentabilité calculée : appeler les ${nf(cp.optimal_depth_pct)} % les plus à risque (${nf(cp.customers_called)} clients) rapporte ${eur(cp.net_gain_eur)} net.`,
          "Au-delà, chaque appel coûte plus qu'il ne rapporte : le modèle dit aussi quand s'arrêter.",
          `Premier signal de départ : ${esc((CH.feature_importance[0]?.label || "").toLowerCase())}.`],
        viz: () => '<div class="legend"><span><i style="background:#257de0"></i>Modèle BankLens</span><span><i style="background:#b8c0cc"></i>Hasard</span></div><div class="chart" id="c-ml" style="height:320px"></div>',
        after: () => chart($("#c-ml"), {
          grid: { left: 4, right: 16, top: 10, bottom: 24, containLabel: true },
          tooltip: { ...tooltipBase, trigger: "axis", formatter: (ps) => `En appelant <b>${pct(100 * ps[0].data[0])}</b> des clients<br>${ps.map((p) => `${p.seriesName} : <b>${pct(100 * p.data[1])}</b> des départs`).join("<br>")}` },
          xAxis: { type: "value", max: 1, name: "Part des clients appelés", nameLocation: "middle", nameGap: 28, nameTextStyle: { color: C.ink3 }, ...axisBase, splitLine: { show: false }, axisLabel: { color: C.ink3, formatter: (v) => pct(100 * v) } },
          yAxis: { type: "value", max: 1, ...axisBase, axisLabel: { color: C.ink3, formatter: (v) => pct(100 * v) } },
          series: [
            { name: "Modèle", type: "line", data: CH.gains, smooth: 0.25, showSymbol: false, lineStyle: { width: 2.5, color: C.blue }, itemStyle: { color: C.blue },
              areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(37,125,224,.18)" }, { offset: 1, color: "rgba(37,125,224,0)" }]) },
              markPoint: { symbol: "circle", symbolSize: 11, itemStyle: { color: C.blue, borderColor: "#fff", borderWidth: 3 }, data: [{ coord: [0.1, CH.capture_top10_pct / 100] }],
                label: { show: true, position: "right", distance: 10, color: C.ink, fontWeight: 700, fontSize: 13, formatter: `10 % appelés → ${pct(CH.capture_top10_pct)} des départs` } } },
            { name: "Hasard", type: "line", data: [[0, 0], [1, 1]], showSymbol: false, lineStyle: { width: 1.5, type: "dashed", color: C.gray }, itemStyle: { color: C.gray } },
          ],
        }) },
      { id: "profils", label: "Profils clients", q: "À qui parle-t-on ?", big: String(SEG.k),
        say: "profils de clients trouvés dans les données, sans idée préconçue.",
        facts: ["K-means sur 11 comportements : revenus, dépenses, épargne, part du numérique, ancienneté…",
          "Le nombre de profils est choisi par la mesure de silhouette, pas à l'œil.",
          "Chaque profil est nommé automatiquement pour être utilisable par le marketing."],
        viz: () => {
          const cols = [C.blue, C.orange, C.aqua, C.violet, "#ee7fac", "#f2a600"];
          return `<div class="personas">${SEG.personas.map((p, i) => `<div class="persona">
            <div class="persona-top"><span class="persona-n"><i style="background:${cols[i]}"></i>${esc(p.persona)}</span><span class="persona-p">${pct(p.share_pct)}</span></div>
            <div class="persona-bar"><i style="width:${p.share_pct}%;background:${cols[i]}"></i></div>
            <dl><dt>Revenu mensuel</dt><dd>${eur(p.monthly_income)}</dd><dt>Dépenses carte / mois</dt><dd>${eur(p.avg_monthly_spend_3m)}</dd><dt>Épargne</dt><dd>${eur(p.savings_balance)}</dd></dl></div>`).join("")}</div>`;
        } },
    ];
    $("#ml-tabs").innerHTML = TABS.map((t, i) => `<button class="ml-tab${i ? "" : " on"}" role="tab" aria-selected="${!i}" data-i="${i}">${t.label}</button>`).join("");
    const showMl = (i) => {
      const t = TABS[i];
      document.querySelectorAll(".ml-tab").forEach((b, j) => { b.classList.toggle("on", i === j); b.setAttribute("aria-selected", i === j); });
      const old = echarts.getInstanceByDom($("#c-ml") || document.createElement("div"));
      if (old) { charts.splice(charts.indexOf(old), 1); old.dispose(); }
      $("#ml-q").textContent = t.q;
      $("#ml-big").textContent = t.big;
      $("#ml-say").innerHTML = t.say;
      $("#ml-facts").innerHTML = t.facts.map((f) => `<li>${f}</li>`).join("");
      $("#ml-viz").innerHTML = t.viz();
      [$(".ml-text"), $("#ml-viz")].forEach((el) => { el.classList.remove("fade-in"); void el.offsetWidth; el.classList.add("fade-in"); });
      t.after?.();
    };
    document.querySelectorAll(".ml-tab").forEach((b) => b.addEventListener("click", () => showMl(+b.dataset.i)));
    onVisible($(".ml-card"), () => showMl(Math.min(TABS.length - 1, +new URLSearchParams(location.search).get("ml") || 0)), 0.2);

    // ================================================================ 04 SIMULATEUR (vraie grille, rejouée ici)
    const card = {};
    CR.scorecard.forEach((r) => (card[r.variable] ||= []).push(r));
    const ptsOf = (v, x) => {
      const rows = card[v];
      if (!rows) return 0;
      if (rows[0].value !== undefined) return (rows.find((r) => r.value === x) || rows[0]).points;
      const hit = rows.find((r) => (r.lo == null || x >= r.lo) && (r.hi == null || x < r.hi));
      if (hit) return hit.points;
      return (x < (rows[0].lo ?? -Infinity) ? rows[0] : rows[rows.length - 1]).points;
    };
    const span = (v) => { const p = (card[v] || []).map((r) => r.points); return [Math.min(...p), Math.max(...p)]; };
    const S = { employment: "CDI", age_at_origination: 34, debt_to_income: 0.18, avg_balance_90d: 1800, principal: 12000, term_months: 48 };
    const EMP = [["CDI", "CDI"], ["CDD", "CDD"], ["INDEPENDANT", "Indépendant"], ["RETRAITE", "Retraité"], ["SANS_EMPLOI", "Sans emploi"]];
    const SL = [
      { k: "age_at_origination", label: "Âge", min: 18, max: 80, step: 1, f: (v) => `${v} ans` },
      { k: "debt_to_income", label: "Taux d'effort (mensualité / revenu)", min: 0, max: 0.5, step: 0.01, f: (v) => pct(100 * v) },
      { k: "avg_balance_90d", label: "Solde moyen du compte (3 mois)", min: -500, max: 12000, step: 100, f: (v) => eur(v) },
      { k: "principal", label: "Montant emprunté", min: 1000, max: 40000, step: 500, f: (v) => eur(v) },
      { k: "term_months", label: "Durée du prêt", min: 12, max: 96, step: 6, f: (v) => `${v} mois` },
    ];
    $("#sim-form").innerHTML = `<div class="field"><div class="field-top"><span class="f-name">Situation professionnelle</span></div>
      <div class="pills" role="radiogroup" aria-label="Situation professionnelle">${EMP.map(([v, l]) => `<button type="button" class="pill${v === S.employment ? " on" : ""}" role="radio" aria-checked="${v === S.employment}" data-v="${v}">${l}</button>`).join("")}</div></div>` +
      SL.map((s) => `<div class="field"><div class="field-top"><label for="r-${s.k}">${s.label}</label><output id="o-${s.k}"></output></div>
        <input type="range" id="r-${s.k}" min="${s.min}" max="${s.max}" step="${s.step}" value="${S[s.k]}"></div>`).join("");

    const LABEL = { employment: "Situation pro.", age_at_origination: "Âge", debt_to_income: "Taux d'effort", avg_balance_90d: "Solde moyen", principal: "Montant", term_months: "Durée" };
    const decide = (g) => ({ A: "Accord automatique", B: "Accord", C: "Étude par un conseiller", D: "Étude approfondie", E: "Refus recommandé" }[g]);
    const sim = () => {
      // Les critères non exposés sont fixés à un profil type ; le solde minimum et les jours à découvert suivent le solde moyen.
      const x = {
        ...S, tenure_months: 36, min_balance_90d: S.avg_balance_90d * 0.5 - 600, days_negative_90d: S.avg_balance_90d < 300 ? 25 : S.avg_balance_90d < 1200 ? 8 : 2,
        savings_at_origination: 2500, n_income_90d: 3, income_cv_90d: 0.02, agios_90d: 12, card_spend_to_income: 0.3, complaints_90d: 0,
        declared_income: 2300, product: "CONSOMMATION", segment: "PARTICULIER",
      };
      const score = Object.keys(card).reduce((a, v) => a + ptsOf(v, x[v]), 0);
      const grade = score >= 680 ? "A" : score >= 640 ? "B" : score >= 600 ? "C" : score >= 560 ? "D" : "E";
      const pd = 1 / (1 + CR.scaling.base_odds * Math.pow(2, (score - CR.scaling.base_score) / CR.scaling.pdo));
      $("#s-score").textContent = nf(score);
      $("#g-arc").style.strokeDasharray = `${Math.max(1, Math.min(100, ((score - 480) / 280) * 100))} 100`;
      const gEl = $("#s-grade");
      gEl.textContent = grade; gEl.style.background = GRADE[grade];
      $("#s-decision").textContent = decide(grade);
      $("#s-pd").textContent = `Classe ${grade} · probabilité de défaut à 9 mois : ${pct(100 * pd, 1)}`;
      $("#s-contrib").innerHTML = '<p class="contrib-title">Points apportés par chaque critère</p>' + Object.keys(LABEL).map((v) => {
        const p = ptsOf(v, x[v]), [lo, hi] = span(v), w = hi > lo ? (100 * (p - lo)) / (hi - lo) : 50;
        return `<div class="ct"><span>${LABEL[v]}</span><div class="ct-track"><i style="width:${Math.max(4, w)}%"></i></div><b>${p} pts</b></div>`;
      }).join("") + '<p class="sim-note">Barre pleine : le meilleur niveau possible pour ce critère. Autres critères fixés à un profil type.</p>';
    };
    const paint = (el) => el.style.setProperty("--p", `${(100 * (el.value - el.min)) / (el.max - el.min)}%`);
    SL.forEach((s) => {
      const el = $(`#r-${s.k}`), out = $(`#o-${s.k}`);
      const upd = () => { S[s.k] = +el.value; out.textContent = s.f(+el.value); paint(el); sim(); };
      el.addEventListener("input", upd);
      out.textContent = s.f(S[s.k]); paint(el);
    });
    document.querySelectorAll(".pill").forEach((b) => b.addEventListener("click", () => {
      S.employment = b.dataset.v;
      document.querySelectorAll(".pill").forEach((p) => { p.classList.toggle("on", p === b); p.setAttribute("aria-checked", p === b); });
      sim();
    }));
    sim();

    // ================================================================ 05 PRODUCTION
    const prod = [
      { bg: "#e8f1fc", fg: C.blue, ic: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M8 7.5l3 8M16 7.5l-3 8"/>',
        b: `${nTasks} tâches`, h: "Orchestrateur", p: "Dépendances, reprises automatiques, journal de chaque exécution. Version Airflow fournie." },
      { bg: "#efeafd", fg: C.violet, ic: '<path d="M4 7l8-4 8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4"/><path d="M4 17l8 4 8-4"/>',
        b: `${nModels} modèles`, h: "Registre versionné", p: "Chaque version garde ses métriques et son empreinte ; l'API sert toujours la meilleure." },
      { bg: "#e6f8f3", fg: "#00896e", ic: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
        b: `PSI ${nf(MO.score_psi, 3)}`, h: "Surveillance de la dérive", p: `Les données du dernier mois comparées à l'entraînement : ${MO.score_status === "stable" ? "stables" : esc(MO.score_status)}. Alerte au-delà de 0,25.` },
      { bg: "#fdf0e8", fg: "#c4531c", ic: '<path d="M8 9l-4 3 4 3M16 9l4 3-4 3M13.5 6l-3 12"/>',
        b: "API", h: "Scores en temps réel", p: "FastAPI : un score de fraude ou de crédit, avec ses raisons, en quelques millisecondes." },
    ];
    $("#prod").innerHTML = prod.map((x) => `<div class="card prod reveal"><div class="ic" style="background:${x.bg};color:${x.fg}"><svg viewBox="0 0 24 24">${x.ic}</svg></div><b>${x.b}</b><h3>${x.h}</h3><p>${x.p}</p></div>`).join("");

    // ================================================================ apparition, navigation
    const ioR = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); ioR.unobserve(e.target); } }), { threshold: 0.12 });
    document.querySelectorAll(".reveal").forEach((el, i) => { el.style.transitionDelay = `${(i % 4) * 70}ms`; ioR.observe(el); });

    const nav = $("#nav"), secs = ["top", "donnees", "analyse", "modeles", "simulateur", "production"].map((id) => document.getElementById(id));
    const onScroll = () => {
      const y = 66;
      const cur = secs.find((s) => { const r = s.getBoundingClientRect(); return r.top <= y && r.bottom > y; }) || secs[0];
      const dark = cur.id === "top" || cur.id === "simulateur";
      nav.classList.toggle("solid", !dark);
      nav.classList.toggle("on-dark", dark && scrollY > 10);
      document.querySelectorAll(".links a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + cur.id));
    };
    addEventListener("scroll", onScroll, { passive: true });
    if (location.hash && document.querySelector(location.hash)) document.querySelector(location.hash).scrollIntoView();
    onScroll();
  }
})();
