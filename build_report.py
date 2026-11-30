#!/usr/bin/env python3
"""Builds report.html (and report.pdf if Playwright is installed) from flags.csv + stations.csv.
usage: python build_report.py <pack_folder>     (reads only stations.csv from the pack, never the raw data)"""
import sys, os, html
import pandas as pd

pack = sys.argv[1]
st = pd.read_csv(os.path.join(pack, "stations.csv")).set_index("station_id")
fl = pd.read_csv("flags.csv", parse_dates=["start_utc", "end_utc"])
T0, T1 = pd.Timestamp("2025-03-01"), pd.Timestamp("2025-04-12")
DAYS = (T1 - T0).days
CH = [("temp_c", "Temperature"), ("rh_pct", "Humidity"), ("pressure_hpa", "Pressure"), ("wind_kmh", "Wind"), ("rain_mm", "Rain"), ("ghi_wm2", "Sunlight")]
SHORT = {"S01": "Saddle Ridge Hut", "S02": "North Mesa School", "S03": "Valley Library", "S04": "Foothills Garden",
         "S05": "Eastside Rec Centre", "S06": "South Hills Fire Stn", "S07": "Riverbend Farm", "S08": "Plains Grange Hall"}


def covers(f, ch):
    return f.channel == ch or f.channel == "all"


def cell(sid, ch):
    f = fl[(fl.station_id == sid) & fl.apply(lambda r: covers(r, ch), axis=1)]
    gap = f[(f.action == "exclude") & ~f.issue.str.contains("duplicated")]
    if len(gap):
        days = ((gap.end_utc - gap.start_utc).dt.total_seconds() / 86400 + 10 / 1440).sum()
        return "gap", f"{days:.1f} d"
    if len(f[f.action == "correct"]):
        return "fix", ""
    if len(f[f.action == "keep"]):
        return "watch", ""
    return "ok", ""


grid = {(s, c): cell(s, c) for s in st.index for c, _ in CH}
counts = {k: sum(1 for v in grid.values() if v[0] == k) for k in ["ok", "fix", "gap", "watch"]}

# ---------- timeline svg
LX, W, RH, TOP = 118, 580, 19, 22
def x(t): return LX + (min(max(t, T0), T1) - T0).total_seconds() / 86400 * W / DAYS
svg = [f'<svg viewBox="0 0 {LX + W + 8} {TOP + RH * 8 + 18}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Timeline of problems by station">']
for i, d in enumerate(pd.date_range(T0, T1 - pd.Timedelta(days=3), freq="7D")):
    svg.append(f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{TOP - 4}" y2="{TOP + RH * 8}" class="tick"/><text x="{x(d):.1f}" y="{TOP - 8}" class="tl" text-anchor="middle">{d.strftime("%d %b")}</text>')
LET = {"temp_c": "T", "rh_pct": "H", "pressure_hpa": "P", "wind_kmh": "W", "rain_mm": "R", "ghi_wm2": "S"}
for r, sid in enumerate(st.index):
    y = TOP + r * RH
    svg.append(f'<text x="0" y="{y + 12.5}" class="sid">{sid}</text><text x="26" y="{y + 12.8}" class="sn">{html.escape(SHORT[sid])}</text>')
    svg.append(f'<line x1="{LX}" x2="{LX + W}" y1="{y + RH - 1}" y2="{y + RH - 1}" class="row"/>')
    for _, f in fl[(fl.station_id == sid) & (fl.channel != "metadata")].iterrows():
        a, b = x(f.start_utc), max(x(f.end_utc + pd.Timedelta(minutes=10)), x(f.start_utc) + 2.2)
        full = f.channel == "all"
        h, yy = (RH - 5, y + 1.5) if full else (RH - 9, y + 3.5)
        cls = {"exclude": "bx", "correct": "bc", "keep": "bk"}[f.action]
        svg.append(f'<rect x="{a:.1f}" y="{yy}" width="{b - a:.1f}" height="{h}" class="{cls}" rx="1.5"/>')
        if not full:
            svg.append(f'<text x="{a + (b - a) / 2:.1f}" y="{y + 12.3}" class="lt" text-anchor="middle">{LET[f.channel]}</text>' if b - a > 7 else
                       f'<text x="{b + 3:.1f}" y="{y + 12.3}" class="lt2">{LET[f.channel]}</text>')
svg.append("</svg>")
TIMELINE = "".join(svg)

# ---------- grid html
SYM = {"ok": "✓", "fix": "↻", "gap": "○", "watch": "✓*"}
rows = []
for sid in st.index:
    tds = "".join(f'<td class="g-{grid[(sid, c)][0]}"><span>{SYM[grid[(sid, c)][0]]}</span><small>{grid[(sid, c)][1]}</small></td>' for c, _ in CH)
    rows.append(f'<tr class="{"hl" if sid == "S06" else ""}"><th><b>{sid}</b> {html.escape(SHORT[sid])}</th>{tds}</tr>')
GRID = "<table class='grid'><thead><tr><th></th>" + "".join(f"<th>{n}</th>" for _, n in CH) + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"

CSS = """
@page { size: A4; margin: 0 }
* { box-sizing: border-box }
:root { --ink:#1f2a30; --mut:#5d6870; --rule:#d9d4c8; --rust:#b3452b; --amb:#d79a2b; --sage:#4f7a5a; --sagebg:#e3ece3; --paper:#fffdf8 }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact }
body { margin:0; font: 9.6pt/1.42 "Helvetica Neue", Helvetica, Arial, "Liberation Sans", sans-serif; color: var(--ink); background:#ddd }
.page { width:210mm; height:297mm; padding:13mm 14mm 11mm; background: var(--paper); margin: 0 auto 6mm; position:relative; overflow:hidden; page-break-after: always }
@media print { body { background:none } .page { margin:0 } }
h1,h2,h3 { font-family: Georgia, "DejaVu Serif", "Liberation Serif", serif; font-weight: 700; margin:0 }
header { display:flex; justify-content:space-between; align-items:flex-end; border-bottom: 2px solid var(--ink); padding-bottom: 2.6mm; margin-bottom: 3.6mm }
header h1 { font-size: 19pt; letter-spacing: -.2px; line-height:1.05 }
header .eyebrow { font-size: 7.6pt; letter-spacing: 1.6px; text-transform: uppercase; color: var(--rust); font-weight:700; margin-bottom: 1.6mm }
header .meta { text-align:right; font-size: 8.2pt; color: var(--mut); line-height:1.35 }
.q { display:flex; gap:3mm; align-items:baseline; margin: 0 0 1.2mm }
.q .n { font-family: Georgia, serif; font-size: 20pt; color: var(--rust); line-height:1 }
.q h2 { font-size: 13.2pt; line-height:1.15 }
.lead { font-size: 10pt; margin: 0 0 2.2mm; max-width: 176mm; line-height:1.38 }
table.grid { width:100%; border-collapse: collapse; font-size: 8.6pt; margin: 1mm 0 1.6mm }
.grid th, .grid td { border-bottom: 1px solid var(--rule); padding: .7mm 1.4mm; text-align:center }
.grid thead th { font-size: 7.4pt; text-transform: uppercase; letter-spacing: .8px; color: var(--mut); font-weight:600 }
.grid tbody th { text-align:left; font-weight:400; white-space:nowrap }
.grid td span { font-weight:700; font-size: 10pt }
.grid td small { display:block; font-size: 6.6pt; line-height:1; height: 1.7mm }
.g-ok { color: var(--sage) } .g-ok span { opacity:.85 }
.g-fix { background:#f6e6c2; color:#7a5200 } .g-gap { background:#f3d9d1; color: var(--rust) } .g-watch { color: var(--sage); background: var(--sagebg) }
tr.hl th { background: #efe8d6 }
.legend { display:flex; gap:5mm; font-size: 8pt; color: var(--mut); margin-bottom: 2.2mm; flex-wrap:nowrap; white-space:nowrap }
.legend b { font-weight:700 }
.caveats { margin:0 0 3.6mm; padding:0; list-style:none; font-size: 8.5pt; color: #2c383f; line-height:1.36 }
.caveats li { padding-left: 4mm; position:relative; margin-bottom: 1mm } .caveats li::before { content:"›"; position:absolute; left:.5mm; color: var(--rust); font-weight:700 }
.tech { background: #fff; border: 1.5px solid var(--ink); border-radius: 2mm; padding: 3mm 4.6mm 2.8mm; }
.tech .where { display:flex; align-items:baseline; gap:3mm; margin: 0 0 1.4mm }
.tech .where .big { font-family: Georgia, serif; font-size: 22pt; color: var(--rust); font-weight:700; line-height:1 }
.tech .where .nm { font-size: 11pt; font-weight:700 }
.cols { display:grid; grid-template-columns: 1fr 1.2fr; gap: 6mm; margin-top: 1.6mm }
.tech h3 { font-size: 8pt; font-family: inherit; text-transform: uppercase; letter-spacing: 1.2px; color: var(--mut); margin-bottom: 1.4mm }
.tech p { margin: 0 0 1.4mm; font-size: 8.8pt; line-height:1.38 }
ol.steps { margin:0; padding:0; list-style:none; counter-reset: s }
ol.steps li { counter-increment: s; padding-left: 6.6mm; position:relative; margin-bottom: 1.2mm; font-size: 8.7pt; line-height:1.34 }
ol.steps li::before { content: counter(s); position:absolute; left:0; top:0; width: 4.8mm; height:4.8mm; border-radius: 50%; background: var(--ink); color:#fff; font-size: 7.6pt; font-weight:700; text-align:center; line-height: 4.8mm }
.second { margin-top: 3mm; font-size: 8.3pt; line-height:1.36; display:grid; grid-template-columns: 1fr 1fr; gap: 5mm }
.second div { border-top: 1px solid var(--rule); padding-top: 2mm }
.second b { font-family: Georgia, serif }
footer { position:absolute; left:14mm; right:14mm; bottom: 7mm; display:flex; justify-content:space-between; font-size: 7.4pt; color: var(--mut); border-top: 1px solid var(--rule); padding-top: 1.6mm }
/* page 2 */
.tlwrap { margin: 2mm 0 1mm } svg { width:100%; height:auto; display:block }
svg text { font-family: "Helvetica Neue", Helvetica, Arial, "Liberation Sans", sans-serif }
.tl { font-size: 9px; fill: #5d6870 } .sid { font-size: 9.6px; font-weight:700; fill:#1f2a30 } .sn { font-size: 8.8px; fill:#5d6870 }
.tick { stroke:#e6e1d4; stroke-width:.8 } .row { stroke:#e6e1d4; stroke-width:.6 }
.bx { fill: var(--rust) } .bc { fill: var(--amb) } .bk { fill: none; stroke: var(--sage); stroke-width: 1.2; stroke-dasharray: 2 1.6 }
.lt { font-size: 9px; font-weight:700; fill:#fff } .lt2 { font-size: 9px; font-weight:700; fill:#1f2a30 }
.key { display:flex; gap:4.5mm; font-size: 7.8pt; color: var(--mut); margin-bottom: 4mm; flex-wrap:wrap }
.key i { display:inline-block; width: 3.4mm; height: 2.4mm; border-radius:.6mm; margin-right: 1.2mm; vertical-align: -.2mm }
h2.s { font-size: 12.4pt; margin: 0 0 2mm } 
table.t { width:100%; border-collapse: collapse; font-size: 8.35pt; line-height: 1.34 }
.t th { text-align:left; font-size: 7.2pt; text-transform: uppercase; letter-spacing: .8px; color: var(--mut); border-bottom: 1.5px solid var(--ink); padding: 0 1.6mm 1.2mm 0 }
.t td { vertical-align: top; padding: 1.55mm 2mm 1.55mm 0; border-bottom: 1px solid var(--rule) }
.t td:first-child { white-space: nowrap; font-weight:700; width: 15mm }
.t .tag { display:inline-block; font-size: 7pt; font-weight:700; padding: .3mm 1.6mm; border-radius: 1mm; color:#fff; white-space:nowrap }
.tag.x { background: var(--rust) } .tag.c { background: #a87410 } .tag.k { background: var(--sage) }
.sure { display:grid; grid-template-columns: 1fr 1fr; gap: 6mm; margin-top: 4.4mm; font-size: 8.7pt }
.sure h3 { font-size: 8pt; font-family: inherit; text-transform: uppercase; letter-spacing: 1.2px; color: var(--mut); margin-bottom: 1.2mm }
.sure ul { margin:0; padding-left: 4mm } .sure li { margin-bottom: .9mm }
"""

def tag(kind, text): return f'<span class="tag {kind}">{text}</span>'

P1 = f"""
<section class="page">
<header><div><div class="eyebrow">Ridgeline Schools Weather Network</div><h1>Data health check</h1></div>
<div class="meta">1 March – 11 April 2025 · 8 stations · all times UTC<br>Prepared for the network coordinator, for Monday’s two decisions</div></header>

<div class="q"><span class="n">1</span><h2>Can the data go into the spring climate summary?</h2></div>
<p class="lead"><b>Yes — all eight stations can be used.</b> No problems were detected at S01. The other seven each had at least one fault, and the table shows recommended treatment. Nothing is thrown away entirely; days broken beyond repair are left empty rather than guessed.</p>
{GRID}
<div class="legend"><span><b style="color:var(--sage)">✓</b> as logged ({counts['ok']} of 48)</span><span><b style="color:#7a5200">↻</b> after correction ({counts['fix']})</span><span><b style="color:var(--rust)">○</b> days left empty ({counts['gap']})</span><span><b style="color:var(--sage)">✓*</b> kept, uncertain ({counts['watch']})</span></div>
<ul class="caveats">
<li><b>Rain at S04:</b> quote only the 5-day total (29 March – 2 April, 33 mm). The gauge was blocked, so the daily split is lost.</li>
<li><b>Pressure at S02 and wind at S07</b> after the repairs of 21 and 26 March are corrected <i>estimates</i>: use for provisional averages only, pending calibration.</li>
<li><b>Temperature at S04:</b> kept, but a 1–2 °C daytime shift after the fence was repainted cannot be ruled out.</li>
</ul>

<div class="q"><span class="n">2</span><h2>Where should the technician go next week?</h2></div>
<div class="tech">
<div class="where"><span class="big">S06</span><span class="nm">South Hills Fire Station</span></div>
<p style="margin:0"><b>Its clock has been 6 hours behind since 24 March.</b> After the battery swap the logger shows local time instead of UTC; to the volunteer it looked right. The GPS receiver proves the error to the minute.</p>
<div class="cols">
<div><h3>Why here</h3>
<p>We can repair the <i>old</i> records on paper, but every <i>new</i> one is mislabelled until the setting is changed, and it may recur after a power loss. Every weather channel is affected; no other fault was detected at S06. The visit can test whether the setting persists.</p></div>
<div><h3>The hour, in order</h3>
<ol class="steps">
<li><b>Look first, touch nothing:</b> compare the logger’s clock with a phone. Expect about 6 hours behind UTC.</li>
<li><b>Set the clock to UTC</b> and switch on GPS time-sync. Check that the next GPS fix agrees within a minute.</li>
<li><b>Check the battery and solar panel.</b> A flat battery caused the reboot; note the voltage.</li>
<li><b>Prove it:</b> if safe and authorized, perform a controlled restart and confirm the clock comes back right by itself.</li>
</ol></div></div></div>
<div class="second">
<div><b>Second best: S03.</b> Its temperature probe failed on and off (four error readings and 3½ days stuck). That is the next fix worth making, but it is one probe, and an on-off fault is hard to find in an hour. Keep the visit at S06.</div>
<div><b>No visit needed:</b> S02 pressure board (+6.7 hPa since the swap; recalibrate when the kit is free) · S07 wind (new anemometer reads 3.7× low; set its scale) · S05 install sheet (latitude 39.57 should be 39.754) · S08 (data plan).</div></div>
<footer><span>Every number comes from checker results and maintenance notes.</span><span>1 / 2</span></footer>
</section>"""

def tr(sid, what, ev, kind, treat):
    return f"<tr><td>{sid}</td><td>{what}</td><td>{ev}</td><td>{tag(kind, treat)}</td></tr>"

P2 = f"""
<section class="page">
<header><div><div class="eyebrow">Ridgeline Schools Weather Network</div><h1>What we found, and how sure we are</h1></div><div class="meta">Detail behind page 1</div></header>
<h2 class="s">When each problem happened</h2>
<div class="tlwrap">{TIMELINE}</div>
<div class="key"><span><i style="background:var(--rust)"></i>left empty</span><span><i style="background:var(--amb)"></i>corrected</span><span><i style="border:1.2px dashed var(--sage)"></i>kept, uncertain</span><span>Tall bar = whole station. Short bar letter: T temperature · H humidity · P pressure · W wind · R rain · S sunlight</span></div>

<h2 class="s">Faults, evidence and what we did</h2>
<table class="t"><thead><tr><th>Station</th><th>What happened</th><th>Evidence</th><th>Treated as</th></tr></thead><tbody>
{tr("S06", "Clock 6 h behind from 24 Mar 16:10, after a battery swap", "All 435 GPS fixes after the swap differ from the logger by exactly 6 h; the logger repeats times it had already logged", "c", "correct +6 h")}
{tr("S03", "Temperature stuck at 6.5 °C for 80 h (18–21 Mar), plus four error readings of −40 or 85 °C", "Flat line while the same station’s humidity and pressure keep moving; −40 and 85 are error codes", "x", "left empty")}
{tr("S05", "Humidity stuck at 100–105 % from 7 Mar noon to 11 Mar midnight", "Above 100 % is impossible; sunny afternoons; the volunteer noticed too; it recovered by itself", "x", "left empty")}
{tr("S04", "Rain gauge blocked, then flushed: 33 mm in 30 min on 2 Apr at 16:10, when it was cleaned", "Zero rain during the 29 Mar storm that gave neighbours 13–21 mm a day; the 33 mm total matches their 31 mm", "c", "total kept")}
{tr("S02", "Pressure jumped +6.7 hPa on 21 Mar at 17:20", "Lands on the board swap; no other station moved; the error has stayed constant since", "c", "−6.7 hPa")}
{tr("S07", "Wind reads 3.7× too low from 26 Mar", "Ratio to neighbours drops from 1.0 to 0.28; 3.6 is the factor between m/s and km/h", "c", "multiply ×3.67")}
{tr("S08", "Offline 16 Mar 14:00 – 18 Mar 01:30 (35 h 40 min); 5 Apr appears twice", "Gap in the clock; the second 5 Apr is a byte-for-byte copy tacked on the end", "x", "gap left, copy dropped")}
{tr("S05", "Install sheet gives latitude 39.57", "982 GPS fixes say 39.754, 20 km away with a 95th-percentile spread of 4.8 m", "c", "use GPS position")}
{tr("S04", "Fence and shield post repainted 15 Mar", "No clean step against neighbours in the week either side", "k", "kept")}
{tr("S02", "3 % of GPS messages corrupted (fleet: 0.3 %)", "Valid fixes remain; checksum failures alone do not establish a weather fault", "k", "kept, check wiring")}
</tbody></table>

<div class="sure">
<div><h3>Confident</h3><ul>
<li>S06 clock: the GPS gives true time to the second.</li>
<li>S03 probe, S05 humidity, S08 gap and copy: unmistakable in the raw numbers.</li>
<li>S05 position: 982 fixes agree.</li></ul></div>
<div><h3>Estimates, and what would settle them</h3><ul>
<li><b>S02 pressure:</b> estimated offset; residual scatter about 1 hPa; a reference barometer would say if only the offset, or also the scale, changed.</li>
<li><b>S07 wind:</b> ×3.67 is close to 3.6 but unproven; a handheld anemometer reading would confirm.</li>
<li><b>S04 temperature:</b> six weeks cannot separate a paint effect from weather.</li></ul></div></div>
<footer><span>Run: python check.py &lt;pack&gt; → flags.csv · python build_report.py &lt;pack&gt; → this report</span><span>2 / 2</span></footer>
</section>"""

doc = f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Ridgeline network health report</title><style>{CSS}</style></head><body>{P1}{P2}</body></html>"
open("report.html", "w", encoding="utf-8").write(doc)
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None); pg = b.new_page(); pg.set_content(doc)
        pg.pdf(path="report.pdf", format="A4", print_background=True, margin=dict(top="0", bottom="0", left="0", right="0")); b.close()
    print("report.html + report.pdf written")
except Exception as e:
    print("report.html written (PDF skipped:", str(e)[:80], ")")
