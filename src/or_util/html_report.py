"""Self-contained HTML report: no CDN, no external assets, inline SVG charts."""

from __future__ import annotations

from html import escape

from or_util import __version__
from or_util.analysis import Analysis
from or_util.quality import LEFT_OUT_RULES, RULES
from or_util.reports import (
    ACC_HEADERS,
    BLOCK_HEADERS,
    ESTIMATE_NOTE,
    NOTE,
    ROOM_HEADERS,
    acc_row,
    block_rows,
    clock,
    num,
    pct,
    room_rows,
)

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--track:rgba(80,40,20,.12);--pill:rgba(255,255,255,.55);
--pill-on:#2b1d16;--pill-on-ink:#fff7ef;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#ffb3a1 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#f7b7c8 0,transparent 55%),#fbe9da}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--track:rgba(255,230,210,.12);
--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.id{white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sev{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff}
.sev.error{background:var(--bad)}.sev.warning{background:var(--warn);color:#2b1d16}
.sig-above{color:var(--bad);font-weight:600}.sig-below{color:var(--ok);font-weight:600}
.note{color:var(--muted);font-size:13px;margin:0 0 10px}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px}
.detail{color:var(--muted);font-size:12px}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;
vertical-align:-1px}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
"""


JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=['overview','rooms','blocks','estimates','flags'];
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function wire(box,table,attr){document.querySelectorAll(box+' button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll(box+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute(attr)===r);});});});}
wire('#afilter','#atable','data-d');wire('#rfilter','#flagtable','data-rule');
var first=document.querySelector('#afilter button[data-k="surgeon"]');if(first)first.click();
})();
"""

COLORS = ("#c2551f", "#2f7f9a", "#6b8f3a", "#8a4fa3", "#c98a12", "#b8322a", "#3b6ea8", "#7a6a5a")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _nc(i: int, left: int = 1) -> str:
    return "" if i < left else ' class="n"'


def _th(label: str, attrs: str = "") -> str:
    return f'<th scope="col"{attrs}>{_e(label)}</th>'


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _tiles(an: Analysis) -> str:
    t, c = an.totals, an.cancel
    items = [
        ("Cases used", f"{t['cases_used']:,}", True),
        ("Room utilization", pct(an.room_all.utilization), True),
        ("Block utilization", pct(an.block_all.utilization), True),
        ("First-case on time", pct(an.first_all.rate), False),
        ("Turnover, median (min)", num(an.turnover.overall.median), False),
        ("Overtime (min)", f"{an.overtime_all.total_minutes:,.0f}", False),
        ("Same-day cancel rate", pct(c.rate), False),
        ("Booked within tolerance", pct(an.accuracy_all.within, 0), False),
        ("Booking bias (min)", num(an.accuracy_all.bias), False),
        ("Better-estimate MAE change",
         "-" if an.backtest.mae_gain is None else f"{-100 * an.backtest.mae_gain:+.1f}%", True),
        ("Flags", f"{t['flags']:,}", False),
    ]
    return "".join(_tile(k, v, hi) for k, v, hi in items)


def _table(headers: list[str], rows: list[list[str]], first_left: int = 1) -> str:
    head = "".join(_th(h, _nc(i, first_left)) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f"<td{_nc(i, first_left)}>{_e(c)}</td>"
                                    for i, c in enumerate(r)) + "</tr>" for r in rows)
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def _bars(label: str, items: list[tuple[str, float | None]], note: str, signed: bool = False,
          as_pct: bool = True) -> str:
    items = [(k, v) for k, v in items if v is not None]
    if not items:
        return '<p class="note">Nothing to chart.</p>'
    top = max([abs(v) for _, v in items] + [1.0 if as_pct else 1.0]) * 1.1
    left, plot_w, row_h = 90, 640, 26
    width, height = left + plot_w + 70, len(items) * row_h + 10
    zero = left + (plot_w / 2 if signed else 0)
    scale = (plot_w / 2 if signed else plot_w) / top
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="{_e(label)}" xmlns="http://www.w3.org/2000/svg">']
    for i, (k, v) in enumerate(items):
        y = 4 + i * row_h
        w = abs(v) * scale
        x = zero - w if v < 0 else zero
        color = COLORS[1] if v < 0 else COLORS[0]
        text = f"{100 * v:.0f}%" if as_pct else f"{v:+.1f}"
        parts.append(f'<text x="0" y="{y + 15}">{_e(k)}</text>'
                     f'<rect x="{x:.1f}" y="{y}" width="{max(w, 1):.1f}" height="{row_h - 8}" '
                     f'rx="5" fill="{color}"><title>{_e(k)} {text}</title></rect>'
                     f'<text x="{(x + w + 6 if v >= 0 else x - 6):.1f}" y="{y + 15}" '
                     f'text-anchor="{"start" if v >= 0 else "end"}" class="muted">{text}</text>')
    parts.append("</svg>")
    return "".join(parts) + f'<p class="note">{_e(note)}</p>'


def _rule_table(an: Analysis) -> str:
    rows = []
    for rule, (title, sev) in RULES.items():
        n = sum(1 for f in an.flags if f.rule == rule)
        ign = "yes" if rule in LEFT_OUT_RULES else "no"
        rows.append(f'<tr><td class="mono">{rule}</td><td>{_e(title)}</td>'
                    f'<td><span class="sev {sev}">{sev}</span></td><td>{ign}</td>'
                    f'<td class="n">{n}</td></tr>')
    head = "".join(_th(h) for h in ("Rule", "What", "Severity", "Case left out")) + _th(
        "Flags", ' class="n"')
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _flag_table(an: Analysis) -> str:
    rules = sorted({f.rule for f in an.flags})
    buttons = '<button class="on" data-k="all">All</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in rules)
    rows = "".join(
        f'<tr data-rule="{f.rule}"><td class="mono id">{_e(f.id)}</td>'
        f'<td><span class="sev {f.severity}">{f.severity}</span></td>'
        f'<td>{_e(RULES[f.rule][0])}</td><td class="mono">{f.source}:{f.row}</td>'
        f'<td class="mono">{_e(f.subject)}</td><td class="detail">{_e(f.message)}</td></tr>'
        for f in an.flags)
    head = "".join(_th(h) for h in ("ID", "Severity", "Flag", "Line", "Subject", "Detail"))
    return (f'<div class="filters" id="rfilter">{buttons}</div><div class="scroll">'
            f'<table id="flagtable"><thead><tr>{head}</tr>'
            f'</thead><tbody>{rows}</tbody></table></div>')


def _accuracy_table(an: Analysis) -> str:
    groups = {"surgeon": an.by_surgeon, "procedure": an.by_procedure}
    buttons = "".join(f'<button data-k="{k}">By {k}</button>' for k in groups)
    rows = []
    for k, items in groups.items():
        for a in items:
            cells = acc_row(a, an.policy.within_minutes)
            rows.append(f'<tr data-d="{k}"><td>{_e(cells[0])}</td>' + "".join(
                f'<td class="n">{_e(c)}</td>' for c in cells[1:]) + "</tr>")
    head = "".join(_th(h or "Group", _nc(i)) for i, h in enumerate(ACC_HEADERS))
    return (f'<div class="filters" id="afilter">{buttons}</div><div class="scroll">'
            f'<table id="atable"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _estimates(an: Analysis) -> str:
    b = an.backtest
    tiles = "".join([
        _tile("Cases back-tested", f"{b.n:,}"), _tile("Booked MAE (min)", num(b.booked.mae)),
        _tile("Better-estimate MAE (min)", num(b.model.mae), True),
        _tile("Booked within tolerance", pct(b.booked.within, 0)),
        _tile("Better estimate within", pct(b.model.within, 0), True),
        _tile("No history yet", f"{b.no_history:,}")])
    rows = [[e.surgeon, e.procedure, e.service, f"{e.n:,}", num(e.median, 0),
             num(e.mean_booked, 0), num(e.gap, 0)] for e in an.estimates]
    tab = _table(["Surgeon", "Procedure", "Service", "n", "Estimate", "Mean booked", "Gap"],
                 rows, first_left=3)
    return (f'<div class="tiles">{tiles}</div><p class="note">{_e(ESTIMATE_NOTE)} Back-test: '
            "each case is estimated from earlier days only, then compared with its booked "
            f"duration on the same cases.</p>{tab}")


def to_html(an: Analysis) -> str:
    p = an.policy
    win = f"{an.first} to {an.last}" if an.first and an.last else "no usable window"
    sub = (f"As of {an.as_of} &middot; window {win} &middot; {an.totals['cases_used']:,} cases, "
           f"{an.totals['block_days']:,} block days")
    title = f"OR utilization: {an.org}"
    bk = an.block_all
    status = (f"Released on time {bk.on_time}, released late {bk.late}, unreleased "
              f"{bk.unreleased} ({bk.unreleased_empty} empty), no owner {bk.unowned}.")
    c = an.cancel
    reasons = _table(["Reason", "n", "Share"], [[r, str(n), pct(s, 0)] for r, n, s in c.reasons])
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<div><h1>{_e(title)}</h1><div class="sub">{sub}</div></div>
<nav aria-label="Sections"><a href="#overview" class="on">Overview</a>
<a href="#rooms">Rooms</a><a href="#blocks">Blocks</a><a href="#estimates">Estimates</a>
<a href="#flags">Flags</a>
<button id="theme" type="button" aria-label="Toggle theme">Theme</button></nav>
</header>
<main>
<section id="overview">
<div class="panel"><p class="note">{_e(NOTE)}</p><div class="tiles">{_tiles(an)}</div></div>
<div class="panel"><h2>Room utilization by room</h2>
{_bars("Room utilization by room", [(r.key, r.utilization) for r in an.rooms],
       f"in-room minutes inside the staffed day ({clock(p.staffed_start)} to "
       f"{clock(p.staffed_end)}) over staffed minutes")}</div>
<div class="panel"><h2>Block utilization by owner</h2>
{_bars("Block utilization by owner", [(b.key, b.utilization) for b in an.block_owners],
       f"in-block in-room minutes plus up to {p.turnover_credit:g} min turnover credit, over "
       "allocated block minutes")}</div>
<div class="panel"><h2>Booking bias by surgeon</h2>
{_bars("Booking bias by surgeon", [(a.key, a.bias) for a in an.by_surgeon],
       "mean minutes the case ran past its booked duration (negative: finished early)",
       signed=True, as_pct=False)}</div>
</section>
<section id="rooms"><div class="panel"><h2>Rooms</h2>
<p class="note">Utilization is in-room minutes inside the staffed day over staffed minutes for
each room-day with a case or a block. First case on time means in-room within
{p.grace_minutes:g} min of schedule. Turnover is wheels-out to wheels-in in one room on one day
(gaps over {p.turnover_cap:g} min left out). OT is in-room minutes past
{clock(p.staffed_end)}.</p>{_table(ROOM_HEADERS, room_rows(an))}</div>
<div class="panel"><h2>Same-day cancellations</h2>
<p class="note">{c.same_day:,} of {c.booked:,} booked cases ({pct(c.rate)}).</p>{reasons}</div>
</section>
<section id="blocks"><div class="panel"><h2>Block time by owner</h2>
<p class="note">{_e(status)} Time released before the deadline is
{"counted" if p.count_released else "not counted"} in utilization; a late release stays in.</p>
{_table(BLOCK_HEADERS, block_rows([*an.block_owners, an.block_all]))}</div>
<div class="panel"><h2>Block time by room</h2>
{_table(["Room", *BLOCK_HEADERS[1:]], block_rows(an.block_rooms))}</div></section>
<section id="estimates"><div class="panel"><h2>Case-duration estimate accuracy</h2>
<p class="note">Bias = actual minus booked (positive: ran long). MAE = mean absolute error.
Within = share of cases inside +/-{p.within_minutes:g} min.</p>{_accuracy_table(an)}</div>
<div class="panel"><h2>A simple better estimate</h2>{_estimates(an)}</div></section>
<section id="flags"><div class="panel"><h2>Data-quality flags ({len(an.flags)})</h2>
{_rule_table(an)}</div><div class="panel"><h2>Flagged rows</h2>{_flag_table(an)}</div>
</section>
</main>
<footer>or-util {__version__}. Synthetic data only. Flags are for review. Modeled on common
perioperative measures; not an official standard.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
