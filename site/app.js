{
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const nf = (d) => new Intl.NumberFormat('fr-FR', {minimumFractionDigits: d, maximumFractionDigits: d});
const n0 = nf(0), n1 = nf(1), n2 = nf(2);
const pct = (v, d = 1, sign = true) => v == null ? '–' : (sign && v > 0 ? '+' : '') + nf(d).format(v * 100) + ' %';
const pp = (v, d = 1) => v == null ? '–' : (v > 0 ? '+' : '') + nf(d).format(v) + ' %';
const usd = (v) => {
  if (v == null) return '–';
  const a = Math.abs(v);
  if (a >= 1e9) return n1.format(v / 1e9) + ' Md$';
  if (a >= 1e6) return n0.format(v / 1e6) + ' M$';
  return n2.format(v) + ' $';
};
const MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const dfr = (s) => { if (!s) return '–'; const [y, m, d] = s.slice(0, 10).split('-').map(Number); return `${d} ${MONTHS[m - 1]} ${y}`; };
const today = () => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), t.getDate()); };
const daysTo = (s) => { const [y, m, d] = s.split('-').map(Number); return Math.round((new Date(y, m - 1, d) - today()) / 864e5); };
const scoreColor = (s) => s == null ? '#9aa59f' : d3.interpolateRgbBasis(['#c0143c', '#b8bfbb', '#00a86b'])(s / 10);
const pill = (s) => s == null ? '<span class="empty">–</span>' : `<span class="pill" style="background:${scoreColor(s)}">${n1.format(s)}</span>`;
const sig = (v) => v == null ? '' : v >= 0 ? 'pos' : 'neg';
const GUID = {1: 'relevée', '-1': 'abaissée', 0: 'pas de changement détecté'};
const tip = $('tip');
const showTip = (ev, html) => { tip.innerHTML = html; tip.hidden = false; const w = tip.offsetWidth; tip.style.left = Math.min(ev.clientX + 14, innerWidth - w - 8) + 'px'; tip.style.top = (ev.clientY + 14) + 'px'; };
const hideTip = () => { tip.hidden = true; };

let IDX = null, cur = null, shown = 100, range = 252, noteMode = 'ia', sortK = 'bot10', sortDir = -1, show = {bench: true, spy: true};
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
  $('h-title').textContent = `Les résultats de ${n0.format(c.length)} entreprises américaines, lus et notés sur 10`;
  $('m-events').textContent = n0.format(IDX.events);
  $('kpis').innerHTML = [
    [n0.format(IDX.events), `publications analysées depuis ${IDX.since || 2015}`],
    [n0.format(IDX.firms), 'entreprises étudiées, y compris celles sorties du S&P 500'],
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
function drawValidation() {
  const el = $('valchart'), v = IDX.validation;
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
    <td><b>${esc(c.ticker)}</b>${c.ai_note ? '<span class="tag">IA</span>' : ''}<small>${esc(c.company)}</small></td>
    <td class="hide-s">${spark(c.spark)}</td>
    <td class="${sig(c.perf_1y)}">${pct(c.perf_1y, 0)}</td>
    <td>${pill(c.bot10)}</td><td>${pill(c.analyst10)}</td>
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
  for (let i = 0; i < p.dates.length; i++) if (p.stock[i] != null) out.push({date: new Date(p.dates[i] + 'T00:00:00'), s: p.stock[i], b: p.bench[i], m: p.spy[i]});
  return out;
}
function drawStock(d) {
  const c = IDX.companies.find((x) => x.ticker === d.ticker) || {};
  document.title = `${d.ticker} · Analyste IA`;
  $('s-sector').textContent = d.sector;
  $('s-title').textContent = `${d.company} (${d.ticker})`;
  $('s-price').textContent = usd(d.spot);
  $('s-chg').textContent = c.chg_1d == null ? '' : pct(c.chg_1d, 2) + ' sur la séance';
  const nx = d.next || {}, imp = nx.implied;
  const days = nx.date ? daysTo(nx.date) : null;
  $('s-chips').innerHTML = `
    <div class="chip"><b style="color:${scoreColor(d.latest.bot.score10)}">${d.latest.bot.score10 == null ? '–' : n1.format(d.latest.bot.score10)}<small style="font-size:15px;color:#55635c">/10</small></b><span>note du bot</span></div>
    <div class="chip"><b style="color:${scoreColor(d.analysts.score10)}">${d.analysts.score10 == null ? '–' : n1.format(d.analysts.score10)}<small style="font-size:15px;color:#55635c">/10</small></b><span>${d.analysts.n ? d.analysts.n + ' analystes' : 'analystes'}</span></div>
    <div class="chip pk"><b>${nx.date ? (days >= 0 ? 'J−' + days : dfr(nx.date)) : '–'}</b><span>${nx.date ? 'résultats le ' + dfr(nx.date) : 'prochains résultats'}${imp?.earnings_only_pct != null ? ' · ± ' + n1.format(imp.earnings_only_pct) + ' %' : ''}</span></div>`;
  drawPrice(d);
  drawBot(d); drawAnalysts(d); drawNext(d); drawLatest(d); drawFund(d); drawHistory(d); drawPeers(d); setNote(d);
}

function drawPrice(d) {
  const el = $('pchart'); el.replaceChildren();
  const all = series(d); if (!all.length) { el.innerHTML = '<p class="empty">Pas de cours disponible.</p>'; return; }
  const data = all.slice(-Math.min(range, all.length));
  const cmp = show.bench || show.spy;
  const base = data[0];
  const val = (r, k) => cmp ? (r[k] / base[k] - 1) * 100 : r[k];
  const keys = [['s', d.ticker, '#00a86b', true], ['b', `Secteur (${d.benchmark})`, '#e0607e', show.bench && d.benchmark !== 'SPY'], ['m', 'S&P 500 (SPY)', 'var(--mut)', show.spy]];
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
    .attr('cx', (r) => x(near(r.date).date)).attr('cy', (r) => y(val(near(r.date), 's')))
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
  const b = d.latest.bot, s = b.score10;
  const verdict = s == null ? '' : s >= 7 ? 'Publication nettement meilleure que la moyenne' : s >= 4 ? 'Publication dans la moyenne' : 'Publication nettement moins bonne que la moyenne';
  $('botcard').innerHTML = `<h2>Note du bot</h2><p class="sub">Dernière publication, ${dfr(d.latest.filed)}</p>
    <div class="big" style="color:${scoreColor(s)}">${s == null ? '–' : n1.format(s)}<small>/10</small></div>
    <div class="gauge"><i style="left:${(s ?? 5) * 10}%"></i></div><div class="scale"><span>0 pire</span><span>5 ordinaire</span><span>10 meilleure</span></div>
    <p><b>${verdict}.</b> Réaction prédite sur 2 jours : ${pp(b.pred_bps / 100, 2)} par rapport au secteur.</p>
    <h3>Ce qui fait la note</h3>
    <div class="bars">${b.subscores.filter((x) => x.feature !== 'cr_leverage').map((x) => `<div><span>${esc(trLabel(x.label))}</span><s><u style="width:${(x.score10 ?? 0) * 10}%;background:${scoreColor(x.score10)}"></u></s><em>${x.score10 == null ? '<span class="empty" title="Donnée pas disponible (10-Q pas encore déposé ou ratio non calculable)">–</span>' : n1.format(x.score10)}</em></div>`).join('')}</div>
    <p class="sub">Chaque barre classe l'ingrédient face à toutes les publications depuis 2015 (10 = meilleur). Poids dans la note : guidance 46 %, surprise 35 %, incertitude 11 %, ton 9 %. Le bilan n'entre pas dans la note : il n'expliquait pas la réaction du cours.</p>`;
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
  el.innerHTML = `<h2>Analystes</h2><p class="sub">Consensus de ${a.n} analystes (Yahoo Finance), converti sur 10</p>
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
      <span>BPA attendu (consensus)</span><b>${nx.eps_avg != null ? usd(nx.eps_avg) : '–'}</b>
      <span>Fourchette BPA</span><b>${nx.eps_low != null ? usd(nx.eps_low) + ' – ' + usd(nx.eps_high) : '–'}</b>
      <span>CA attendu</span><b>${usd(nx.rev_avg)}</b>
    </div>
    <h3>Volatilité probable le jour des résultats</h3>
    ${rows.length ? `<div class="moves">${rows.map(([l, v, c, t]) => `<div title="${esc(t)}"><span>${l}</span><s style="width:${(v / mx * 100).toFixed(0)}%;background:${c}"></s><b>± ${n1.format(v)} %</b></div>`).join('')}</div>` : '<p class="empty">Pas assez de données.</p>'}
    <p class="sub">${imp?.earnings_only_pct != null ? 'Les options anticipent un mouvement de ± ' + n1.format(imp.earnings_only_pct) + ' % à la publication, contre ± ' + n1.format(nx.hist_abs_move_pct ?? 0) + ' % en moyenne historiquement.' : 'Pas d\'options cotées juste après la date : estimation par l\'historique des réactions.'}</p>`;
}

function drawLatest(d) {
  const L = d.latest, el = $('latest');
  const figs = L.figures || [];
  const sur = d.surprises || [];
  const cr = L.credit || {};
  const mx = Math.min(Math.max(...sur.map((s) => Math.abs(s.surprise_pct ?? 0)), 0.01), 0.3);
  el.innerHTML = `<h2>Derniers résultats</h2><p class="sub">Publiés le ${dfr(L.filed)} · <a href="${esc(L.url)}">communiqué SEC</a></p>
    ${figs.length ? `<div class="scroll"><table><thead><tr><th>Trimestre (XBRL)</th><th>Il y a un an</th><th>Ce trimestre</th><th>Évolution</th></tr></thead><tbody>
      ${figs.map((f) => `<tr><td>${esc(FIG[f.metric] || f.label)}</td><td>${usd(f.prior_year)}</td><td><b>${usd(f.value)}</b></td><td class="${sig(f.yoy)}">${pct(f.yoy, 0)}</td></tr>`).join('')}
    </tbody></table></div>` : '<p class="empty">Le rapport trimestriel (10-Q) n\'est pas encore déposé : chiffres XBRL à venir.</p>'}
    <div class="kv"><span>Guidance</span><b>${GUID[L.guidance] ?? '–'}</b><span>Ton du communiqué (−1 à +1)</span><b class="${sig(L.tone)}">${L.tone == null ? '–' : n2.format(L.tone)}</b>
      <span>Dette / EBITDA</span><b>${cr.leverage == null ? '–' : n1.format(cr.leverage) + 'x'}</b><span>Couverture des intérêts</span><b>${cr.coverage == null ? '–' : n1.format(cr.coverage) + 'x'}</b></div>
    ${sur.length ? `<h3>BPA publié face au consensus</h3><div class="bars">${sur.map((s) => `<div><span>${dfr(s.quarter)} · ${usd(s.actual)} vs ${usd(s.estimate)}</span><s><u style="width:${Math.min(1, Math.abs(s.surprise_pct ?? 0) / mx) * 100}%;background:${(s.surprise_pct ?? 0) >= 0 ? '#00a86b' : '#c0143c'}"></u></s><em class="${sig(s.surprise_pct)}">${pct(s.surprise_pct, 0)}</em></div>`).join('')}</div>` : ''}`;
}
const FIG = {revenue: "Chiffre d'affaires", operating_income: 'Résultat opérationnel', net_income: 'Résultat net', eps_diluted: 'BPA dilué', operating_cash_flow: "Flux de trésorerie d'exploitation"};

function drawFund(d) {
  const el = $('fund');
  const qs = (d.quarters || []).filter((q) => q.revenue != null || q.eps != null);
  el.innerHTML = `<h2>12 derniers trimestres</h2><p class="sub">Chiffres déposés à la SEC (XBRL). Survolez pour le détail.</p>
    <h3>Chiffre d'affaires</h3><div id="f-rev" class="chart" style="min-height:150px"></div>
    <h3>BPA dilué</h3><div id="f-eps" class="chart" style="min-height:150px"></div>
    <h3>Marge opérationnelle</h3><div id="f-mar" class="chart" style="min-height:120px"></div>`;
  bars($('f-rev'), qs, 'revenue', usd, 150);
  bars($('f-eps'), qs, 'eps', usd, 150);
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
  el.innerHTML = `<h2>Le bot face au marché</h2><p class="sub">Pour chacune des dernières publications : la note du bot (point) et la réaction du cours sur 2 jours, nette du secteur (barre).</p><div id="h-chart" class="chart"></div>`;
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
  const peers = [d.ticker, ...(c.peers || [])].map((t) => IDX.companies.find((x) => x.ticker === t)).filter(Boolean);
  $('peers').innerHTML = `<h2>Comparaison avec le secteur</h2><p class="sub">Même industrie d'abord, puis même secteur (ETF ${esc(d.benchmark)})</p>
    <div class="scroll"><table class="rank"><thead><tr><th>Action</th><th>1 an</th><th>Bot</th><th>Analystes</th><th>Résultats</th></tr></thead><tbody>
    ${peers.map((p) => `<tr data-t="${esc(p.ticker)}" style="${p.ticker === d.ticker ? 'background:var(--soft)' : ''}"><td><b>${esc(p.ticker)}</b><small>${esc(p.company)}</small></td>
      <td class="${sig(p.perf_1y)}">${pct(p.perf_1y, 0)}</td><td>${pill(p.bot10)}</td><td>${pill(p.analyst10)}</td><td>${p.next_date ? dfr(p.next_date) : '–'}</td></tr>`).join('')}
    </tbody></table></div>`;
}
$('peers').addEventListener('click', (e) => { const tr = e.target.closest('tr[data-t]'); if (tr) location.hash = tr.dataset.t; });

function setNote(d, mode) {
  if (mode) noteMode = mode;
  const m = noteMode === 'ia' && d.notes.ia ? 'ia' : 'free';
  $('note').src = m === 'ia' ? d.notes.ia : d.notes.free;
  [...$('notemode').children].forEach((b) => { b.setAttribute('aria-pressed', b.dataset.m === m); if (b.dataset.m === 'ia') { b.disabled = !d.notes.ia; b.title = d.notes.ia ? '' : 'Note IA disponible pour 10 entreprises'; } });
}
$('notemode').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b && !b.disabled && cur) setNote(cur, b.dataset.m); });

// ---------- routing ----------
async function route() {
  const h = decodeURIComponent(location.hash.slice(1));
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

fetch('data/index.json').then((r) => r.json()).then((d) => {
  IDX = d; $('gen').textContent = dfr(d.generated);
  drawHome(); route();
}).catch(() => { document.querySelector('.lede').textContent = 'Les données n\'ont pas pu être chargées.'; });

addEventListener('claude:export', (e) => { if (IDX) e.detail.setRows('#rank', IDX.companies.map((c) => ({
  'Action': c.ticker, 'Entreprise': c.company, 'Secteur': c.sector, 'Perf. 1 an': pct(c.perf_1y, 0), 'Note bot': c.bot10, 'Note analystes': c.analyst10,
  'Potentiel objectif': pct(c.upside, 0), 'Prochains résultats': c.next_date || '', 'Mouvement attendu': c.implied_pct ?? ''}))); });
}
