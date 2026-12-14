/* Block 44: the web chart. Canvas by hand, no external library.
 * Data: web-data.json, real candles from the declared chain. Feed label,
 * age and quote clock stay on screen. Paper trades are drawn from the
 * honest register and from the open paper position, never invented.
 */
(function () {
  "use strict";

  var C = window.NottraChartCore;
  var DATA_URL = "web-data.json";
  var TF_LIST = ["1m", "5m", "15m", "1h", "4h", "1d"];
  var COLORS = {
    sma20: "#e3b341", sma50: "#58a6ff", sma200: "#bc8cff", rsi: "#3fb950",
    pos: "#3fb950", neg: "#ff7b72", txt: "#e6edf3", muted: "#a7b3c0",
    grid: "#21262d", axis: "#30363d", accent: "#58a6ff", warn: "#e3b341",
    panel: "#0b0f14"
  };

  var canvas = document.getElementById("web-chart");
  var wrap = document.getElementById("web-chart-wrap");
  var meta = document.getElementById("web-chart-meta");
  var cross = document.getElementById("web-chart-cross");
  var tip = document.getElementById("web-chart-tip");
  var legend = document.getElementById("web-chart-legend");
  var symSel = document.getElementById("web-sym");
  var tfSel = document.getElementById("web-tf");
  var tzSel = document.getElementById("web-tz");
  var cb20 = document.getElementById("web-sma20");
  var cb50 = document.getElementById("web-sma50");
  var cb200 = document.getElementById("web-sma200");
  var cbRsi = document.getElementById("web-rsi");
  var resetBtn = document.getElementById("web-reset");

  var state = {
    bundle: null, payload: {}, symbol: "BTC/USD", tf: "1h",
    tz: "Europe/Rome", view: null, candles: [], sessions: [], series: null,
    hover: null, tradeHits: [], banners: [], feedByKey: {},
    lastMs: 0, frames: 0, dragging: false, dragX: 0, dragView: null,
    pointers: {}, pinch: null, bundleStale: false
  };

  if (!canvas || !C) return;

  function nf(v, d) {
    if (v === null || v === undefined || !isFinite(v)) return "n/d";
    var digits = d === undefined ? 2 : d;
    return Number(v).toLocaleString("it-IT", {
      minimumFractionDigits: digits, maximumFractionDigits: digits
    });
  }
  function pfmt(v) {
    if (v === null || v === undefined || !isFinite(v)) return "n/d";
    var a = Math.abs(v);
    return nf(v, a >= 10 ? 2 : a >= 1 ? 4 : 6);
  }
  function euro(v) { return nf(v, 2) + " €"; }
  function ageText(seconds) {
    if (seconds === null || seconds === undefined || !isFinite(seconds)) return "età non disponibile";
    var s = Math.max(0, Number(seconds));
    if (s < 90) return Math.round(s) + " s";
    if (s < 5400) return Math.round(s / 60) + " min";
    return nf(s / 3600, 1) + " ore";
  }
  function tzLabel() {
    var found = C.ZONES.filter(function (z) { return z.id === state.tz; })[0];
    return found ? found.label + " (" + found.id + ")" : state.tz;
  }
  function payloadFor(symbol, tf) {
    var charts = (state.bundle || {}).charts || {};
    return (charts[symbol] || {})[tf] || {};
  }
  function activePayload() { return payloadFor(state.symbol, state.tf); }

  function buildSeries(candles) {
    var closes = candles.map(function (c) { return c.c; });
    return {
      sma20: C.sma(closes, 20), sma50: C.sma(closes, 50),
      sma200: C.sma(closes, 200), rsi14: C.rsi(closes, 14)
    };
  }

  function defaultCount(total, plotWidth) {
    if (!total) return 0;
    var want = Math.round(Math.max(60, Math.min(320, plotWidth / 6)));
    return Math.min(total, want);
  }

  function selectPayload() {
    state.payload = activePayload();
    state.candles = C.normalizeCandles(state.payload.candles || []);
    state.sessions = state.candles.map(function (c) { return C.sessionAt(c.t); });
    state.series = buildSeries(state.candles);
    state.legendKey = null;
    state.view = C.fitView(state.candles.length, 220);
    state.hover = null;
    state.tradeHits = [];
    var key = state.symbol + "|" + state.tf;
    var label = state.payload.feed_label || "prezzo di mercato";
    var prev = state.feedByKey[key];
    state.banners = [];
    if (prev && prev !== label) {
      state.banners.push("FEED CAMBIATO: " + prev + " → " + label);
    }
    state.feedByKey[key] = label;
    draw();
  }

  function layout() {
    var W = Math.max(280, Math.round(state.cssW || canvas.clientWidth || 960));
    var H = Math.max(280, Math.round(state.cssH || canvas.clientHeight || 520));
    var rsiOn = !!(cbRsi && cbRsi.checked);
    var padL = 8, padR = 66, padT = W < 560 ? 38 : 24, padB = 22;
    var volH = Math.max(34, Math.round(H * 0.14));
    var rsiH = rsiOn ? Math.max(58, Math.round(H * 0.18)) : 0;
    var gap = 6;
    var mainH = H - padT - padB - volH - rsiH - gap * (rsiOn ? 2 : 1);
    return { W: W, H: H, padL: padL, padR: padR, padT: padT, padB: padB,
             plotW: W - padL - padR, volH: volH, rsiH: rsiH, gap: gap,
             mainH: Math.max(80, mainH) };
  }

  function resizeCanvas() {
    var rect = canvas.getBoundingClientRect();
    var dpr = Math.min(window.devicePixelRatio || 1, 3);
    var w = Math.max(1, Math.round((rect.width || 960) * dpr));
    var h = Math.max(1, Math.round((rect.height || 520) * dpr));
    // Reallocating the buffer on every frame is slow: only when size changes.
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    state.cssW = rect.width || 960;
    state.cssH = rect.height || 520;
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function drawLevel(lines, y, text, color, dash) {
    var L = lines;
    if (y === null || y === undefined || !isFinite(y)) return;
    L.ctx.save();
    L.ctx.strokeStyle = color;
    L.ctx.fillStyle = color;
    L.ctx.lineWidth = 1;
    L.ctx.setLineDash(dash || []);
    L.ctx.beginPath();
    L.ctx.moveTo(L.padL, y);
    L.ctx.lineTo(L.padL + L.plotW, y);
    L.ctx.stroke();
    L.ctx.setLineDash([]);
    L.ctx.font = "11px system-ui";
    L.ctx.textAlign = "right";
    var below = y < (L.top || 0) + 14;
    L.ctx.textBaseline = below ? "top" : "bottom";
    L.ctx.fillText(text, L.padL + L.plotW - 4, below ? y + 4 : y - 2);
    L.ctx.restore();
  }

  function marker(x, y, up, color) {
    var ctx = canvas.getContext("2d");
    ctx.save();
    ctx.fillStyle = color;
    ctx.beginPath();
    if (up) {
      ctx.moveTo(x, y - 9); ctx.lineTo(x - 6, y + 1); ctx.lineTo(x + 6, y + 1);
    } else {
      ctx.moveTo(x, y + 9); ctx.lineTo(x - 6, y - 1); ctx.lineTo(x + 6, y - 1);
    }
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = COLORS.panel;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.restore();
  }

  function draw() {
    if (!state.bundle) return;
    var started = (window.performance && performance.now) ? performance.now() : Date.now();
    var ctx = resizeCanvas();
    var L = layout();
    lamp();
    ctx.clearRect(0, 0, L.W, L.H);
    ctx.fillStyle = COLORS.panel;
    ctx.fillRect(0, 0, L.W, L.H);

    var p = state.payload || {};
    var candles = state.candles;
    var header = (state.symbol || "") + " · " + state.tf + " · " +
      (p.feed_label || "prezzo di mercato") + " · età " + ageText(p.feed_age_s);
    ctx.font = "12px system-ui";
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillStyle = COLORS.txt;
    ctx.fillText(header, L.padL, 5, L.plotW - 4);
    ctx.textAlign = "right";
    ctx.fillStyle = COLORS.accent;
    var tzY = L.W < 560 ? 21 : 5;
    ctx.fillText("Ora: " + tzLabel(), L.W - L.padR, tzY);

    if (!p.available) {
      meta.textContent = "PERIODO NON DISPONIBILE: " + (p.reason || "nessuna candela reale") +
        " — fonte: " + (p.source || "non disponibile");
      ctx.textAlign = "left";
      ctx.fillStyle = COLORS.warn;
      ctx.font = "13px system-ui";
      ctx.fillText("Nessuna candela reale per questo periodo. Il grafico non inventa prezzi.", L.padL + 8, L.padT + 18);
      maybeLegend(0);
      finishDraw(started);
      return;
    }
    if (!candles.length) {
      meta.textContent = "Nessuna candela nel payload per " + state.symbol + " " + state.tf;
      maybeLegend(0);
      finishDraw(started);
      return;
    }
    meta.textContent = feedLine(p);

    var view = C.clampView(state.view || C.fitView(candles.length, 220), candles.length, 20);
    state.view = view;
    var end = view.start + view.count;
    // A bundle older than 24 hours never shows forward levels (Block 37 rule).
    var openHere = state.bundleStale ? [] : openPositions().filter(function (pos) {
      return pos.symbol === state.symbol;
    });
    var extras = [];
    openHere.forEach(function (pos) { extras.push(pos.entry, pos.stop, pos.target); });
    var smaVisible = [state.series.sma50, state.series.sma200].filter(Boolean);
    [20, 50, 200].forEach(function (period) {
      var arr = state.series["sma" + period];
      if (!arr) return;
      for (var i = view.start; i < end; i++) {
        if (arr[i] !== null && arr[i] !== undefined) extras.push(arr[i]);
      }
    });
    var bounds = C.priceBounds(candles, view.start, end, extras);
    // Headroom so the entry/stop/target labels never sit on the header.
    var headroom = Math.max((bounds.hi - bounds.lo) * 0.04, 1e-9);
    bounds = { lo: bounds.lo - headroom, hi: bounds.hi + headroom, empty: bounds.empty };
    var step = L.plotW / view.count;
    var bodyW = Math.max(1, Math.min(9, step * 0.72));
    function X(i) { return L.padL + (i - view.start + 0.5) * step; }
    function Y(v) { return L.padT + C.yForPrice(v, bounds, L.mainH); }

    // Session bands: declared fixed UTC windows, drawn across price+volume.
    var bandTop = L.padT, bandH = L.mainH + L.gap + L.volH;
    C.SESSIONS.forEach(function (session) {
      var runStart = null, runEnd = null;
      function flush() {
        if (runStart === null) return;
        var x1 = L.padL + (runStart - view.start) * step;
        var x2 = L.padL + (runEnd - view.start + 1) * step;
        ctx.fillStyle = session.color;
        ctx.fillRect(x1, bandTop, Math.max(1, x2 - x1), bandH);
        runStart = null; runEnd = null;
      }
      for (var i = view.start; i < end; i++) {
        var inside = (state.sessions[i] || []).indexOf(session.name) >= 0;
        if (inside) {
          if (runStart === null) runStart = i;
          runEnd = i;
        } else {
          flush();
        }
      }
      flush();
    });

    // Price grid and right axis.
    ctx.font = "11px system-ui";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (var g = 0; g <= 4; g++) {
      var price = bounds.lo + (bounds.hi - bounds.lo) * g / 4;
      var gy = L.padT + L.mainH - (L.mainH * g / 4);
      ctx.strokeStyle = COLORS.grid;
      ctx.beginPath(); ctx.moveTo(L.padL, gy); ctx.lineTo(L.padL + L.plotW, gy); ctx.stroke();
      ctx.fillStyle = COLORS.muted;
      ctx.fillText(pfmt(price), L.padL + L.plotW + 6, gy);
    }
    ctx.strokeStyle = COLORS.axis;
    ctx.strokeRect(L.padL, L.padT, L.plotW, L.mainH);

    // Time grid and bottom axis in the chosen zone.
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    var ticks = L.W < 560 ? 3 : 5;
    for (var k = 0; k <= ticks; k++) {
      var idx = view.start + Math.round((view.count - 1) * k / ticks);
      var tx = L.padL + (idx - view.start + 0.5) * step;
      ctx.strokeStyle = COLORS.grid;
      ctx.beginPath();
      ctx.moveTo(tx, L.padT);
      ctx.lineTo(tx, L.padT + L.mainH + L.gap + L.volH);
      ctx.stroke();
      ctx.fillStyle = COLORS.muted;
      ctx.textAlign = k === 0 ? "left" : k === ticks ? "right" : "center";
      var labelX = k === 0 ? L.padL : k === ticks ? L.padL + L.plotW : tx;
      ctx.fillText(C.formatTime(candles[idx].t, state.tz, true), labelX, L.H - L.padB + 6);
    }
    ctx.textAlign = "center";

    // Candles: full body, thin wick. Wicks are batched in two paths so
    // 5.000 candles stay fast; every candle still gets its own body.
    state.tradeHits = [];
    var volMax = C.volumeMax(candles, view.start, end);
    var volTop = L.padT + L.mainH + L.gap;
    function wicks(upSide) {
      ctx.beginPath();
      var any = false;
      for (var w = view.start; w < end; w++) {
        var cw = candles[w];
        if (!cw || cw.h === null || cw.l === null || cw.o === null || cw.c === null) continue;
        if ((cw.c >= cw.o) !== upSide) continue;
        var wx = L.padL + (w - view.start + 0.5) * step;
        ctx.moveTo(wx, Y(cw.h));
        ctx.lineTo(wx, Y(cw.l));
        any = true;
      }
      if (any) { ctx.strokeStyle = upSide ? COLORS.pos : COLORS.neg; ctx.stroke(); }
    }
    wicks(true);
    wicks(false);
    for (var i2 = view.start; i2 < end; i2++) {
      var c = candles[i2];
      if (!c || c.o === null || c.c === null) continue;
      var up = c.c >= c.o;
      var color = up ? COLORS.pos : COLORS.neg;
      var x = L.padL + (i2 - view.start + 0.5) * step;
      var y1 = Y(Math.max(c.o, c.c)), y2 = Y(Math.min(c.o, c.c));
      ctx.fillStyle = color;
      ctx.fillRect(x - bodyW / 2, y1, bodyW, Math.max(1, y2 - y1));
      if (c.v !== null && volMax > 0) {
        var vh = Math.max(1, c.v / volMax * L.volH);
        ctx.globalAlpha = 0.5;
        ctx.fillRect(x - bodyW / 2, volTop + L.volH - vh, bodyW, vh);
        ctx.globalAlpha = 1;
      }
    }
    ctx.fillStyle = COLORS.muted;
    ctx.font = "10px system-ui";
    ctx.textAlign = "left";
    ctx.fillText(volMax > 0 ? "volume" : "volume non disponibile", L.padL + 2, volTop + 2);

    // Moving averages, each with its own colour (legend below the chart).
    function line(arr, color) {
      if (!arr) return;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      var started = false;
      for (var i = view.start; i < end; i++) {
        var v = arr[i];
        if (v === null || v === undefined || !isFinite(v)) { started = false; continue; }
        var xx = L.padL + (i - view.start + 0.5) * step;
        var yy = Y(v);
        if (!started) { ctx.moveTo(xx, yy); started = true; } else { ctx.lineTo(xx, yy); }
      }
      ctx.stroke();
      ctx.restore();
    }
    if (cb20 && cb20.checked) line(state.series.sma20, COLORS.sma20);
    if (cb50 && cb50.checked) line(state.series.sma50, COLORS.sma50);
    if (cb200 && cb200.checked) line(state.series.sma200, COLORS.sma200);

    // RSI panel.
    if (L.rsiH > 0) {
      var rsiTop = L.padT + L.mainH + L.gap + L.volH + L.gap;
      ctx.fillStyle = "rgba(22,27,34,0.85)";
      ctx.fillRect(L.padL, rsiTop, L.plotW, L.rsiH);
      ctx.strokeStyle = COLORS.axis;
      ctx.strokeRect(L.padL, rsiTop, L.plotW, L.rsiH);
      [30, 50, 70].forEach(function (level) {
        var yy = rsiTop + (100 - level) / 100 * L.rsiH;
        ctx.strokeStyle = level === 50 ? COLORS.grid : COLORS.axis;
        ctx.setLineDash(level === 50 ? [] : [4, 4]);
        ctx.beginPath(); ctx.moveTo(L.padL, yy); ctx.lineTo(L.padL + L.plotW, yy); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = COLORS.muted;
        ctx.font = "10px system-ui";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(String(level), L.padL + 4, yy);
      });
      ctx.save();
      ctx.strokeStyle = COLORS.rsi;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      var rs = false;
      for (var r = view.start; r < end; r++) {
        var rv = state.series.rsi14[r];
        if (rv === null || rv === undefined) { rs = false; continue; }
        var rx = L.padL + (r - view.start + 0.5) * step;
        var ry = rsiTop + (100 - rv) / 100 * L.rsiH;
        if (!rs) { ctx.moveTo(rx, ry); rs = true; } else { ctx.lineTo(rx, ry); }
      }
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = COLORS.rsi;
      ctx.font = "11px system-ui";
      ctx.textAlign = "right";
      ctx.fillText("RSI 14", L.padL + L.plotW - 4, rsiTop + 10);
    }

    // Closed paper trades: one marker on the exit candle, result in euro.
    closedTrades().forEach(function (tr) {
      if (tr.symbol !== state.symbol) return;
      var idx = C.candleIndexAt(candles, tr.closeDate);
      if (idx === null || idx < view.start || idx >= end) return;
      var px = tr.closeRate;
      if (px === null || px === undefined) px = candles[idx].c;
      var py = Y(px);
      if (py === null) return;
      var color = tr.pnl >= 0 ? COLORS.pos : COLORS.neg;
      marker(L.padL + (idx - view.start + 0.5) * step, py, tr.pnl >= 0, color);
      state.tradeHits.push({
        x: L.padL + (idx - view.start + 0.5) * step, y: py, trade: tr
      });
    });

    // Open paper operation: entry, stop and target with the euro at risk.
    var lane = { padL: L.padL, plotW: L.plotW, ctx: ctx, top: L.padT };
    openHere.forEach(function (pos) {
      var entryY = Y(pos.entry), stopY = Y(pos.stop), targetY = Y(pos.target);
      drawLevel(lane, entryY, "ENTRATA " + pfmt(pos.entry) + " · in gioco " + euro(pos.stake),
                COLORS.accent, []);
      drawLevel(lane, stopY, "STOP " + pfmt(pos.stop) + " · rischio " + euro(pos.euro_risk),
                COLORS.neg, [6, 4]);
      drawLevel(lane, targetY, "TARGET " + pfmt(pos.target) + " · utile " + euro(pos.euro_reward),
                COLORS.pos, [6, 4]);
    });

    // Crosshair and tooltip.
    tip.style.display = "none";
    if (state.hover && state.hover.inside) {
      var ch = C.crosshair(candles, view, L.plotW, L.mainH,
                           state.hover.x - L.padL, state.hover.y - L.padT,
                           bounds, state.tz);
      if (ch) {
        ctx.save();
        ctx.strokeStyle = "rgba(230,237,243,0.55)";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(ch.x + L.padL, L.padT);
        ctx.lineTo(ch.x + L.padL, L.padT + L.mainH);
        ctx.stroke();
        if (ch.y !== null) {
          ctx.beginPath();
          ctx.moveTo(L.padL, ch.y + L.padT);
          ctx.lineTo(L.padL + L.plotW, ch.y + L.padT);
          ctx.stroke();
        }
        ctx.setLineDash([]);
        if (ch.y !== null) {
          ctx.fillStyle = COLORS.axis;
          var tagY = ch.y + L.padT;
          ctx.fillRect(L.padL + L.plotW, tagY - 9, L.padR, 18);
          ctx.fillStyle = COLORS.txt;
          ctx.font = "11px system-ui";
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          ctx.fillText(ch.price !== null ? pfmt(ch.price) : "n/d", L.padL + L.plotW + 6, tagY);
        }
        ctx.fillStyle = COLORS.axis;
        var label = C.formatTime(ch.time, state.tz, true);
        var tw = Math.max(96, ctx.measureText(label).width + 16);
        var tagX = Math.min(L.padL + L.plotW - tw, Math.max(L.padL, L.padL + ch.x - tw / 2));
        ctx.fillRect(tagX, L.padT + L.mainH + 3, tw, 18);
        ctx.fillStyle = COLORS.txt;
        ctx.textAlign = "center";
        ctx.fillText(label, tagX + tw / 2, L.padT + L.mainH + 12);
        ctx.restore();
        var hit = nearTrade(ch.x + L.padL, ch.y === null ? null : ch.y + L.padT);
        var session = ch.session ? " · sessione " + ch.session : " · fuori sessione";
        var html = "<strong>" + C.formatTime(ch.time, state.tz, true) + " · " + tzLabel() + "</strong>" +
          "<br>prezzo " + pfmt(ch.price) + " · chiusura " + pfmt(ch.close) +
          "<br>apertura " + pfmt(candles[ch.index].o) + " · max " + pfmt(candles[ch.index].h) +
          " · min " + pfmt(candles[ch.index].l) +
          "<br>volume " + (candles[ch.index].v === null ? "non disponibile" : nf(candles[ch.index].v, 0)) +
          session;
        if (hit) {
          html += "<br><strong>operazione paper " + (hit.trade.pnl >= 0 ? "in attivo" : "in perdita") +
            ": " + (hit.trade.pnl >= 0 ? "+" : "") + euro(hit.trade.pnl) + "</strong>" +
            "<br>chiusa il " + C.formatTime(hit.trade.closeDate, state.tz, true);
        }
        tip.innerHTML = html;
        tip.style.display = "block";
        var wrapW = wrap.clientWidth;
        var tipX = state.hover.x + 16;
        if (tipX + 240 > wrapW) tipX = Math.max(4, state.hover.x - 250);
        tip.style.left = tipX + "px";
        tip.style.top = Math.max(4, state.hover.y - 20) + "px";
        cross.textContent = "Mirino: " + C.formatTime(ch.time, state.tz, true) +
          " · prezzo sotto il cursore " + pfmt(ch.price) +
          " · chiusura " + pfmt(ch.close) + " · " + tzLabel() +
          (ch.session ? " · sessione " + ch.session : " · fuori sessione");
        if (state.symbol) {
          meta.textContent = feedLine(p);
        }
      }
    }

    // Feed banner inside the chart when the feed changed.
    if (state.banners.length) {
      ctx.fillStyle = COLORS.warn;
      ctx.font = "12px system-ui";
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillText(state.banners[state.banners.length - 1], L.W - L.padR, L.padT + 6);
    }

    maybeLegend(view.count);
    finishDraw(started);
  }

  function finishDraw(started) {
    var ended = (window.performance && performance.now) ? performance.now() : Date.now();
    state.lastMs = Math.max(0.1, ended - started);
    state.frames += 1;
    if (state.frames % 10 === 0) lamp();
  }

  function lamp() {
    var f = document.getElementById("web-fps");
    if (f && state.lastMs > 0) {
      f.textContent = "Disegno: " + nf(state.lastMs, 1) + " ms → " +
        Math.round(1000 / state.lastMs) + " fps · " + nf(state.view ? state.view.count : 0, 0) +
        " candele visibili";
    }
  }

  function feedLine(p) {
    var gap = "";
    if (p.gap && p.gap.available && p.gap.gap_points !== null) {
      gap = " · scarto " + nf(p.gap.gap_points, 2) + " pt (" + nf(p.gap.gap_pct_of_market, 4) + "%)";
      if (p.gap.over_threshold) gap += " — OLTRE SOGLIA " + nf(p.gap.threshold_pct, 2) + "%";
    }
    return (p.header || ((state.symbol || "") + " · " + (p.feed_label || "prezzo di mercato"))) +
      " · dato: " + (p.data_at || "n/d") + " · età " + (p.age_label || "n/d") + gap +
      " · ora mostrata: " + tzLabel();
  }

  function legendHtml(visible) {
    var p = state.payload || {};
    var openHere = openPositions().filter(function (pos) { return pos.symbol === state.symbol; });
    var closed = closedTrades().filter(function (tr) { return tr.symbol === state.symbol; });
    function chip(color, text) {
      return '<span class="chip"><i style="background:' + color + '"></i>' + text + "</span>";
    }
    var spans = [];
    if (cb20 && cb20.checked) spans.push(chip(COLORS.sma20, "SMA 20 · giallo"));
    if (cb50 && cb50.checked) spans.push(chip(COLORS.sma50, "SMA 50 · blu"));
    if (cb200 && cb200.checked) spans.push(chip(COLORS.sma200, "SMA 200 · viola"));
    if (cbRsi && cbRsi.checked) spans.push(chip(COLORS.rsi, "RSI 14 · verde, pannello basso"));
    spans.push(chip("#8b949e", "volume · verde/rosso"));
    spans.push(chip(C.SESSIONS[0].color.replace("0.10", "0.55"), "Londra 08:00–16:30 UTC"));
    spans.push(chip(C.SESSIONS[1].color.replace("0.10", "0.55"), "New York 13:30–20:00 UTC"));
    var tradeTxt = openHere.length
      ? "Operazioni paper: " + openHere.length + " aperta (" +
        openHere.map(function (pos) {
          return pos.symbol + " ingresso " + pfmt(pos.entry) + ", rischio " + euro(pos.euro_risk);
        }).join("; ") + ")"
      : "Operazioni paper: nessuna aperta su questo strumento";
    tradeTxt += " · " + closed.length + " chiuse disegnate (segno sulla candela di uscita)";
    var fps = "Disegno: " + nf(state.lastMs, 1) + " ms → " + Math.round(1000 / state.lastMs) +
      " fps · " + nf(visible, 0) + " candele visibili su " + nf(state.candles.length, 0) +
      " nel periodo · serie: " + (p.series_note || p.source || "n/d");
    return spans.join("") +
      '<p class="muted">' + tradeTxt + "</p>" +
      '<p class="muted">Fuso: <strong>' + tzLabel() + "</strong> — le sessioni sono orari fissi UTC dichiarati (non seguono l'ora legale).</p>" +
      '<p class="muted" id="web-fps">' + fps + "</p>";
  }

  function maybeLegend(visible) {
    var key = [state.symbol, state.tf, state.tz,
      cb20 && cb20.checked, cb50 && cb50.checked, cb200 && cb200.checked,
      cbRsi && cbRsi.checked, visible, state.candles.length,
      (state.payload || {}).feed_label, openPositions().length].join("|");
    if (state.legendKey === key) return;
    state.legendKey = key;
    legend.innerHTML = legendHtml(visible);
  }

  function openPositions() {
    var list = (state.bundle || {}).open_positions || [];
    return list.filter(function (pos) { return pos && pos.symbol && isFinite(pos.entry); });
  }

  function closedTrades() {
    var rows = ((state.bundle || {}).results || {}).rows || [];
    var out = [];
    rows.forEach(function (r) {
      if (!r || r.outcome === "aperta") return;
      if (r.close_date === null || r.close_date === undefined) return;
      if (r.pnl_abs === null || r.pnl_abs === undefined) return;
      out.push({
        symbol: r.symbol, closeDate: r.close_date, pnl: +r.pnl_abs,
        closeRate: (r.close_rate === null || r.close_rate === undefined) ? null : +r.close_rate,
        outcome: r.outcome || "esito non dichiarato"
      });
    });
    return out;
  }

  function nearTrade(x, y) {
    if (x === null || y === null) return null;
    var found = null;
    state.tradeHits.forEach(function (hit) {
      if (Math.abs(hit.x - x) <= 10 && Math.abs(hit.y - y) <= 10) found = hit;
    });
    return found;
  }

  function setSymbolOptions() {
    var charts = (state.bundle || {}).charts || {};
    var syms = Object.keys(charts);
    symSel.innerHTML = syms.map(function (s) {
      return '<option value="' + s + '">' + s + "</option>";
    }).join("");
    if (syms.indexOf("BTC/USD") >= 0) symSel.value = "BTC/USD";
    else if (syms.length) symSel.value = syms[0];
    tfSel.innerHTML = TF_LIST.map(function (tf) {
      return '<option value="' + tf + '">' + tf + "</option>";
    }).join("");
    tfSel.value = "1h";
    tzSel.innerHTML = C.ZONES.map(function (z) {
      return '<option value="' + z.id + '">' + z.label + " (" + z.id + ")</option>";
    }).join("");
    tzSel.value = state.tz;
  }

  function applySelection() {
    state.symbol = symSel.value || "BTC/USD";
    state.tf = tfSel.value || "1h";
    state.tz = tzSel.value || "Europe/Rome";
    selectPayload();
  }

  function resetView() {
    var L = layout();
    state.view = C.fitView(state.candles.length, defaultCount(state.candles.length, L.plotW));
    state.hover = null;
    tip.style.display = "none";
    draw();
  }

  function clampHover(x, y) {
    var L = layout();
    return {
      x: x, y: y, inside: x >= L.padL && x <= L.padL + L.plotW &&
        y >= L.padT && y <= L.padT + L.mainH
    };
  }

  function zoomAt(factor, clientX) {
    var L = layout();
    var rect = canvas.getBoundingClientRect();
    var ratio = C.clamp((clientX - rect.left - L.padL) / L.plotW, 0, 1);
    state.view = C.zoomView(state.view, factor, ratio, state.candles.length, 20);
    draw();
  }

  // Pointer: drag to pan, pinch to zoom, hover for the crosshair.
  canvas.addEventListener("pointerdown", function (e) {
    rectCache = canvas.getBoundingClientRect();
    state.pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    canvas.setPointerCapture(e.pointerId);
    var ids = Object.keys(state.pointers);
    if (ids.length === 2) {
      var a = state.pointers[ids[0]], b = state.pointers[ids[1]];
      state.pinch = {
        dist: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
        view: { start: state.view.start, count: state.view.count },
        mid: (a.x + b.x) / 2
      };
      state.dragging = false;
    } else {
      state.dragging = true;
      state.dragX = e.clientX;
      state.dragView = { start: state.view.start, count: state.view.count };
    }
    e.preventDefault();
  });
  var rectCache = null;
  canvas.addEventListener("pointermove", function (e) {
    var rect = rectCache || canvas.getBoundingClientRect();
    var L = layout();
    var x = e.clientX - rect.left, y = e.clientY - rect.top;
    state.pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    var ids = Object.keys(state.pointers);
    if (ids.length >= 2 && state.pinch) {
      var a = state.pointers[ids[0]], b = state.pointers[ids[1]];
      var dist = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
      var factor = dist / Math.max(1, state.pinch.dist);
      var ratio = C.clamp((state.pinch.mid - rect.left - L.padL) / L.plotW, 0, 1);
      state.view = C.zoomView(state.pinch.view, factor, ratio, state.candles.length, 20);
      draw();
      e.preventDefault();
      return;
    }
    if (state.dragging && state.dragView) {
      var step = L.plotW / state.dragView.count;
      var delta = Math.round((state.dragX - e.clientX) / step);
      state.view = C.clampView({ start: state.dragView.start + delta,
                                 count: state.dragView.count },
                               state.candles.length, 20);
      draw();
      return;
    }
    state.hover = clampHover(x, y);
    draw();
  });
  function endPointer(e) {
    delete state.pointers[e.pointerId];
    if (Object.keys(state.pointers).length < 2) state.pinch = null;
    if (!Object.keys(state.pointers).length) {
      state.dragging = false;
      state.dragView = null;
    }
  }
  canvas.addEventListener("pointerup", endPointer);
  canvas.addEventListener("pointercancel", endPointer);
  canvas.addEventListener("pointerleave", function (e) {
    endPointer(e);
    state.hover = null;
    tip.style.display = "none";
    draw();
  });
  canvas.addEventListener("wheel", function (e) {
    e.preventDefault();
    zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX);
  }, { passive: false });
  canvas.addEventListener("dblclick", resetView);
  canvas.setAttribute("tabindex", "0");
  canvas.addEventListener("keydown", function (e) {
    var step = Math.max(1, Math.round(state.view.count / 10));
    if (e.key === "ArrowLeft") { state.view = C.panView(state.view, -step, state.candles.length); }
    else if (e.key === "ArrowRight") { state.view = C.panView(state.view, step, state.candles.length); }
    else if (e.key === "+" || e.key === "=") { state.view = C.zoomView(state.view, 1.25, 0.5, state.candles.length, 20); }
    else if (e.key === "-") { state.view = C.zoomView(state.view, 0.8, 0.5, state.candles.length, 20); }
    else if (e.key === "0") { resetView(); return; }
    else { return; }
    draw();
    e.preventDefault();
  });

  [cb20, cb50, cb200, cbRsi].forEach(function (box) {
    if (box) box.addEventListener("change", draw);
  });
  if (resetBtn) resetBtn.addEventListener("click", resetView);
  symSel.addEventListener("change", applySelection);
  tfSel.addEventListener("change", applySelection);
  tzSel.addEventListener("change", applySelection);

  var resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(draw, 120);
  });
  if (window.ResizeObserver) {
    new ResizeObserver(function () { draw(); }).observe(wrap);
  }

  function done(bundle) {
    if (!bundle) {
      meta.textContent = "DATO NON DISPONIBILE: web-data.json non leggibile. Nessun prezzo inventato.";
      return;
    }
    state.bundle = bundle;
    state.bundleStale = !!bundle.stale;
    state.banners = state.bundleStale ? ["FILE DATI OLTRE 24 ORE: livelli non mostrati"] : [];
    setSymbolOptions();
    applySelection();
    if (state.bundleStale) {
      meta.textContent = "FILE DATI OLTRE 24 ORE: il grafico mostra le candele reali, l'età è scritta sopra.";
    }
  }

  function loadBundle() {
    if (window.fetch) {
      fetch(DATA_URL).then(function (r) { return r.ok ? r.json() : null; })
        .then(done).catch(function () { done(null); });
    } else {
      done(null);
    }
  }

  // Test and measurement hook: same draw path as the user sees.
  window.NOTTRA_CHART = {
    select: function (symbol, tf, tz) {
      if (symbol && symSel) symSel.value = symbol;
      if (tf && tfSel) tfSel.value = tf;
      if (tz && tzSel) tzSel.value = tz;
      applySelection();
    },
    setViewAll: function () {
      state.view = { start: 0, count: state.candles.length };
      draw();
    },
    reset: resetView,
    draw: draw,
    stats: function () {
      return {
        fps: state.lastMs > 0 ? Math.round(1000 / state.lastMs) : null,
        ms: Math.round(state.lastMs * 10) / 10,
        visible: state.view ? state.view.count : 0,
        total: state.candles.length,
        symbol: state.symbol, tf: state.tf, tz: state.tz,
        tradesOpen: openPositions().length,
        tradesClosed: closedTrades().length,
        markersDrawn: state.tradeHits.length,
        firstMarker: state.tradeHits.length ? { x: state.tradeHits[0].x, y: state.tradeHits[0].y } : null,
        feed: (state.payload || {}).feed_label || ""
      };
    }
  };

  loadBundle();
})();
