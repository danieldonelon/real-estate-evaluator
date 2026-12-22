const state = {
  spec: null,
  mode: "rental",
  values: {},
  timer: null,
  report: null,
  view: "deal",
  projects: [],
  comparePick: new Set(),
  includeOpen: true,
  compareReport: null,
};

const moneyFmt = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function fmt(value, format) {
  if (value == null || Number.isNaN(Number(value)) && format !== "text") return "n/a";
  if (format === "text") return String(value);
  const number = Number(value);
  if (!Number.isFinite(number)) return "n/a";
  if (format === "money") return moneyFmt.format(number);
  if (format === "pct") return `${(number * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })}%`;
  if (format === "x") return `${number.toLocaleString("en-US", { maximumFractionDigits: 2 })}×`;
  if (format === "year") return `Year ${number}`;
  return number.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function scoreClass(value) {
  if (value == null) return "";
  if (value >= 75) return "good";
  if (value >= 50) return "watch";
  return "bad";
}

async function getJSON(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}

function defaultsFor(mode) {
  const values = {};
  for (const section of state.spec[mode].sections) {
    for (const field of section.fields) values[field.key] = field.default;
  }
  return values;
}

function optionValue(option) {
  return typeof option === "string" ? option : option.value;
}

function optionLabel(option) {
  return typeof option === "string" ? option : option.label;
}

function parseField(field, raw) {
  if (field.type === "text" || field.type === "select") return raw;
  if (field.type === "bool") return Boolean(raw);
  const number = parseFloat(String(raw).replace(/[$,\s]/g, ""));
  if (!Number.isFinite(number)) return 0;
  if (field.type === "percent") return number / 100;
  if (field.type === "int") return Math.round(number);
  return number;
}

function displayValue(field, value) {
  if (field.type === "percent") {
    const shown = Number(value) * 100;
    return Number.isFinite(shown) ? String(Math.round(shown * 1000) / 1000) : "";
  }
  if (field.type === "money" && value) return Number(value).toLocaleString("en-US");
  if (value == null) return "";
  return String(value);
}

function visible(field) {
  if (!field.show_if) return true;
  const [key, expected] = field.show_if;
  return state.values[state.mode][key] === expected;
}

function renderModes() {
  const nav = document.getElementById("modes");
  nav.innerHTML = "";
  for (const [mode, spec] of Object.entries(state.spec)) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = spec.title;
    button.className = mode === state.mode ? "active" : "";
    button.addEventListener("click", () => {
      state.mode = mode;
      setView("deal");
      renderModes();
      renderForm();
      analyze();
    });
    nav.appendChild(button);
  }
}

function renderForm() {
  const spec = state.spec[state.mode];
  const panel = document.getElementById("form-panel");
  panel.innerHTML = `<p class="blurb">${esc(spec.blurb)}</p>`;
  for (const section of spec.sections) {
    const wrap = document.createElement("div");
    wrap.className = "section";
    wrap.innerHTML = `<h2>${esc(section.title)}</h2>`;
    const grid = document.createElement("div");
    grid.className = "fields";
    for (const field of section.fields) {
      const label = document.createElement("label");
      label.className = `field${field.wide ? " wide" : ""}${field.type === "bool" ? " check-field" : ""}${visible(field) ? "" : " hidden"}`;
      label.dataset.key = field.key;
      const value = state.values[state.mode][field.key];
      if (field.type === "bool") {
        label.innerHTML = `<input type="checkbox" ${value ? "checked" : ""}><span>${esc(field.label)}</span>`;
        label.querySelector("input").addEventListener("change", (event) => {
          state.values[state.mode][field.key] = event.target.checked;
          updateVisibility();
          schedule();
        });
      } else if (field.type === "select") {
        const options = (field.options || []).map((option) => {
          const selected = optionValue(option) === value ? " selected" : "";
          return `<option value="${esc(optionValue(option))}"${selected}>${esc(optionLabel(option))}</option>`;
        }).join("");
        label.innerHTML = `<span>${esc(field.label)}</span><select>${options}</select>${field.hint ? `<span class="hint">${esc(field.hint)}</span>` : ""}`;
        label.querySelector("select").addEventListener("change", (event) => {
          state.values[state.mode][field.key] = event.target.value;
          updateVisibility();
          schedule();
        });
      } else {
        const step = field.type === "int" ? "1" : "any";
        label.innerHTML = `<span>${esc(field.label)}</span><input inputmode="decimal" step="${step}" value="${esc(displayValue(field, value))}">${field.hint ? `<span class="hint">${esc(field.hint)}</span>` : ""}`;
        const input = label.querySelector("input");
        input.addEventListener("input", () => {
          state.values[state.mode][field.key] = parseField(field, input.value);
          schedule();
        });
        input.addEventListener("blur", () => {
          input.value = displayValue(field, state.values[state.mode][field.key]);
        });
      }
      grid.appendChild(label);
    }
    wrap.appendChild(grid);
    panel.appendChild(wrap);
  }
}

function updateVisibility() {
  const fields = state.spec[state.mode].sections.flatMap((section) => section.fields);
  for (const field of fields) {
    const node = document.querySelector(`#form-panel .field[data-key="${field.key}"]`);
    if (!node) continue;
    node.classList.toggle("hidden", !visible(field));
  }
}

function schedule() {
  clearTimeout(state.timer);
  state.timer = setTimeout(analyze, 250);
}

async function analyze() {
  const report = document.getElementById("report");
  if (!state.report) report.innerHTML = `<p class="status">Calculating…</p>`;
  try {
    const payload = { mode: state.mode, ...state.values[state.mode] };
    state.report = await getJSON("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    renderReport();
  } catch (error) {
    report.innerHTML = `<div class="callout"><h3>Could not calculate</h3><p>${esc(error.message)}</p></div>`;
  }
}

function renderReport() {
  const data = state.report;
  const report = document.getElementById("report");
  const scores = data.scores || {};
  report.innerHTML = `
    <div class="verdict">
      <h2>${esc(data.name || "Deal")}</h2>
      <p>${esc(data.place ? data.place + ". " : "")}${esc(data.verdict || "")}</p>
    </div>
    <div class="scores">
      ${scoreBlock("Performance", scores.performance, "Returns against your targets")}
      ${scoreBlock("Reliability", scores.reliability, "Share of stress tests that still work")}
      ${scoreBlock("Feasibility", scores.feasibility, "Share of the base-case checks")}
    </div>
    <div class="cards">${(data.cards || []).map(cardHTML).join("")}</div>
    ${warningsHTML(data.warnings)}
    <div class="two">
      <div class="callout"><h3>Checks</h3><ul class="check-list">${(data.checks || []).map(checkHTML).join("")}</ul></div>
      <div class="callout"><h3>Stress tests</h3>${stressHTML(data.stress)}</div>
    </div>
    ${maxHTML(data.max_prices)}
    ${stackHTML(data.stack)}
    <div class="table-wrap chart-wrap"><h3>Chart</h3><canvas id="chart"></canvas></div>
    ${(data.tables || []).map(tableHTML).join("")}
    ${sensitivityHTML(data.sensitivity)}
    <details>
      <summary>Equations used</summary>
      <ul class="equations">${(data.equations || []).map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
    </details>
  `;
  const canvas = document.getElementById("chart");
  if (!data.chart) {
    canvas.closest(".chart-wrap").remove();
  } else {
    drawChart(canvas, data.chart, state.mode);
  }
}

function scoreBlock(label, value, hint) {
  const shown = value == null ? "n/a" : Math.round(value);
  return `<div class="score ${scoreClass(value)}"><span>${esc(label)}</span><b>${shown}</b><span class="hint">${esc(hint)}</span></div>`;
}

function cardHTML(card) {
  const klass = `card ${card.primary ? "primary" : ""} ${card.tone || ""}`;
  return `<article class="${klass}"><span class="label">${esc(card.label)}</span><strong>${esc(fmt(card.value, card.format))}</strong><span class="hint">${esc(card.hint || "")}</span></article>`;
}

function checkHTML(check) {
  return `<li><span class="pill ${esc(check.status)}">${esc(check.status)}</span><span><b>${esc(check.name)}.</b> ${esc(check.detail)}</span></li>`;
}

function warningsHTML(warnings) {
  if (!warnings || !warnings.length) return "";
  return `<div class="callout"><h3>Notes</h3><ul class="warnings">${warnings.map((line) => `<li>${esc(line)}</li>`).join("")}</ul></div>`;
}

function stressHTML(rows) {
  if (!rows || !rows.length) return "<p>No stress tests.</p>";
  const mode = state.mode;
  const head = mode === "flip"
    ? ["Shock", "Profit", "IRR", "Still works"]
    : mode === "occupy"
      ? ["Shock", "Advantage", "Still favors buying"]
      : ["Shock", "Cash flow", "DSCR", "IRR", "Still works"];
  const body = rows.map((row) => {
    const cells = [`<td>${esc(row.name)}</td>`];
    if (mode === "occupy") {
      cells.push(`<td class="${row.cash_flow >= 0 ? "pos" : "neg"}">${esc(fmt(row.cash_flow, "money"))}</td>`);
    } else {
      cells.push(`<td>${esc(fmt(row.cash_flow, "money"))}</td>`);
      if (mode !== "flip") cells.push(`<td>${esc(fmt(row.dscr, "x"))}</td>`);
      cells.push(`<td>${esc(fmt(row.irr, "pct"))}</td>`);
    }
    cells.push(`<td><span class="pill ${row.holds ? "pass" : "fail"}">${row.holds ? "Yes" : "No"}</span></td>`);
    return `<tr>${cells.join("")}</tr>`;
  }).join("");
  return `<div class="table-wrap" style="border:0;box-shadow:none;padding:0"><table><thead><tr>${head.map((label) => `<th>${esc(label)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function maxHTML(rows) {
  if (!rows || !rows.length) return "";
  const body = rows.map((row) => `<tr><td>${esc(row.metric)}</td><td>${esc(fmt(row.price, "money"))}</td><td>${esc(row.note || "")}</td></tr>`).join("");
  return `<div class="table-wrap"><h3>Highest price that still hits the target</h3><table><thead><tr><th>Test</th><th>Max price</th><th>How it is solved</th></tr></thead><tbody>${body}</tbody></table></div>`;
}

function stackHTML(stack) {
  if (!stack || !stack.length) return "";
  const total = Math.max(...stack.map((row) => Math.abs(row.amount)), 1);
  const rows = stack.map((row) => {
    const width = Math.max(2, Math.round(Math.abs(row.amount) / total * 100));
    const klass = row.label === "Profit" ? (row.amount >= 0 ? "profit" : "loss") : "";
    return `<div class="stack-row"><span>${esc(row.label)}</span><span class="bar"><i class="${klass}" style="width:${width}%"></i></span><span>${esc(fmt(row.amount, "money"))}</span></div>`;
  }).join("");
  return `<div class="callout"><h3>Where the after-repair value goes</h3><div class="stack">${rows}</div></div>`;
}

function tableHTML(table) {
  const head = table.columns.map((col) => `<th>${esc(col.label)}</th>`).join("");
  const body = table.rows.map((row) => {
    const cells = table.columns.map((col) => {
      const text = fmt(row[col.key], col.format);
      const negative = col.format === "money" && Number(row[col.key]) < 0;
      return `<td class="${negative ? "neg" : ""}">${esc(text)}</td>`;
    }).join("");
    return `<tr>${cells}</tr>`;
  }).join("");
  return `<div class="table-wrap"><h3>${esc(table.title)}</h3><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function sensitivityHTML(grid) {
  if (!grid) return "";
  const head = [`<th>${esc(grid.corner)}</th>`].concat(grid.cols.map((col) => `<th>${esc(fmt(col, grid.col_format))}</th>`)).join("");
  const body = grid.rows.map((row) => {
    const cells = [`<td>${esc(row.label)}</td>`].concat(row.cells.map((value) => {
      const numeric = value != null && Number.isFinite(Number(value));
      const klass = !numeric ? "" : Number(value) < 0 ? "neg" : "pos";
      return `<td class="${klass}">${esc(fmt(value, grid.cell_format))}</td>`;
    }));
    return `<tr>${cells.join("")}</tr>`;
  }).join("");
  return `<div class="table-wrap"><h3>${esc(grid.title)}</h3><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function drawChart(canvas, chart, mode) {
  const width = canvas.clientWidth || 640;
  const height = 240;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const labels = chart.labels || [];
  const left = chart.cash_flow || [];
  const rightA = chart.value || [];
  const rightB = chart.debt || [];
  if (!labels.length) return;
  const pad = { l: 58, r: 64, t: 16, b: 28 };
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const leftMax = Math.max(1, ...left.map((v) => Math.abs(v)));
  const rightMax = Math.max(1, ...rightA, ...rightB);
  const x = (i) => pad.l + (plotW * (i + 0.5)) / labels.length;
  const yLeft = (v) => pad.t + plotH / 2 - (v / leftMax) * (plotH / 2 - 8);
  const yRight = (v) => pad.t + plotH - (v / rightMax) * plotH;

  ctx.strokeStyle = "#d9d0c2";
  ctx.beginPath();
  ctx.moveTo(pad.l, yLeft(0));
  ctx.lineTo(width - pad.r, yLeft(0));
  ctx.stroke();

  const barW = Math.max(4, plotW / labels.length * 0.45);
  left.forEach((value, i) => {
    const y0 = yLeft(0);
    const y1 = yLeft(value);
    ctx.fillStyle = value >= 0 ? "#1e4a38" : "#8c342c";
    ctx.fillRect(x(i) - barW / 2, Math.min(y0, y1), barW, Math.abs(y1 - y0));
  });

  drawLine(ctx, rightA, x, yRight, "#8a5a16");
  drawLine(ctx, rightB, x, yRight, "#5e584e");

  ctx.fillStyle = "#5e584e";
  ctx.font = "11px Segoe UI";
  labels.forEach((label, i) => {
    if (labels.length > 16 && i % 2) return;
    ctx.fillText(label, x(i) - 8, height - 8);
  });
  const names = mode === "occupy"
    ? ["Advantage", "Buyer wealth", "Renter wealth"]
    : ["Cash to you", "Value", "Loan"];
  ctx.fillStyle = "#1e4a38";
  ctx.fillText(names[0], pad.l, 12);
  ctx.fillStyle = "#8a5a16";
  ctx.fillText(names[1], pad.l + 90, 12);
  ctx.fillStyle = "#5e584e";
  ctx.fillText(names[2], pad.l + 190, 12);
}

function drawLine(ctx, series, x, y, color) {
  ctx.beginPath();
  series.forEach((value, i) => {
    const px = x(i);
    const py = y(value);
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  });
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.stroke();
}

function modeTitle(mode) {
  return state.spec?.[mode]?.title || mode;
}

async function refreshProjects() {
  const select = document.getElementById("projects");
  const data = await getJSON("/api/projects");
  state.projects = data.projects;
  const current = select.value;
  select.innerHTML = `<option value="">Load a saved deal</option>`;
  for (const project of data.projects) {
    const option = document.createElement("option");
    option.value = project.name;
    option.textContent = `${project.name} (${modeTitle(project.mode)})`;
    option.dataset.payload = JSON.stringify(project);
    select.appendChild(option);
  }
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  if (state.view === "compare") renderCompare();
}

async function saveProject() {
  const suggested = state.values[state.mode].name || "Project";
  const name = window.prompt("Name this deal. An existing name is replaced.", suggested);
  if (!name) return;
  const inputs = { ...state.values[state.mode], name: name.trim() };
  const saved = await getJSON("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, mode: state.mode, inputs }),
  });
  state.values[state.mode].name = saved.name;
  const nameInput = document.querySelector('#form-panel .field[data-key="name"] input');
  if (nameInput) nameInput.value = saved.name;
  await refreshProjects();
  document.getElementById("projects").value = saved.name;
  const status = document.getElementById("save-status");
  status.textContent = "Saved";
  setTimeout(() => {
    if (status.textContent === "Saved") status.textContent = "";
  }, 2500);
}

function loadProject() {
  const select = document.getElementById("projects");
  const option = select.selectedOptions[0];
  if (!option || !option.dataset.payload) return;
  const project = JSON.parse(option.dataset.payload);
  if (!state.spec[project.mode]) return;
  state.mode = project.mode;
  state.values[state.mode] = { ...defaultsFor(state.mode), ...project.inputs };
  renderModes();
  renderForm();
  analyze();
}

function resetExample() {
  state.values[state.mode] = defaultsFor(state.mode);
  renderForm();
  analyze();
}

function setView(view) {
  state.view = view;
  const comparing = view === "compare";
  document.getElementById("form-panel").hidden = comparing;
  document.getElementById("report").hidden = comparing;
  document.getElementById("compare-panel").hidden = !comparing;
  document.querySelector("main").classList.toggle("single", comparing);
  document.getElementById("compare").classList.toggle("active", comparing);
  if (comparing) renderCompare();
}

function compareHTML(data) {
  const head = [`<th>Measure</th>`].concat(data.columns.map((column) => (
    `<th><b>${esc(column.name)}</b><span class="hint">${esc(column.mode_label)}${column.place ? ` · ${esc(column.place)}` : ""}</span></th>`
  ))).join("");
  const body = data.rows.map((row) => {
    const cells = row.values.map((value, index) => {
      const best = (row.best || []).includes(index);
      return `<td class="${best ? "best" : ""}">${esc(fmt(value, row.format))}</td>`;
    }).join("");
    return `<tr><td>${esc(row.label)}</td>${cells}</tr>`;
  }).join("");
  const notes = data.columns.map((column) => `<p><b>${esc(column.name)}.</b> ${esc(column.verdict)}</p>`).join("");
  return `
    <div class="callout"><h3>How they rank</h3><p>${esc(data.summary)}</p></div>
    <div class="table-wrap"><table class="compare"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>
    <div class="callout"><h3>Each verdict</h3>${notes}</div>
  `;
}

function renderCompare() {
  const panel = document.getElementById("compare-panel");
  const saved = state.projects || [];
  const picks = saved.map((project) => `
    <div class="pick">
      <label>
        <input type="checkbox" data-name="${esc(project.name)}" ${state.comparePick.has(project.name) ? "checked" : ""}>
        <span><b>${esc(project.name)}</b><span class="hint">${esc(modeTitle(project.mode))}</span></span>
      </label>
      <button type="button" class="text-btn" data-remove="${esc(project.name)}">Remove</button>
    </div>
  `).join("");
  const openName = state.values[state.mode].name || "Untitled";
  panel.innerHTML = `
    <div class="callout no-print">
      <h2>Compare deals</h2>
      <p>Save each option with Save. Check at least two, or check one and include the deal you have open. A shaded cell is the stronger number on that row. Higher is stronger, except the 70% rule and the break-even year.</p>
      <div class="picks">${picks || `<p class="status">No saved deals yet.</p>`}</div>
      <div class="pick">
        <label>
          <input type="checkbox" id="include-open" ${state.includeOpen ? "checked" : ""}>
          <span><b>Deal open now</b><span class="hint">${esc(openName)} · ${esc(modeTitle(state.mode))}</span></span>
        </label>
      </div>
      <div class="compare-actions">
        <button type="button" id="run-compare">Compare selected</button>
        <button type="button" id="back-deal" class="ghost">Back to the deal</button>
      </div>
      <p id="compare-status" class="status"></p>
    </div>
    <div id="compare-results">${state.compareReport ? compareHTML(state.compareReport) : ""}</div>
  `;
  panel.querySelectorAll("input[data-name]").forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) state.comparePick.add(input.dataset.name);
      else state.comparePick.delete(input.dataset.name);
    });
  });
  panel.querySelector("#include-open").addEventListener("change", (event) => {
    state.includeOpen = event.target.checked;
  });
  panel.querySelector("#back-deal").addEventListener("click", () => setView("deal"));
  panel.querySelector("#run-compare").addEventListener("click", () => runCompare().catch((error) => {
    const status = document.getElementById("compare-status");
    if (status) status.textContent = error.message;
  }));
  panel.querySelectorAll("button[data-remove]").forEach((button) => {
    button.addEventListener("click", () => removeProject(button.dataset.remove));
  });
}

async function removeProject(name) {
  if (!window.confirm(`Remove “${name}” from saved deals?`)) return;
  await getJSON(`/api/projects?name=${encodeURIComponent(name)}`, { method: "DELETE" });
  state.comparePick.delete(name);
  await refreshProjects();
}

async function runCompare() {
  const deals = [];
  for (const project of state.projects) {
    if (!state.comparePick.has(project.name)) continue;
    deals.push({ name: project.name, mode: project.mode, inputs: project.inputs });
  }
  if (state.includeOpen) {
    const openName = state.values[state.mode].name || "Untitled";
    deals.push({
      name: `${openName} (open)`,
      mode: state.mode,
      inputs: state.values[state.mode],
    });
  }
  const status = document.getElementById("compare-status");
  if (deals.length < 2) {
    status.textContent = "Select at least two deals, or one saved deal plus the open deal.";
    return;
  }
  status.textContent = "Comparing…";
  state.compareReport = await getJSON("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ deals }),
  });
  status.textContent = "";
  document.getElementById("compare-results").innerHTML = compareHTML(state.compareReport);
}

async function init() {
  state.spec = await getJSON("/api/spec");
  for (const mode of Object.keys(state.spec)) state.values[mode] = defaultsFor(mode);
  renderModes();
  renderForm();
  document.getElementById("save").addEventListener("click", () => saveProject().catch((error) => alert(error.message)));
  document.getElementById("reset").addEventListener("click", resetExample);
  document.getElementById("projects").addEventListener("change", loadProject);
  document.getElementById("compare").addEventListener("click", () => setView(state.view === "compare" ? "deal" : "compare"));
  await refreshProjects();
  const requested = new URLSearchParams(location.search).get("deal");
  const select = document.getElementById("projects");
  const match = requested && [...select.options].find((option) => option.value === requested);
  if (match) {
    select.value = requested;
    loadProject();
  } else {
    await analyze();
  }
}

init().catch((error) => {
  document.getElementById("report").innerHTML = `<div class="callout"><h3>The page could not start</h3><p>${esc(error.message)}</p></div>`;
});
