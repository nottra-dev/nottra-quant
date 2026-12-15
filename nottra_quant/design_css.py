"""Block 34: one shared design system (CSS) for site and dashboard."""

from __future__ import annotations

# Token values are documented in docs/design-system.md. Keep the two
# in sync: this string is the single source used by both surfaces.
SHARED_CSS = """
:root{color-scheme:dark;--bg:#0d1117;--panel:#161b22;--panel2:#1c232e;--inset:#0b0f14;--line:#30363d;--line2:#21262d;--txt:#e6edf3;--txt2:#c9d1d9;--muted:#a7b3c0;--accent:#58a6ff;--accent-in:#0b1e33;--pos:#3fb950;--neg:#ff7b72;--warn:#e3b341;--warn-bg:#2a2110;--warn-line:#8a6d1f;--bad-bg:#2d1414;--bad-line:#6e2320;--ok-bg:#12291a;--ok-line:#238636;--r:8px;--r-sm:6px;--s1:4px;--s2:8px;--s3:12px;--s4:16px;--s5:24px;--t1:12px;--t2:13px;--t3:15px;--t4:18px;--t5:22px}
*{box-sizing:border-box}
html,body{max-width:100%}
body{margin:0;font:400 var(--t3)/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;background:var(--bg);color:var(--txt)}
header{padding:var(--s4) var(--s5) var(--s2);border-bottom:1px solid var(--line)}
h1{margin:0 0 var(--s1);font-size:var(--t5);font-weight:700;letter-spacing:0}
h2{margin:0 0 var(--s2);font-size:var(--t4);font-weight:700;color:var(--txt)}
.topnav{display:flex;flex-wrap:wrap;gap:var(--s2);margin-top:var(--s2)}
.topnav a{background:var(--panel2);border:1px solid var(--line);border-radius:var(--r-sm);padding:var(--s1) var(--s3);color:var(--accent);font-size:var(--t2);text-decoration:none}
.topnav a:hover{background:var(--line)}
main{padding:var(--s4) var(--s5) 40px;display:flex;flex-direction:column;gap:var(--s4);min-width:0}
section{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:var(--s3) var(--s4);min-width:0}
a{color:var(--accent)}
.lead{color:var(--txt2);font-size:var(--t2);margin:0 0 var(--s2)}
.muted{color:var(--muted);font-size:var(--t1)}
.num,.card .value,td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.badge{display:inline-block;background:var(--inset);color:var(--txt2);border:1px solid var(--line);border-radius:999px;padding:1px var(--s2);font-size:var(--t1);font-weight:700}
.badge.ok{background:var(--ok-bg);border-color:var(--ok-line);color:var(--pos)}
.badge.bad{background:var(--bad-bg);border-color:var(--bad-line);color:var(--neg)}
.badge.warn{background:var(--warn-bg);border-color:var(--warn-line);color:var(--warn)}
.banner,.mode-paper,.mode-live{display:inline-block;border:1px solid var(--warn-line);background:var(--warn-bg);color:var(--warn);border-radius:var(--r-sm);padding:var(--s2) var(--s3);font-weight:700;max-width:100%}
.mode-paper{background:var(--ok-bg);border-color:var(--ok-line);color:var(--pos)}
.mode-live{background:var(--bad-bg);border-color:var(--bad-line);color:var(--neg)}
button{background:var(--panel2);color:var(--txt);border:1px solid var(--line);border-radius:var(--r-sm);padding:var(--s2) var(--s3);margin:0 var(--s2) var(--s2) 0;cursor:pointer;font-size:14px;font-weight:400}
button:hover{background:var(--line)}
button.danger{border-color:var(--bad-line);color:var(--neg)}
button[aria-sort]{font-weight:700}
input[type=search],input[type=password],input[type=number],select{background:var(--inset);color:var(--txt);border:1px solid var(--line);border-radius:var(--r-sm);padding:7px 10px;font-size:var(--t2)}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
table{width:100%;border-collapse:collapse;font-size:var(--t2)}
th,td{padding:var(--s1) var(--s2);border-bottom:1px solid var(--line2);text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:700;font-size:var(--t1)}
th button{background:none;border:0;color:var(--accent);padding:2px 0;margin:0;font-size:inherit;font-weight:700;cursor:pointer;text-align:left}
th button:hover{background:none;text-decoration:underline}
.pos,.ok{color:var(--pos)}
.neg,.bad{color:var(--neg)}
.warn-txt{color:var(--warn)}
.okmsg{color:var(--pos);font-weight:700}
.errmsg{color:var(--neg);font-weight:700}
.warnbox{background:var(--warn-bg);color:var(--warn);border:1px solid var(--warn-line);border-radius:var(--r-sm);padding:var(--s2) var(--s3);margin:var(--s2) 0}
pre{background:var(--inset);border:1px solid var(--line);border-radius:var(--r-sm);padding:10px;white-space:pre-wrap;font-size:var(--t1);max-height:240px;overflow:auto}
ul{margin:0;padding-left:18px}
li{margin-bottom:var(--s2)}
.cards{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr))}
.card{background:var(--inset);border:1px solid var(--line);border-radius:var(--r);padding:10px 12px}
.card .label{color:var(--txt2);font-size:var(--t1);font-weight:700}
.card .value{font-size:var(--t5);font-weight:700;line-height:1.2}
.card .sub{color:var(--txt2);font-size:var(--t1)}
.field{display:block;margin:var(--s2) 0;font-size:var(--t2);color:var(--txt2)}
.field input,.field select{display:block;width:100%;max-width:420px;margin-top:var(--s1);background:var(--inset);color:var(--txt);border:1px solid var(--line);border-radius:var(--r-sm);padding:8px 10px}
.bar{height:14px;background:var(--panel2);border:1px solid var(--line);border-radius:var(--r-sm);margin:var(--s1) 0 10px}
.bar>div{height:100%;background:var(--pos);border-radius:var(--r-sm)}
.bar>div.warnbar{background:var(--warn)}
.bar>div.badbar{background:var(--neg)}
canvas{width:100%;max-width:100%;height:180px;background:var(--inset);border:1px solid var(--line);border-radius:var(--r-sm);box-sizing:border-box}
"""

# Site/dashboard-only helpers kept out of the shared core would split
# the surfaces again, so they live here and are appended by both.
SITE_ONLY_CSS = """
.site-main{max-width:1000px;margin:0 auto}
table.site-scan{font-size:14px;table-layout:auto}
table.site-scan th,table.site-scan td{white-space:normal;overflow-wrap:anywhere;min-width:0}
table.site-scan td.n{white-space:nowrap;overflow-wrap:normal}
table.site-scan tbody tr[data-asset]{cursor:pointer}
table.site-scan tbody tr[data-asset]:hover{background:var(--panel2)}
tr.reason-row{display:none}
tr.reason-row.open{display:table-row}
tr.reason-row td{background:var(--inset);color:var(--txt);font-size:var(--t2);line-height:1.5}
.legal{margin-top:var(--s5);padding:12px;border:1px solid var(--line);border-radius:var(--r);background:var(--panel);font-size:14px}
.state{padding:var(--s4);border:1px solid var(--warn-line);background:var(--warn-bg);border-radius:var(--r)}
.controls{display:flex;gap:var(--s3);flex-wrap:wrap;margin:10px 0}
.controls input[type=search]{width:100%;max-width:280px}
.table-wrap{overflow-x:hidden;max-width:100%}
main table{width:100%;table-layout:fixed}
main th,main td{overflow-wrap:anywhere;min-width:0}
main td code{overflow-wrap:anywhere;word-break:break-word}
@media(max-width:640px){.table-wrap{overflow-x:hidden}table.site-scan{font-size:var(--t1);table-layout:fixed}table.site-scan td,table.site-scan th{overflow-wrap:anywhere}table.site-scan td.n{white-space:normal}h1{font-size:var(--t4)}main.site-main{padding:var(--s3)}header{padding:var(--s3) var(--s3) var(--s2)}td,th{padding:4px 4px}}
"""

SITE_ONLY_CSS += """
.audit-summary{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));margin:12px 0}
.audit-table td{vertical-align:top}
.audit-table .audit-proof{max-width:620px;font-size:var(--t2)}
.audit-table details summary{cursor:pointer;color:var(--accent)}
.audit-table ul{margin:6px 0 0;padding-left:18px}
.audit-table li{margin:2px 0;color:var(--txt2);overflow-wrap:anywhere}
.audit-score{display:inline-block;min-width:20px;text-align:center;font-weight:700;margin-right:2px}
.audit-score.s5{color:var(--pos)}
.audit-score.s4{color:var(--warn)}
.audit-score.s3,.audit-score.s2,.audit-score.s1{color:var(--neg)}
@media(max-width:640px){.audit-table{font-size:var(--t1);table-layout:fixed;width:100%}.audit-table th,.audit-table td{white-space:normal;overflow-wrap:anywhere;word-break:break-word;padding:4px}.audit-table th:nth-child(1){width:30%}.audit-table th:nth-child(2){width:22%}.audit-table .audit-proof{max-width:none;width:auto}.audit-summary{grid-template-columns:minmax(0,1fr)}}
"""

DASHBOARD_ONLY_CSS = """
body.dash{overflow-wrap:anywhere}
body.dash,body.dash section{overflow-wrap: anywhere}
.scan-wrap,.agent-wrap{overflow-x:auto;max-width:100%}
table.scan tbody tr[data-scan-asset]{cursor:pointer}
table.scan tbody tr[data-scan-asset]:hover{background:var(--panel2)}
.scan-detail td{background:var(--inset);border-bottom:2px solid var(--line)}
.scan-reason{color:var(--txt);font-size:var(--t2);line-height:1.5;overflow-wrap:anywhere}
.agent-detail{color:var(--txt);font-size:var(--t2);line-height:1.5;overflow-wrap:anywhere;max-width:100%}
.agent-detail h3{margin:10px 0 4px;font-size:14px}
.agent-detail ul{margin:4px 0;padding-left:18px}
.agent-detail li{overflow-wrap:anywhere}
.agent-actions button{margin:2px 4px 2px 0}
@media(max-width:500px){main{padding:10px 10px 30px}header{padding:12px 12px 8px}table{font-size:var(--t1)}.cards{grid-template-columns:minmax(0,1fr)}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""
