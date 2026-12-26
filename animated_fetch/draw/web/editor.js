// Connects the page to the drawing (model.js) and to the local server.
import * as model from "/model.js";

const $ = (id) => document.getElementById(id);
const token = new URLSearchParams(location.search).get("t") || "";
const MAX_BYTES = 8_000_000;
const SAVE_DELAY = 800;
const PREVIEW_WIDTH = 192;
const BASIC = [
  "#ffffff", "#c2c3c7", "#83769c", "#5f574f", "#1d1b26", "#ff004d", "#ff77a8", "#ffa028", "#ffec27", "#ffccaa",
  "#ab5236", "#7e2553", "#00e436", "#008751", "#1d5b3a", "#29adff", "#1c4fd8", "#1d2b53", "#b45cff", "#5ef0e0",
];

let name = "", rows = 23, revision = "none";
let drawing = null, history = new model.History();
let tool = "pencil", color = "#ffa028";
let stroke = null;                  // while the pointer is down: { from, last, before, paint }
let changes = 0, saved = 0;         // the drawing is saved when these are equal
let saving = false, timer = 0;
let conflict = null;                // the revision on disk, while someone has to choose which version to keep
const unanswered = new Set();       // fingerprints of saves that got no answer
let playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---- server ----

async function call(method, path, body, { headers = {}, seconds = 10, read = "json" } = {}) {
  let answer;
  try {
    const signal = AbortSignal.timeout(seconds * 1000);
    answer = await fetch(path, { method, body, signal, headers: { "X-Draw-Token": token, ...headers } });
    if (answer.ok) return await answer[read]();
  } catch (error) {
    const reason = error.name === "TimeoutError" ? "animated-fetch is not answering" : "animated-fetch has stopped";
    throw Object.assign(new Error(reason), { status: 0 });
  }
  const problem = await answer.json().catch(() => ({}));
  throw Object.assign(new Error(problem.error || `error ${answer.status}`),
    { status: answer.status, revision: problem.revision });
}

const fingerprint = async (text) => {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
};

const send = async (text) => {
  ({ revision } = await call("PUT", "/api/drawing", text, { headers: { "X-Revision": revision } }));
};

/** Save, knowing that an earlier save that got no answer may still have reached the disk. */
async function put(text) {
  try {
    await send(text);
  } catch (error) {
    if (error.status === 0) unanswered.add(await fingerprint(text));
    if (!unanswered.has(error.revision)) throw error;
    revision = error.revision;                  // that "other version" is our own
    await send(text);
  }
  unanswered.clear();
}

function changed() {
  changes++;
  showStatus();
  clearTimeout(timer);
  timer = setTimeout(save, SAVE_DELAY);
}

async function save() {
  clearTimeout(timer);
  if (saving || stroke) return;               // both call save() again when done
  if (conflict !== null) {
    showConflict();
    return;
  }
  saving = true;
  const version = changes;
  showStatus();
  let failed = false;
  try {
    await put(JSON.stringify(model.toJSON(drawing)));
    saved = version;
    hideBanner();
  } catch (error) {
    failed = true;
    if (error.status === 409) {
      conflict = error.revision;
      showConflict();
    } else {
      showBanner(`Not saved: ${error.message}.`, ["Try again", save], DOWNLOAD);
    }
  }
  saving = false;
  showStatus();
  if (!failed && saved !== changes) save();
}

const DOWNLOAD = ["Download drawing", downloadDrawing];

function showConflict() {
  const keepMine = () => {
    revision = conflict;
    conflict = null;
    hideBanner();
    save();
  };
  if (conflict === "none") {
    showBanner("The file of this drawing was removed.", ["Save it again", keepMine], DOWNLOAD);
  } else {
    showBanner("This drawing changed in another window. Which one do you want to keep?",
      ["Use mine", keepMine], ["Load the other one", load], DOWNLOAD);
  }
}

async function load() {
  let start;
  try {
    start = await call("GET", "/api/start");
  } catch (error) {
    const reason = error.status === 403 ? "Open this page with the link shown in the terminal" : `Cannot load: ${error.message}`;
    showBanner(`${reason}.`, ["Try again", load], ...(drawing ? [DOWNLOAD] : []));
    return;
  }
  conflict = null;
  hideBanner();
  ({ name, rows, revision } = start);
  document.title = `${name} - animated-fetch`;
  for (const el of document.querySelectorAll(".name")) el.textContent = name;
  if (start.drawing) edit(model.fromJSON(start.drawing), true);
  else showStart(start.examples);
}

function download(blob, file) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = file;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

function downloadDrawing() {
  download(new Blob([JSON.stringify(model.toJSON(drawing))], { type: "application/json" }), `${name}.drawing.json`);
}

async function exportGif() {
  $("gif").disabled = true;
  $("gif").textContent = "Making GIF...";
  try {
    const gif = await call("POST", "/api/gif", JSON.stringify(model.toJSON(drawing)), { seconds: 120, read: "blob" });
    download(gif, `${name}.gif`);
  } catch (error) {
    showBanner(`The GIF could not be made: ${error.message}.`, ["Close", hideBanner]);
  }
  $("gif").disabled = false;
  $("gif").textContent = "Export GIF";
}

// ---- messages ----

function showBanner(text, ...actions) {
  $("banner-text").textContent = text;
  $("banner-actions").replaceChildren(...actions.map(([label, run]) => button(label, run)));
  $("banner").hidden = false;
}

/** Close the message; a question that still needs an answer comes back. */
function hideBanner() {
  $("banner").hidden = true;
  if (conflict !== null) showConflict();
}

function showStatus() {
  const text = saving ? "Saving..." : saved !== changes ? "Not saved" : revision === "none" ? "" : "Saved";
  $("status").textContent = text;
  $("status").classList.toggle("bad", text === "Not saved");
}

function button(label, run) {
  const el = document.createElement("button");
  el.type = "button";
  el.textContent = label;
  el.addEventListener("click", run);
  return el;
}

// ---- start screen ----

function showStart(examples) {
  drawing = null;
  $("editor").hidden = true;
  $("start").hidden = false;
  $("examples").replaceChildren(...Object.entries(examples).map(([title, doc]) => {
    const example = model.fromJSON(doc);
    const card = button("", () => { edit(example, false); changed(); });
    const canvas = document.createElement("canvas");
    const label = document.createElement("b");
    label.textContent = title.replaceAll("-", " ").replace(/^./, (c) => c.toUpperCase());
    card.append(canvas, label);
    paint(canvas, example, example.frames[0]);
    return card;
  }));
}

async function openFile() {
  const [file] = $("open").files;
  $("open").value = "";
  if (!file) return;
  try {
    if (file.size > MAX_BYTES) throw new Error("too large to be a drawing");
    await put(await file.text());           // the server checks it before anything here uses it
    await load();
  } catch (error) {
    showBanner(`${file.name} could not be opened: ${error.message}.`, ["Close", hideBanner]);
  }
}

// ---- painting ----

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

/** Put palette numbers on a canvas, one pixel per cell. */
function paint(canvas, { size, palette }, cells, width = size) {
  if (canvas.width !== width || canvas.height !== width) canvas.width = canvas.height = width;
  const image = new ImageData(width, width), colors = palette.map(rgb);
  cells.forEach((c, i) => { if (c) image.data.set([...colors[c - 1], 255], i * 4); });
  canvas.getContext("2d").putImageData(image, 0, 0);
}

const layer = document.createElement("canvas");
let cell = 8;

function drawGrid() {
  const { size, frames, current } = drawing, grid = $("grid"), box = $("stage");
  const ratio = devicePixelRatio || 1;
  const room = Math.min(box.clientWidth, box.clientHeight) - 24;
  cell = Math.max(1, Math.floor((room * ratio) / size));          // whole screen pixels, so cells stay equal
  const side = cell * size;
  if (grid.width !== side) grid.width = grid.height = side;
  grid.style.width = grid.style.height = `${side / ratio}px`;
  const cx = grid.getContext("2d");
  cx.imageSmoothingEnabled = false;
  cx.fillStyle = "#33303d";
  cx.fillRect(0, 0, side, side);
  cx.fillStyle = "#3b3847";
  for (let y = 0; y < size; y++) for (let x = y % 2; x < size; x += 2) cx.fillRect(x * cell, y * cell, cell, cell);
  if ($("onion").checked && current > 0) {
    cx.globalAlpha = 0.25;
    paint(layer, drawing, frames[current - 1]);
    cx.drawImage(layer, 0, 0, side, side);
    cx.globalAlpha = 1;
  }
  paint(layer, drawing, frames[current]);
  cx.drawImage(layer, 0, 0, side, side);
}

let uses = null;                    // color counts for the preview, renewed after each change
let shown = "", began = performance.now();

function drawPreview(now) {
  requestAnimationFrame(drawPreview);
  if (!drawing) return;
  const { size, fps, frames, current } = drawing;
  const index = playing ? Math.floor(((now - began) / 1000) * fps) % frames.length : current;
  const key = `${index} ${changes} ${size}`;
  if (key === shown && !stroke) return;
  shown = key;
  const width = Math.min(size, rows * 2), canvas = $("preview");
  paint(canvas, drawing, model.reduceFrame(frames[Math.max(0, index)], size, size, width, width, uses), width);
  canvas.style.width = canvas.style.height = `${Math.max(1, Math.floor(PREVIEW_WIDTH / width)) * width}px`;
}

function drawFrames() {
  const { frames, current } = drawing, list = $("frames");
  const hadFocus = list.contains(document.activeElement);
  while (list.children.length > frames.length) list.lastChild.remove();
  while (list.children.length < frames.length) {
    const index = list.children.length;
    const el = button("", () => select(index));
    el.append(document.createElement("canvas"), String(index + 1));
    el.setAttribute("aria-label", `Frame ${index + 1}`);
    list.append(el);
  }
  frames.forEach((frame, i) => {
    const el = list.children[i];
    el.setAttribute("aria-current", i === current);
    paint(el.firstChild, drawing, frame);
  });
  list.children[current].scrollIntoView({ block: "nearest", inline: "nearest" });
  if (hadFocus) list.children[current].focus();
  $("count").textContent = `Frame ${current + 1} of ${frames.length}`;
  $("left").disabled = current === 0;
  $("right").disabled = current === frames.length - 1;
  $("copy").disabled = $("add").disabled = frames.length >= model.MAX_FRAMES;
}

function swatches(box, colors) {
  box.replaceChildren(...colors.map((c) => {
    const el = button("", () => { pickColor(c); if (tool === "eraser") pickTool("pencil"); });
    el.style.background = c;
    el.setAttribute("aria-label", `Color ${c}`);
    el.dataset.color = c;
    return el;
  }));
}

/** Show everything again after a change. */
function refresh() {
  uses = model.countUses(drawing);
  drawGrid();
  drawFrames();
  swatches($("used"), model.usedColors(drawing).map((c) => drawing.palette[c - 1]));
  pickColor(color);
  $("speed").value = drawing.fps;
  $("speed-text").textContent = `${drawing.fps} frames a second`;
  $("undo").disabled = !history.past.length;
  $("redo").disabled = !history.future.length;
  shown = "";
}

// ---- actions ----

function edit(next, isSaved) {
  drawing = next;
  stroke = null;
  history = new model.History();
  if (isSaved) saved = changes;
  $("start").hidden = true;
  $("editor").hidden = false;
  refresh();
  showStatus();
}

function pickTool(next) {
  tool = next;
  for (const el of document.querySelectorAll("[data-tool]")) el.setAttribute("aria-pressed", el.dataset.tool === tool);
}

function pickColor(next) {
  color = next.toLowerCase();
  $("color").value = color;
  for (const el of document.querySelectorAll("[data-color]")) el.setAttribute("aria-pressed", el.dataset.color === color);
}

function select(index) {
  if (stroke || index < 0 || index >= drawing.frames.length) return;
  drawing.current = index;
  refresh();
}

/** Run a change as one undo step. */
function change(run) {
  if (stroke) return;
  history.push(drawing);
  run();
  refresh();
  changed();
}

function step(direction) {
  if (stroke || !history[direction](drawing)) return;
  refresh();
  changed();
}

function togglePlay() {
  playing = !playing;
  began = performance.now();
  $("play").textContent = playing ? "Pause" : "Play";
}

// ---- drawing with the pointer ----

function cellAt(event) {
  const box = $("grid").getBoundingClientRect();
  return [event.clientX - box.left, event.clientY - box.top].map((v) => Math.floor((v / box.width) * drawing.size));
}

function strokeTo([x, y]) {
  const { size, frames, current } = drawing, frame = frames[current], { from, last, before, paint: c } = stroke;
  if (tool === "pencil" || tool === "eraser") {
    model.line(frame, size, ...last, x, y, c);
  } else if (tool !== "fill") {
    frame.set(before);
    if (tool === "line") model.line(frame, size, ...from, x, y, c);
    else model[tool](frame, size, ...from, x, y, c, $("filled").checked);
  }
  stroke.last = [x, y];
  drawGrid();
}

function strokeStart(event) {
  if (event.button !== 0 || stroke) return;
  event.preventDefault();
  document.activeElement.blur();              // or the next key would go to the last button or slider used
  history.push(drawing);
  const c = tool === "eraser" ? 0 : model.colorIndex(drawing, color);
  if (c < 0) {
    history.drop();
    showBanner("This drawing already has 255 colors. Choose one from \"In this drawing\".", ["OK", hideBanner]);
    return;
  }
  const at = cellAt(event);
  stroke = { id: event.pointerId, from: at, last: at, before: drawing.frames[drawing.current].slice(), paint: c };
  $("grid").setPointerCapture(event.pointerId);
  if (tool === "fill") model.fill(drawing.frames[drawing.current], drawing.size, ...at, c);
  strokeTo(at);
}

function strokeMove(event) {
  if (stroke?.id !== event.pointerId) return;
  strokeTo(cellAt(event));
}

function strokeEnd(event) {
  if (stroke?.id !== event.pointerId) return;
  const frame = drawing.frames[drawing.current], { before } = stroke;
  if (event.type === "pointercancel") frame.set(before);
  stroke = null;
  const same = frame.every((c, i) => c === before[i]);
  if (same) history.drop();
  refresh();
  if (!same) changed();
  else if (saved !== changes) save();
}

// ---- wiring ----

$("open").addEventListener("change", openFile);
for (const el of document.querySelectorAll("[data-size]")) {
  el.addEventListener("click", () => edit(model.newDrawing(Number(el.dataset.size)), true));
}
for (const el of document.querySelectorAll("[data-tool]")) el.addEventListener("click", () => pickTool(el.dataset.tool));
$("color").addEventListener("input", () => pickColor($("color").value));
$("onion").addEventListener("change", drawGrid);
$("undo").addEventListener("click", () => step("undo"));
$("redo").addEventListener("click", () => step("redo"));
$("save").addEventListener("click", save);
$("gif").addEventListener("click", exportGif);
$("play").addEventListener("click", togglePlay);
$("speed").addEventListener("change", () => change(() => { drawing.fps = Number($("speed").value); }));
$("copy").addEventListener("click", () => change(() => model.copyFrame(drawing, drawing.current)));
$("add").addEventListener("click", () => change(() => model.addFrame(drawing, drawing.current)));
$("delete").addEventListener("click", () => change(() => model.deleteFrame(drawing, drawing.current)));
$("left").addEventListener("click", () => change(() => model.moveFrame(drawing, drawing.current, drawing.current - 1)));
$("right").addEventListener("click", () => change(() => model.moveFrame(drawing, drawing.current, drawing.current + 1)));
$("grid").addEventListener("pointerdown", strokeStart);
$("grid").addEventListener("pointermove", strokeMove);
$("grid").addEventListener("pointerup", strokeEnd);
$("grid").addEventListener("pointercancel", strokeEnd);

const KEYS = { b: "pencil", e: "eraser", f: "fill", l: "line" };

addEventListener("keydown", (event) => {
  if (!drawing || event.altKey) return;
  const key = event.key.toLowerCase();
  if (event.ctrlKey || event.metaKey) {
    if (key === "z") {
      event.preventDefault();
      step(event.shiftKey ? "redo" : "undo");
    }
    return;
  }
  const inControl = event.target.closest("input, button");
  if (key === " " && !inControl) {
    event.preventDefault();
    togglePlay();
  } else if ((key === "arrowleft" || key === "arrowright") && !event.target.closest("input")) {
    event.preventDefault();
    select(drawing.current + (key === "arrowleft" ? -1 : 1));
  } else if (KEYS[key] && !stroke) {
    pickTool(KEYS[key]);
  }
});

// After a mouse click, Space should pause the preview and not press the same button again.
addEventListener("click", (event) => {
  if (event.detail > 0) event.target.closest("button")?.blur();
});

addEventListener("beforeunload", (event) => { if (saved !== changes) event.preventDefault(); });
new ResizeObserver(() => { if (drawing) drawGrid(); }).observe($("stage"));

swatches($("basic"), BASIC);
pickTool(tool);
pickColor(color);
if (!playing) $("play").textContent = "Play";
requestAnimationFrame(drawPreview);
load();
