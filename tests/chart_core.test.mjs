// Block 44: tests for nottra_quant/chart_core.js. No DOM, no network.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = readFileSync(path.join(here, "..", "nottra_quant", "chart_core.js"), "utf8");
new Function(source)();
const C = globalThis.NottraChartCore;

let passed = 0;
const failures = [];
function ok(name, condition) {
  if (condition) { passed += 1; } else { failures.push(name); }
}
function near(a, b, eps = 1e-9) {
  return Math.abs(a - b) <= eps;
}

const candles = [];
for (let i = 0; i < 100; i++) {
  candles.push({
    t: new Date(Date.UTC(2026, 11, 14, 10, 0, 0) + i * 3600000).toISOString(),
    o: 100 + i, h: 102 + i, l: 99 + i, c: 101 + i, v: 10 + i
  });
}

// 1. index <-> pixel roundtrip
const view = { start: 40, count: 10 };
ok("xForIndex mid", near(C.xForIndex(45, view, 500), 275));
ok("indexForX mid", C.indexForX(275, view, 500) === 45);
ok("indexForX clamps low", C.indexForX(-50, view, 500) === 40);
ok("indexForX clamps high", C.indexForX(9999, view, 500) === 49);
ok("xForIndex empty view is null", C.xForIndex(0, { start: 0, count: 0 }, 500) === null);

// 2. price <-> pixel roundtrip
const bounds = C.priceBounds(candles, 0, candles.length, []);
ok("bounds low", bounds.lo === 99);
ok("bounds high", bounds.hi === 201);
ok("yForPrice top", near(C.yForPrice(bounds.hi, bounds, 400), 0));
ok("yForPrice bottom", near(C.yForPrice(bounds.lo, bounds, 400), 400));
ok("priceForY roundtrip", near(C.priceForY(C.yForPrice(150, bounds, 400), bounds, 400), 150, 1e-6));
ok("yForPrice null is null", C.yForPrice(null, bounds, 400) === null);

// 3. time zones: 17:00 UTC is 18:00 Rome and 12:00 New York in December
const iso = "2026-12-14T17:00:00+00:00";
ok("utc hour", C.zoneParts(iso, "UTC").h === 17);
ok("rome hour", C.zoneParts(iso, "Europe/Rome").h === 18);
ok("new york hour", C.zoneParts(iso, "America/New_York").h === 12);
ok("format UTC", C.formatTime(iso, "UTC", false) === "17:00");
ok("format Rome", C.formatTime(iso, "Europe/Rome", false) === "18:00");
ok("format New York with date", C.formatTime(iso, "America/New_York", true) === "14/12 12:00");
ok("bad date is n/d", C.formatTime("not-a-date", "UTC", false) === "n/d");

// 4. declared sessions, fixed UTC
ok("london session", C.sessionAt("2026-12-14T09:00:00Z").includes("Londra"));
ok("new york session", C.sessionAt("2026-12-14T15:00:00Z").includes("New York"));
ok("outside sessions", C.sessionAt("2026-12-14T22:00:00Z").length === 0);

// 5. crosshair: price, time and index under the cursor
const ch = C.crosshair(candles, view, 500, 400, 275, 200, bounds, "Europe/Rome");
ok("crosshair index", ch && ch.index === 45);
ok("crosshair close", ch && ch.close === 146);
// candle 45 is 2026-12-16T07:00Z: in Rome (December, UTC+1) that is 08:00
ok("crosshair time label", ch && ch.timeLabel === "16/12 08:00");
ok("crosshair session empty", ch && ch.session === "");
const empty = C.crosshair([], view, 500, 400, 10, 10, bounds, "UTC");
ok("crosshair empty is null", empty === null);

// 6. null values never break the draw
const dirty = [
  { t: "2026-12-14T10:00:00Z", o: 100, h: null, l: 99, c: null, v: null },
  { t: "2026-12-14T11:00:00Z", o: 101, h: 103, l: undefined, c: 102, v: 0 },
  { t: null, o: null, h: null, l: null, c: null, v: null }
];
const clean = C.normalizeCandles(dirty);
ok("normalize drops rows without time", clean.length === 2);
ok("normalize keeps null close", clean[0].c === null);
const dirtyBounds = C.priceBounds(dirty, 0, dirty.length, [null, undefined, 110]);
ok("dirty bounds low", dirtyBounds.lo === 99);
ok("dirty bounds high", dirtyBounds.hi === 110);
ok("empty bounds is declared", C.priceBounds([], 0, 0, []).empty === true);
ok("sma ignores nulls", C.sma([1, 2, null, 4, 5], 2).some(v => v === null));
const rsi = C.rsi([100, 101, 102, 103, 102, 101, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109], 14);
ok("rsi has value after warmup", rsi[15] !== null && rsi[15] > 0 && rsi[15] <= 100);

// 7. extreme zoom in and out
const minCount = 20;
let zin = { start: 0, count: 100 };
for (let i = 0; i < 50; i++) zin = C.zoomView(zin, 2, 0.5, 100, minCount);
ok("zoom in stops at minimum", zin.count === minCount);
let zout = { start: 40, count: 20 };
for (let i = 0; i < 50; i++) zout = C.zoomView(zout, 0.5, 0.5, 100, minCount);
ok("zoom out stops at total", zout.count === 100 && zout.start === 0);
ok("zoom out cannot go negative", zout.start === 0);
const pan = C.panView({ start: 90, count: 20 }, 50, 100);
ok("pan clamps at right edge", pan.start === 80 && pan.count === 20);
const zoomAnchor = C.zoomView({ start: 50, count: 20 }, 2, 1, 100, 10);
ok("zoom keeps right anchor", zoomAnchor.start + zoomAnchor.count === 70);

// 8. fitView on 5000 candles: last window, never beyond the series
const fit = C.fitView(5000, 200);
ok("fit view count", fit.count === 200);
ok("fit view end", fit.start === 4800);
ok("fit empty", C.fitView(0, 200).count === 0);

const total = passed + failures.length;
console.log(`chart-core: ${passed} passed, ${failures.length} failed, ${total} tests`);
if (failures.length) {
  console.error("FAILED: " + failures.join(" | "));
  process.exit(1);
}
