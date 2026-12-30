// Draws the results page. Every number comes ready from Python: this file only turns them into marks.
const panel = document.getElementById("painel");
const tip = document.getElementById("dica");
const L = JSON.parse(document.getElementById("textos").textContent);
const COLORS = { low: "#c2452d", middle: "#8fa0bd", high: "#1746d1" };
let page = null;
let theme = "";
let shown = 6;

const esc = (value) => String(value).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, name) => values[name]);
const icon = (name) => `<svg class="i" aria-hidden="true"><use href="/static/icons.svg#${name}"/></svg>`;
const signed = (n) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(Math.round(n));
const minus = (n) => String(n).replace("-", "−");
const short = (value, kind) => (kind === "nps" ? signed(value) : value.toFixed(1));
const card = (size, title, text, body, extra = "") =>
  `<section class="c ${size} ${extra}"><h2>${title}</h2>${text ? `<p class="small soft">${text}</p>` : ""}${body}</section>`;

function filters() {
  const button = (key, name, n) => `<button data-grupo="${key}" aria-pressed="${key === page.selected}">${esc(name)} <span>${n}</span></button>`;
  const total = page.groups.reduce((sum, group) => sum + group.answers, 0);
  return `<div class="filtro" role="group" aria-label="${L.filter}">${button("", L.everyone, total)}
    ${page.groups.map((g) => button(g.key, g.name, g.answers)).join("")}
    ${page.locked.map((name) => `<span class="trancado" data-dica="${L.locked}" tabindex="0">${icon("lock")}${esc(name)}</span>`).join("")}</div>
    ${page.left_out ? `<p class="nota">${icon("lock")}<span>${fill(L.leftOut, { n: page.left_out })}</span></p>` : ""}`;
}

function hero(main) {
  const nps = main.kind === "nps";
  const before = main.over_time.at(-2);
  const change = before ? main.value - before.value : 0;
  const size = nps ? String(Math.abs(Math.round(change))) : Math.abs(change).toFixed(1);
  const same = Number(size) === 0;
  const trend = before ? `<p class="tendencia">${same ? "" : icon(change > 0 ? "arrow-up-right" : "arrow-down-right")}${same ? L.same : fill(change > 0 ? L.above : L.below, { n: size })}</p>` : "";
  const interval = main.margin ? fill(L.margin, { low: short(main.margin[0], main.kind), high: short(main.margin[1], main.kind) }) : L.noMargin;
  const ranges = nps ? ["0–6", "7–8", "9–10"] : ["1–2", "3", "4–5"];
  const bands = ["low", "middle", "high"].map((name, i) => [main.bands[name], L[name], ranges[i]]);
  return `<section class="c c4 azul"><h2>${nps ? L.nps : L.mean}</h2><p class="leve">${nps ? L.npsScale : L.meanScale}</p>
    <p class="grande">${short(main.value, main.kind)}</p>${trend}<p class="leve">${interval}</p>
    <div class="faixas" aria-hidden="true">${bands.map(([n], i) => (n ? `<span style="flex:${n};background:${["#ff9a80", "#8ea8f5", "#fff"][i]}"></span>` : "")).join("")}</div>
    <div class="tres">${bands.map(([n, name, range]) => `<span><b>${n}</b>${name}<br>${range}</span>`).join("")}</div></section>`;
}

function distribution(main) {
  const most = Math.max(...main.counts.map((c) => c.count));
  const dots = most <= 24;
  const step = 684 / main.counts.length;
  const height = dots ? Math.max(3, Math.ceil(most / 2)) * 19 + 10 : 190;
  const marks = main.counts.map(({ score, count, band }, i) => {
    const x = step * (i + 0.5);
    let body = "";
    if (dots) for (let j = 0; j < count; j++) body += `<circle cx="${x + (j % 2 ? 9.5 : -9.5)}" cy="${height - 10 - Math.floor(j / 2) * 19}" r="8" fill="${COLORS[band]}"/>`;
    else if (count) {
      const size = (count / most) * (height - 24);
      body = `<rect x="${x - 17}" y="${height - size}" width="34" height="${size}" rx="4" fill="${COLORS[band]}"/><text x="${x}" y="${height - size - 7}" text-anchor="middle">${count}</text>`;
    }
    const label = count === 1 ? fill(L.person, { score }) : fill(L.people, { score, n: count });
    return `<g class="coluna-g" data-dica="${label}"><rect class="fundo" x="${x - step / 2 + 2}" y="0" width="${step - 4}" height="${height + 30}" rx="8"/>${body}<text x="${x}" y="${height + 20}" text-anchor="middle" class="forte">${score}</text></g>`;
  });
  const summary = main.counts.map((c) => `${c.score}: ${c.count}`).join(", ");
  return card("c8", esc(main.question || L.spreadTitle), dots ? L.dots : L.bars,
    `<svg viewBox="0 0 684 ${height + 32}" role="img" aria-label="${summary}">${marks.join("")}</svg>`);
}

function summary(main) {
  const { invited, answered } = page.participation;
  const rate = invited ? (100 * answered) / invited : 0;
  const cell = (label, value, text, extra = "") => `<div><p class="soft small">${label}</p><b>${value}</b><p class="small soft">${text}</p>${extra}</div>`;
  const cells = [cell(L.rate, `${Math.round(rate)}%`, fill(L.ofPeople, { answered, invited }), `<div class="med"><span style="width:${rate}%"></span></div>`)];
  if (main) {
    const margin = main.mean_margin;
    cells.push(cell(L.average, main.mean.toFixed(1), margin ? fill(L.between, { low: margin[0].toFixed(1), high: margin[1].toFixed(1) }) : L.noMargin));
    cells.push(cell(L.median, main.median, L.medianText));
    cells.push(cell(L.spread, main.spread.toFixed(1), main.spread > (main.top === 10 ? 2.5 : 1.2) ? L.divided : L.close));
  }
  return `<section class="c kpis">${cells.join("")}</section>`;
}

function heatmap() {
  const { groups, rows } = page.heatmap;
  if (!rows.length) return "";
  const names = [...groups, ...page.locked];
  const chosen = page.groups.findIndex((g) => g.key === page.selected);
  const cell = (value, i) => {
    if (value === null) return `<td class="oculto" data-dica="${L.locked}">${icon("lock")}</td>`;
    const depth = Math.max(0, Math.min(1, (value - 2) / 2.6));
    const mix = (from, to) => Math.round(from + (to - from) * depth);
    const faded = chosen >= 0 && chosen !== i ? " apagado" : "";
    return `<td class="${faded}" style="background:rgb(${mix(232, 23)},${mix(239, 70)},${mix(255, 209)});color:${depth > 0.55 ? "#fff" : "#14213d"}">${value.toFixed(1)}</td>`;
  };
  const body = rows.map((row) => `<tr><th scope="row">${esc(row.question)}</th>${[...row.values, ...page.locked.map(() => null)].map(cell).join("")}</tr>`);
  return card("c8", L.heatmap, L.heatmapText, `<div class="rolar"><table><thead><tr><td></td>${names.map((n) => `<th scope="col">${esc(n)}</th>`).join("")}</tr></thead><tbody>${body.join("")}</tbody></table></div>`);
}

function attention() {
  const { status, title, text } = page.attention;
  const [symbol, look] = status === "alert" ? ["alert-triangle", "aviso"] : ["circle-check", "calmo"];
  return `<section class="c c4 destaque ${look}">${icon(symbol)}<h2>${esc(title)}</h2>${text.map((line) => `<p>${esc(line)}</p>`).join("")}
    ${status === "single" ? "" : `<p class="small fim">${L.method}</p>`}</section>`;
}

function drivers() {
  const list = page.drivers;
  if (!list.length) return card("c5", L.drivers, L.driversText, `<p class="sem">${L.driversFew}</p>`);
  return card("c5", L.drivers, L.driversText, `<ul class="fatores">${list.map(({ question, value }, i) =>
    `<li><div class="topo"><b>${esc(question)}</b><span class="soft">${minus(value.toFixed(2))}</span></div><div class="med"><span class="${i ? "" : "primeiro"}" style="width:${Math.max(0, value) * 100}%"></span></div></li>`).join("")}</ul>`);
}

function line(points, { low, high, ticks, text, area, label, every = 1, W = 520, H = 180 }) {
  const right = W - 44;
  const x = (i) => (points.length > 1 ? 18 + (i * (right - 36)) / (points.length - 1) : right / 2);
  const y = (value) => H - ((value - low) / (high - low || 1)) * (H - 20);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p.value)}`).join("");
  const grid = ticks.map((v) => `<line x1="0" x2="${right}" y1="${y(v)}" y2="${y(v)}" stroke="#e3e9f2"/><text x="${W}" y="${y(v) + 4}" text-anchor="end">${text(v)}</text>`);
  const marks = points.map((p, i) => {
    const last = i === points.length - 1;
    const named = last || (i % every === 0 && points.length - 1 - i >= every * 0.7);
    return `<g data-dica="${esc(label(p))}"><circle cx="${x(i)}" cy="${y(p.value)}" r="15" fill="transparent"/>${last || !area ? `<circle cx="${x(i)}" cy="${y(p.value)}" r="${last ? 6.5 : 4}" fill="${last ? "#ffb627" : "#1746d1"}" stroke="#fff" stroke-width="2"/>` : ""}${named ? `<text x="${x(i)}" y="${H + 22}" text-anchor="middle">${esc(p.label)}</text>` : ""}</g>`;
  });
  const fillArea = area && points.length > 1 ? `<path d="${path}L${x(points.length - 1)} ${H}L18 ${H}Z" fill="#1746d1" opacity=".1"/>` : "";
  return `<svg viewBox="0 0 ${W} ${H + 28}" role="img" aria-label="${esc(points.map(label).join(", "))}">${grid.join("")}${fillArea}<path d="${path}" fill="none" stroke="#1746d1" stroke-width="2.5" stroke-linejoin="round"/>${marks.join("")}</svg>`;
}

function overTime(main) {
  const points = main.over_time;
  if (points.length < 2) return card("c7", L.overTime, "", `<p class="sem">${L.overTimeOne}</p>`);
  const values = points.map((p) => p.value);
  const step = main.kind === "nps" ? (Math.max(...values) - Math.min(...values) > 80 ? 50 : 20) : 0.5;
  const low = Math.floor((Math.min(...values) - step / 4) / step) * step;
  const high = Math.ceil((Math.max(...values) + step / 4) / step) * step;
  const ticks = [];
  for (let v = low; v <= high + 0.001; v += step) ticks.push(v);
  return card("c7", L.overTime, L.overTimeText, line(points, { low, high, ticks, text: (v) => short(v, main.kind), label: (p) => `${p.label}: ${short(p.value, main.kind)}` }));
}

function daily() {
  const points = page.participation.daily;
  const top = Math.max(4, Math.ceil((points.at(-1)?.value || 1) / 4) * 4);
  return card("c5", L.daily, `${L.dailyText}, ${L.everyone.toLowerCase()}`, line(points, {
    low: 0, high: top, ticks: [0, top / 2, top], text: String, area: true, W: 380, H: page.comments_hidden || !page.comments.length ? 160 : 300, every: Math.max(1, Math.ceil(points.length / 4)),
    label: (p) => fill(L.answers, { label: p.label, n: p.value }),
  }));
}

function choices() {
  return page.choices.map(({ question, options }) => {
    const total = options.reduce((sum, o) => sum + o.count, 0);
    if (!total) return "";
    return card("c12", esc(question), "", `<ul class="fatores">${options.map((o) => `<li><div class="topo"><b>${esc(o.text)}</b><span class="soft">${o.count} (${Math.round((100 * o.count) / total)}%)</span></div><div class="med"><span style="width:${(100 * o.count) / total}%"></span></div></li>`).join("")}</ul>`);
  }).join("");
}

function comments() {
  if (page.comments_hidden) return card("c7", L.comments, "", `<p class="sem">${L.hiddenComments}</p>`);
  const themes = [...new Set(page.comments.map((c) => c.theme))];
  const list = page.comments.filter((c) => !theme || c.theme === theme);
  const bands = { low: L.lowScore, middle: L.middleScore, high: L.highScore };
  const item = (c) => `<li style="--k:${COLORS[c.band] || "#d5deeb"}"><p>${esc(c.text)}</p><p class="small soft">${[c.who && esc(c.who), L.themes[c.theme], bands[c.band]].filter(Boolean).join(", ")}</p></li>`;
  const buttons = themes.length > 1 ? `<div class="temas">${["", ...themes].map((name) => `<button data-tema="${name}" aria-pressed="${name === theme}">${name ? L.themes[name] : L.allThemes}</button>`).join("")}</div>` : "";
  return card("c7", L.comments, "", `${buttons}${list.length ? `<ul class="comentarios">${list.slice(0, shown).map(item).join("")}</ul>${list.length > shown ? `<button class="b" data-mais>${L.more}</button>` : ""}` : `<p class="sem">${L.noComments}</p>`}`, "comentario");
}

function draw() {
  const main = page.main;
  let body;
  if (!page.enough) body = `${summary(null)}<section class="c"><div class="vazio">${icon("lock")}<h2>${L.few}</h2><p>${page.participation.answered ? L.fewText : L.noneText}</p></div></section>`;
  else if (main) body = hero(main) + distribution(main) + summary(main) + heatmap() + attention() + drivers() + overTime(main) + daily() + comments() + choices();
  else body = summary(null) + daily() + comments() + choices();
  panel.innerHTML = `${page.enough ? filters() : ""}<div class="grade espaco">${body}</div>`;
  panel.setAttribute("aria-busy", "false");
}

async function load(group) {
  panel.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(`${panel.dataset.url}?group=${encodeURIComponent(group)}`);
    if (!response.ok || response.redirected) throw new Error(String(response.status));
    page = await response.json();
    theme = "";
    shown = 6;
    draw();
    panel.querySelector(`[data-grupo="${CSS.escape(group)}"]`)?.focus({ preventScroll: true });
  } catch {
    panel.setAttribute("aria-busy", "false");
    panel.innerHTML = `<p class="recado error" role="alert">${icon("alert-triangle")}${L.error}</p>`;
  }
}

panel.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if ("grupo" in button.dataset) load(button.dataset.grupo);
  if ("tema" in button.dataset) { theme = button.dataset.tema; shown = 6; }
  if ("mais" in button.dataset) shown += 12;
  if ("tema" in button.dataset || "mais" in button.dataset) panel.querySelector(".comentario").outerHTML = comments();
});

function showTip(event) {
  const target = event.target.closest?.("[data-dica]");
  tip.classList.toggle("visivel", Boolean(target));
  if (!target) return;
  tip.textContent = target.dataset.dica;
  const box = target.getBoundingClientRect();
  const [x, y] = event.type === "focusin" ? [box.left, box.bottom] : [event.clientX, event.clientY];
  tip.style.left = `${Math.max(8, Math.min(x + 12, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${Math.min(y + 14, innerHeight - tip.offsetHeight - 8)}px`;
}
for (const type of ["pointermove", "pointerdown", "focusin"]) panel.addEventListener(type, showTip);
panel.addEventListener("pointerleave", () => tip.classList.remove("visivel"));

document.querySelector("[data-navega]")?.addEventListener("change", (event) => { location.href = event.target.value; });
load("");
