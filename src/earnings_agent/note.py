"""Render a Report as a one-page analyst note (HTML, prints to one A4 page as PDF)."""
from __future__ import annotations

from html import escape
from pathlib import Path

import pandas as pd

from . import verify
from .analyst import Report

BADGE = {
    "verified": ("Matches XBRL", "ok"), "mismatch": ("Differs from XBRL", "bad"),
    "not_in_xbrl": ("Not in XBRL yet", "muted"), "non_gaap": ("Non-GAAP", "muted"),
    "quote_ok": ("Quote found", "ok"), "quote_not_found": ("Rejected: quote not found", "bad"),
}

CSS = """
@page { size: A4; margin: 12mm; }
:root { --ink:#1f2328; --muted:#6e7781; --line:#e6e8eb; --ok:#1a7f37; --bad:#cf222e; --accent:#2f6fdf; --bg:#f6f8fa; }
* { box-sizing: border-box; }
body { font: 10.5px/1.45 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: var(--ink); margin: 0; }
.page { max-width: 186mm; margin: 0 auto; padding: 14px 0; }
header { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid var(--ink); padding-bottom: 6px; }
h1 { font-size: 18px; margin: 0; letter-spacing: -0.01em; }
h1 small { font-weight: 400; color: var(--muted); font-size: 12px; margin-left: 6px; }
.meta { color: var(--muted); text-align: right; font-size: 9.5px; }
h2 { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 12px 0 4px; }
.summary { font-size: 12px; margin: 8px 0 2px; }
.grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: 14px; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 600; color: var(--muted); font-size: 9px; border-bottom: 1px solid var(--line); padding: 3px 4px; }
td { border-bottom: 1px solid var(--line); padding: 3px 4px; vertical-align: top; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.badge { display: inline-block; font-size: 8.5px; padding: 0 5px; border-radius: 8px; white-space: nowrap; border: 1px solid; }
.badge.ok { color: var(--ok); border-color: var(--ok); }
.badge.bad { color: var(--bad); border-color: var(--bad); }
.badge.muted { color: var(--muted); border-color: var(--line); }
a { color: var(--accent); text-decoration: none; }
.q { color: var(--muted); font-size: 9px; font-style: italic; }
.alerts li { margin: 2px 0; }
.alerts .bad { color: var(--bad); }
.kpis { display: flex; gap: 8px; margin: 8px 0; }
.kpi { flex: 1; background: var(--bg); border-radius: 6px; padding: 6px 8px; }
.kpi b { display: block; font-size: 15px; font-variant-numeric: tabular-nums; }
.kpi span { color: var(--muted); font-size: 9px; }
footer { margin-top: 10px; border-top: 1px solid var(--line); padding-top: 5px; color: var(--muted); font-size: 8.5px; }
"""


def money(v: float | None, per_share: bool = False) -> str:
    if v is None or pd.isna(v):
        return "n/a"
    if per_share:
        return f"${v:,.2f}"
    a = abs(v)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            return f"{'-' if v < 0 else ''}${a / div:,.2f}{suf}"
    return f"${v:,.0f}"


def ratio(v: float | None, suffix: str = "x", signed: bool = False) -> str:
    if v is None or pd.isna(v):
        return "n/a"
    if abs(v) > 100:  # interest close to zero: the exact multiple means nothing
        return f"{'-' if v < 0 else '>'}100{suffix}"
    return f"{v:+.1f}{suffix}" if signed else f"{v:.1f}{suffix}"


def badge(status: str) -> str:
    text, cls = BADGE.get(status, (status, "muted"))
    return f'<span class="badge {cls}">{escape(text)}</span>'


def render(r: Report) -> str:
    ex = r.extraction
    fig_checks = [c for c in r.checks if c.kind == "figure"]
    s = verify.summary(r.checks)
    src = f'<a href="{escape(r.release_url)}">press release</a>'
    if r.periodic_url:
        src += f' · <a href="{escape(r.periodic_url)}">10-Q/10-K</a>'

    # Key figures: only items whose quote was found.
    rows = []
    for c in fig_checks:
        if c.status == "quote_not_found":
            continue
        per_share = "eps" in c.label.lower() or (c.value is not None and abs(c.value) < 100)
        xb = f'<a href="{escape(c.xbrl_url)}">{money(c.xbrl_value, per_share)}</a>' if c.xbrl_url else ""
        rows.append(f"<tr><td>{escape(c.label)}<div class='q'>“{escape(c.quote[:140])}”</div></td>"
                    f"<td class='num'>{money(c.value, per_share)}</td><td class='num'>{xb}</td><td>{badge(c.status)}</td></tr>")
    if not ex and r.xbrl_figures:
        # No LLM: the quarter's figures come straight from XBRL, with the same quarter a year earlier.
        for x in r.xbrl_figures:
            ps = x["metric"] == "eps_diluted"
            yoy = f"{x['yoy']:+.0%}" if x["yoy"] is not None else ""
            rows.append(f"<tr><td>{escape(x['label'])}</td><td class='num'>{money(x['prior_year'], ps)}</td>"
                        f"<td class='num'><a href=\"{escape(x['url'])}\">{money(x['value'], ps)}</a></td>"
                        f"<td class='num'>{yoy}</td></tr>")
    figures = "".join(rows) or "<tr><td colspan=4>No figure extracted.</td></tr>"
    fig_head = ("<tr><th>Item (XBRL, quarter)</th><th>Year before</th><th>This quarter</th><th>y/y</th></tr>"
                if not ex and r.xbrl_figures else
                "<tr><th>Item and source</th><th>Release</th><th>XBRL</th><th>Check</th></tr>")

    guid = []
    for g in (ex.guidance if ex else []):
        if not any(c.kind == "guidance" and c.quote == g.quote and c.status == "quote_ok" for c in r.checks):
            continue
        rng = ""
        if g.low is not None or g.high is not None:
            per_share = g.metric == "eps" or (g.high or g.low or 0) < 100
            rng = money(g.low, per_share) + (f" – {money(g.high, per_share)}" if g.high not in (None, g.low) else "")
            if g.previous_low is not None or g.previous_high is not None:
                prev = money(g.previous_low, per_share) + (f" – {money(g.previous_high, per_share)}" if g.previous_high not in (None, g.previous_low) else "")
                rng += f"<div class='q'>was {prev}</div>"
        guid.append(f"<tr><td>{escape(g.metric)} · {escape(g.period)}</td><td><b>{escape(g.direction)}</b></td>"
                    f"<td class='num'>{rng}</td></tr><tr><td colspan=3 class='q'>“{escape(g.quote[:160])}”</td></tr>")
    if not ex and r.guidance_rule is not None:
        word = {1: "raised", -1: "lowered or withdrawn", 0: "no change stated in a sentence"}[r.guidance_rule]
        guid.append(f"<tr><td>Rule-based reading of the release</td><td><b>{word}</b></td><td></td></tr>")
    for f in r.forecasts:
        names = {"revenue": "Revenue", "ebitda_adjusted": "Adjusted EBITDA", "eps": "EPS", "eps_adjusted": "Adjusted EPS"}
        show = lambda v: f"{v:.1%}" if f["metric"].startswith("growth") else money(v, f["metric"] not in ("revenue", "ebitda_adjusted"))  # noqa: B023, E731
        rng = show(f["low"]) + (f" – {show(f['high'])}" if f["high"] != f["low"] else "")
        if f["status"] in ("raised", "lowered"):
            rng += f"<div class='q'>was {show(f['old_low'])} – {show(f['old_high'])}</div>"
        word = {"new": "forecast", "kept": "unchanged"}.get(f["status"], f["status"])
        guid.append(f"<tr><td>{names.get(f['metric'], f['metric'].replace('_', ' ').capitalize())} · {f['period']}</td><td><b>{word}</b></td><td class='num'>{rng}</td></tr>"
                    f"<tr><td colspan=3 class='q'>“{escape(f['sentence'][:240])}”</td></tr>")
    guidance = "".join(guid) or "<tr><td colspan=3>No guidance in the release.</td></tr>"

    cm = r.credit
    credit_rows = ""
    if cm:
        credit_rows = "".join(f"<tr><td>{k}</td><td class='num'>{v}</td></tr>" for k, v in [
            ("Total debt" + {"principal": " (principal, notes to the accounts)", "parts": " (sum of the borrowings tagged)", "yahoo": " (Yahoo Finance: XBRL tags only part of it)"}.get(cm.debt_basis, ""), "none tagged" if cm.debt_basis == "none" else money(cm.debt)), (f"Total debt at {cm.debt_prior_end:%d %b %Y}" if cm.debt_prior_end else "Total debt a year earlier", money(cm.debt_prior)),
            ("Net debt", money(cm.net_debt)), ("EBITDA, last 12 months" + (" (Yahoo Finance)" if cm.ebitda_source else ""), money(cm.ebitda_ttm)),
            ("Debt / EBITDA", f"{ratio(cm.leverage)} ({ratio(cm.leverage_yoy, 'x', True)} y/y)"),
            ("Net debt / EBITDA", ratio(cm.net_leverage)),
            ("Interest coverage (EBIT / interest)", f"{ratio(cm.coverage)} ({ratio(cm.coverage_yoy, 'x', True)} y/y)"),
            ("Debt due within 12 months", money(cm.debt_due_12m)),
        ])
    signals = "".join(
        f"<li><b>{escape(c.topic.replace('_', ' '))}</b> ({escape(c.assessment)}): {escape(c.summary)}</li>"
        for c in (ex.credit if ex else [])
        if any(k.kind == "credit" and k.quote == c.quote and k.status == "quote_ok" for k in r.checks)
    )
    alerts = [f"<li class='bad'>{escape(a)}</li>" for a in (cm.alerts if cm else [])]
    alerts += [f"<li class='bad'>{escape(f.summary)} <span class='q'>“{escape(f.quote[:120])}”</span></li>"
               for f in (ex.red_flags if ex else [])
               if any(k.kind == "red_flag" and k.quote == f.quote and k.status == "quote_ok" for k in r.checks)]
    def _ps(c):
        return "eps" in c.label.lower() or (c.value is not None and abs(c.value) < 100)
    alerts += [f"<li class='bad'>{escape(c.label)}: extracted {money(c.value, _ps(c))} "
               f"but XBRL says {money(c.xbrl_value, _ps(c))}</li>"
               for c in fig_checks if c.status == "mismatch"]
    # "None" would read as a clean bill of health when nothing could be computed.
    empty = {"no_debt": "No borrowing on the balance sheet: nothing to flag.", "financial": "Credit ratios do not apply to financial companies: borrowing is part of their business.",
             "incomplete": "Not assessed: debt, earnings or interest cost is missing from XBRL, so some ratios cannot be computed."}
    alerts_html = "".join(alerts) or f"<li>{empty.get(r.credit_status, 'None.')}</li>"

    rejected = [c for c in r.checks if c.status == "quote_not_found"]
    rejected_html = "".join(
        f"<li>{escape(c.kind.replace('_', ' '))}: {escape(c.label)}"
        f"{' ' + money(c.value) if c.kind == 'figure' and c.value is not None else ''}"
        f" <span class='q'>({escape(c.note or 'quote not in the filing')})</span></li>" for c in rejected)
    verified = f"{s['figures_verified']}/{s['figures_checked_vs_xbrl']}" if s["figures_checked_vs_xbrl"] else "0/0"
    kpi1 = (f"<b>{verified}</b><span>figures matching XBRL</span>" if ex else
            f"<b>{len(r.xbrl_figures)}</b><span>figures read from XBRL</span>")
    tone = ex.tone if ex else r.lexicon.tone
    q_label = f"quarter ended {r.quarter_end:%d %b %Y}" if r.quarter_end is not None else "quarter n/a"
    warn = "".join(f"<div>⚠ {escape(w)}</div>" for w in r.warnings)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>{escape(r.ticker)} — earnings & credit note</title><style>{CSS}</style></head><body><div class="page">
<header><h1>{escape(r.company)}<small>{escape(r.ticker)} · {escape(r.sic_description)}</small></h1>
<div class="meta">{escape(q_label)}<br>released {r.filed:%d %b %Y %H:%M} New York · {src}</div></header>
<p class="summary">{escape(ex.summary) if ex else "Free mode (no AI extraction): figures and ratios from XBRL, tone from the Loughran-McDonald dictionary, guidance from rules."}</p>
<div class="kpis">
 <div class="kpi">{kpi1}</div>
 <div class="kpi"><b>{tone:+.2f}</b><span>management tone (-1 to +1)</span></div>
 <div class="kpi"><b>{ratio(cm.leverage) if cm else 'n/a'}</b><span>debt / EBITDA</span></div>
 <div class="kpi"><b>{len(alerts) if alerts or r.credit_status not in empty else 'n/a'}</b><span>alerts</span></div>
</div>
<div class="grid"><div>
<h2>Key figures</h2><table>{fig_head}{figures}</table>
<h2>Guidance</h2><table><tr><th>Metric</th><th>Change</th><th>Range</th></tr>{guidance}</table>
{f'<h2>Rejected by verification (not used above)</h2><ul class="alerts">{rejected_html}</ul>' if rejected else ''}
</div><div>
<h2>Credit (from XBRL)</h2><table>{credit_rows or f'<tr><td>{empty.get(r.credit_status, "No XBRL data.")}</td></tr>'}</table>
<h2>Credit signals in the text</h2><ul class="alerts">{signals or '<li>None mentioned.</li>'}</ul>
<h2>Alerts</h2><ul class="alerts">{alerts_html}</ul>
</div></div>
<footer>{warn}
{f"Every figure and statement above comes with its source sentence; items whose quote is not in the filing are rejected ({s['items_quote_not_found']} of {s['items']} this time). Figures are compared with SEC XBRL company facts (tolerance 0.5%, EPS ±$0.01)." if ex else "Free mode: no AI extraction. Figures are the company's own SEC XBRL facts for the quarter (links); guidance is a rule-based reading of the release."}
Credit ratios are computed from XBRL only. Dictionary tone (Loughran-McDonald) {r.lexicon.tone:+.2f}.
Model {escape(r.model or 'none')}, prompt {escape(r.prompt_version)}. Not investment advice.
</footer></div></body></html>"""


def write(r: Report, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"note_{r.ticker}_{r.filed:%Y%m%d}.html"
    p.write_text(render(r), encoding="utf-8")
    return p
