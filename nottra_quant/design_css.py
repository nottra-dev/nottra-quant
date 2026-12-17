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
header a{display:inline-block;padding:3px 0;min-height:24px}
th button{min-height:28px;min-width:28px;padding:4px 6px}
p.muted a,footer a,.legal a{display:inline-block;min-height:24px;padding:3px 0}
input[type=checkbox],input[type=radio]{width:18px;height:18px}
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
.table-wide{overflow-x:auto;-webkit-overflow-scrolling:touch}
.table-wide table.site-scan{width:100%;min-width:0;table-layout:auto}
.table-wide table.site-scan th,.table-wide table.site-scan td{white-space:normal;overflow-wrap:normal;word-break:normal}
.table-wide table.site-scan th:nth-child(n+2):nth-child(-n+7),.table-wide table.site-scan td:nth-child(n+2):nth-child(-n+7){white-space:nowrap}
.table-wide table.site-scan td:first-child{min-width:150px}
.table-wide table.site-scan th:last-child,.table-wide table.site-scan td:last-child{min-width:220px}
@media(max-width:900px){.table-wide table.site-scan{min-width:980px}}
main table{width:100%;table-layout:fixed}
main th,main td{overflow-wrap:anywhere;min-width:0}
main code{overflow-wrap:anywhere;word-break:break-word}
main td code{overflow-wrap:anywhere;word-break:break-word}
@media(max-width:640px){.table-wrap{overflow-x:hidden}.table-wrap.table-wide{overflow-x:auto}table.site-scan{font-size:var(--t1);table-layout:fixed}table.site-scan td,table.site-scan th{overflow-wrap:anywhere}table.site-scan td.n{white-space:normal}h1{font-size:var(--t4)}main.site-main{padding:var(--s3)}header{padding:var(--s3) var(--s3) var(--s2)}td,th{padding:4px 4px}}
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
.scan51-top{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin:8px 0}
.scan51-status{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:var(--t1);color:var(--muted);min-width:0}
.scan51-pill{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);border-radius:999px;padding:2px 8px;background:var(--inset);font-size:var(--t1);color:var(--txt2)}
.scan51-pill.ok{border-color:var(--ok-line);background:var(--ok-bg);color:var(--pos)}
.scan51-pill.warn{border-color:var(--warn-line);background:var(--warn-bg);color:var(--warn)}
.scan51-pill.bad{border-color:var(--bad-line);background:var(--bad-bg);color:var(--neg)}
.scan51-cards{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(min(132px,100%),1fr));margin:8px 0}
.scan51-card{background:var(--inset);border:1px solid var(--line);border-radius:var(--r-sm);padding:8px 10px;min-width:0}
.scan51-card .k{font-size:var(--t1);color:var(--muted);font-weight:700}
.scan51-card .v{font-size:var(--t4);font-weight:700;font-variant-numeric:tabular-nums;line-height:1.25}
.scan51-card .s{font-size:var(--t1);color:var(--muted)}
.scan51-toolbar{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr));gap:8px;align-items:end;margin:10px 0}
.scan51-toolbar label{display:flex;flex-direction:column;gap:4px;font-size:var(--t1);color:var(--muted);min-width:0}
.scan51-toolbar input[type=search],.scan51-toolbar select{width:100%;max-width:100%;min-width:0;margin:0}
.scan51-toolbar label.scan51-check{flex-direction:row;align-items:center;gap:6px;color:var(--txt2);min-height:36px;border:1px solid var(--line);border-radius:var(--r-sm);padding:6px 8px;background:var(--inset)}
.scan51-toolbar label.scan51-check input{width:auto;margin:0}
.scan51-tablewrap{width:100%;max-width:100%;overflow-x:auto;overscroll-behavior:contain;border:1px solid var(--line2);border-radius:var(--r-sm)}
table.scan51{min-width:760px;width:100%;border-collapse:collapse;font-size:var(--t2)}
table.scan51 th,table.scan51 td{padding:8px;border-bottom:1px solid var(--line2);vertical-align:top}
table.scan51 th{background:var(--inset);color:var(--muted);font-size:var(--t1);white-space:nowrap}
table.scan51 th button{padding:1px 0}
table.scan51 tbody tr.scan51-row{cursor:pointer}
table.scan51 tbody tr.scan51-row:hover{background:var(--panel2)}
table.scan51 tbody tr.scan51-row.selected{background:var(--accent-in)}
.scan51-sym{font-weight:700;font-size:var(--t3)}
.scan51-sub{color:var(--muted);font-size:var(--t1);line-height:1.35}
.scan51-num{font-variant-numeric:tabular-nums;white-space:nowrap}
.scan51-pos{color:var(--pos)}
.scan51-neg{color:var(--neg)}
.scan51-bar{height:7px;background:var(--panel2);border:1px solid var(--line2);border-radius:999px;overflow:hidden;margin-top:4px;min-width:74px}
.scan51-bar>span{display:block;height:100%;background:var(--accent)}
.scan51-bar>span.hi{background:var(--pos)}
.scan51-bar>span.mid{background:var(--warn)}
.scan51-bar>span.lo{background:var(--neg)}
.scan51-chips{display:flex;flex-wrap:wrap;gap:3px;margin-top:5px}
button.scan51-chip{appearance:none;background:var(--panel2);border:1px solid var(--line);border-radius:4px;padding:1px 5px;margin:0;font-size:10px;line-height:1.45;color:var(--txt2);cursor:pointer;min-width:0;white-space:nowrap}
table.scan51 tr.scan51-row td:last-child,table.scan51 th:last-child{width:1%;white-space:nowrap}
table.scan51 tr.scan51-detail td{white-space:normal}
button.scan51-chip:hover{border-color:var(--accent);color:var(--txt)}
.scan51-reason-cell{font-size:var(--t1);color:var(--txt2);line-height:1.4;max-width:320px}
.scan51-detail td{background:var(--inset);border-bottom:2px solid var(--line);padding:0}
.scan51-panel{padding:12px;display:flex;flex-direction:column;gap:12px;min-width:0}
.scan51-panel-head{display:flex;flex-wrap:wrap;gap:8px;align-items:baseline;justify-content:space-between}
.scan51-grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:12px;min-width:0}
.scan51-box{background:var(--panel);border:1px solid var(--line);border-radius:var(--r-sm);padding:10px;min-width:0}
.scan51-box h4{margin:0 0 6px;font-size:var(--t2);color:var(--txt)}
.scan51-kv{display:grid;grid-template-columns:minmax(90px,auto) 1fr;gap:3px 8px;font-size:var(--t1);line-height:1.45}
.scan51-kv dt{color:var(--muted)}
.scan51-kv dd{margin:0;color:var(--txt2);overflow-wrap:anywhere}
.scan51-chart{width:100%;height:132px;background:var(--inset);border:1px solid var(--line2);border-radius:var(--r-sm);display:block}
.scan51-comp-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:6px}
button.scan51-comp{display:flex;flex-direction:column;align-items:flex-start;gap:3px;width:100%;text-align:left;margin:0;padding:7px 8px;background:var(--panel2);border:1px solid var(--line);border-radius:var(--r-sm);cursor:pointer;color:var(--txt)}
button.scan51-comp:hover{border-color:var(--accent)}
button.scan51-comp[aria-expanded=true]{border-color:var(--accent);background:var(--accent-in)}
.scan51-comp .lbl{font-size:var(--t1);color:var(--txt2);font-weight:700}
.scan51-comp .val{font-size:var(--t3);font-weight:700;font-variant-numeric:tabular-nums}
.scan51-comp .w{font-size:10px;color:var(--muted)}
.scan51-comp-detail{font-size:var(--t1);color:var(--txt2);background:var(--inset);border:1px solid var(--line2);border-radius:var(--r-sm);padding:8px;margin-top:6px;line-height:1.45;overflow-wrap:anywhere}
.scan51-check-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px;font-size:var(--t1)}
.scan51-check-list li{display:flex;gap:6px;align-items:flex-start;margin:0;padding:4px 0;border-bottom:1px solid var(--line2)}
.scan51-check-list .badge{flex:0 0 auto}
.scan51-history-table{width:100%;font-size:var(--t1);min-width:0}
.scan51-history-table th,.scan51-history-table td{padding:4px 5px;border-bottom:1px solid var(--line2);white-space:normal;overflow-wrap:anywhere}
.scan51-runs{font-size:var(--t1);color:var(--muted);overflow-wrap:anywhere}
.scan51-runs summary{cursor:pointer;color:var(--accent)}
.scan51-src-list{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0}
@media(max-width:640px){section{max-width:100%;min-width:0}.scan51-toolbar{grid-template-columns:minmax(0,1fr)}table.scan51{min-width:0;width:100%;font-size:var(--t1);display:block}table.scan51 thead{display:none}table.scan51 tbody{display:block}table.scan51 tr.scan51-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;padding:10px 8px;border-bottom:1px solid var(--line2);background:transparent}table.scan51 tr.scan51-row.selected{background:var(--accent-in);border-radius:var(--r-sm)}table.scan51 tr.scan51-row td{display:block;border:none;padding:0;min-width:0;width:auto}table.scan51 tr.scan51-row td:last-child,table.scan51 th:last-child{width:auto;white-space:normal}td.scan51-c-sym{grid-column:1;grid-row:1}td.scan51-c-chg{grid-column:2;grid-row:1;text-align:right;font-weight:700;align-self:start}td.scan51-c-price{grid-column:1 / -1;grid-row:2}td.scan51-c-price .scan51-num{font-weight:700}td.scan51-c-sig{grid-column:1 / -1;grid-row:3}td.scan51-c-score{grid-column:1 / -1;grid-row:4}td.scan51-c-status{grid-column:1;grid-row:5;align-self:center}td.scan51-c-act{grid-column:2;grid-row:5;justify-self:end;align-self:start}table.scan51 tr.scan51-detail{display:block}table.scan51 tr.scan51-detail td{display:block;width:100%;padding:0;white-space:normal}tr.scan51-detail>td>div{max-width:100%;overflow-x:auto}.scan51-kv{grid-template-columns:minmax(72px,auto) minmax(0,1fr)}.scan51-sm-hide{display:none}td.scan51-c-sig .scan51-sm-hide{display:block;max-width:none;margin-top:4px;font-size:10px;line-height:1.4}.scan51-reason-cell{max-width:none}.scan51-cards{grid-template-columns:repeat(2,minmax(0,1fr))}.scan51-grid2{grid-template-columns:minmax(0,1fr)}}
@media(max-width:500px){main{padding:10px 10px 30px}header{padding:12px 12px 8px}table{font-size:var(--t1)}.cards{grid-template-columns:minmax(0,1fr)}.scan51-panel{padding:8px}.scan51-history-table{font-size:10px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""
