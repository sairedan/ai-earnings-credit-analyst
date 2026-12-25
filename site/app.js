{
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const nf = (d) => new Intl.NumberFormat('fr-FR', {minimumFractionDigits: d, maximumFractionDigits: d});
const n0 = nf(0), n1 = nf(1), n2 = nf(2);
const pct = (v, d = 1, sign = true) => v == null ? '–' : (sign && v > 0 ? '+' : '') + nf(d).format(v * 100) + ' %';
const pp = (v, d = 1) => v == null ? '–' : (v > 0 ? '+' : '') + nf(d).format(v) + ' %';
const SYM = {USD: '$', EUR: '€', JPY: '¥', KRW: '₩', HKD: 'HK$', CNY: '¥ CN', ZAR: 'R', TWD: 'NT$', GBP: '£', CHF: 'CHF'};
let CUR = 'USD';
const usd = (v) => {
  if (v == null) return '–';
  const a = Math.abs(v), sy = SYM[CUR] || CUR || '';
  if (v === 0) return '0' + (sy ? ' ' + sy : '');
  if (a >= 1e12) return n1.format(v / 1e12) + ' T' + sy;
  if (a >= 1e9) return n1.format(v / 1e9) + ' Md' + sy;
  if (a >= 1e6) return n0.format(v / 1e6) + ' M' + sy;
  return nf(a >= 1000 ? 0 : 2).format(v) + (sy ? ' ' + sy : '');
};
// Amounts from a company's accounts: its reporting currency, which may differ from the price's.
const inCur = (c, v) => { const keep = CUR; CUR = c ?? ''; const out = usd(v); CUR = keep; return out; };
// Per-share earnings outside the SEC: shown as published, without guessing the currency.
const eps = (v) => cur?.kind === 'world' ? inCur('', v) : usd(v);
const MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const dfr = (s) => { if (!s) return '–'; const [y, m, d] = s.slice(0, 10).split('-').map(Number); return `${d} ${MONTHS[m - 1]} ${y}`; };
const today = () => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), t.getDate()); };
const daysTo = (s) => { const [y, m, d] = s.split('-').map(Number); return Math.round((new Date(y, m - 1, d) - today()) / 864e5); };
const scoreColor = (s) => s == null ? '#9aa59f' : d3.interpolateRgbBasis(['#c0143c', '#b8bfbb', '#00a86b'])(s / 10);
const pill = (s) => s == null ? '<span class="empty">–</span>' : `<span class="pill" style="background:${scoreColor(s)}">${n1.format(s)}</span>`;
const sig = (v) => v == null ? '' : v >= 0 ? 'pos' : 'neg';
const FMETRIC = {revenue: 'chiffre d\'affaires', ebitda_adjusted: 'EBITDA ajusté', eps_adjusted: 'BPA ajusté', eps: 'BPA', ffo_per_share: 'FFO par action', ffo_per_share_adjusted: 'FFO ajusté par action',
  growth_total: 'croissance du CA', growth_organic: 'croissance organique', growth_comparable: 'croissance comparable', growth_same_store: 'croissance à magasins constants', growth_constant_currency: 'croissance à changes constants', growth_core: 'croissance sous-jacente'};
const fperiod = (p) => p.startsWith('FY') ? 'exercice ' + p.slice(3) : 'T' + p[1] + ' exercice ' + p.slice(3);
const frange = (f, lo, hi) => {
  const one = (v) => f.metric.startsWith('growth') ? n1.format(v * 100) + ' %' : f.metric === 'revenue' || f.metric === 'ebitda_adjusted' ? usd2(v) : n2.format(v) + ' $';
  return one(lo) === one(hi) ? one(lo) : one(lo) + ' à ' + one(hi);
};
const usd2 = (v) => Math.abs(v) >= 1e9 ? n2.format(v / 1e9) + ' Md$' : n1.format(v / 1e6) + ' M$';
// Ranges read as numbers, when no sentence says how the guidance moved.
const numbersText = (fs) => {
  if (!fs || !fs.length) return 'pas de fourchette chiffrée repérée';
  const s = new Set(fs.map((f) => f.status)); s.delete('new');
  if (!s.size) return 'chiffrée, ci-dessous';
  return (s.has('raised') && s.has('lowered') ? 'mitigée' : s.has('raised') ? 'relevée' : s.has('lowered') ? 'abaissée' : 'inchangée') + ' <small>(fourchettes comparées, sans effet sur la note)</small>';
};
const forecastRows = (L) => (L.forecasts || []).map((f) => `<span>Prévision ${esc(fperiod(f.period))}, ${FMETRIC[f.metric] || esc(f.metric)}</span><b title="${esc(f.sentence)}">${frange(f, f.low, f.high)}${f.old_low != null && f.status !== 'new' ? ` <small>(${f.status === 'kept' ? 'comme avant' : 'avant : ' + frange(f, f.old_low, f.old_high)})</small>` : ''}</b>`).join('');
const guidText = (L) => ({unread: numbersText(L.forecasts), kept: 'maintenue ou resserrée', none: 'aucune prévision détectée'})[L.guidance === 0 || L.guidance == null ? L.guidance_status : ''] ?? GUID[L.guidance] ?? '–';
const GUID = {1: 'relevée', '-1': 'abaissée', 0: 'aucune hausse ni baisse détectée'};
const tip = $('tip');
const showTip = (ev, html) => { tip.innerHTML = html; tip.hidden = false; const w = tip.offsetWidth; tip.style.left = Math.min(ev.clientX + 14, innerWidth - w - 8) + 'px'; tip.style.top = (ev.clientY + 14) + 'px'; };
const hideTip = () => { tip.hidden = true; };

let IDX = null, explained = false, cur = null, shown = 100, range = 252, noteMode = 'ia', sortK = 'bot10', sortDir = -1, show = {bench: true, spy: true};
const cache = {};
const store = (() => { try { return localStorage; } catch { return null; } })();

// ---------- search ----------
const q = $('q'), sugg = $('sugg');
let sel = -1, hits = [];
function suggest() {
  const s = q.value.trim().toLowerCase();
  if (!s || !IDX) { sugg.hidden = true; return; }
  hits = IDX.companies.filter((c) => c.ticker.toLowerCase().startsWith(s) || c.company.toLowerCase().includes(s)).slice(0, 8);
  sel = hits.length ? 0 : -1;
  sugg.innerHTML = hits.map((c, i) => `<li role="option" data-t="${esc(c.ticker)}" aria-selected="${i === sel}"><b>${esc(c.ticker)}</b><span>${esc(c.company)}</span></li>`).join('') || '<li class="empty">Aucune action trouvée</li>';
  sugg.hidden = false;
}
const go = (t) => { q.value = ''; sugg.hidden = true; location.hash = t; };
q.addEventListener('input', suggest);
q.addEventListener('keydown', (e) => {
  if (sugg.hidden) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault(); sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length;
    [...sugg.children].forEach((li, i) => li.setAttribute('aria-selected', i === sel));
  } else if (e.key === 'Enter' && hits[sel]) { e.preventDefault(); go(hits[sel].ticker); }
  else if (e.key === 'Escape') sugg.hidden = true;
});
sugg.addEventListener('mousedown', (e) => { const li = e.target.closest('li[data-t]'); if (li) { e.preventDefault(); go(li.dataset.t); } });
q.addEventListener('blur', () => setTimeout(() => { sugg.hidden = true; }, 150));

// ---------- home ----------
function drawHome() {
  const c = IDX.companies, v = IDX.validation;
  $('h-top').textContent = pp(v[v.length - 1].mean_reaction_pct, 2);
  $('h-bot').textContent = pp(v[0].mean_reaction_pct, 2).replace('-', '−');
  const up = c.filter((x) => x.next_date && daysTo(x.next_date) >= 0 && daysTo(x.next_date) <= 45).length;
  $('h-title').textContent = `Les résultats de ${n0.format(c.length)} entreprises, des États-Unis à Tokyo, lus et notés sur 10`;
  const UNIVS = [...new Set(c.map((x) => x.universe).filter(Boolean))];
  const UL = {'S&P 500': 'S&P 500', 'Mid cap': 'Moyennes capitalisations US', 'US large': 'Grandes US hors S&P 500'};
  $('univ').innerHTML = '<option value="">Tous les marchés</option>' + UNIVS.sort((a, b) => (a.length > 8) - (b.length > 8) || a.localeCompare(b)).map((u) => `<option value="${esc(u)}">${esc(UL[u] || u)} (${c.filter((x) => x.universe === u).length})</option>`).join('');
  $('m-events').textContent = n0.format(IDX.events);
  if (IDX.validation_by) $('val-by').innerHTML = 'Le chiffre d\'ensemble mélange deux marchés différents. Notes 8 à 10 puis 0 à 2 : ' + Object.entries(IDX.validation_by).map(([k, t]) => `<b>${esc(k)}</b> ${pp(t[t.length - 1].mean_reaction_pct, 2)} et ${pp(t[0].mean_reaction_pct, 2).replace('-', '−')}`).join(' ; ') + '. La liste des moyennes capitalisations est celle d\'aujourd\'hui, ce qui embellit leur résultat (biais de survie).';
  $('kpis').innerHTML = [
    [n0.format(IDX.events), `communiqués SEC lus depuis ${IDX.since || 2015}, dont ${n0.format(IDX.validation.reduce((a, x) => a + x.n, 0))} servent au test`],
    [n0.format(c.length), 'entreprises avec une fiche, dont ' + n0.format(c.filter((x) => !UL[x.universe]).length) + ' hors des États-Unis ou étrangères cotées aux États-Unis'],
    [up, 'résultats dans les 45 prochains jours'],
  ].map(([b, s]) => `<div><b>${b}</b><span>${s}</span></div>`).join('');
  drawValidation();

  const cal = c.filter((x) => x.next_date && daysTo(x.next_date) >= 0).sort((a, b) => a.next_date.localeCompare(b.next_date)).slice(0, 24);
  $('cal').innerHTML = cal.map((x) => `<a href="#${esc(x.ticker)}"><span class="d">${dfr(x.next_date)}${x.next_estimated ? ' (est.)' : ''}</span>
    <b>${esc(x.ticker)}</b><span class="m">${x.implied_pct != null ? '± ' + n1.format(x.implied_pct) + ' % attendu' : x.hist_move_pct != null ? '± ' + n1.format(x.hist_move_pct) + ' % en moyenne' : ''}</span></a>`).join('') || '<p class="empty">Aucune date connue.</p>';

  const sectors = [...new Set(c.map((x) => x.sector))].sort();
  $('sector').innerHTML = '<option value="">Tous les secteurs</option>' + sectors.map((s) => `<option>${esc(s)}</option>`).join('');
  drawRank();
  drawSize();
}
function drawSize() {
  const s = IDX.size_study || [];
  if (!s.length) { $('taille').hidden = true; return; }
  const get = (u, w, m) => s.find((r) => r.universe === u && r.window.startsWith(w) && r.model === m) || {};
  const U = [...new Set(s.map((r) => r.universe))];
  const UL = {'S&P 500 (members since 2015)': 'S&P 500 (membres depuis 2015)', 'US mid caps ($2-12 bn)': 'Moyennes capitalisations (2 à 12 Md$)'};
  $('size').tBodies[0].innerHTML = U.map((u) => {
    const r = get(u, 'Days 0', 'SUE + text (dictionary)'), d = get(u, 'Days +2', 'SUE only (baseline)');
    return `<tr><td>${esc(UL[u] || u)}</td><td>${n0.format(r.events || 0)}</td><td>${n2.format(r.mean_ic ?? 0)} <span class="sub">(t ${n1.format(r.ic_t_nw ?? 0)})</span></td>
      <td>${n2.format(d.mean_ic ?? 0)} <span class="sub">(t ${n1.format(d.ic_t_nw ?? 0)})</span></td>
      <td class="${sig(d.ls_net_bps_per_q)}">${n0.format(d.ls_net_bps_per_q ?? 0)} pb <span class="sub">(t ${n1.format(d.ls_t_nw ?? 0)})</span></td></tr>`;
  }).join('');
  $('size-note').textContent = "Le texte et la surprise expliquent la réaction des deux premiers jours, plus fortement chez les moyennes capitalisations. Ensuite, aucune stratégie n'est rentable après coûts, dans aucun des deux univers : la dérive post-résultats décrite dans la littérature a disparu sur cet échantillon. Limite : la liste des moyennes capitalisations est celle d'aujourd'hui (biais de survie).";
}
function drawValidation(id = 'valchart', v = IDX.validation) {
  const el = $(id);
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth), H = 250, m = {t: 16, r: 10, b: 40, l: 44};
  const x = d3.scaleBand().domain(v.map((d) => d.bucket)).range([m.l, W - m.r]).padding(0.25);
  const ext = d3.max(v, (d) => Math.abs(d.mean_reaction_pct)) * 1.25;
  const y = d3.scaleLinear().domain([-ext, ext]).range([H - m.b, m.t]);
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', 'Réaction moyenne par tranche de note');
  svg.append('g').attr('class', 'gridl').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4).tickSize(-(W - m.l - m.r)).tickFormat((d) => n1.format(d) + ' %'));
  svg.selectAll('rect').data(v).join('rect').attr('x', (d) => x(d.bucket)).attr('width', x.bandwidth())
    .attr('y', (d) => y(Math.max(0, d.mean_reaction_pct))).attr('height', (d) => Math.abs(y(d.mean_reaction_pct) - y(0)))
    .attr('rx', 4).attr('fill', (d) => d.mean_reaction_pct >= 0 ? '#00a86b' : '#c0143c')
    .on('pointermove', (e, d) => showTip(e, `Note ${esc(d.bucket)} : ${pp(d.mean_reaction_pct, 2)} en moyenne<br>${n1.format(d.share_positive_pct)} % de hausses · ${n0.format(d.n)} publications`))
    .on('pointerleave', hideTip);
  svg.selectAll('text.v').data(v).join('text').attr('class', 'v').attr('text-anchor', 'middle')
    .attr('x', (d) => x(d.bucket) + x.bandwidth() / 2).attr('y', (d) => d.mean_reaction_pct >= 0 ? y(d.mean_reaction_pct) - 5 : y(d.mean_reaction_pct) + 14)
    .style('font-weight', 600).style('fill', 'var(--ink)').text((d) => pp(d.mean_reaction_pct, 2));
  svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0)).style('stroke', 'var(--mut)');
  svg.append('g').attr('transform', `translate(0,${H - m.b + 6})`).selectAll('text').data(v).join('text').attr('text-anchor', 'middle')
    .attr('x', (d) => x(d.bucket) + x.bandwidth() / 2).attr('y', 12).text((d) => 'note ' + d.bucket);
}
function spark(vals) {
  if (!vals || vals.length < 2) return '';
  const w = 90, h = 26, lo = Math.min(...vals), hi = Math.max(...vals);
  const pts = vals.map((v, i) => `${(i / (vals.length - 1) * w).toFixed(1)},${(h - 2 - (v - lo) / ((hi - lo) || 1) * (h - 4)).toFixed(1)}`).join(' ');
  return `<svg width="${w}" height="${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${vals[vals.length - 1] >= vals[0] ? '#00a86b' : '#c0143c'}" stroke-width="1.6"/></svg>`;
}
function drawRank() {
  const sec = $('sector').value, uv = $('univ').value;
  const list = IDX.companies.filter((c) => (!sec || c.sector === sec) && (!uv || c.universe === uv)).sort((a, b) => {
    const x = a[sortK], y = b[sortK];
    if (x == null) return 1; if (y == null) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
  });
  document.querySelectorAll('#rank th').forEach((th) => th.setAttribute('aria-sort', th.dataset.k === sortK ? (sortDir > 0 ? 'ascending' : 'descending') : 'none'));
  $('more').hidden = list.length <= shown;
  $('more').textContent = `Afficher plus (${n0.format(list.length - shown)} restantes)`;
  $('rank').tBodies[0].innerHTML = list.slice(0, shown).map((c) => `<tr data-t="${esc(c.ticker)}" tabindex="0">
    <td><b>${esc(c.ticker)}</b>${c.ai_note ? '<span class="tag">IA</span>' : ''}${c.kind === 'world' ? '<span class="tag cs" title="Note surprise vs consensus">C</span>' : ''}<small>${esc(c.company)}</small></td>
    <td class="hide-s">${spark(c.spark)}</td>
    <td class="${sig(c.perf_1y)}">${pct(c.perf_1y, 0)}</td>
    <td>${(AUDIT[c.ticker] || []).some((f) => f.level === 'block') ? '<span class="empty" title="En vérification">…</span>' : pill(c.bot10)}</td><td>${pill(c.analyst10)}</td>
    <td class="hide-s ${sig(c.upside)}">${pct(c.upside, 0)}</td>
    <td>${c.next_date ? dfr(c.next_date) : '–'}</td>
    <td class="hide-s">${c.implied_pct != null ? '± ' + n1.format(c.implied_pct) + ' %' : '–'}</td></tr>`).join('');
}
document.querySelectorAll('#rank th:not(.nosort)').forEach((th) => th.addEventListener('click', () => {
  if (sortK === th.dataset.k) sortDir = -sortDir; else { sortK = th.dataset.k; sortDir = ['ticker', 'next_date'].includes(sortK) ? 1 : -1; }
  shown = 100; drawRank();
}));
$('sector').addEventListener('change', () => { shown = 100; drawRank(); });
$('univ').addEventListener('change', () => { shown = 100; drawRank(); });
$('more').addEventListener('click', () => { shown += 200; drawRank(); });
$('rank').addEventListener('click', (e) => { const tr = e.target.closest('tr[data-t]'); if (tr) location.hash = tr.dataset.t; });
$('rank').addEventListener('keydown', (e) => { const tr = e.target.closest('tr[data-t]'); if (tr && e.key === 'Enter') location.hash = tr.dataset.t; });

// ---------- stock page ----------
async function loadStock(t) {
  if (!cache[t]) {
    const r = await fetch(`data/${encodeURIComponent(t)}.json`);
    if (!r.ok) throw new Error('missing');
    cache[t] = await r.json();
  }
  return cache[t];
}
function series(d) {
  const p = d.prices, out = [];
  for (let i = 0; i < p.dates.length; i++) if (p.stock[i] != null) out.push({date: new Date(p.dates[i] + 'T00:00:00'), s: p.stock[i], b: p.bench?.[i] ?? null, m: p.spy?.[i] ?? null});
  return out;
}
function drawStock(d) {
  const c = IDX.companies.find((x) => x.ticker === d.ticker) || {};
  document.title = `${d.ticker} · Analyste IA`;
  CUR = d.currency || 'USD';
  $('s-sector').textContent = d.kind === 'world' ? `${d.market} · ${d.sector}` : d.sector;
  $('s-title').textContent = `${d.company} (${d.ticker})`;
  $('s-price').textContent = usd(d.spot);
  $('s-chg').textContent = c.chg_1d == null ? '' : pct(c.chg_1d, 2) + ' sur la séance';
  const nx = d.next || {}, imp = nx.implied;
  const days = nx.date ? daysTo(nx.date) : null;
  $('s-chips').innerHTML = `
    <div class="chip"><b style="color:${scoreColor(d.latest.bot.score10)}">${d.latest.bot.score10 == null || (AUDIT[d.ticker] || []).some((f) => f.level === 'block') ? '–' : n1.format(d.latest.bot.score10)}<small style="font-size:15px;color:#55635c">/10</small></b><span>note du bot</span></div>
    <div class="chip"><b style="color:${scoreColor(d.analysts.score10)}">${d.analysts.score10 == null ? '–' : n1.format(d.analysts.score10)}<small style="font-size:15px;color:#55635c">/10</small></b><span>${d.analysts.n ? d.analysts.n + ' analystes' : 'analystes'}</span></div>
    <div class="chip pk"><b>${nx.date ? (days >= 0 ? 'J−' + days : dfr(nx.date)) : '–'}</b><span>${nx.date ? 'résultats le ' + dfr(nx.date) : 'prochains résultats'}${imp?.earnings_only_pct != null ? ' · ± ' + n1.format(imp.earnings_only_pct) + ' %' : ''}</span></div>`;
  drawPrice(d);
  drawBot(d); drawAnalysts(d); drawNext(d); drawLatest(d); drawFund(d); drawHistory(d); drawPeers(d); setNote(d); drawTakeaway(d);
}

function drawPrice(d) {
  const el = $('pchart'); el.replaceChildren();
  const all = series(d); if (!all.length) { el.innerHTML = '<p class="empty">Pas de cours disponible.</p>'; return; }
  const data = all.slice(-Math.min(range, all.length));
  const cmp = show.bench || show.spy;
  const base = {}; for (const k of ['s', 'b', 'm']) base[k] = (data.find((r) => r[k] != null) || {})[k];
  const val = (r, k) => r[k] == null ? null : cmp ? (r[k] / base[k] - 1) * 100 : r[k];
  const keys = [['s', d.ticker, '#00a86b', true], ['b', d.kind === 'world' && d.benchmark !== 'SPY' ? `Indice local (${d.benchmark})` : `Secteur (${d.benchmark})`, '#e0607e', show.bench && d.benchmark !== 'SPY'], ['m', 'S&P 500 (SPY)', 'var(--mut)', show.spy]];
  $('c-title').textContent = cmp ? 'Performance comparée' : 'Cours';
  $('c-legend').innerHTML = keys.map(([k, label, col], i) => i === 0 ? `<label><i style="background:${col}"></i><b>${esc(label)}</b></label>` :
    (k === 'b' && d.benchmark === 'SPY') ? '' : `<label><input type="checkbox" data-k="${k === 'b' ? 'bench' : 'spy'}" ${keys[i][3] ? 'checked' : ''}><i style="background:${col}"></i>${esc(label)}</label>`).join('');
  const W = Math.max(300, el.clientWidth), H = Math.round(Math.min(380, Math.max(240, W * 0.7))), m = {t: 14, r: 66, b: 30, l: 10};
  const x = d3.scaleTime().domain(d3.extent(data, (r) => r.date)).range([m.l, W - m.r]);
  const vals = keys.filter((k) => k[3]).flatMap(([k]) => data.map((r) => val(r, k)).filter((v) => v != null && !isNaN(v)));
  const y = d3.scaleLinear().domain(d3.extent(vals)).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', `Cours de ${d.ticker}`);
  svg.append('g').attr('class', 'gridl').attr('transform', `translate(${W - m.r},0)`).call(d3.axisRight(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat((v) => cmp ? (v > 0 ? '+' : '') + n0.format(v) + ' %' : n0.format(v) + ' $'));
  svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(W < 600 ? 4 : 8).tickFormat((t) => MONTHS[t.getMonth()] + (t.getMonth() === 0 ? ' ' + t.getFullYear() : '')));
  if (!cmp) {
    svg.append('path').datum(data).attr('d', d3.area().x((r) => x(r.date)).y0(H - m.b).y1((r) => y(r.s))).style('fill', '#00a86b').style('opacity', 0.1);
  } else {
    svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0)).style('stroke', 'var(--mut)').style('stroke-dasharray', '3 3');
  }
  for (const [k, , col, on] of [...keys].reverse()) {
    if (!on) continue;
    svg.append('path').datum(data.filter((r) => r[k] != null)).attr('d', d3.line().x((r) => x(r.date)).y((r) => y(val(r, k))))
      .style('fill', 'none').style('stroke', col).style('stroke-width', k === 's' ? 2.6 : 1.8);
  }
  // Earnings markers on the stock line.
  const from = data[0].date;
  const rel = (d.releases || []).map((r) => ({...r, date: new Date(r.day0 + 'T00:00:00')})).filter((r) => r.date >= from);
  const near = (dt) => data.reduce((a, b) => Math.abs(b.date - dt) < Math.abs(a.date - dt) ? b : a);
  svg.selectAll('circle.er').data(rel).join('circle').attr('class', 'er').attr('r', 6)
    .attr('cx', (r) => x(near(r.date).date)).attr('cy', (r) => y(val(near(r.date), 's') ?? 0))
    .attr('fill', (r) => r.reaction_pct == null ? '#9aa59f' : r.reaction_pct >= 0 ? '#00a86b' : '#c0143c').attr('stroke', 'var(--bg)').attr('stroke-width', 2)
    .on('pointermove', (e, r) => showTip(e, `<b>Résultats du ${dfr(r.day0)}</b><br>Réaction 2 jours : ${pp(r.reaction_pct, 1)} (nette du secteur)<br>Note du bot : ${r.bot10 == null ? '–' : n1.format(r.bot10) + '/10'}`))
    .on('pointerleave', hideTip);
  // Hover readout.
  const guide = svg.append('line').attr('y1', m.t).attr('y2', H - m.b).style('stroke', 'var(--mut)').style('display', 'none');
  svg.insert('rect', 'circle.er').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).style('fill', 'transparent')
    .on('pointermove', (e) => {
      const [px] = d3.pointer(e); const dt = x.invert(px);
      const r = data[Math.min(data.length - 1, d3.bisector((a) => a.date).center(data, dt))];
      guide.attr('x1', x(r.date)).attr('x2', x(r.date)).style('display', null);
      showTip(e, `<b>${r.date.getDate()} ${MONTHS[r.date.getMonth()]} ${r.date.getFullYear()}</b><br>` + keys.filter((k) => k[3]).map(([k, label]) =>
        `${esc(label)} : ${cmp ? pp(val(r, k), 1) : usd(r[k])}`).join('<br>'));
    })
    .on('pointerleave', () => { guide.style('display', 'none'); hideTip(); });
}
$('c-legend').addEventListener('change', (e) => { const k = e.target.dataset.k; if (k) { show[k] = e.target.checked; drawPrice(cur); } });
$('range').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return;
  range = +b.dataset.r; [...$('range').children].forEach((x) => x.setAttribute('aria-pressed', x === b)); drawPrice(cur);
});

function drawBot(d) {
  const blocked = (AUDIT[d.ticker] || []).filter((f) => f.level === 'block');
  if (blocked.length) {
    $('botcard').innerHTML = `<h2>Note du bot</h2><p class="sub">Dernière publication, ${dfr(d.latest.filed)}</p><div class="big" style="color:var(--mut)">–</div>
      <p><b>Note suspendue le temps d'une vérification.</b> Le contrôle automatique a repéré une donnée à confirmer : ${esc(blocked[0].message)}. Plutôt que d'afficher une note peut-être fausse, elle est masquée jusqu'à la vérification.</p>
      <a class="howlink" href="#x-qualite">Comment les fiches sont contrôlées →</a>`;
    return;
  }
  const b = d.latest.bot, s = b.score10;
  const verdict = s == null ? '' : s >= 7 ? 'Publication nettement meilleure que la moyenne' : s >= 4 ? 'Publication dans la moyenne' : 'Publication nettement moins bonne que la moyenne';
  const cs = b.kind === 'consensus';
  $('botcard').innerHTML = `<h2>Note du bot${cs ? ' <span class="tag cs">surprise vs consensus</span>' : ''}</h2><p class="sub">${d.latest.filed ? 'Dernière publication, ' + dfr(d.latest.filed) : 'Pas de consensus publié pour cette société'}</p>
    <div class="big" style="color:${scoreColor(s)}">${s == null ? '–' : n1.format(s)}<small>/10</small></div>
    <div class="gauge"><i style="left:${(s ?? 5) * 10}%"></i></div><div class="scale"><span>0 pire</span><span>5 ordinaire</span><span>10 meilleure</span></div>
    ${d.latest.bot_from ? `<p class="sub">Même société cotée deux fois : la publication n'a qu'une note, celle calculée pour <a href="#${esc(d.latest.bot_from.ticker)}">${esc(d.latest.bot_from.ticker)}</a> (publication du ${dfr(d.latest.bot_from.filed)}).</p>` : ''}
    ${!cs && b.steps && b.steps.find((x) => x.feature === 'sue')?.raw == null ? '<p class="sub"><b>Attention :</b> la surprise de bénéfice n\'a pas pu être calculée pour ce trimestre (chiffres XBRL absents ou historique trop court). La note repose sur le texte seul.</p>' : ''}
    <p><b>${verdict}.</b> Réaction prédite sur 2 jours : ${pp(b.pred_bps / 100, 2)} par rapport ${cs && d.benchmark !== 'SPY' ? "à l'indice local" : 'au secteur'}.</p>
    ${cs && d.latest.eps != null ? `<p class="sub">Pas de communiqué au format SEC pour cette société : la note repose sur le BPA publié face au consensus des analystes (${eps(d.latest.eps)} contre ${eps(d.latest.est)} attendus).</p>` : ''}
    ${b.steps ? `<h3>Ce qui fait la note</h3><div class="bars contrib">${(cs ? b.steps : ORDER.map((f) => b.steps.find((x) => x.feature === f)).filter(Boolean)).map((x) => `<div><span>${esc(ING[x.feature]?.short || x.label)}</span><s><u style="left:${x.contrib_bps >= 0 ? 50 : 50 - Math.min(50, Math.abs(x.contrib_bps) / 1.5)}%;width:${Math.min(50, Math.abs(x.contrib_bps) / 1.5)}%;background:${x.contrib_bps >= 0 ? '#00a86b' : '#c0143c'}"></u></s><em class="${sig(x.contrib_bps)}">${bp(x.contrib_bps)}</em></div>`).join('')}</div>
    <p class="sub">Contribution de chaque ingrédient à la réaction prédite, en points de base.</p>` : ''}
    <a class="howlink" href="${cs ? '#x-monde' : '#note-expliquee'}">Comment cette note est calculée : poids, exemples${cs ? '' : ', simulateur'} →</a>`;
}
const LABELS = {'Earnings surprise (SUE)': 'Surprise de bénéfice (SUE)', 'Guidance': 'Guidance', 'Tone of the release': 'Ton du communiqué',
  "Tone vs the firm's own history": 'Ton vs son historique', 'Uncertainty vs own history': 'Incertitude (moins = mieux)', 'Balance sheet (debt / EBITDA)': 'Bilan (dette / EBITDA)'};
const trLabel = (l) => LABELS[l] || l;

function drawAnalysts(d) {
  const a = d.analysts || {}, el = $('anacard');
  if (!a.n) { el.innerHTML = '<h2>Analystes</h2><p class="empty">Pas de consensus disponible.</p>'; return; }
  const cols = {strongBuy: ['Achat fort', '#007a4d'], buy: ['Achat', '#00a86b'], hold: ['Conserver', '#b8bfbb'], sell: ['Vente', '#e0607e'], strongSell: ['Vente forte', '#c0143c']};
  const t = a.target || {}, spot = d.spot;
  let rangeHtml = '';
  if (t.low && t.high && spot) {
    const lo = Math.min(t.low, spot) * 0.97, hi = Math.max(t.high, spot) * 1.03, p = (v) => ((v - lo) / (hi - lo) * 100).toFixed(1) + '%';
    rangeHtml = `<h3>Objectifs de cours (12 mois)</h3><div class="range"><div class="ln" style="left:${p(t.low)};right:calc(100% - ${p(t.high)})"></div>
      <div class="mk" style="left:${p(spot)};background:var(--ink)"></div><div class="lb" style="left:${p(spot)}">cours ${usd(spot)}</div>
      <div class="mk" style="left:${p(t.mean)};background:var(--em)"></div></div>
      <div class="kv"><span>Bas / moyen / haut</span><b>${usd(t.low)} / ${usd(t.mean)} / ${usd(t.high)}</b><span>Potentiel vers l'objectif moyen</span><b class="${sig(t.mean / spot - 1)}">${pct(t.mean / spot - 1, 0)}</b></div>`;
  }
  const hist = (a.history || []).slice().reverse();
  el.innerHTML = `<h2>Analystes</h2><p class="sub">Consensus de ${a.n} analystes (Yahoo Finance), converti sur 10. Recommandation sur l'action à 12 mois, pas sur la publication : <a href="#x-lim">pourquoi elle peut différer du bot</a>.</p>
    <div class="big" style="color:${scoreColor(a.score10)}">${n1.format(a.score10)}<small>/10</small></div>
    <div class="stack">${Object.entries(cols).map(([k, [, c]]) => `<i style="width:${(a.counts[k] / a.n * 100).toFixed(1)}%;background:${c}" title="${a.counts[k]}"></i>`).join('')}</div>
    <div class="keys">${Object.entries(cols).map(([k, [l, c]]) => `<span><i style="background:${c}"></i>${l} ${a.counts[k]}</span>`).join('')}</div>
    ${hist.length > 1 ? `<p class="sub">Évolution sur 3 mois : ${hist.map((h) => n1.format(h.score10)).join(' → ')}</p>` : ''}
    ${rangeHtml}
    ${(a.actions || []).length ? `<h3>Dernières décisions</h3><ul class="acts">${a.actions.slice(0, 5).map((x) => `<li><span>${dfr(x.date)}</span><b>${esc(x.firm)}</b><span>${esc(x.to || '')}${x.target ? ' · ' + usd(x.target) : ''}</span></li>`).join('')}</ul>` : ''}`;
}

function drawNext(d) {
  const nx = d.next || {}, imp = nx.implied, el = $('nextcard');
  const days = nx.date ? daysTo(nx.date) : null;
  const rows = [];
  if (imp?.earnings_only_pct != null) rows.push(['Prix des options', imp.earnings_only_pct, '#00a86b', `straddle ${usd(imp.straddle)} échéance ${dfr(imp.expiry)}, part ordinaire retirée`]);
  if (nx.hist_abs_move_pct != null) rows.push(['Moyenne des 12 derniers', nx.hist_abs_move_pct, '#e0607e', 'mouvement absolu moyen sur 2 jours, net du secteur']);
  if (nx.daily_vol_pct != null) rows.push(['Jour ordinaire', nx.daily_vol_pct, '#b8bfbb', 'écart-type d\'une séance sur 60 jours']);
  const mx = Math.max(...rows.map((r) => r[1]), 1);
  el.innerHTML = `<h2>Prochains résultats</h2><p class="sub">${nx.date ? (nx.estimated ? 'Date estimée' : 'Date annoncée') : 'Date non connue'}</p>
    <div class="big">${nx.date ? (days >= 0 ? 'J−' + days : '–') : '–'}</div>
    <p><b>${nx.date ? dfr(nx.date) : ''}</b></p>
    <div class="kv">
      <span>BPA attendu (consensus)</span><b>${nx.eps_avg != null ? eps(nx.eps_avg) : '–'}</b>
      <span>Fourchette BPA</span><b>${nx.eps_low != null ? eps(nx.eps_low) + ' – ' + eps(nx.eps_high) : '–'}</b>
      <span>CA attendu</span><b>${d.kind === 'world' ? inCur(d.fin_currency, nx.rev_avg) : usd(nx.rev_avg)}</b>
    </div>
    <h3>Volatilité probable le jour des résultats</h3>
    ${rows.length ? `<div class="moves">${rows.map(([l, v, c, t]) => `<div title="${esc(t)}"><span>${l}</span><s style="width:${(v / mx * 100).toFixed(0)}%;background:${c}"></s><b>± ${n1.format(v)} %</b></div>`).join('')}</div>` : '<p class="empty">Pas assez de données.</p>'}
    <p class="sub">${imp?.earnings_only_pct != null ? 'Les options anticipent un mouvement de ± ' + n1.format(imp.earnings_only_pct) + ' % à la publication, contre ± ' + n1.format(nx.hist_abs_move_pct ?? 0) + ' % en moyenne historiquement.' : 'Pas d\'options cotées juste après la date : estimation par l\'historique des réactions.'}</p>`;
}

function drawLatest(d) {
  const L = d.latest, el = $('latest');
  if (L.kind === 'consensus') {
    const sur = d.surprises || [], rel = (d.releases || []).slice().reverse().slice(0, 8);
    el.innerHTML = `<h2>Derniers résultats</h2><p class="sub">Publiés le ${dfr(L.filed)} · BPA et consensus : Yahoo Finance</p>
      <div class="kv"><span>BPA publié (devise de publication)</span><b>${eps(L.eps)}</b><span>Consensus des analystes</span><b>${eps(L.est)}</b>
      <span>Écart</span><b class="${sig(L.eps - L.est)}">${L.est ? pct((L.eps - L.est) / Math.abs(L.est), 0) : '–'}</b>
      ${L.surprise_px == null ? '' : `<span>Écart en % du cours</span><b class="${sig(L.surprise_px)}">${pct(L.surprise_px, 2)}</b>`}</div>
      ${balanceLines(d)}
      <h3>Dernières publications</h3><div class="scroll"><table><thead><tr><th>Date</th><th>BPA</th><th>Consensus</th><th>Réaction 2 j</th><th>Note</th></tr></thead><tbody>
      ${rel.map((r) => `<tr><td>${dfr(r.day0)}</td><td>${eps(r.eps)}</td><td>${eps(r.est)}</td><td class="${sig(r.reaction_pct)}">${pp(r.reaction_pct, 1)}</td><td>${pill(r.bot10)}</td></tr>`).join('')}</tbody></table></div>`;
    return;
  }
  const figs = L.figures || [];
  const sur = d.surprises || [];
  const cr = L.credit || {};
  const mx = Math.min(Math.max(...sur.map((s) => Math.abs(s.surprise_pct ?? 0)), 0.01), 0.3);
  el.innerHTML = `<h2>Derniers résultats</h2><p class="sub">Publiés le ${dfr(L.filed)} · <a href="${esc(L.url)}">communiqué SEC</a></p>
    ${figs.length ? `<div class="scroll"><table><thead><tr><th>Trimestre (XBRL)</th><th>Il y a un an</th><th>Ce trimestre</th><th>Évolution</th></tr></thead><tbody>
      ${figs.map((f) => f.doubt ? `<tr><td>${esc(FIG[f.metric] || f.label)}</td><td colspan="3" class="empty">en vérification : les données XBRL (${usd(f.doubt.xbrl)}) et Yahoo (${usd(f.doubt.yahoo)}) ne concordent pas</td></tr>` : `<tr><td>${esc(FIG[f.metric] || f.label)}</td><td>${usd(f.prior_year)}</td><td><b>${usd(f.value)}</b></td><td class="${sig(f.yoy)}">${pct(f.yoy, 0)}</td></tr>`).join('')}
    </tbody></table></div>` : '<p class="empty">Les chiffres XBRL de ce trimestre ne sont pas encore disponibles dans la base de la SEC.</p>'}
    ${(L.guidance_evidence || []).length ? `<details class="evid"><summary>Guidance : <b>${guidText(L)}</b>. Voir les phrases lues dans le communiqué</summary><ul>${L.guidance_evidence.map((e) => `<li><span class="k ${e.kind}">${{raise: 'hausse', lower: 'baisse', withdraw: 'retrait', ignored: 'ignorée (comparaison)'}[e.kind]}</span> « ${esc(e.sentence)} »</li>`).join('')}</ul></details>` : ''}
    <div class="kv"><span>Guidance</span><b>${guidText(L)}</b>${forecastRows(L)}<span>Ton du communiqué (−1 à +1)</span><b class="${sig(L.tone)}">${L.tone == null ? '–' : n2.format(L.tone)}</b>
      ${debtLines(cr, L.credit_status)}<span>Dette / EBITDA</span><b>${cr.leverage_doubt ? '<span>masqué : EBITDA atypique, en vérification</span>' : cr.leverage == null && cr.ebitda_ttm <= 0 && !['financial', 'no_debt'].includes(L.credit_status) ? '<span class="neg">non calculable : EBITDA négatif</span>' : cr.ebitda_ttm == null && cr.debt != null && !['financial', 'no_debt'].includes(L.credit_status) ? 'pas encore calculable : il faut quatre trimestres comparables publiés' : ratio(cr.leverage, L.credit_status)}</b><span>Couverture des intérêts</span><b>${cr.coverage < 0 && !['financial', 'no_debt'].includes(L.credit_status) ? '<span class="neg">négative : exploitation en perte</span>' : cr.no_interest && L.credit_status !== 'financial' ? 'charge d\'intérêts non publiée' : ratio(cr.coverage, L.credit_status)}</b></div>
    ${L.credit_status === 'financial' ? '' : `<p class="sub">Dette : emprunts courants et non courants, hors loyers de location simple (les locations-financements ne comptent que si la société les balise avec sa dette) et hors engagements de retraite. EBITDA : résultat opérationnel (à défaut, résultat avant impôt + intérêts) + amortissements sur 12 mois, dépréciations et recherche acquise passée en charge réintégrées. Couverture : même résultat opérationnel ÷ charge d'intérêts, ou intérêts payés si la charge n'est pas balisée. La dette lue à la SEC est recoupée avec le bilan de Yahoo Finance, qui la remplace quand l\'écart est net ou qu\'une ligne manque.${CAPTIVE.includes(d.ticker) ? ' <b>Attention :</b> la dette inclut celle de la filiale de financement, les ratios ne disent pas l\'endettement de l\'activité industrielle.' : ''}</p>`}
    ${sur.length ? `<h3>BPA publié face au consensus</h3><div class="bars">${sur.map((s) => `<div><span>${dfr(s.quarter)} · ${eps(s.actual)} vs ${eps(s.estimate)}</span><s><u style="width:${Math.min(1, Math.abs(s.surprise_pct ?? 0) / mx) * 100}%;background:${(s.surprise_pct ?? 0) >= 0 ? '#00a86b' : '#c0143c'}"></u></s><em class="${sig(s.surprise_pct)}">${pct(s.surprise_pct, 0)}</em></div>`).join('')}</div>` : ''}`;
}
// Foreign companies: Yahoo's balance sheet, in the currency of the accounts.
function balanceLines(d) {
  const b = d.balance, cur = d.fin_currency || d.currency;
  if (d.financial || !b || b.debt == null) return '';
  const amt = (v) => inCur(cur, v);
  const lines = [['Dette totale', amt(b.debt) + (b.prior != null ? ` <small>(${amt(b.prior)} au ${dfr(b.prior_end)})</small>` : '')]];
  if (b.leases) lines.push(['dont contrats de location', amt(b.leases)]);
  if (b.cash != null) lines.push(['Trésorerie et placements courts', amt(b.cash)], ['Dette nette', amt(b.debt - b.cash)]);
  if (b.due_12m != null) lines.push(['Dette à rembourser sous 12 mois', amt(b.due_12m)]);
  if (b.ebitda != null) lines.push(['Dette / EBITDA', b.ebitda > 0 ? ratio(b.debt / b.ebitda) : '<span class="neg">non calculable : EBITDA négatif</span>']);
  return `<h3>Dette</h3><p class="sub">Bilan au ${dfr(b.end)}, source Yahoo Finance, montants en ${esc(cur)}. Contrairement aux fiches américaines, la dette inclut les contrats de location.</p><div class="kv">${lines.map(([k, v]) => `<span>${k}</span><b>${v}</b>`).join('')}</div>`;
}
// The amounts themselves: for a heavily borrowing company they matter more than any ratio, and stay
// meaningful when EBITDA is negative.
function debtLines(cr, status) {
  if (status === 'financial') return '';
  const lines = [];
  if (cr.period_end) lines.push(['Comptes utilisés pour la dette', dfr(String(cr.period_end).slice(0, 10))]);
  if (cr.debt != null) lines.push([{principal: 'Principal des emprunts (annexe aux comptes)', parts: 'Emprunts balisés, additionnés', yahoo: 'Dette totale (Yahoo Finance)'}[cr.debt_basis] ?? 'Dette totale', usd(cr.debt) + (cr.debt_prior != null ? ` <small>(${usd(cr.debt_prior)} ${cr.debt_prior_end ? 'au ' + dfr(String(cr.debt_prior_end).slice(0, 10)) : 'un an avant'})</small>` : '')]);
  else if (cr.debt_basis === 'none') lines.push(['Dette totale', 'aucun emprunt au bilan']);
  else lines.push(['Dette totale', 'non publiée en détail']);
  if (cr.cash != null) lines.push(['Trésorerie et placements courts', usd(cr.cash)]);
  if (cr.net_debt != null) lines.push(['Dette nette', usd(cr.net_debt)]);
  if (cr.debt_due_12m != null) lines.push(['Dette à rembourser sous 12 mois', usd(cr.debt_due_12m)]);
  if (cr.ebitda_ttm != null) lines.push([cr.ebitda_source === 'yahoo' ? 'EBITDA sur 12 mois (Yahoo Finance)' : 'EBITDA sur 12 mois', `<span class="${sig(cr.ebitda_ttm)}">${usd(cr.ebitda_ttm)}</span>`]);
  return lines.map(([k, v]) => `<span>${k}</span><b>${v}</b>`).join('');
}
const ratio = (v, status) => status === 'financial' ? 'non pertinent (société financière)' : status === 'no_debt' ? 'sans objet : pas d\'emprunt' : v == null ? 'donnée non publiée' : v > 100 ? 'plus de 100x' : n1.format(v).replace('-', '−') + 'x';
// Companies whose debt is largely that of a lending arm: the ratios mix two businesses.
const CAPTIVE = ['F', 'GM', 'DE', 'CAT', 'PCAR', 'HOG'];
const median = (a) => { const v = a.filter((x) => x != null).sort((x, y) => x - y); return v.length < 3 ? null : (v[Math.floor((v.length - 1) / 2)] + v[Math.ceil((v.length - 1) / 2)]) / 2; };
const FIG = {revenue: "Chiffre d'affaires", operating_income: 'Résultat opérationnel', net_income: 'Résultat net', eps_diluted: 'BPA dilué', operating_cash_flow: "Flux de trésorerie d'exploitation"};

function drawFund(d) {
  const el = $('fund');
  const qs = (d.quarters || []).filter((q) => q.revenue != null || q.eps != null);
  el.innerHTML = `<h2>Derniers trimestres</h2><p class="sub">${d.kind === 'world' ? `Comptes publiés, via Yahoo Finance${d.fin_currency ? ' (en ' + d.fin_currency + ')' : ''}` : 'Chiffres déposés à la SEC (XBRL)'}. Survolez pour le détail.</p>
    <h3>Chiffre d'affaires</h3><div id="f-rev" class="chart" style="min-height:150px"></div>
    <h3>BPA dilué</h3><div id="f-eps" class="chart" style="min-height:150px"></div>
    <h3>Marge opérationnelle</h3><div id="f-mar" class="chart" style="min-height:120px"></div>`;
  bars($('f-rev'), qs, 'revenue', d.kind === 'world' ? (v) => inCur(d.fin_currency, v) : usd, 150);
  bars($('f-eps'), qs, 'eps', eps, 150);
  bars($('f-mar'), qs, 'op_margin', (v) => pct(v, 1, false), 120);
}
function bars(el, qs, k, fmt, H) {
  const data = qs.filter((q) => q[k] != null);
  if (!data.length) { el.innerHTML = '<p class="empty">Non disponible.</p>'; return; }
  const W = Math.max(260, el.clientWidth), m = {t: 6, r: 4, b: 20, l: 4};
  const x = d3.scaleBand().domain(data.map((q) => q.quarter)).range([m.l, W - m.r]).padding(0.2);
  const lo = Math.min(0, d3.min(data, (q) => q[k])), hi = Math.max(0, d3.max(data, (q) => q[k]));
  const y = d3.scaleLinear().domain([lo, hi]).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img');
  svg.selectAll('rect').data(data).join('rect').attr('x', (q) => x(q.quarter)).attr('width', x.bandwidth()).attr('rx', 3)
    .attr('y', (q) => y(Math.max(0, q[k]))).attr('height', (q) => Math.max(1, Math.abs(y(q[k]) - y(0))))
    .attr('fill', (q, i) => i === data.length - 1 ? '#00a86b' : q[k] < 0 ? '#e0607e' : 'var(--grid)')
    .style('stroke', (q, i) => i === data.length - 1 ? 'none' : 'var(--line)')
    .on('pointermove', (e, q) => showTip(e, `Trimestre au ${dfr(q.quarter)} : <b>${fmt(q[k])}</b>`)).on('pointerleave', hideTip);
  const last = data[data.length - 1];
  svg.append('text').attr('x', x(last.quarter) + x.bandwidth()).attr('y', H - 4).attr('text-anchor', 'end').text(fmt(last[k]));
  svg.append('text').attr('x', x(data[0].quarter)).attr('y', H - 4).text(MONTHS[+data[0].quarter.slice(5, 7) - 1] + ' ' + data[0].quarter.slice(0, 4));
}

function drawHistory(d) {
  const el = $('history'); const r = (d.releases || []).filter((x) => x.reaction_pct != null);
  el.innerHTML = `<h2>Le bot face au marché</h2><p class="sub">Pour chacune des dernières publications : la note du bot (point) et la réaction du cours sur 2 jours, nette ${d.kind === 'world' && d.benchmark !== 'SPY' ? "de l'indice local" : 'du secteur'} (barre).</p><div id="h-chart" class="chart"></div>`;
  if (!r.length) return;
  const c = $('h-chart'), W = Math.max(300, c.clientWidth), H = 260, m = {t: 14, r: 40, b: 34, l: 48};
  const x = d3.scaleBand().domain(r.map((e) => e.day0)).range([m.l, W - m.r]).padding(0.3);
  const ext = d3.max(r, (e) => Math.abs(e.reaction_pct)) * 1.15 || 1;
  const y = d3.scaleLinear().domain([-ext, ext]).range([H - m.b, m.t]);
  const y2 = d3.scaleLinear().domain([0, 10]).range([H - m.b, m.t]);
  const svg = d3.select(c).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img');
  svg.append('g').attr('class', 'gridl').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat((v) => n0.format(v) + ' %'));
  svg.append('g').attr('class', 'axis').attr('transform', `translate(${W - m.r},0)`).call(d3.axisRight(y2).ticks(5).tickFormat((v) => v + '/10'));
  svg.selectAll('rect').data(r).join('rect').attr('x', (e) => x(e.day0)).attr('width', x.bandwidth()).attr('rx', 3)
    .attr('y', (e) => y(Math.max(0, e.reaction_pct))).attr('height', (e) => Math.abs(y(e.reaction_pct) - y(0)))
    .attr('fill', (e) => e.reaction_pct >= 0 ? '#00a86b' : '#c0143c').style('opacity', 0.75);
  svg.selectAll('circle').data(r.filter((e) => e.bot10 != null)).join('circle').attr('r', 5.5)
    .attr('cx', (e) => x(e.day0) + x.bandwidth() / 2).attr('cy', (e) => y2(e.bot10)).attr('fill', 'var(--ink)').attr('stroke', 'var(--bg)').attr('stroke-width', 2);
  svg.selectAll('rect.hit').data(r).join('rect').attr('class', 'hit').attr('x', (e) => x(e.day0)).attr('width', x.bandwidth()).attr('y', m.t).attr('height', H - m.t - m.b).style('fill', 'transparent')
    .on('pointermove', (e, v) => showTip(e, `<b>${dfr(v.day0)}</b><br>Note du bot : ${v.bot10 == null ? '–' : n1.format(v.bot10) + '/10'}<br>Réaction 2 jours : ${pp(v.reaction_pct, 1)}<br>Guidance : ${GUID[v.guidance] ?? '–'}`)).on('pointerleave', hideTip);
  const every = Math.ceil(r.length / (W < 600 ? 4 : 8));
  svg.append('g').selectAll('text').data(r.filter((_, i) => i % every === 0)).join('text').attr('text-anchor', 'middle')
    .attr('x', (e) => x(e.day0) + x.bandwidth() / 2).attr('y', H - 10).text((e) => MONTHS[+e.day0.slice(5, 7) - 1] + ' ' + e.day0.slice(2, 4));
  const hit = r.filter((e) => e.bot10 != null && Math.abs(e.bot10 - 5) >= 1);
  const ok = hit.filter((e) => (e.bot10 > 5) === (e.reaction_pct > 0)).length;
  if (hit.length) el.insertAdjacentHTML('beforeend', `<p class="sub">Quand le bot s'écarte de la moyenne (note ≤ 4 ou ≥ 6), le cours est allé dans son sens ${ok} fois sur ${hit.length}.</p>`);
}

function drawPeers(d) {
  const c = IDX.companies.find((x) => x.ticker === d.ticker) || {peers: []};
  const others = (c.peers || []).map((t) => IDX.companies.find((x) => x.ticker === t)).filter(Boolean);
  const peers = [c, ...others].filter((x) => x.ticker);
  const times = (v) => v == null ? '–' : n1.format(v) + 'x', rate = (v) => v == null ? '–' : pct(v, 1, false);
  const col = d.financial ? [['pb', 'Cours / actif net', times], ['roe', 'ROE', rate]] : [['pe', 'PER', times], ['ev_ebitda', 'VE / EBITDA', times]];
  const m = d.multiples || {};
  const med = (k) => median(others.map((p) => p[k]));
  const lines = [['PER (12 derniers mois)', times(m.pe), times(med('pe'))], ['PER prévisionnel', times(m.forward_pe), null]];
  if (d.financial) lines.push(['Cours / actif net', times(m.pb), times(med('pb'))], ['Rentabilité des fonds propres (ROE)', rate(m.roe), rate(med('roe'))],
    ['Rentabilité des actifs (ROA)', rate(m.roa), null], ['Fonds propres / total du bilan', rate(d.bank_ratios?.equity_to_assets), null]);
  else lines.push(['VE / EBITDA', times(m.ev_ebitda), times(med('ev_ebitda'))], ['Cours / actif net', times(m.pb), times(med('pb'))]);
  if (d.p_ffo != null) lines.push(['Cours / FFO approché (résultat net + amortissements)', times(d.p_ffo), null]);
  lines.push(['Rendement du dividende', rate(m.dividend_yield), null]);
  const known = lines.filter((l) => l[1] !== '–');
  $('valo').innerHTML = `<h2>Valorisation${d.financial ? ' et rentabilité' : ''}</h2><p class="sub">Ratios publiés par Yahoo Finance, comparés à la médiane des pairs ci-contre. Un ratio négatif ou aberrant n'est pas affiché.</p>
    ${known.length ? `<div class="scroll"><table><thead><tr><th>Ratio</th><th>${esc(d.ticker)}</th><th>Médiane des pairs</th></tr></thead><tbody>${known.map((l) => `<tr><td>${esc(l[0])}</td><td><b>${l[1]}</b></td><td>${l[2] ?? '–'}</td></tr>`).join('')}</tbody></table></div>` : '<p class="empty">Pas de ratio disponible.</p>'}`;
  $('peers').innerHTML = `<h2>Comparables</h2><p class="sub">Même industrie, les plus proches en capitalisation ; complétés par le même secteur quand l'industrie compte peu de sociétés${d.kind === 'world' ? `. Sur le même marché (${esc(d.market)})` : ''}.</p>
    <div class="scroll"><table class="rank"><thead><tr><th>Action</th><th>1 an</th><th>Bot</th><th class="hide-s">Analystes</th>${col.map(([, l]) => `<th class="hide-s">${l}</th>`).join('')}</tr></thead><tbody>
    ${peers.map((p) => `<tr data-t="${esc(p.ticker)}" style="${p.ticker === d.ticker ? 'background:var(--soft)' : ''}"><td><b>${esc(p.ticker)}</b><small>${esc(p.company)}</small></td>
      <td class="${sig(p.perf_1y)}">${pct(p.perf_1y, 0)}</td><td>${pill(p.bot10)}</td><td class="hide-s">${pill(p.analyst10)}</td>${col.map(([k, , f]) => `<td class="hide-s">${f(p[k])}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div>`;
}
$('peers').addEventListener('click', (e) => { const tr = e.target.closest('tr[data-t]'); if (tr) location.hash = tr.dataset.t; });

function setNote(d, mode) {
  const card = document.querySelector('.notecard');
  card.hidden = !d.notes.free; card.parentElement.classList.toggle('solo', !d.notes.free);
  if (!d.notes.free) { $('note').removeAttribute('src'); return; }
  if (mode) noteMode = mode;
  const m = noteMode === 'ia' && d.notes.ia ? 'ia' : 'free';
  $('note').src = m === 'ia' ? d.notes.ia : d.notes.free;
  [...$('notemode').children].forEach((b) => { b.setAttribute('aria-pressed', b.dataset.m === m); if (b.dataset.m === 'ia') { b.disabled = !d.notes.ia; b.title = d.notes.ia ? '' : 'Note IA disponible pour 10 entreprises'; } });
}
$('notemode').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b && !b.disabled && cur) setNote(cur, b.dataset.m); });

// ---------- plain-language summary of the latest release ----------
function drawTakeaway(d) {
  const el = $('takeaway'), L = d.latest, b = L.bot || {}, s = b.score10, cs = L.kind === 'consensus';
  const rel = (d.releases || []).filter((r) => r.bot10 != null);
  const last = (d.releases || [])[(d.releases || []).length - 1];
  const out = [];
  if (s == null) { el.innerHTML = '<h2>Ce qu\'il faut retenir</h2><p class="empty">Pas assez de données pour noter la dernière publication (pas de consensus publié, ou données manquantes).</p>'; return; }
  const lvl = s >= 8 ? 'très bonne' : s >= 6 ? 'plutôt bonne' : s > 4 ? 'ordinaire' : s > 2 ? 'plutôt décevante' : 'très décevante';
  out.push(`<b>La publication du ${dfr(L.filed)} est ${lvl} : ${n1.format(s)}/10.</b> Cela veut dire qu'elle fait mieux que ${n0.format(Math.min(99, s * 10))} % des publications ${cs ? 'étudiées dans le monde' : 'américaines'} depuis ${cs ? '2005' : '2015'}, toutes entreprises confondues. C'est une note de la publication, pas une recommandation sur l'action.`);
  // Versus its own history.
  if (rel.length >= 3) {
    const past = rel.slice(0, -1), prev = past[past.length - 1];
    const better = past.filter((r) => r.bot10 < s).length;
    const avg = d3.mean(past, (r) => r.bot10);
    out.push(`<b>Par rapport à ses propres publications :</b> meilleure que ${better} des ${past.length} précédentes (moyenne de l'entreprise : ${n1.format(avg)}/10). Au trimestre précédent, la note était de ${n1.format(prev.bot10)}/10${Math.abs(s - prev.bot10) >= 2 ? (s > prev.bot10 ? ' : nette amélioration' : ' : net recul') : ''}. Les 4 dernières : ${rel.slice(-4).map((r) => n1.format(r.bot10)).join(' → ')}.`);
  }
  // What drove the score.
  const st = (b.steps || []).filter((x) => x.contrib_bps != null).sort((a, c) => Math.abs(c.contrib_bps) - Math.abs(a.contrib_bps));
  const why = (x) => {
    const v = x.raw;
    // Tone is judged against the average release: a positive tone can still weigh negatively.
    if (x.feature === 'lex_tone' && v != null && x.contrib_bps < 0 && v > 0.2) return 'le ton, positif, l\'est moins que celui d\'un communiqué moyen';
    if (x.feature === 'lex_tone' && v != null && x.contrib_bps > 0 && v < -0.2) return 'le ton, négatif, l\'est moins que ce que le modèle considère comme pénalisant';
    switch (x.feature) {
      case 'lex_guidance': return v == null ? 'les prévisions de la direction <b>ne sont pas décrites comme relevées ou abaissées</b> : elles ne pèsent pas dans la note' : v === 1 ? 'la direction a <b>relevé ses prévisions</b>' : v === -1 ? 'la direction a <b>abaissé ou retiré ses prévisions</b>' : "<b>aucune hausse ni baisse des prévisions</b> n'a été détectée (ce qui est un peu moins bien que la moyenne, car beaucoup d'entreprises les relèvent)";
      case 'sue': return v == null ? 'la surprise de bénéfice n\'est pas encore calculable (chiffres XBRL pas encore disponibles)' : `le bénéfice par action est ${v > 1 ? 'nettement au-dessus' : v > 0.3 ? 'au-dessus' : v < -1 ? 'nettement en dessous' : v < -0.3 ? 'en dessous' : 'proche'} de celui du même trimestre l'an dernier, compte tenu de ses variations habituelles (SUE ${fmtRaw('sue', v)})`;
      case 's_lex_tone': return v == null ? 'le ton ne peut pas encore être comparé à ses habitudes' : `le communiqué est écrit sur un ton ${v > 0.05 ? '<b>plus positif que d\'habitude</b>' : v < -0.05 ? '<b>moins positif que d\'habitude</b>' : 'proche de ses habitudes'}`;
      case 'lex_tone': return `le ton général du texte est ${v > 0.2 ? 'positif' : v < -0.2 ? 'négatif' : 'neutre'}`;
      case 's_lex_uncertainty': return `la direction emploie ${v > 0 ? 'plus' : 'moins'} de mots prudents que d'habitude`;
      case 'beat': return v > 0 ? 'le bénéfice <b>bat le consensus</b> des analystes' : v < 0 ? 'le bénéfice <b>manque le consensus</b> des analystes' : 'le bénéfice est pile au consensus';
      case 'surprise_px': return `l'écart au consensus représente ${pct(v, 2)} du cours de l'action`;
      case 'surprise_sue': return v == null ? 'pas assez de surprises passées pour comparer' : `cette surprise est ${v > 1 ? 'nettement plus forte' : v > 0 ? 'un peu plus forte' : v < -1 ? 'nettement plus faible' : 'un peu plus faible'} que ses surprises habituelles`;
      default: return x.label;
    }
  };
  if (st.length) {
    const pos = st.filter((x) => x.contrib_bps > 5).slice(0, 2), neg = st.filter((x) => x.contrib_bps < -5).slice(0, 2);
    out.push(`<b>Ce qui fait la note :</b> ${pos.length ? 'en positif, ' + pos.map(why).join(' et ') + '. ' : ''}${neg.length ? 'En négatif, ' + neg.map(why).join(' et ') + '.' : ''}${!pos.length && !neg.length ? 'aucun ingrédient ne s\'écarte vraiment de la moyenne.' : ''}`);
  }
  // Figures: a year ago and the previous quarter.
  if (!cs && (L.figures || []).length) {
    const f = Object.fromEntries(L.figures.map((x) => [x.metric, x]));
    const bits = [['revenue', "chiffre d'affaires"], ['eps_diluted', 'BPA'], ['operating_income', 'résultat opérationnel']].filter(([k]) => f[k]?.yoy != null).map(([k, l]) => `${l} ${pct(f[k].yoy, 0)}`);
    if (bits.length) out.push(`<b>Sur un an</b> (même trimestre de l'année précédente, chiffres XBRL) : ${bits.join(', ')}.`);
  }
  if (cs && L.eps != null && L.est != null) out.push(`<b>Les chiffres :</b> BPA de ${eps(L.eps)} pour ${eps(L.est)} attendus par les analystes (${L.est ? pct((L.eps - L.est) / Math.abs(L.est), 0) : '–'}). Hors des États-Unis, le bot ne lit pas le texte du communiqué : il ne juge ni les prévisions ni le ton.`);
  const q = (d.quarters || []).filter((x) => x.revenue != null);
  if (q.length >= 2) { const a = q[q.length - 2], c = q[q.length - 1]; out.push(`<b>Par rapport au trimestre précédent :</b> chiffre d'affaires ${pct(c.revenue / a.revenue - 1, 0)}${c.op_margin != null && a.op_margin != null ? `, marge opérationnelle ${pct(c.op_margin, 1, false)} contre ${pct(a.op_margin, 1, false)}` : ''}. À lire avec prudence : beaucoup d'activités sont saisonnières, d'où la comparaison avec l'an dernier dans la note.`); }
  // Guidance track record (US).
  if (!cs) { const g = (d.releases || []).slice(-4).map((r) => r.guidance); const up = g.filter((x) => x === 1).length, dn = g.filter((x) => x === -1).length;
    if (g.length >= 3) out.push(`<b>Prévisions sur les ${g.length} dernières publications</b> (lecture automatique des phrases du communiqué) : ${up} relèvement${up > 1 ? 's' : ''} et ${dn} baisse${dn > 1 ? 's' : ''} détectés. Une prévision donnée seulement dans un tableau n'est pas lue : « aucun » ne veut pas dire « inchangée »${up >= 3 ? '. La direction relève régulièrement, le marché finit par l\'attendre' : ''}.`); }
  // Market reaction.
  if (last) {
    const r = last?.reaction_pct;
    out.push(r == null ? '<b>Réaction du marché :</b> pas encore connue (il faut deux séances après la publication).' :
      `<b>Réaction du marché :</b> ${pp(r, 1)} en deux séances par rapport ${cs && d.benchmark !== 'SPY' ? "à l'indice local" : 'au secteur'}, ${(r > 0) === (s > 5) ? 'dans le sens de la note' : 'à contre-sens de la note'}. ${(r > 0) !== (s > 5) ? "Ça arrive environ 4 fois sur 10 : la note ne voit pas ce que le marché attendait exactement, ni la conférence avec les analystes." : ''}`);
  }
  // Analysts.
  const a = d.analysts || {};
  if (a.score10 != null) {
    const gap = a.score10 - s;
    out.push(`<b>Et les analystes ?</b> Leur note est de ${n1.format(a.score10)}/10. ${Math.abs(gap) >= 2.5 ? `L'écart avec le bot est normal : les analystes recommandent l'action pour 12 mois (prix, stratégie, secteur), le bot juge seulement cette publication. ${gap > 0 ? "Les analystes peuvent rester à l'achat malgré un trimestre moyen s'ils croient à la suite." : "Une bonne publication ne suffit pas toujours à rendre l'action attractive à son prix actuel."}` : 'Les deux notes vont dans le même sens.'} Rappel : les analystes sont optimistes en moyenne, un 7/10 de leur part est une note ordinaire.`);
  }
  const nx = d.next || {};
  if (nx.date && daysTo(nx.date) >= 0) out.push(`<b>Prochain rendez-vous :</b> ${dfr(nx.date)}${nx.estimated ? ' (date estimée)' : ''}${nx.implied?.earnings_only_pct != null ? `, les options anticipent un mouvement de ± ${n1.format(nx.implied.earnings_only_pct)} %` : nx.hist_abs_move_pct != null ? `, le cours a bougé de ± ${n1.format(nx.hist_abs_move_pct)} % en moyenne aux dernières publications` : ''}.`);
  el.innerHTML = `<h2>Ce qu'il faut retenir</h2><p class="sub">Texte généré automatiquement à partir des chiffres de cette fiche. <a href="#x-faq">Questions fréquentes</a></p><ul class="take">${out.map((x) => `<li>${x}</li>`).join('')}</ul>`;
}

// ---------- the score, explained ----------
const ING = {
  sue: {
    title: 'Surprise de bénéfice (SUE)', short: 'Surprise',
    what: "Le bénéfice par action (BPA) du trimestre a-t-il battu celui du même trimestre l'an dernier, et de combien par rapport aux variations habituelles de l'entreprise ?",
    how: "SUE = (BPA du trimestre − BPA du même trimestre un an plus tôt) ÷ écart-type de cette variation sur les 8 trimestres précédents. On compare au même trimestre de l'an passé pour neutraliser la saisonnalité (Noël pour un distributeur, l'été pour une compagnie aérienne). Le BPA vient des données XBRL déposées à la SEC, pas du texte.",
    ex: "BPA de <code>1,50 $</code> contre <code>1,20 $</code> un an plus tôt : hausse de <code>0,30 $</code>. Si ces hausses varient d'habitude de <code>0,15 $</code> (écart-type), SUE = 0,30 ÷ 0,15 = <code>+2,0</code> : une très bonne surprise. La même hausse de 0,30 $ chez une entreprise dont le BPA bouge d'habitude de 0,60 $ donne SUE = +0,5 : rien de spécial. C'est pour cela qu'on divise par la volatilité propre à l'entreprise.",
  },
  lex_guidance: {
    title: 'Guidance (prévisions de la direction)', short: 'Guidance',
    what: "La direction relève-t-elle, maintient-elle ou abaisse-t-elle ses prévisions pour la suite ?",
    how: "Des règles cherchent dans le texte un verbe de hausse ou de baisse à moins de 80 caractères des mots guidance, outlook ou forecast, dans la même phrase. Si le communiqué donne des prévisions (souvent un tableau) sans phrase qui dise dans quel sens elles ont bougé, la fiche montre les fourchettes et les compare à celles du communiqué précédent, mais la guidance ne pèse pas dans la note : seule la lecture des phrases a été testée sur l'historique. +1 si relevée, −1 si abaissée, retirée ou suspendue, 0 sinon. Si les deux apparaissent, la prévision la plus proche du bénéfice par action décide. Le paragraphe juridique « forward-looking statements » est retiré avant.",
    ex: "« The company <code>raises its full-year outlook</code> » → <code>+1</code>. « We are <code>lowering our guidance</code> for fiscal 2027 » → <code>−1</code>. « The company <code>withdrew its outlook</code> » → <code>−1</code>. « We <code>reaffirm</code> our guidance » → <code>0</code> (maintenue, pas de changement).",
  },
  lex_tone: {
    title: 'Ton du communiqué', short: 'Ton',
    what: 'Le texte est-il globalement positif ou négatif ?',
    how: "On compte les mots positifs et négatifs du dictionnaire financier de Loughran et McDonald (université de Notre-Dame), conçu pour les documents financiers : « liability » ou « tax » n'y sont pas négatifs, contrairement aux dictionnaires généraux. Ton = (positifs − négatifs) ÷ (positifs + négatifs), entre −1 et +1.",
    ex: "Un communiqué avec <code>12</code> mots positifs (« record », « strong », « improved »…) et <code>4</code> négatifs (« decline », « loss »…) : ton = (12 − 4) ÷ (12 + 4) = <code>+0,50</code>.",
  },
  s_lex_tone: {
    title: 'Ton par rapport à ses habitudes', short: 'Ton vs habitude',
    what: "Le ton est-il meilleur ou moins bon que d'habitude pour cette entreprise ?",
    how: "Ton de ce communiqué − moyenne du ton de tous ses communiqués précédents. Certaines entreprises écrivent toujours de façon enthousiaste : seul l'écart à leur style habituel est une information. Il faut au moins 2 communiqués passés.",
    ex: "Une entreprise dont le ton moyen est <code>+0,40</code> publie un communiqué à <code>+0,10</code> : écart = <code>−0,30</code>, mauvais signe même si le ton reste positif. Une autre, habituellement à <code>−0,20</code>, publie à <code>0,00</code> : écart = <code>+0,20</code>, bon signe.",
  },
  s_lex_uncertainty: {
    title: "Incertitude par rapport à ses habitudes", short: 'Incertitude',
    what: "La direction emploie-t-elle plus de mots prudents que d'habitude ?",
    how: "Part des mots d'incertitude (« may », « might », « could », « uncertain », « risk », « approximately »…) dans le texte, moins sa moyenne sur les communiqués précédents. Plus d'incertitude devrait être un mauvais signe.",
    ex: "Habituellement <code>8</code> mots prudents pour 1 000 ; ce trimestre <code>11</code> pour 1 000 : écart = <code>+3 ‰</code>.",
  },
};
const ORDER = ['sue', 'lex_guidance', 's_lex_tone', 'lex_tone', 's_lex_uncertainty'];
const fmtRaw = (f, v) => v == null ? 'manquant' : f === 's_lex_uncertainty' ? (v > 0 ? '+' : '') + n1.format(v * 1000) + ' ‰' : f === 'lex_guidance' ? ({1: '+1 (relevée)', '-1': '−1 (abaissée)', 0: '0 (inchangée)'}[v] ?? n0.format(v)) : (v > 0 ? '+' : '') + n2.format(v);
const bp = (v, d = 0) => v == null ? '–' : Math.abs(v) < 0.5 * 10 ** -d ? '0 pb' : (v > 0 ? '+' : v < 0 ? '−' : '') + nf(d).format(Math.abs(v)) + ' pb';
const W8 = () => Object.fromEntries(IDX.method.weights.map((w) => [w.feature, w]));
function noteFromPred(p) {
  const q = IDX.method.pred_quantiles_bps;
  if (p <= q[0]) return 0; if (p >= q[100]) return 10;
  let i = d3.bisectRight(q, p) - 1; i = Math.max(0, Math.min(99, i));
  return (i + (p - q[i]) / ((q[i + 1] - q[i]) || 1)) / 10;
}
function calc(vals) {
  const w = W8(); let total = IDX.method.const_bps; const steps = [];
  for (const f of ['sue', 'lex_tone', 's_lex_tone', 'lex_guidance', 's_lex_uncertainty']) {
    const x = w[f], v = vals[f];
    const c = v == null ? null : Math.min(Math.max(v, x.lo), x.hi);
    const z = c == null ? 0 : (c - x.mean) / x.sd;
    steps.push({feature: f, raw: v, clipped: c, z, weight_bps: x.weight_bps, contrib_bps: x.weight_bps * z}); total += x.weight_bps * z;
  }
  return {steps, pred_bps: total, score10: noteFromPred(total)};
}
function stepsTable(r) {
  const w = W8();
  const rows = ORDER.map((f) => r.steps.find((s) => s.feature === f)).map((s) => `<tr><td>${esc(ING[s.feature].short)}</td><td>${fmtRaw(s.feature, s.raw)}${s.clipped != null && s.raw != null && Math.abs(s.clipped - s.raw) > 1e-9 ? ' → ' + fmtRaw(s.feature, s.clipped) + '*' : ''}</td>
    <td>${(s.z > 0 ? '+' : '') + n2.format(s.z)}</td><td>× ${n1.format(s.weight_bps)}</td><td class="${sig(s.contrib_bps)}"><b>${bp(s.contrib_bps, 1)}</b></td></tr>`).join('');
  return `<div class="scroll"><table class="steps-t"><thead><tr><th>Ingrédient</th><th>Valeur</th><th>Écarts-types</th><th>Poids</th><th>Contribution</th></tr></thead>
    <tbody>${rows}<tr><td>Constante</td><td colspan="3"></td><td>${bp(IDX.method.const_bps, 1)}</td></tr></tbody>
    <tfoot><tr><td>Réaction prédite</td><td colspan="3"></td><td class="${sig(r.pred_bps)}">${bp(r.pred_bps, 0)}</td></tr></tfoot></table></div>`;
}
function miniBars(rows) {
  const mx = Math.max(...rows.map((r) => Math.abs(r[1])), 0.1);
  return `<div class="minibars">${rows.map(([l, v]) => `<div><span>${l}</span><s><u style="${v >= 0 ? 'left:50%' : 'right:50%'};width:${(Math.abs(v) / mx * 50).toFixed(1)}%;background:${v >= 0 ? '#00a86b' : '#c0143c'}"></u></s><em class="${sig(v)}">${pp(v, 2)}</em></div>`).join('')}</div>`;
}

const FAQ = [
  ["La note du bot dit-elle s'il faut acheter l'action ?", "Non. Elle juge la dernière publication de résultats : était-elle meilleure ou moins bonne que d'habitude ? Le cours intègre cette information en deux séances. Ensuite, les tests ne trouvent aucun gain exploitable après frais sur les 20 séances suivantes. Une note de 9 publiée trois jours après les résultats n'est donc pas un signal d'achat."],
  ["Pourquoi la note du bot est-elle si différente de celle des analystes ?", "Elles ne mesurent pas la même chose. Le bot note une publication (le passé immédiat, sur deux séances). Les analystes recommandent l'action pour les 12 prochains mois, en tenant compte du prix, de la stratégie et du secteur. Une entreprise solide peut publier un trimestre décevant (bot à 3, analystes à 8) : les deux ont raison. Les analystes sont aussi optimistes en moyenne, avec moins de 10 % d'avis « vendre » : leur 7/10 est une note ordinaire, alors que la moyenne du bot est 5 par construction."],
  ["Les analystes ne sont-ils pas forcément meilleurs que le bot ?", "Ils ont plus d'informations (rencontres avec la direction, modèles détaillés), mais leurs recommandations battent peu le marché une fois les frais payés, selon la littérature académique. Le bot ne cherche pas à les remplacer : il lit vite et de la même façon des dizaines de milliers de publications, et son résultat est vérifié publiquement sur ce site (graphique « Est-ce que la note fonctionne ? »)."],
  ["La note juge-t-elle l'entreprise ?", "Non, seulement sa dernière publication. Une très bonne entreprise peut avoir un trimestre noté 2, une entreprise en difficulté un trimestre noté 9 (par exemple si elle relève enfin ses prévisions). Pour juger l'entreprise, regardez les chiffres sur 12 trimestres, l'historique des notes et l'avis des analystes."],
  ["La note tient-elle compte des publications précédentes ?", "Oui, de trois façons. La surprise compare le bénéfice au même trimestre de l'an dernier, divisé par les variations habituelles de l'entreprise sur 8 trimestres. Le « ton vs habitudes » compare le texte à tous ses communiqués précédents. Et chaque fiche indique si la note est haute ou basse pour cette entreprise (bloc « Ce qu'il faut retenir » et graphique « Le bot face au marché »)."],
  ["Une note de 9 suivie d'une baisse : le bot s'est-il trompé ?", "Pas forcément. Une note de 8 à 10 est suivie d'une hausse environ 6 fois sur 10, pas 10 sur 10. Le bot ne voit pas exactement ce que le marché attendait (le consensus détaillé, les rumeurs), ni ce qui se dit pendant la conférence avec les analystes. Il faut juger la note sur des centaines de publications, comme sur le graphique de validation, pas sur une seule."],
  ["Pourquoi comparer au secteur et pas au cours brut ?", "Pour isoler l'effet de la publication. Si toute la tech baisse de 3 % le jour où Apple publie, ce n'est pas à cause des résultats d'Apple. On retire donc le mouvement de l'ETF sectoriel (ou de l'indice local hors des États-Unis)."],
  ["Pourquoi deux notes différentes, aux États-Unis et ailleurs ?", "Aux États-Unis, tous les communiqués sont déposés à la SEC dans un format commun, gratuit et horodaté : le bot peut lire le texte (prévisions, ton). Ailleurs, il n'existe pas de telle base gratuite. La note y repose donc sur le bénéfice publié face au consensus des analystes, testée séparément sur 28 000 publications depuis 2005. Les deux sont sur la même échelle de 0 à 10, mais la note hors États-Unis ne juge ni les prévisions ni le ton."],
  ["Pourquoi certaines notes manquent-elles ?", "Pas de consensus publié pour la société (fréquent pour celles qui publient tous les six mois, comme LVMH), pas encore de rapport trimestriel déposé, ou entreprise trop récemment cotée. Un ingrédient manquant compte comme moyen, ce qui rapproche la note de 5."],
  ["Le chiffre « réaction prédite » paraît petit. Pourquoi ?", "C'est une moyenne : pour des publications semblables, certaines montent de 8 %, d'autres baissent de 6 %, et la moyenne est de +1,2 %. Le mouvement réel moyen, hausse ou baisse, est d'environ ± 5 %. La note classe ces moyennes, elle ne prédit pas le chiffre exact du lendemain."],
  ["Qu'est-ce que la note IA ?", "Pour 10 entreprises, Claude a lu le communiqué en entier et extrait chaque élément avec la citation exacte (vérifiée mot pour mot dans le texte). Ça sert à contrôler ce que le dictionnaire rate (par exemple « not strong »). Elle n'est pas faite pour toutes les entreprises car le projet n'utilise aucune API payante."],
];
function drawExplain() {
  const M = IDX.method; if (!M) return;
  const w = W8(), N = n0.format(M.n_train);
  document.querySelectorAll('.x-n').forEach((e) => { e.textContent = N; });
  $('x-formula').innerHTML = `<b>Réaction prédite (pb)</b> = ${n1.format(M.const_bps)} ${ORDER.map((f) => `${w[f].weight_bps >= 0 ? '+' : '−'} <b>${n1.format(Math.abs(w[f].weight_bps))}</b> × ${ING[f].short.toLowerCase()} <small>(en écarts-types)</small>`).join(' ')}<br>
    <b>Note</b> = part des ${N} publications passées dont la réaction prédite est plus faible, sur 10.`;

  // Ingredients
  const by = {
    sue: miniBars(M.by_sue.map((b, i) => [['Très mauvaise', 'Mauvaise', 'Neutre', 'Bonne', 'Très bonne'][i] + ` <small>(${n1.format(b.lo)} à ${n1.format(b.hi)})</small>`, b.mean_pct])),
    lex_guidance: miniBars(M.by_guidance.slice().reverse().map((g) => [{1: 'Relevée', 0: 'Pas de changement', '-1': 'Abaissée'}[g.guidance] + ` <small>(${n0.format(g.n)})</small>`, g.mean_pct])),
    s_lex_tone: miniBars(M.by_s_tone.map((b, i) => [['Bien pire', 'Pire', 'Comme d\'habitude', 'Meilleur', 'Bien meilleur'][i], b.mean_pct])),
  };
  $('x-ingredients').innerHTML = ORDER.map((f) => {
    const x = w[f], I = ING[f];
    return `<div class="card"><span class="w">${n0.format(x.share * 100)} %</span><h2>${esc(I.title)}</h2>
      <p class="sub">Poids : ${x.weight_bps >= 0 ? '+' : '−'}${n1.format(Math.abs(x.weight_bps))} pb par écart-type · ${Math.abs(x.t) >= 2 ? 'effet fiable (t = ' + n1.format(x.t) + ')' : 'effet non significatif (t = ' + n1.format(x.t) + ')'}</p>
      <h3>Ce qu'il mesure</h3><p>${I.what}</p>
      <h3>Comment</h3><p>${I.how}</p>
      <h3>Exemple</h3><div class="ex-box">${I.ex}</div>
      ${by[f] ? `<h3>Réaction moyenne sur 2 jours, depuis 2015</h3>${by[f]}` : ''}
      <p class="sub">Un écart-type = ${f === 'lex_guidance' ? n2.format(x.sd) : fmtRaw(f, x.sd).replace('+', '')}. Valeurs bornées entre ${fmtRaw(f, x.lo)} et ${fmtRaw(f, x.hi)}.${x.missing_share > 0.001 ? ' Manquant dans ' + n0.format(x.missing_share * 100) + ' % des cas : compté comme moyen (contribution 0).' : ''}</p></div>`;
  }).join('');

  // Why the weights
  const sw = ORDER.map((f) => w[f]);
  $('x-why').innerHTML = `
    <p><b>Les poids ne sont pas choisis à la main.</b> Ils sont estimés sur ${N} publications (S&P 500 depuis 2015, y compris les entreprises sorties de l'indice, et moyennes capitalisations), par une régression linéaire (moindres carrés ordinaires). Elle cherche les cinq poids qui, multipliés par les ingrédients, approchent le mieux la réaction réelle du cours sur les deux jours suivant chaque publication.</p>
    <p><b>La réaction mesurée</b> est le rendement de l'action sur le jour 0 et le jour +1, moins celui de son ETF sectoriel (XLK pour la tech, XLF pour les banques…). Le jour 0 est la première séance qui peut réagir : un communiqué déposé à 16 h 30 à New York compte pour le lendemain.</p>
    <p><b>Pourquoi « par écart-type » ?</b> Les ingrédients n'ont pas la même unité : un SUE va de −6 à +6, le ton de −1 à +1, l'incertitude se mesure en ‰ de mots. Chacun est converti en nombre d'écarts-types par rapport à sa moyenne, pour que les poids soient comparables. Un poids de ${n0.format(w.sue.weight_bps)} pb sur la surprise veut dire : une surprise plus forte d'un écart-type (${n1.format(w.sue.sd)} de SUE) ajoute en moyenne ${n2.format(w.sue.weight_bps / 100)} % à la réaction attendue, les autres ingrédients restant égaux.</p>
    <p><b>Pourquoi borner ?</b> Les 1 % de valeurs les plus extrêmes de chaque côté sont ramenées à la limite. Un BPA qui passe de 0,01 $ à 2 $ donnerait un SUE de plusieurs centaines et écraserait tout le reste.</p>
    <p><b>Pourquoi la surprise et la guidance pèsent le plus (${n0.format(w.sue.share * 100)} % et ${n0.format(w.lex_guidance.share * 100)} %).</b> Ce sont les deux informations que le marché ne connaissait pas : le chiffre réel du trimestre et la vision de la direction pour la suite. La guidance compte autant que le bénéfice passé, car un cours reflète surtout l'avenir. Les relèvements sont suivis de ${pp(M.by_guidance.find((g) => g.guidance === 1)?.mean_pct, 2)} en moyenne, les baisses de ${pp(M.by_guidance.find((g) => g.guidance === -1)?.mean_pct, 2)}.</p>
    <p><b>Pourquoi le ton compte moins (${n0.format(w.s_lex_tone.share * 100)} %).</b> Le ton apporte une information en plus de la surprise : une direction qui écrit moins positivement que d'habitude annonce souvent des difficultés que les chiffres ne montrent pas encore. Mais il est bruité (le dictionnaire ne comprend pas « not strong »), donc la régression lui donne moins de poids.</p>
    <p><b>Pourquoi le ton brut a un poids ${w.lex_tone.weight_bps < 0 ? 'légèrement négatif' : 'faible'} (${bp(w.lex_tone.weight_bps, 1)}).</b> Le ton brut et le ton vs habitudes se recoupent. Une fois l'écart aux habitudes connu, le niveau brut ajoute peu : il dit surtout si l'entreprise écrit toujours de façon enthousiaste, ce que le marché sait déjà. Son poids est petit et il ne faut pas lui donner de sens économique.</p>
    <p><b>Pourquoi l'incertitude ne compte presque pas (${bp(w.s_lex_uncertainty.weight_bps, 1)}, t = ${n1.format(w.s_lex_uncertainty.t)}).</b> Sur les 80 grandes entreprises du départ, elle avait un petit effet négatif. Sur ${N} publications, il disparaît : c'est probablement du hasard. Elle est gardée pour rester fidèle au modèle testé, mais pèse moins de 1 %.</p>
    <p><b>Ce qui a été testé et rejeté.</b> Les ratios de crédit tirés de XBRL (dette / EBITDA, couverture des intérêts, leur variation) n'amélioraient pas la prévision hors échantillon : ils ne sont pas dans la note. Ils restent affichés sur chaque fiche pour l'analyse crédit.</p>`;
  $('x-wtable').tBodies[0].innerHTML = sw.map((x) => `<tr><td>${esc(ING[x.feature].short)}</td><td class="${sig(x.weight_bps)}">${bp(x.weight_bps, 1)}</td><td>${n0.format(x.share * 100)} %</td><td>${n1.format(x.t)}</td><td>${Math.abs(x.t) >= 2 ? 'oui' : 'non'}</td></tr>`).join('');
  { const el = $('x-wchart'); el.replaceChildren();
    const W = Math.max(280, el.clientWidth), H = 200, m = {t: 8, r: 50, b: 8, l: 110};
    const y = d3.scaleBand().domain(sw.map((x) => x.feature)).range([m.t, H - m.b]).padding(0.3);
    const ext = d3.max(sw, (x) => Math.abs(x.weight_bps));
    const x = d3.scaleLinear().domain([Math.min(0, d3.min(sw, (x) => x.weight_bps)), ext]).range([m.l, W - m.r]);
    const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', 'Poids de chaque ingrédient');
    svg.selectAll('rect').data(sw).join('rect').attr('y', (d) => y(d.feature)).attr('height', y.bandwidth()).attr('rx', 3)
      .attr('x', (d) => x(Math.min(0, d.weight_bps))).attr('width', (d) => Math.abs(x(d.weight_bps) - x(0))).attr('fill', (d) => d.weight_bps >= 0 ? '#00a86b' : '#c0143c');
    svg.selectAll('text.l').data(sw).join('text').attr('class', 'l').attr('x', m.l - 8).attr('text-anchor', 'end').attr('y', (d) => y(d.feature) + y.bandwidth() / 2 + 4).text((d) => ING[d.feature].short);
    svg.selectAll('text.v').data(sw).join('text').attr('class', 'v').attr('x', (d) => x(Math.max(0, d.weight_bps)) + 6).attr('y', (d) => y(d.feature) + y.bandwidth() / 2 + 4).style('font-weight', 600).style('fill', 'var(--ink)').text((d) => bp(d.weight_bps, 0));
    svg.append('line').attr('x1', x(0)).attr('x2', x(0)).attr('y1', m.t).attr('y2', H - m.b).style('stroke', 'var(--mut)'); }

  // From prediction to score
  const q = M.pred_quantiles_bps;
  $('x-rank').innerHTML = `
    <p>La réaction prédite est un nombre en points de base, peu parlant seul. On la compare donc à toutes les prédictions faites sur les ${N} publications passées.</p>
    <p><b>Note = part des publications passées dont la prédiction est plus basse, ramenée sur 10.</b> C'est un classement (un rang centile), pas une moyenne.</p>
    <div class="ex-box">Une note de <code>5</code> correspond à une prédiction de ${bp(q[50])} : la publication médiane. Une note de <code>9</code> correspond à ${bp(q[90])} ou plus : mieux que 90 % des publications. Une note de <code>1</code>, à ${bp(q[10])} ou moins.</div>
    <p>Pourquoi un classement ? Pour que la note soit lisible et stable : la moitié des publications est au-dessus de 5, un dixième au-dessus de 9. Une prédiction de ${bp(q[90])} paraît faible, mais le mouvement réel moyen est de ± ${n1.format(M.mean_abs_move_pct)} % : la prédiction est la <i>moyenne</i> de ce qui arrive aux publications de ce type, une fois hausses et baisses compensées.</p>`;
  { const el = $('x-qchart'); el.replaceChildren();
    const W = Math.max(280, el.clientWidth), H = 240, m = {t: 10, r: 14, b: 30, l: 40};
    const pts = q.slice(1, 100).map((v, i) => ({p: v, n: (i + 1) / 10}));
    const x = d3.scaleLinear().domain([q[2], q[98]]).range([m.l, W - m.r]).clamp(true);
    const y = d3.scaleLinear().domain([0, 10]).range([H - m.b, m.t]);
    const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', 'Note selon la réaction prédite');
    svg.append('g').attr('class', 'gridl').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)));
    svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => n0.format(v) + ' pb'));
    svg.append('path').datum(pts.filter((d) => d.p >= q[2] && d.p <= q[98])).attr('d', d3.line().x((d) => x(d.p)).y((d) => y(d.n))).style('fill', 'none').style('stroke', '#00a86b').style('stroke-width', 2.5);
    const dot = svg.append('circle').attr('r', 5).attr('fill', 'var(--ink)').style('display', 'none');
    svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).style('fill', 'transparent')
      .on('pointermove', (e) => { const p = x.invert(d3.pointer(e)[0]), n = noteFromPred(p); dot.attr('cx', x(p)).attr('cy', y(n)).style('display', null); showTip(e, `Prédiction ${bp(p)} → note <b>${n1.format(n)}</b>`); })
      .on('pointerleave', () => { dot.style('display', 'none'); hideTip(); }); }

  // Worked examples
  $('x-examples').innerHTML = (M.examples || []).map((e) => {
    const top = [...e.steps].sort((a, b) => Math.abs(b.contrib_bps) - Math.abs(a.contrib_bps))[0];
    return `<div class="card"><h2><a href="#${esc(e.ticker)}">${esc(e.company)} (${esc(e.ticker)})</a></h2>
      <p class="sub">Communiqué du ${dfr(e.filed)} · <a href="${esc(e.url)}">source SEC</a></p>
      ${stepsTable(e)}
      <p><b>Note : <span style="color:${scoreColor(e.score10)}">${n1.format(e.score10)}/10</span>.</b> La prédiction de ${bp(e.pred_bps)} est plus élevée que celle de ${n0.format(e.score10 * 10)} % des publications passées.
      Ce qui a le plus pesé : <b>${esc(ING[top.feature].short.toLowerCase())}</b> (${bp(top.contrib_bps)}).</p>
      <p class="sub">Lecture d'une ligne : la valeur brute (bornée si elle est extrême, marquée *) est convertie en écarts-types ((valeur − moyenne) ÷ écart-type), puis multipliée par le poids. Ex. surprise : (${fmtRaw('sue', e.steps[0].raw)} − ${n2.format(w.sue.mean)}) ÷ ${n2.format(w.sue.sd)} = ${n2.format(e.steps[0].z)} écart-type, × ${n1.format(w.sue.weight_bps)} = ${bp(e.steps[0].contrib_bps, 1)}.</p>
      ${e.reaction_pct != null ? `<p>Ce qui s'est passé : <b class="${sig(e.reaction_pct)}">${pp(e.reaction_pct, 1)}</b> sur 2 jours par rapport au secteur.</p>` : ''}</div>`;
  }).join('');

  // Simulator
  const S = [
    ['sue', 'Surprise de bénéfice (SUE)', -6, 6, 0.1, 0.2, 'De −6 (BPA bien en dessous de l\'an dernier) à +6.'],
    ['lex_guidance', 'Guidance', -1, 1, 1, 0, '−1 abaissée, 0 inchangée, +1 relevée.'],
    ['s_lex_tone', 'Ton vs habitudes', -0.5, 0.6, 0.01, 0, 'Ton de ce communiqué moins sa moyenne passée.'],
    ['lex_tone', 'Ton du communiqué', -0.7, 0.7, 0.01, -0.08, '(positifs − négatifs) ÷ (positifs + négatifs).'],
    ['s_lex_uncertainty', 'Incertitude vs habitudes (‰ de mots)', -6, 9, 0.5, 0, 'Mots prudents pour 1 000, moins la moyenne passée.'],
  ];
  const PRE = {'Publication moyenne': {sue: 0.19, lex_guidance: 0, s_lex_tone: 0, lex_tone: -0.08, s_lex_uncertainty: 0},
    'Bonne surprise, guidance relevée': {sue: 2, lex_guidance: 1, s_lex_tone: 0.15, lex_tone: 0.2, s_lex_uncertainty: -1},
    'Bonne surprise mais guidance abaissée': {sue: 2, lex_guidance: -1, s_lex_tone: -0.1, lex_tone: -0.1, s_lex_uncertainty: 1},
    'Mauvaise surprise, ton en baisse': {sue: -2, lex_guidance: 0, s_lex_tone: -0.25, lex_tone: -0.3, s_lex_uncertainty: 2}};
  $('x-inputs').innerHTML = `<h2>Les ingrédients</h2><div class="presets">${Object.keys(PRE).map((k) => `<button data-p="${esc(k)}">${esc(k)}</button>`).join('')}</div>` +
    S.map(([f, l, lo, hi, st, v0, help]) => `<label>${l}<output id="o-${f}"></output><input type="range" id="i-${f}" min="${lo}" max="${hi}" step="${st}" value="${v0}"><small>${help}</small></label>`).join('');
  const upd = () => {
    const vals = {}; for (const [f] of S) { const v = +$('i-' + f).value; vals[f] = f === 's_lex_uncertainty' ? v / 1000 : v; $('o-' + f).textContent = fmtRaw(f, vals[f]); }
    const r = calc(vals);
    $('x-out').innerHTML = `<h2>Résultat</h2><div class="big" style="color:${scoreColor(r.score10)}">${n1.format(r.score10)}<small>/10</small></div>
      <div class="gauge"><i style="left:${r.score10 * 10}%"></i></div><div class="scale"><span>0 pire</span><span>5 ordinaire</span><span>10 meilleure</span></div>
      <p>Réaction prédite : <b>${bp(r.pred_bps)}</b> (${pp(r.pred_bps / 100, 2)}) sur 2 jours par rapport au secteur.</p>${stepsTable(r)}`;
  };
  $('x-inputs').oninput = upd;
  $('x-inputs').onclick = (e) => { const b = e.target.closest('button[data-p]'); if (!b) return; const p = PRE[b.dataset.p];
    for (const [f] of S) $('i-' + f).value = f === 's_lex_uncertainty' ? p[f] : p[f]; upd(); };
  upd();

  // Does it work?
  const v = IDX.validation;
  $('x-valtext').innerHTML = `
    <p><b>Le test qui compte est hors échantillon.</b> Chaque année, les poids sont réestimés avec les seules publications des années précédentes (au moins 40 jours avant), puis appliqués aux publications de l'année, que le modèle n'a jamais vues. C'est proche de ce qu'aurait obtenu un utilisateur à l'époque, avec une réserve : le bénéfice XBRL est parfois publié après le communiqué, donc la note n'était pas toujours calculable le soir même.</p>
    <p>Résultat : les publications notées 8 à 10 ont été suivies de <b class="pos">${pp(v[v.length - 1].mean_reaction_pct, 2)}</b> en moyenne sur 2 jours (${n0.format(v[v.length - 1].share_positive_pct)} % de hausses), celles notées 0 à 2 de <b class="neg">${pp(v[0].mean_reaction_pct, 2)}</b> (${n0.format(v[0].share_positive_pct)} % de hausses). L'écart augmente régulièrement d'une tranche à l'autre.</p>
    <p><b>Mais ce n'est pas une boule de cristal.</b> Le modèle explique ${n1.format(M.r2 * 100)} % des variations (R²) : une note de 8 à 10 se trompe de sens ${n0.format(100 - v[v.length - 1].share_positive_pct)} fois sur 100. Les surprises de chiffre d'affaires, les commentaires en conférence téléphonique et ce que le marché attendait (le consensus) ne sont pas dans la note.</p>`;
  drawValidation('x-valchart');
  const Wd = IDX.world;
  if (Wd) {
    const wv = Wd.validation, ww = Object.fromEntries(Wd.weights.map((x) => [x.feature, x]));
    $('x-world').innerHTML = `
      <p><b>Le problème.</b> Hors des États-Unis, il n'existe pas de base gratuite des communiqués de résultats comme la SEC : chaque entreprise publie sur son site, en japonais, coréen, chinois ou français, dans des formats différents. Le bot ne peut donc pas lire le texte (guidance, ton) de façon fiable et comparable.</p>
      <p><b>La solution.</b> Pour ces ${n0.format(Wd.firms)} sociétés (Paris, Tokyo, Séoul, Hong Kong, Shanghai/Shenzhen, Johannesburg, et les sociétés étrangères cotées aux États-Unis comme Nebius, Alibaba ou Toyota), la note utilise l'information disponible partout : le <b>bénéfice par action publié face au consensus des analystes</b> (Yahoo Finance), sur ${n0.format(Wd.events)} publications depuis 2005.</p>
      <p><b>Trois ingrédients</b>, combinés et classés exactement comme pour la note américaine :</p>
      <ul>
        <li><b>Surprise en % du cours</b> (${n0.format(ww.surprise_px.share * 100)} % du poids) : (BPA publié − consensus) ÷ cours de l'action. Diviser par le cours rend comparables un BPA de 300 ¥ et un BPA de 3 €. Ex. : BPA de 210 ¥, consensus 200 ¥, cours 2 500 ¥ → +0,4 %.</li>
        <li><b>Surprise vs ses surprises passées</b> (${n0.format(ww.surprise_sue.share * 100)} %) : la même surprise divisée par la variabilité de ses 8 surprises précédentes. Certaines entreprises battent toujours le consensus de 5 % (la direction guide prudemment) : pour elles, +5 % n'est pas une nouvelle.</li>
        <li><b>Bat ou manque</b> (${n0.format(ww.beat.share * 100)} %) : +1 si le BPA dépasse le consensus, −1 s'il est en dessous. Le marché réagit beaucoup au simple fait de rater, même de peu.</li>
      </ul>
      <p><b>La réaction mesurée</b> va de la clôture de la veille à la clôture du lendemain de l'annonce, moins l'indice local (Nikkei 225, KOSPI, Hang Seng, indice composite de Shanghai, CAC 40, FTSE/JSE Top 40 ; S&P 500 pour les sociétés cotées aux États-Unis). Ce fenêtrage couvre les annonces faites après la clôture, fréquentes en Asie.</p>
      <p><b>Test hors échantillon</b> (réestimé chaque année, comme pour la note américaine) : notes 8 à 10 suivies de <b class="${sig(wv[wv.length - 1].mean_reaction_pct)}">${pp(wv[wv.length - 1].mean_reaction_pct, 2)}</b> en moyenne, notes 0 à 2 de <b class="${sig(wv[0].mean_reaction_pct)}">${pp(wv[0].mean_reaction_pct, 2)}</b>.</p>
      <p class="sub">Limites : le consensus Yahoo est absent pour certaines sociétés européennes et sud-africaines qui publient tous les six mois (LVMH, Naspers) : leur fiche affiche cours, analystes et volatilité, sans note. Les listes de sociétés sont celles d'aujourd'hui (biais de survie).</p>`;
    drawValidation('x-wvalchart', wv);
    $('x-wmarkets').tBodies[0].innerHTML = Wd.markets.sort((a, b) => b.n - a.n).map((m) => `<tr><td>${esc(m.market)}</td><td>${n0.format(m.n)}</td><td class="${sig(m.top_pct)}">${pp(m.top_pct, 2)}</td><td class="${sig(m.bottom_pct)}">${pp(m.bottom_pct, 2)}</td></tr>`).join('');
  } else $('x-monde').hidden = true;

  const A = IDX.audit;
  $('x-quality').innerHTML = `<p>Chaque mise à jour (tous les jours de bourse) passe un <b>contrôle automatique de toutes les fiches</b> avant publication :</p>
    <ul><li><b>Lecture des prévisions :</b> chaque phrase qui a servi à décider « relevée », « abaissée » ou « inchangée » est conservée et affichée sur la fiche (bloc « Voir les phrases lues »). Un communiqué qui contient à la fois une hausse et une baisse est mis de côté pour relecture humaine.</li>
    <li><b>Cours :</b> au moins 20 séances, dernière cotation récente, aucune variation de plus de 45 % en une séance sans explication (division d'action non ajustée), cours affiché cohérent avec la dernière clôture.</li>
    <li><b>Chiffres :</b> évolutions sur un an supérieures à 300 % vérifiées, BPA hors États-Unis comparé au consensus (un écart de plus de 200 % signale une erreur d'unité ou de devise), objectifs de cours aberrants repérés.</li>
    <li><b>Chiffre d'affaires :</b> la valeur lue dans XBRL est comparée à celle de Yahoo pour le même trimestre ; si elles divergent nettement, la ligne est retirée et signalée « en vérification ».</li>
    <li><b>Doubles cotations :</b> une société cotée à deux endroits (Toyota à New York et à Tokyo) n'a qu'une note par publication.</li>
    <li><b>Calendrier :</b> date de résultats dépassée sans publication enregistrée, publication de plus de 200 jours.</li></ul>
    <p>Quand une donnée est clairement suspecte, <b>la note de la fiche est masquée</b> (« note suspendue ») plutôt qu'affichée fausse. Les cas douteux sont relus chaque jour, et chaque correction est enregistrée avec sa raison dans le code public (fichiers <code>universe/overrides.csv</code> et <code>universe/reviewed.csv</code>).</p>
    ${A ? `<p class="sub">Dernier contrôle : ${esc(A.generated)} · ${n0.format(A.companies)} fiches · ${A.block} note(s) suspendue(s) · ${A.check} point(s) en relecture.</p>` : ''}`;
  $('x-faqlist').innerHTML = FAQ.map(([q, a]) => `<details><summary>${esc(q)}</summary><p>${esc(a)}</p></details>`).join('');
  $('x-limits').innerHTML = [
    "<b>Ce n'est pas un conseil d'achat.</b> Le cours réagit à la publication en deux séances. Après, aucun ingrédient ne prédit le rendement des 20 jours suivants, une fois les frais déduits : quand la note est publiée, l'essentiel du mouvement a déjà eu lieu.",
    "<b>Pourquoi la note du bot peut être loin de celle des analystes.</b> Elles ne répondent pas à la même question. Le bot juge la dernière publication (meilleure ou moins bonne que prévu, sur deux séances). Les analystes recommandent d'acheter, garder ou vendre l'action pour les 12 mois à venir, en tenant compte du prix et de la stratégie. Une excellente entreprise peut publier un trimestre décevant : analystes à 8, bot à 3, et les deux ont raison. De plus, les analystes sont optimistes en moyenne (moins de 10 % d'avis « vendre ») : un 7/10 des analystes est une note moyenne, alors que la moyenne du bot est 5 par construction.",
    "<b>La note juge la publication, pas l'entreprise.</b> Une excellente entreprise peut avoir un trimestre noté 2, une entreprise en difficulté un trimestre noté 9.",
    "<b>Pas de consensus des analystes dans la note.</b> La surprise est mesurée par rapport à l'an dernier, faute d'historique gratuit des prévisions des analystes. La fiche affiche à part le BPA face au consensus (Yahoo Finance).",
    "<b>Analyse de crédit.</b> La dette vient des comptes déposés à la SEC, recoupée avec le bilan de Yahoo Finance : en cas d'écart net, ou si une ligne manque, c'est Yahoo qui est affiché, avec sa mention. Quand une société ne publie pas sa charge d'intérêts (Apple, certains constructeurs de maisons), la couverture ne peut pas être calculée et la fiche le dit. Les ratios ne s'appliquent ni aux banques et assurances, ni aux sociétés sans emprunt. Les loyers de location simple ne sont pas comptés dans la dette.",
    "<b>Le texte apporte moins que la surprise et la guidance.</b> Voir les poids ci-dessus : le ton pèse peu, et l'incertitude presque rien.",
    "<b>Lecture par dictionnaire.</b> « Not strong » compte comme positif. La note IA (10 entreprises) lit le texte avec Claude et sert à vérifier ce que le dictionnaire rate.",
    "<b>Quand une donnée manque</b> (chiffres XBRL pas encore disponibles, moins de 2 communiqués passés), l'ingrédient compte comme moyen : la note se rapproche de 5.",
  ].map((x) => `<li>${x}</li>`).join('');
}

// ---------- routing ----------
async function route() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (h === 'note-expliquee' || /^x-/.test(h)) {
    $('home').hidden = true; $('stock').hidden = true; $('explain').hidden = false; cur = null;
    document.title = 'La note expliquée · Analyste IA';
    if (!explained) { drawExplain(); explained = true; }
    if (h.startsWith('x-') && $(h)) $(h).scrollIntoView(); else scrollTo(0, 0);
    return;
  }
  $('explain').hidden = true;
  const t = IDX.companies.find((c) => c.ticker === h.toUpperCase());
  if (t) {
    $('home').hidden = true; $('stock').hidden = false;
    try { cur = await loadStock(t.ticker); drawStock(cur); scrollTo(0, 0); } catch { $('s-title').textContent = 'Données introuvables'; }
    try { store?.setItem('ea-last', t.ticker); } catch {}
  } else {
    $('stock').hidden = true; $('home').hidden = false; cur = null; document.title = 'Analyste IA des résultats';
    if (h && $(h)) $(h).scrollIntoView(); else if (!h) scrollTo(0, 0);
    drawValidation();
  }
}
addEventListener('hashchange', route);
let rt; const ro = new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => { if (cur) { drawPrice(cur); drawFund(cur); drawHistory(cur); } else if (IDX) drawValidation(); }, 120); });
ro.observe(document.body);

let AUDIT = {};
const auditP = fetch('data/audit.json').then((r) => r.ok ? r.json() : null).then((a) => { for (const f of a?.flags || []) (AUDIT[f.ticker] ||= []).push(f); return a; }).catch(() => null);
Promise.all([fetch('data/index.json').then((r) => r.json()), auditP]).then(([d, a]) => {
  IDX = d; IDX.audit = a; $('gen').textContent = dfr(d.generated);
  drawHome(); route();
}).catch(() => { document.querySelector('.lede').textContent = 'Les données n\'ont pas pu être chargées.'; });

addEventListener('claude:export', (e) => { if (IDX) e.detail.setRows('#rank', IDX.companies.map((c) => ({
  'Action': c.ticker, 'Entreprise': c.company, 'Secteur': c.sector, 'Perf. 1 an': pct(c.perf_1y, 0), 'Note bot': c.bot10, 'Note analystes': c.analyst10,
  'Potentiel objectif': pct(c.upside, 0), 'Prochains résultats': c.next_date || '', 'Mouvement attendu': c.implied_pct ?? ''}))); });
}
