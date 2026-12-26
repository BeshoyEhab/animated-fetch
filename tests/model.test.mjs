// The drawing page's logic. Run by tests/test_draw_page.py, or directly with: node --test tests/model.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as m from "../animated_fetch/draw/web/model.js";

const cases = JSON.parse(readFileSync(new URL("reduce_cases.json", import.meta.url)));
const lit = (frame, w) => [...frame].flatMap((c, i) => (c ? [`${i % w},${Math.floor(i / w)}`] : []));
const grid = (...rows) => Uint8Array.from(rows.join(""), Number);

test("a new drawing has one blank frame", () => {
  const d = m.newDrawing(48);
  assert.deepEqual([d.size, d.fps, d.palette, d.frames.length, d.current], [48, 8, [], 1, 0]);
  assert.ok(d.frames[0].every((c) => c === 0) && d.frames[0].length === 48 * 48);
});

test("JSON round trip keeps the picture and drops unused colors", () => {
  const d = m.newDrawing(24);
  m.colorIndex(d, "#111111");
  const red = m.colorIndex(d, "#ff0000");
  m.line(d.frames[0], 24, 1, 2, 3, 2, red);
  m.addFrame(d, 0);
  d.fps = 5;
  const json = m.toJSON(d);
  assert.deepEqual([json.format, json.version, json.width, json.height, json.fps],
    ["animated-fetch-drawing", 1, 24, 24, 5]);
  assert.deepEqual(json.palette, ["#ff0000"]);
  assert.equal(json.frames[0][2], "00010101" + "00".repeat(20));
  assert.deepEqual(m.toJSON(m.fromJSON(json)), json);
});

test("drawing outside the grid changes nothing and does not wrap", () => {
  const f = new Uint8Array(16);
  m.line(f, 4, 3, 1, 9, 1, 1);
  assert.deepEqual(lit(f, 4), ["3,1"]);
  m.line(f, 4, -5, -5, -1, 9, 1);
  m.rect(f, 4, 5, 5, 8, 8, 1, true);
  m.ellipse(f, 4, -9, -9, -5, -5, 1, true);
  m.fill(f, 4, -1, 0, 1);
  m.fill(f, 4, 0, 4, 1);
  assert.deepEqual(lit(f, 4), ["3,1"]);
});

test("a fast diagonal stroke has no gaps", () => {
  const f = new Uint8Array(48 * 48);
  m.line(f, 48, 2, 40, 45, 3, 1);
  const cells = lit(f, 48).map((s) => s.split(",").map(Number)).sort((a, b) => a[0] - b[0]);
  assert.deepEqual([cells[0], cells.at(-1)], [[2, 40], [45, 3]]);
  for (let k = 1; k < cells.length; k++) {
    assert.ok(Math.abs(cells[k][0] - cells[k - 1][0]) <= 1 && Math.abs(cells[k][1] - cells[k - 1][1]) <= 1);
  }
});

test("shapes work in every drag direction, outlined and filled", () => {
  const outline = grid("1111", "1001", "1001", "1111");
  for (const [a, b, c, d] of [[0, 0, 3, 3], [3, 3, 0, 0], [3, 0, 0, 3]]) {
    const f = new Uint8Array(16);
    m.rect(f, 4, a, b, c, d, 1, false);
    assert.deepEqual(f, outline);
  }
  const full = new Uint8Array(16);
  m.rect(full, 4, 3, 3, 0, 0, 1, true);
  assert.ok(full.every((c) => c === 1));
  const round = new Uint8Array(25);
  m.ellipse(round, 5, 4, 4, 0, 0, 1, true);
  assert.deepEqual(round, grid("01110", "11111", "11111", "11111", "01110"));
  const ring = new Uint8Array(25);
  m.ellipse(ring, 5, 0, 0, 4, 4, 1, false);
  assert.deepEqual(ring, grid("01110", "10001", "10001", "10001", "01110"));
  const dot = new Uint8Array(25);
  m.ellipse(dot, 5, 2, 2, 2, 2, 1, false);
  assert.deepEqual(lit(dot, 5), ["2,2"]);
});

test("fill stops at edges and handles the largest grid", () => {
  const f = grid("0010", "0010", "1110", "0000");
  m.fill(f, 4, 0, 0, 2);
  assert.deepEqual(f, grid("2210", "2210", "1110", "0000"));
  m.fill(f, 4, 0, 0, 2);
  assert.deepEqual(f, grid("2210", "2210", "1110", "0000"));
  const big = new Uint8Array(96 * 96);
  m.fill(big, 96, 50, 50, 3);
  assert.ok(big.every((c) => c === 3));
});

test("at most 255 colors, and unused ones are replaced", () => {
  const d = m.newDrawing(24);
  const color = (k) => `#0000${k.toString(16).padStart(2, "0")}`;
  for (let k = 0; k < 255; k++) d.frames[0][k] = m.colorIndex(d, color(k));
  assert.equal(m.colorIndex(d, color(7)), 8);
  assert.equal(m.colorIndex(d, color(7).toUpperCase()), 8);
  assert.equal(m.colorIndex(d, "#ffffff"), -1);
  d.frames[0][3] = 0;
  assert.equal(m.colorIndex(d, "#ffffff"), 4);
  assert.deepEqual([d.palette.length, d.palette[3]], [255, "#ffffff"]);
});

test("adding, copying, moving and deleting frames", () => {
  const d = m.newDrawing(24);
  d.frames[0][0] = 1;
  m.copyFrame(d, 0);
  assert.deepEqual([d.current, d.frames.length, d.frames[1][0]], [1, 2, 1]);
  d.frames[1][0] = 2;
  assert.equal(d.frames[0][0], 1);
  m.addFrame(d, 0);
  assert.deepEqual([d.current, d.frames.map((f) => f[0])], [1, [1, 0, 2]]);
  m.moveFrame(d, 2, 0);
  assert.deepEqual([d.current, d.frames.map((f) => f[0])], [0, [2, 1, 0]]);
  m.moveFrame(d, 0, -1);
  m.moveFrame(d, 2, 3);
  assert.deepEqual(d.frames.map((f) => f[0]), [2, 1, 0]);
  m.deleteFrame(d, 2);
  assert.deepEqual([d.current, d.frames.map((f) => f[0])], [1, [2, 1]]);
  m.deleteFrame(d, 0);
  m.deleteFrame(d, 0);
  assert.deepEqual([d.current, d.frames.map((f) => f[0])], [0, [0]]);
});

test("a 201st frame is refused", () => {
  const d = m.newDrawing(24);
  while (d.frames.length < 200) assert.ok(m.addFrame(d, 0));
  d.current = 5;
  assert.equal(m.addFrame(d, 5), false);
  assert.equal(m.copyFrame(d, 5), false);
  assert.deepEqual([d.frames.length, d.current], [200, 5]);
});

test("undo and redo restore pixels, frames, order, colors, speed and position", () => {
  const d = m.newDrawing(24);
  const h = new m.History();
  const states = [JSON.stringify([m.toJSON(d), d.current])];
  const step = (change) => {
    h.push(d);
    change();
    states.push(JSON.stringify([m.toJSON(d), d.current]));
  };
  step(() => m.line(d.frames[0], 24, 0, 0, 5, 5, m.colorIndex(d, "#ff0000")));
  step(() => m.copyFrame(d, 0));
  step(() => m.line(d.frames[1], 24, 5, 0, 0, 5, m.colorIndex(d, "#00ff00")));
  step(() => m.moveFrame(d, 1, 0));
  step(() => { d.fps = 3; });
  step(() => m.deleteFrame(d, 0));
  const now = () => JSON.stringify([m.toJSON(d), d.current]);
  for (let k = states.length - 2; k >= 0; k--) { assert.ok(h.undo(d)); assert.equal(now(), states[k]); }
  assert.equal(h.undo(d), false);
  for (let k = 1; k < states.length; k++) { assert.ok(h.redo(d)); assert.equal(now(), states[k]); }
  assert.equal(h.redo(d), false);
  h.undo(d);
  h.push(d);
  assert.equal(h.redo(d), false);
});

test("countUses covers every frame", () => {
  const d = m.newDrawing(24);
  d.palette = ["#111111", "#222222"];
  m.line(d.frames[0], 24, 0, 0, 3, 0, 1);
  m.copyFrame(d, 0);
  m.line(d.frames[1], 24, 0, 1, 1, 1, 2);
  assert.deepEqual([...m.countUses(d)].slice(1, 4), [8, 2, 0]);
});

test("undo history is limited", () => {
  const small = m.newDrawing(24), h = new m.History();
  for (let k = 0; k < 150; k++) h.push(small);
  let steps = 0;
  while (h.undo(small)) steps++;
  assert.equal(steps, 100);
  const large = m.newDrawing(96), g = new m.History();
  while (large.frames.length < 200) m.addFrame(large, 0);
  for (let k = 0; k < 40; k++) g.push(large);
  steps = 0;
  while (g.undo(large)) steps++;
  assert.equal(steps, Math.floor(32_000_000 / (96 * 96 * 200)));
});

for (const c of cases) {
  test(`reduceFrame: ${c.name}`, () => {
    assert.deepEqual([...m.reduceFrame(Uint8Array.from(c.frame), c.w, c.h, c.pw, c.ph, c.uses)], c.expected);
  });
}
