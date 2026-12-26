// A drawing in memory, and everything that changes it. Knows nothing about the page.
// drawing: { size, fps, palette: ["#rrggbb"], frames: [Uint8Array], current }
// A frame holds one palette number per cell, row by row; 0 is transparent and 1 is palette[0].

export const MAX_FRAMES = 200;
export const MAX_COLORS = 255;
const UNDO_STEPS = 100;
const UNDO_BYTES = 32_000_000;

export function newDrawing(size) {
  return { size, fps: 8, palette: [], frames: [new Uint8Array(size * size)], current: 0 };
}

export function fromJSON(doc) {
  const frames = doc.frames.map((rows) => {
    const hex = rows.join("");
    return Uint8Array.from({ length: hex.length / 2 }, (_, i) => parseInt(hex.slice(i * 2, i * 2 + 2), 16));
  });
  return { size: doc.width, fps: doc.fps, palette: doc.palette.map((c) => c.toLowerCase()), frames, current: 0 };
}

export function usedColors(drawing) {
  const used = new Set();
  for (const frame of drawing.frames) for (const c of frame) used.add(c);
  used.delete(0);
  return [...used].sort((a, b) => a - b);
}

export function toJSON(drawing) {
  const { size, fps } = drawing;
  const used = usedColors(drawing);
  const hex = new Array(MAX_COLORS + 1).fill("00");
  used.forEach((c, i) => { hex[c] = (i + 1).toString(16).padStart(2, "0"); });
  const row = (frame, y) => Array.from(frame.subarray(y * size, (y + 1) * size), (c) => hex[c]).join("");
  return {
    format: "animated-fetch-drawing", version: 1, width: size, height: size, fps,
    palette: used.map((c) => drawing.palette[c - 1]),
    frames: drawing.frames.map((frame) => Array.from({ length: size }, (_, y) => row(frame, y))),
  };
}

/** The palette number for a color, adding it if needed; -1 when all 255 are in use. */
export function colorIndex(drawing, color) {
  const { palette } = drawing;
  color = color.toLowerCase();
  const known = palette.indexOf(color);
  if (known >= 0) return known + 1;
  if (palette.length < MAX_COLORS) return palette.push(color);
  const used = new Set(usedColors(drawing));
  const free = palette.findIndex((_, i) => !used.has(i + 1));
  if (free < 0) return -1;
  palette[free] = color;
  return free + 1;
}

// ---- drawing on one frame ----

function set(frame, w, x, y, c) {
  if (x >= 0 && y >= 0 && x < w && y < w) frame[y * w + x] = c;
}

export function line(frame, w, x0, y0, x1, y1, c) {
  const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  let error = dx + dy;
  for (;;) {
    set(frame, w, x0, y0, c);
    if (x0 === x1 && y0 === y1) return;
    const twice = 2 * error;
    if (twice >= dy) { error += dy; x0 += sx; }
    if (twice <= dx) { error += dx; y0 += sy; }
  }
}

/** Paint the cells of a box that are inside(x, y); without `filled`, only those on its edge. */
function shape(frame, w, x0, y0, x1, y1, c, filled, inside) {
  for (let y = Math.max(0, y0); y <= Math.min(w - 1, y1); y++) {
    for (let x = Math.max(0, x0); x <= Math.min(w - 1, x1); x++) {
      if (!inside(x, y)) continue;
      if (filled || !inside(x - 1, y) || !inside(x + 1, y) || !inside(x, y - 1) || !inside(x, y + 1)) {
        frame[y * w + x] = c;
      }
    }
  }
}

export function rect(frame, w, xa, ya, xb, yb, c, filled) {
  const x0 = Math.min(xa, xb), x1 = Math.max(xa, xb), y0 = Math.min(ya, yb), y1 = Math.max(ya, yb);
  shape(frame, w, x0, y0, x1, y1, c, filled, (x, y) => x >= x0 && x <= x1 && y >= y0 && y <= y1);
}

export function ellipse(frame, w, xa, ya, xb, yb, c, filled) {
  const x0 = Math.min(xa, xb), x1 = Math.max(xa, xb), y0 = Math.min(ya, yb), y1 = Math.max(ya, yb);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, rx = (x1 - x0 + 1) / 2, ry = (y1 - y0 + 1) / 2;
  shape(frame, w, x0, y0, x1, y1, c, filled, (x, y) => ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1);
}

export function fill(frame, w, x, y, c) {
  if (x < 0 || y < 0 || x >= w || y >= w) return;
  const from = frame[y * w + x];
  if (from === c) return;
  const todo = [y * w + x];
  while (todo.length) {
    const i = todo.pop();
    if (frame[i] !== from) continue;
    frame[i] = c;
    if (i % w > 0) todo.push(i - 1);
    if (i % w < w - 1) todo.push(i + 1);
    if (i >= w) todo.push(i - w);
    if (i < w * (w - 1)) todo.push(i + w);
  }
}

// ---- frames ----

function insert(drawing, at, frame) {
  if (drawing.frames.length >= MAX_FRAMES) return false;
  drawing.frames.splice(at + 1, 0, frame);
  drawing.current = at + 1;
  return true;
}

export const addFrame = (drawing, at) => insert(drawing, at, new Uint8Array(drawing.size ** 2));
export const copyFrame = (drawing, at) => insert(drawing, at, drawing.frames[at].slice());

export function moveFrame(drawing, from, to) {
  if (to < 0 || to >= drawing.frames.length) return;
  drawing.frames.splice(to, 0, ...drawing.frames.splice(from, 1));
  drawing.current = to;
}

export function deleteFrame(drawing, at) {
  drawing.frames.splice(at, 1);
  if (!drawing.frames.length) drawing.frames.push(new Uint8Array(drawing.size ** 2));
  drawing.current = Math.min(at, drawing.frames.length - 1);
}

// ---- undo ----

const copy = ({ size, fps, palette, frames, current }) =>
  ({ size, fps, palette: [...palette], frames: frames.map((f) => f.slice()), current });
const bytes = (state) => state.frames.length * state.size ** 2;

export class History {
  past = [];
  future = [];

  /** Call before a change. */
  push(drawing) {
    this.past.push(copy(drawing));
    this.future = [];
    let total = this.past.reduce((sum, state) => sum + bytes(state), 0);
    while (this.past.length > UNDO_STEPS || (total > UNDO_BYTES && this.past.length > 1)) {
      total -= bytes(this.past.shift());
    }
  }

  /** Forget the last push, when nothing changed after all. */
  drop() { this.past.pop(); }

  undo(drawing) { return this.#swap(drawing, this.past, this.future); }
  redo(drawing) { return this.#swap(drawing, this.future, this.past); }

  #swap(drawing, from, to) {
    if (!from.length) return false;
    to.push(copy(drawing));
    Object.assign(drawing, from.pop());
    return true;
  }
}

// ---- terminal preview ----

/** Which cells each output pixel covers along one axis. */
function cover(cells, pixels) {
  if (pixels >= cells) {
    return Array.from({ length: pixels }, (_, i) => [Math.floor(((2 * i + 1) * cells) / (2 * pixels))]);
  }
  const owned = Array.from({ length: pixels }, () => []);
  for (let c = 0; c < cells; c++) owned[Math.floor(((2 * c + 1) * pixels) / (2 * cells))].push(c);
  return owned;
}

/** How many cells use each palette number, over the whole drawing. */
export function countUses(drawing) {
  const uses = new Uint32Array(MAX_COLORS + 1);
  for (const frame of drawing.frames) for (const c of frame) uses[c]++;
  return uses;
}

/**
 * Shrinking keeps the rarest color, so thin lines stay visible.
 * Same rule as reduce_frame in scenes/drawing.py; tests/reduce_cases.json checks both.
 */
export function reduceFrame(frame, w, h, pw, ph, uses = countUses({ frames: [frame] })) {
  const out = new Uint8Array(pw * ph), columns = cover(w, pw), rows = cover(h, ph);
  for (let j = 0; j < ph; j++) {
    for (let i = 0; i < pw; i++) {
      let best = 0;
      for (const y of rows[j]) {
        for (const x of columns[i]) {
          const c = frame[y * w + x];
          if (c && (!best || uses[c] < uses[best] || (uses[c] === uses[best] && c < best))) best = c;
        }
      }
      out[j * pw + i] = best;
    }
  }
  return out;
}
