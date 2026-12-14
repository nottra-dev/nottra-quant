/* Block 44: pure chart math. No DOM, no canvas, no network.
 * The page inlines this file; tests/chart_core.test.mjs runs it in Node.
 * Every function ignores null/NaN values instead of drawing invented data.
 */
(function () {
  "use strict";

  // Declared fixed UTC windows. They do not follow local summer time:
  // the page says so in clear words, once.
  var SESSIONS = [
    { name: "Londra", start: 8 * 60, end: 16 * 60 + 30, color: "rgba(88,166,255,0.10)" },
    { name: "New York", start: 13 * 60 + 30, end: 20 * 60, color: "rgba(227,179,65,0.10)" }
  ];

  var ZONES = [
    { id: "UTC", label: "UTC" },
    { id: "America/New_York", label: "New York" },
    { id: "Europe/Rome", label: "Roma" }
  ];

  function clamp(n, min, max) {
    if (!isFinite(n)) return min;
    return Math.max(min, Math.min(max, n));
  }

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function utcParts(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return null;
    return { y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate(),
             h: d.getUTCHours(), min: d.getUTCMinutes(), weekday: d.getUTCDay(),
             minutes: d.getUTCHours() * 60 + d.getUTCMinutes() };
  }

  function zoneParts(iso, tz) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return null;
    var zone = tz || "UTC";
    try {
      var f = new Intl.DateTimeFormat("en-GB", {
        timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", hourCycle: "h23"
      });
      var p = {};
      f.formatToParts(d).forEach(function (part) {
        if (part.type !== "literal") p[part.type] = part.value;
      });
      return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour, min: +p.minute };
    } catch (err) {
      return utcParts(iso);
    }
  }

  function formatTime(iso, tz, withDate) {
    var p = zoneParts(iso, tz);
    if (!p) return "n/d";
    var t = pad2(p.h) + ":" + pad2(p.min);
    return withDate ? pad2(p.d) + "/" + pad2(p.m) + " " + t : t;
  }

  function formatDay(iso, tz) {
    var p = zoneParts(iso, tz);
    return p ? pad2(p.d) + "/" + pad2(p.m) : "n/d";
  }

  function sessionAt(iso) {
    var p = utcParts(iso);
    if (!p) return [];
    return SESSIONS.filter(function (s) {
      return p.minutes >= s.start && p.minutes < s.end;
    }).map(function (s) { return s.name; });
  }

  function fitView(total, maxCount) {
    total = Math.max(0, total | 0);
    maxCount = Math.max(1, maxCount | 0);
    var count = Math.min(total, maxCount);
    return { start: Math.max(0, total - count), count: count };
  }

  function clampView(view, total, minCount) {
    total = Math.max(0, total | 0);
    if (!total) return { start: 0, count: 0 };
    minCount = Math.max(5, Math.min(total, minCount | 0 || 30));
    var count = clamp(view && view.count ? Math.round(view.count) : minCount, minCount, total);
    var start = clamp(view && view.start ? Math.round(view.start) : 0, 0, total - count);
    return { start: start, count: count };
  }

  function panView(view, delta, total) {
    var next = { start: view.start + delta, count: view.count };
    return clampView(next, total, view.count);
  }

  function zoomView(view, factor, anchorRatio, total, minCount) {
    total = Math.max(0, total | 0);
    if (!total) return { start: 0, count: 0 };
    minCount = Math.max(5, Math.min(total, minCount | 0 || 20));
    var ratio = clamp(anchorRatio == null ? 0.5 : anchorRatio, 0, 1);
    var anchor = view.start + ratio * Math.max(1, view.count);
    var count = clamp(Math.round(view.count / (factor || 1)), minCount, total);
    var start = clamp(Math.round(anchor - ratio * count), 0, total - count);
    return { start: start, count: count };
  }

  function stepFor(view, plotWidth) {
    if (!(plotWidth > 0) || !view || !view.count) return 0;
    return plotWidth / view.count;
  }

  function xForIndex(i, view, plotWidth) {
    var step = stepFor(view, plotWidth);
    if (!step) return null;
    return (i - view.start + 0.5) * step;
  }

  function indexForX(x, view, plotWidth) {
    var step = stepFor(view, plotWidth);
    if (!step) return null;
    var raw = view.start + Math.floor(x / step);
    return clamp(raw, view.start, view.start + view.count - 1);
  }

  function priceBounds(candles, start, end, extras) {
    var lo = Infinity, hi = -Infinity;
    var list = candles || [];
    start = Math.max(0, start | 0);
    end = Math.min(list.length, end == null ? list.length : end | 0);
    for (var i = start; i < end; i++) {
      var c = list[i] || {};
      [c.l, c.h, c.o, c.c].forEach(function (v) {
        if (v === null || v === undefined || !isFinite(v)) return;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      });
    }
    (extras || []).forEach(function (v) {
      if (v === null || v === undefined || !isFinite(v)) return;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    });
    if (!isFinite(lo) || !isFinite(hi)) return { lo: 0, hi: 1, empty: true };
    if (hi === lo) {
      var pad = Math.max(Math.abs(hi) * 0.001, 1e-9);
      lo -= pad; hi += pad;
    }
    return { lo: lo, hi: hi, empty: false };
  }

  function yForPrice(price, bounds, height) {
    if (price === null || price === undefined || !isFinite(price)) return null;
    if (!bounds || !(height > 0) || !(bounds.hi > bounds.lo)) return null;
    return (bounds.hi - price) / (bounds.hi - bounds.lo) * height;
  }

  function priceForY(y, bounds, height) {
    if (!bounds || !(height > 0) || !(bounds.hi > bounds.lo) || !isFinite(y)) return null;
    var ratio = clamp(y / height, 0, 1);
    return bounds.hi - ratio * (bounds.hi - bounds.lo);
  }

  function sma(values, period) {
    var out = [], sum = 0, valid = 0;
    period = Math.max(1, period | 0);
    for (var i = 0; i < values.length; i++) {
      var v = values[i];
      if (v === null || v === undefined || !isFinite(v)) {
        out.push(null);
        sum = 0; valid = 0;
        continue;
      }
      sum += v; valid += 1;
      if (i >= period) {
        var old = values[i - period];
        if (old === null || old === undefined || !isFinite(old)) {
          sum = v; valid = 1;
        } else {
          sum -= old; valid = period;
        }
      }
      out.push(i >= period - 1 && valid === period ? sum / period : null);
    }
    return out;
  }

  function rsi(values, period) {
    period = Math.max(2, period | 0);
    var out = new Array(values.length).fill(null);
    var gain = 0, loss = 0, prev = null, warm = 0;
    for (var i = 0; i < values.length; i++) {
      var v = values[i];
      if (v === null || v === undefined || !isFinite(v)) {
        prev = null; gain = 0; loss = 0; warm = 0;
        continue;
      }
      if (prev === null) { prev = v; continue; }
      var diff = v - prev;
      prev = v;
      if (warm < period) {
        gain += Math.max(0, diff);
        loss += Math.max(0, -diff);
        warm += 1;
        if (warm === period) {
          gain /= period; loss /= period;
          out[i] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
        }
        continue;
      }
      gain = (gain * (period - 1) + Math.max(0, diff)) / period;
      loss = (loss * (period - 1) + Math.max(0, -diff)) / period;
      out[i] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    }
    return out;
  }

  function volumeMax(candles, start, end) {
    var max = 0, list = candles || [];
    end = Math.min(list.length, end == null ? list.length : end | 0);
    for (var i = Math.max(0, start | 0); i < end; i++) {
      var v = (list[i] || {}).v;
      if (v !== null && v !== undefined && isFinite(v) && v > max) max = v;
    }
    return max;
  }

  function candleIndexAt(candles, iso) {
    var stamp = new Date(iso).getTime();
    if (isNaN(stamp) || !candles || !candles.length) return null;
    for (var i = 0; i < candles.length; i++) {
      var t = new Date(candles[i].t).getTime();
      if (!isNaN(t) && t >= stamp) return i;
    }
    return null;
  }

  function crosshair(candles, view, plotWidth, plotHeight, x, y, bounds, tz) {
    if (!candles || !candles.length || !view || !view.count) return null;
    var index = indexForX(x, view, plotWidth);
    if (index === null) return null;
    var candle = candles[index];
    if (!candle) return null;
    var price = priceForY(y, bounds, plotHeight);
    var cx = xForIndex(index, view, plotWidth);
    return {
      index: index,
      x: cx,
      y: yForPrice(candle.c, bounds, plotHeight),
      price: price,
      close: candle.c,
      time: candle.t,
      timeLabel: candle.t ? formatTime(candle.t, tz, true) : "n/d",
      session: candle.t ? sessionAt(candle.t).join(" + ") : ""
    };
  }

  function normalizeCandles(raw) {
    var out = [];
    (raw || []).forEach(function (c) {
      if (!c || !c.t) return;
      var row = { t: c.t };
      ["o", "h", "l", "c", "v"].forEach(function (k) {
        var v = c[k];
        row[k] = (v === null || v === undefined || !isFinite(v)) ? null : +v;
      });
      out.push(row);
    });
    return out;
  }

  globalThis.NottraChartCore = {
    SESSIONS: SESSIONS,
    ZONES: ZONES,
    clamp: clamp,
    utcParts: utcParts,
    zoneParts: zoneParts,
    formatTime: formatTime,
    formatDay: formatDay,
    sessionAt: sessionAt,
    fitView: fitView,
    clampView: clampView,
    panView: panView,
    zoomView: zoomView,
    xForIndex: xForIndex,
    indexForX: indexForX,
    priceBounds: priceBounds,
    yForPrice: yForPrice,
    priceForY: priceForY,
    sma: sma,
    rsi: rsi,
    volumeMax: volumeMax,
    candleIndexAt: candleIndexAt,
    crosshair: crosshair,
    normalizeCandles: normalizeCandles
  };
})();
