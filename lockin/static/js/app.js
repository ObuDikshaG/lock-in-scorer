(() => {
  "use strict";

  /* ---------- helpers (all DOM is built with textContent, never innerHTML) ---------- */
  function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false) continue;
      el.append(c);
    }
    return el;
  }
  const $ = (sel) => document.querySelector(sel);
  const fmt = (n) => (n === null || n === undefined ? "n/a" : String(Math.round(n * 10) / 10));
  const riskClass = (c) => ({ Low: "risk-low", Medium: "risk-medium", High: "risk-high" }[c] || "risk-na");
  const riskText = (c) => (c === "Not assessable" ? c : `${c} risk`);

  async function request(path, options) {
    const res = await fetch(path, options);
    let data = null;
    try { data = await res.json(); } catch (_) { /* non-JSON error */ }
    if (!res.ok) {
      const err = new Error((data && data.error) || `Request failed (${res.status})`);
      err.details = (data && data.details) || [];
      throw err;
    }
    return data;
  }
  const post = (path, body) => request(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });

  async function download(payload, format) {
    const res = await fetch(`/api/report?format=${format}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error("Could not create the report. Check the inputs and try again.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = h("a", { href: url, download: `lock-in-assessment.${format}` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function showError(container, err) {
    container.replaceChildren(h("div", { class: "error", role: "alert" },
      h("strong", { text: err.message }),
      err.details && err.details.length ? h("ul", {}, err.details.map((d) => h("li", { text: d }))) : null));
  }

  /* ---------- architecture input form ---------- */
  let formCounter = 0;
  function createForm(root, catalog, examples) {
    const uid = `f${formCounter++}`;
    const state = { selected: new Set(), customs: [] };
    const byId = Object.fromEntries(catalog.services.map((s) => [s.id, s]));

    const nameInput = h("input", { type: "text", maxlength: 80, placeholder: "e.g. Order Management Platform", "aria-label": "Application name" });
    const providerSel = h("select", { "aria-label": "Primary cloud provider" }, catalog.providers.map((p) => h("option", { value: p, text: p })));
    const exampleSel = h("select", { "aria-label": "Load an example" }, h("option", { value: "", text: "Load an example…" }),
      examples.map((e, i) => h("option", { value: String(i), text: e.label })));
    const search = h("input", { type: "search", placeholder: "Search services…", "aria-label": "Search services" });
    const catSel = h("select", { "aria-label": "Filter by category" }, h("option", { value: "", text: "All categories" }),
      Object.entries(catalog.categories).map(([k, v]) => h("option", { value: k, text: v.label })));
    const list = h("div", { class: "svc-list" });
    const chips = h("div", { class: "chips" });
    const count = h("span", { class: "count" });

    const cName = h("input", { type: "text", maxlength: 80, placeholder: "Custom service name", "aria-label": "Custom service name" });
    const cCat = h("select", { "aria-label": "Custom service category" },
      Object.entries(catalog.categories).map(([k, v]) => h("option", { value: k, text: v.label })));
    const cMode = h("select", { "aria-label": "Custom service characteristics" },
      h("option", { value: "unknown", text: "Unknown: flag for manual assessment" }),
      h("option", { value: "declare", text: "I know its characteristics: declare them" }));
    const attrBox = h("div", { class: "attr-grid hidden" });
    const attrSels = {};
    for (const f of catalog.factors) {
      const sel = h("select", {}, f.options.map((o) => h("option", { value: o.value, text: o.label })));
      attrSels[f.attribute] = sel;
      attrBox.append(h("label", { class: "field" }, h("span", { text: f.label }), h("small", { text: f.question }), sel));
    }
    cMode.addEventListener("change", () => attrBox.classList.toggle("hidden", cMode.value !== "declare"));

    function addCustom() {
      const name = cName.value.trim();
      if (!name) { cName.focus(); return; }
      const item = { name, category: cCat.value };
      if (cMode.value === "declare") {
        item.attributes = Object.fromEntries(Object.entries(attrSels).map(([k, s]) => [k, s.value]));
      }
      state.customs.push(item);
      cName.value = "";
      renderChips();
    }

    function chip(label, tag, onRemove) {
      return h("span", { class: "chip" }, label, tag ? h("em", { text: tag }) : null,
        h("button", { type: "button", "aria-label": `Remove ${label}`, onclick: onRemove, text: "×" }));
    }
    function renderChips() {
      chips.replaceChildren();
      for (const id of state.selected) {
        chips.append(chip(byId[id].name, "", () => { state.selected.delete(id); renderList(); renderChips(); }));
      }
      state.customs.forEach((c, i) => chips.append(
        chip(c.name, c.attributes ? "custom, declared" : "custom, unassessed", () => { state.customs.splice(i, 1); renderChips(); })));
      count.textContent = `${state.selected.size + state.customs.length} service(s) selected`;
    }
    function renderList() {
      const q = search.value.trim().toLowerCase();
      list.replaceChildren();
      for (const [ckey, cmeta] of Object.entries(catalog.categories)) {
        if (catSel.value && catSel.value !== ckey) continue;
        const items = catalog.services.filter((s) => s.category === ckey &&
          (!q || `${s.name} ${s.provider} ${(s.aliases || []).join(" ")}`.toLowerCase().includes(q)));
        if (!items.length) continue;
        list.append(h("div", { class: "svc-group", text: cmeta.label }));
        for (const s of items) {
          const id = `${uid}-${s.id}`;
          const cb = h("input", { type: "checkbox", id });
          cb.checked = state.selected.has(s.id);
          cb.addEventListener("change", () => {
            if (cb.checked) state.selected.add(s.id); else state.selected.delete(s.id);
            renderChips();
          });
          list.append(h("label", { class: "svc-item", for: id }, cb, h("span", { text: s.name }), h("span", { class: "svc-prov", text: s.provider })));
        }
      }
      if (!list.children.length) list.append(h("p", { class: "count", text: "No matching services. Add it as a custom service below." }));
    }
    search.addEventListener("input", renderList);
    catSel.addEventListener("change", renderList);

    function setPayload(p) {
      nameInput.value = p.name || "";
      if (catalog.providers.includes(p.provider)) providerSel.value = p.provider;
      state.selected = new Set((p.services || []).filter((s) => s.service_id && byId[s.service_id]).map((s) => s.service_id));
      state.customs = (p.services || []).filter((s) => !s.service_id).map((s) => ({ ...s }));
      renderList(); renderChips();
    }
    function getPayload() {
      return {
        name: nameInput.value, provider: providerSel.value,
        services: [...[...state.selected].map((id) => ({ service_id: id })), ...state.customs],
      };
    }
    exampleSel.addEventListener("change", () => {
      if (exampleSel.value !== "") setPayload(examples[Number(exampleSel.value)]);
      exampleSel.value = "";
    });

    root.replaceChildren(
      h("div", { class: "card" },
        h("div", { class: "grid-2" },
          h("label", { class: "field" }, h("span", { text: "Application name" }), nameInput),
          h("label", { class: "field" }, h("span", { text: "Cloud provider (descriptive only, does not change the score)" }), providerSel))),
      h("div", { class: "card" },
        h("div", { class: "row-between" }, h("h3", { text: "Services and technologies" }), h("div", {}, exampleSel)),
        h("div", { class: "toolbar" }, search, catSel), list, chips, h("div", {}, count)),
      h("div", { class: "card" },
        h("h3", { text: "Add a custom service" }),
        h("div", { class: "toolbar" }, cName, cCat, cMode),
        attrBox,
        h("div", { class: "actions" }, h("button", { type: "button", class: "btn btn-secondary", onclick: addCustom, text: "Add custom service" }))));
    renderList(); renderChips();
    return { getPayload, setPayload };
  }

  /* ---------- result rendering ---------- */
  function gauge(score, cls, small) {
    const g = h("div", { class: `gauge ${cls}${small ? " sm" : ""}` },
      h("div", { class: "gauge-inner" }, h("strong", { text: fmt(score) }), h("span", { text: "out of 100" })));
    g.style.setProperty("--pct", score === null ? 0 : score);
    return g;
  }
  function scaleBar(score) {
    const bar = h("div", { class: "scale", role: "img", "aria-label": "Risk scale: Low 0 to 30, Medium 31 to 60, High 61 to 100" },
      h("span", { class: "z z-low", text: "Low 0–30" }), h("span", { class: "z z-med", text: "Medium 31–60" }), h("span", { class: "z z-high", text: "High 61–100" }));
    if (score !== null) { const m = h("i", { class: "marker" }); m.style.setProperty("--pos", score); bar.append(m); }
    return bar;
  }
  function barRow(label, pct, valueText, alt) {
    const fill = h("i", { class: alt ? "b" : "" });
    fill.style.width = `${Math.max(0, Math.min(100, pct || 0))}%`;
    return h("div", { class: "bar-row" }, h("span", { text: label }), h("div", { class: "bar" }, fill), h("span", { class: "bar-val", text: valueText }));
  }
  function serviceDetails(s) {
    return h("details", { class: "svc" },
      h("summary", {},
        h("div", {}, h("div", { class: "svc-title", text: s.name }),
          h("div", { class: "svc-sub", text: `${s.provider}, ${s.category}${s.source === "user_declared" ? ", declared by you" : ""}` })),
        h("div", { class: "svc-score" }, h("span", { class: "svc-sub", text: `${fmt(s.share_percent)}% weight, ${fmt(s.contribution)} pts` }),
          h("strong", { text: fmt(s.score) }), h("span", { class: `badge ${riskClass(s.classification)}`, text: s.classification }))),
      h("div", { class: "svc-body" },
        h("p", { text: s.explanation }),
        h("div", { class: "table-scroll" }, h("table", {},
          h("thead", {}, h("tr", {}, h("th", { text: "Factor" }), h("th", { text: "Rating" }), h("th", { class: "num", text: "Points" }))),
          h("tbody", {}, s.factors.map((f) => h("tr", {}, h("td", { text: f.label }), h("td", { text: f.choice_label }),
            h("td", { class: "num", text: `${fmt(f.points)} / ${fmt(f.max_points)}` })))))),
        h("p", { class: "svc-sub", text: `Basis: ${s.basis}` })));
  }
  function reportButtons(payload, container) {
    const run = (fmtName) => async (ev) => {
      const btn = ev.currentTarget; btn.disabled = true;
      try { await download(payload, fmtName); } catch (e) { showError(container, e); } finally { btn.disabled = false; }
    };
    return h("div", { class: "actions" },
      h("button", { type: "button", class: "btn btn-secondary", onclick: run("html"), text: "Download report (HTML)" }),
      h("button", { type: "button", class: "btn btn-secondary", onclick: run("json"), text: "Download data (JSON)" }));
  }
  function renderAssessment(container, r, payload) {
    const o = r.overall;
    const cov = o.coverage;
    const nodes = [];
    nodes.push(h("div", { class: "card" },
      h("div", { class: "result-head" }, gauge(o.score, riskClass(o.classification)),
        h("div", { class: "result-meta" },
          h("h2", { text: r.application }),
          h("span", { class: `badge ${riskClass(o.classification)}`, text: riskText(o.classification) }),
          h("p", { text: `Provider: ${r.provider}. ${cov.rated} of ${cov.total} service(s) rated (${cov.percent}% coverage).` }),
          o.range_if_unassessed ? h("p", { text: `If the unassessed services were rated best or worst case, the score would fall between ${fmt(o.range_if_unassessed.min)} and ${fmt(o.range_if_unassessed.max)}.` }) : null)),
      scaleBar(o.score)));
    if (r.unassessed.length) {
      nodes.push(h("div", { class: "warn", role: "status" }, h("strong", { text: "Manual assessment needed." }),
        h("ul", {}, r.unassessed.map((u) => h("li", { text: `${u.name} (${u.category}): ${u.reason}` })))));
    }
    if (r.services.length) {
      nodes.push(h("div", { class: "card" }, h("h3", { text: "Risk breakdown by factor" }),
        h("p", { class: "svc-sub", text: "Each bar is the weighted average level (0 to 100). Points add up to the overall score." }),
        r.factor_breakdown.map((f) => barRow(`${f.label} (${Math.round(f.weight * 100)}%)`, f.average_score, `${fmt(f.average_score)} avg, ${fmt(f.contribution)} / ${fmt(f.max_contribution)} pts`))));
      nodes.push(h("div", { class: "card" }, h("h3", { text: "Breakdown by category" }),
        r.category_breakdown.map((c) => barRow(`${c.label} (${c.count})`, c.average_score, `${fmt(c.average_score)} avg, ${fmt(c.contribution)} pts`))));
      nodes.push(h("div", { class: "card" }, h("h3", { text: "Service analysis" }),
        h("p", { class: "svc-sub", text: "Sorted by contribution to the overall score. Open a service to see its factor ratings." }),
        r.services.map(serviceDetails)));
    }
    nodes.push(h("div", { class: "card" }, h("h3", { text: "Recommendations" }),
      r.recommendations.length ? r.recommendations.map((rec) => h("div", { class: "rec" },
        h("span", { class: `prio ${rec.priority}`, text: rec.priority }),
        h("div", {}, h("h4", { text: rec.title }), h("p", { text: rec.detail })))) : h("p", { text: "No recommendations." })));
    const holder = h("div", {});
    nodes.push(holder, reportButtons(payload, holder));
    nodes.push(h("p", { class: "svc-sub" }, "How is this calculated? See the ", h("a", { href: "/methodology", text: "scoring methodology" }), "."));
    container.replaceChildren(...nodes);
    container.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function renderCompare(container, data, payloads) {
    const { a, b, comparison: c } = data;
    const side = (r) => h("div", { class: "card" }, h("div", { class: "result-head" }, gauge(r.overall.score, riskClass(r.overall.classification), true),
      h("div", { class: "result-meta" }, h("h2", { text: r.application }), h("span", { class: `badge ${riskClass(r.overall.classification)}`, text: riskText(r.overall.classification) }),
        h("p", { text: `${r.overall.coverage.rated} of ${r.overall.coverage.total} services rated` }))));
    const nodes = [h("div", { class: "card" }, h("h3", { text: "Result" }), h("p", { text: c.summary }),
      c.score_delta !== null ? h("p", { class: c.score_delta > 0 ? "delta-up" : "delta-down", text: `B minus A: ${c.score_delta > 0 ? "+" : ""}${fmt(c.score_delta)} points` }) : null),
      h("div", { class: "compare-head" }, side(a), side(b))];
    if (c.factors) {
      nodes.push(h("div", { class: "card" }, h("h3", { text: "Factor comparison (average, 0 to 100)" }),
        h("div", { class: "table-scroll" }, h("table", {},
          h("thead", {}, h("tr", {}, h("th", { text: "Factor" }), h("th", { class: "num", text: "A" }), h("th", { class: "num", text: "B" }), h("th", { class: "num", text: "B minus A" }))),
          h("tbody", {}, c.factors.map((f) => h("tr", {}, h("td", { text: f.label }), h("td", { class: "num", text: fmt(f.a) }), h("td", { class: "num", text: fmt(f.b) }),
            h("td", { class: `num ${f.delta > 0 ? "delta-up" : f.delta < 0 ? "delta-down" : ""}`, text: `${f.delta > 0 ? "+" : ""}${fmt(f.delta)}` }))))))));
    }
    const col = (r, p) => {
      const holder = h("div", {});
      return h("div", {}, h("h3", { class: "side-title", text: `${r.application}: services` }),
        r.unassessed.length ? h("div", { class: "warn" }, `${r.unassessed.length} service(s) need manual assessment: ${r.unassessed.map((u) => u.name).join(", ")}`) : null,
        r.services.map(serviceDetails), holder, reportButtons(p, holder));
    };
    nodes.push(h("div", { class: "compare-grid" }, col(a, payloads.a), col(b, payloads.b)));
    container.replaceChildren(...nodes);
    container.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /* ---------- start-up ---------- */
  async function init() {
    const out = $("#assess-results");
    let catalog, examples;
    try {
      [catalog, { examples }] = await Promise.all([request("/api/catalog"), request("/api/examples")]);
    } catch (e) {
      showError(out, new Error("Could not load the service catalog. Refresh the page.")); return;
    }
    const formA1 = createForm($("#assess-form"), catalog, examples);
    const formA = createForm($("#compare-form-a"), catalog, examples);
    const formB = createForm($("#compare-form-b"), catalog, examples);

    $("#assess-btn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget; const payload = formA1.getPayload();
      btn.disabled = true; btn.textContent = "Calculating…";
      try { renderAssessment(out, await post("/api/assess", payload), payload); } catch (e) { showError(out, e); }
      finally { btn.disabled = false; btn.textContent = "Calculate lock-in score"; }
    });
    $("#compare-btn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget; const payloads = { a: formA.getPayload(), b: formB.getPayload() };
      const box = $("#compare-results");
      btn.disabled = true; btn.textContent = "Comparing…";
      try { renderCompare(box, await post("/api/compare", payloads), payloads); } catch (e) { showError(box, e); }
      finally { btn.disabled = false; btn.textContent = "Compare architectures"; }
    });
    document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("is-active", t === tab));
      $("#view-assess").classList.toggle("hidden", tab.dataset.view !== "assess");
      $("#view-compare").classList.toggle("hidden", tab.dataset.view !== "compare");
    }));
  }
  init();
})();
