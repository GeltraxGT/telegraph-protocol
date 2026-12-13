"use strict";
/* Telegraph Protocol — labelled in-browser simulation.
   Mirrors CONTRACT.md core rules: Morse A-Z 0-9 space; dot=1, dash=3,
   intra-letter gap=1, letter gap=3, word gap=7 units. Operator skill trades
   speed against base error rate. Line noise flips, drops or inserts elements;
   garbled characters are counted, never silently fixed. Urgent telegrams
   jump ahead of waiting routine ones, never interrupting the line. */

const MORSE = {
  A:".-",B:"-...",C:"-.-.",D:"-..",E:".",F:"..-.",G:"--.",H:"....",I:"..",
  J:".---",K:"-.-",L:".-..",M:"--",N:"-.",O:"---",P:".--.",Q:"--.-",
  R:".-.",S:"...",T:"-",U:"..-",V:"...-",W:".--",X:"-..-",Y:"-.--",Z:"--..",
  "0":"-----","1":".----","2":"..---","3":"...--","4":"....-","5":".....",
  "6":"-....","7":"--...","8":"---..","9":"----."
};
const REVERSE = {};
for (const [ch, code] of Object.entries(MORSE)) REVERSE[code] = ch;

const OPERATORS = {
  novice:  { label:"Novice",  speed:0.6, baseError:0.08 },
  trained: { label:"Trained", speed:1.0, baseError:0.03 },
  expert:  { label:"Expert",  speed:1.6, baseError:0.01 }
};
const FIXED_UNITS_PER_CHAR = 10; // five 2-unit slots (element + separator), stated in the UI

const $ = (id) => document.getElementById(id);
const els = {
  loading:$("loading"), statusText:$("status-text"), key:$("key"),
  keyState:$("key-state"), pendingCode:$("pending-code"), pendingGuess:$("pending-guess"),
  manualOutput:$("manual-output"), message:$("message"), noise:$("noise"),
  noiseOut:$("noise-out"), operator:$("operator"), effectiveError:$("effective-error"),
  wave:$("wave"), decoded:$("decoded"), queue:$("queue"), queueEmpty:$("queue-empty"),
  reduced:$("reduced-motion")
};

const state = {
  signalOn:false, transmitting:false, sending:null, queue:[],
  delivered:0, errors:0, charsReceived:0, charsSent:0, unitsSent:0,
  manualText:"", pending:"", keyDownAt:0, keyHeld:false,
  events:[], nextId:1
};
let letterTimer = null, wordTimer = null;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const reducedMotion = () => els.reduced.checked;
const operator = () => OPERATORS[els.operator.value];
const noiseRate = () => Number(els.noise.value) / 100;
const effectiveErrorRate = () => Math.min(0.6, noiseRate() + operator().baseError);
const unitMs = () => reducedMotion() ? 6 : 150 / operator().speed;

function setStatus(icon, text){
  els.statusText.textContent = text;
  els.statusText.previousElementSibling.textContent = icon;
}

/* ---------- text helpers ---------- */
function sanitize(raw){
  const upper = raw.toUpperCase();
  let kept = "", dropped = 0;
  for (const ch of upper){
    if (MORSE[ch] || ch === " ") kept += ch; else dropped++;
  }
  return { text: kept.replace(/\s+/g, " ").trim(), dropped };
}
function morseUnits(text){
  let units = 0;
  for (let i = 0; i < text.length; i++){
    const ch = text[i];
    if (ch === " "){ units += 7; continue; }
    const code = MORSE[ch];
    for (const el of code) units += el === "." ? 1 : 3;
    units += code.length - 1;                       // intra-letter gaps
    if (i + 1 < text.length && text[i + 1] !== " ") units += 3; // letter gap
  }
  return units;
}
const WORDS = ["zero","one","two","three","four","five","six","seven","eight","nine",
  "ten","eleven","twelve","thirteen","fourteen","fifteen","sixteen","seventeen","eighteen","nineteen"];
const TENS = ["","","twenty","thirty","forty","fifty","sixty","seventy","eighty","ninety"];
function inWords(n){
  if (n < 20) return WORDS[n];
  if (n < 100) return TENS[Math.floor(n/10)] + (n % 10 ? "-" + WORDS[n % 10] : "");
  if (n < 1000) return WORDS[Math.floor(n/100)] + " hundred" + (n % 100 ? " " + inWords(n % 100) : "");
  if (n < 100000) return inWords(Math.floor(n/1000)) + " thousand" + (n % 1000 ? " " + inWords(n % 1000) : "");
  return String(n);
}
const counted = (n) => `${inWords(n)} (${n})`;

/* ---------- counters / comparison / queue rendering ---------- */
function renderCounters(){
  $("c-delivered").textContent = counted(state.delivered);
  $("c-errors").textContent = counted(state.errors);
  $("c-chars").textContent = counted(state.charsReceived);
  $("c-units").textContent = counted(state.unitsSent);
  $("c-upc").textContent = state.charsSent
    ? `${(state.unitsSent / state.charsSent).toFixed(2)} units per character`
    : "not yet measurable";
  $("c-waiting").textContent = counted(state.queue.length);
}
function renderCompare(){
  const { text } = sanitize(els.message.value);
  $("compare-text").textContent = text
    ? `For the message “${text}” (${counted(text.length)} characters, spaces included):`
    : "Type a message above to compare the two codes.";
  const m = text ? morseUnits(text) : 0;
  const f = text ? FIXED_UNITS_PER_CHAR * text.length : 0;
  $("morse-units").textContent = text ? counted(m) : "—";
  $("fixed-units").textContent = text ? counted(f) : "—";
  $("morse-upc").textContent = text ? (m / text.length).toFixed(2) : "—";
  $("fixed-upc").textContent = text ? (f / text.length).toFixed(2) : "—";
  $("compare-verdict").textContent = !text ? "" :
    m < f ? `✓ Morse is cheaper here by ${counted(f - m)} units — frequency-skewed text rewards short codes for common letters.` :
    m > f ? `⚠ Fixed-length is cheaper here by ${counted(m - f)} units — the Morse advantage has vanished or reversed on this text.` :
            "= Dead heat on this text: both codes cost the same number of units.";
}
function renderQueue(){
  els.queue.innerHTML = "";
  const rows = [];
  if (state.sending) rows.push({ item: state.sending, sending: true });
  for (const item of state.queue) rows.push({ item, sending: false });
  for (const { item, sending } of rows){
    const li = document.createElement("li");
    li.textContent = item.text;
    const badge = document.createElement("span");
    badge.className = "badge" + (sending ? " sending" : item.priority === "urgent" ? " urgent" : "");
    badge.textContent = sending ? "▶ SENDING NOW"
      : item.priority === "urgent" ? "⚑ URGENT" : "○ routine";
    li.appendChild(badge);
    els.queue.appendChild(li);
  }
  els.queueEmpty.style.display = rows.length ? "none" : "";
  $("start-queue").disabled = state.transmitting || state.queue.length === 0;
  renderCounters();
}
function renderEffectiveError(){
  els.noiseOut.textContent = `${els.noise.value}%`;
  const pct = Math.round(effectiveErrorRate() * 100);
  els.effectiveError.textContent =
    `Effective per-element error chance: ${pct}% ` +
    `(${els.noise.value}% line noise + ${Math.round(operator().baseError * 100)}% ` +
    `${operator().label.toLowerCase()} operator base rate). ` +
    `Each error flips, drops or inserts an element.`;
}

/* ---------- waveform ---------- */
function setSignal(on){
  if (state.signalOn === on) return;
  state.signalOn = on;
  state.events.push({ t: performance.now(), on });
  if (state.events.length > 4000) state.events.splice(0, 1000);
  els.key.classList.toggle("down", on);
  els.keyState.textContent = on ? "Key down · signal ON" : "Key up · signal OFF";
  if (reducedMotion()) drawWave();
}
function drawWave(){
  const ctx = els.wave.getContext("2d");
  const W = els.wave.width, H = els.wave.height;
  const windowMs = 12000;
  const now = reducedMotion() && state.events.length
    ? state.events[state.events.length - 1].t + 400
    : performance.now();
  const t0 = now - windowMs;
  ctx.fillStyle = "#1c160c"; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = "#4a3d24"; ctx.lineWidth = 1;
  for (const y of [30, H - 30]){ ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  ctx.fillStyle = "#cbb27a"; ctx.font = "13px Georgia, serif";
  ctx.fillText("ON", 8, 24); ctx.fillText("OFF", 8, H - 36);
  // signal level at window start
  let level = false;
  for (const e of state.events){ if (e.t <= t0) level = e.on; else break; }
  const x = (t) => ((t - t0) / windowMs) * W;
  const y = (on) => on ? 30 : H - 30;
  ctx.strokeStyle = "#f0c75e"; ctx.lineWidth = 3; ctx.beginPath();
  ctx.moveTo(0, y(level));
  for (const e of state.events){
    if (e.t < t0) continue;
    ctx.lineTo(x(e.t), y(level));
    level = e.on;
    ctx.lineTo(x(e.t), y(level));
  }
  ctx.lineTo(W, y(level)); ctx.stroke();
}
function waveLoop(){
  if (!reducedMotion()) drawWave();
  requestAnimationFrame(waveLoop);
}

/* ---------- transmission engine ---------- */
function corruptCode(code){
  /* Returns the element string actually put on the line. */
  let out = "";
  for (const el of code){
    if (Math.random() < effectiveErrorRate()){
      const kind = Math.random();
      if (kind < 0.5) out += el === "." ? "-" : ".";       // flip
      else if (kind < 0.8) { /* dropped element */ }
      else out += el + (Math.random() < 0.5 ? "." : "-");  // spurious extra
    } else out += el;
  }
  return out;
}
async function keyElements(code){
  /* Key one received code string; returns units actually sent. */
  let units = 0;
  for (let i = 0; i < code.length; i++){
    const dur = code[i] === "." ? 1 : 3;
    setSignal(true);  await sleep(dur * unitMs());
    setSignal(false); units += dur;
    if (i + 1 < code.length){ await sleep(unitMs()); units += 1; }
  }
  return units;
}
function appendDecoded(sent, received){
  if (els.decoded.textContent.startsWith("(nothing received yet)")) els.decoded.textContent = "";
  const span = document.createElement("span");
  if (received === sent){
    span.textContent = received;
  } else {
    span.className = "garbled";
    span.textContent = received + "✗";
    span.title = `Sent “${sent}”, received “${received}” — counted as an error, not corrected`;
  }
  els.decoded.appendChild(span);
}
async function sendTelegram(item){
  state.sending = item; renderQueue();
  setStatus("▶", `Sending ${item.priority} telegram “${item.text}” ` +
    `(${operator().label.toLowerCase()} operator, ${els.noise.value}% line noise)…`);
  if (state.delivered > 0 || state.charsReceived > 0){
    const sep = document.createElement("span");
    sep.textContent = " ⏎ ";
    els.decoded.appendChild(sep);
  }
  const text = item.text;
  for (let i = 0; i < text.length; i++){
    const ch = text[i];
    state.charsSent++; state.charsReceived++;
    if (ch === " "){
      await sleep(7 * unitMs()); state.unitsSent += 7;
      appendDecoded(" ", " ");
    } else {
      const receivedCode = corruptCode(MORSE[ch]);
      state.unitsSent += await keyElements(receivedCode);
      const received = REVERSE[receivedCode] || "?";
      if (received !== ch) state.errors++;
      appendDecoded(ch, received);
      if (i + 1 < text.length && text[i + 1] !== " "){
        await sleep(3 * unitMs()); state.unitsSent += 3;
      }
    }
    renderCounters();
  }
  state.delivered++;
  state.sending = null;
  setStatus("✓", `Delivered ${item.priority} telegram “${text}”. ` +
    `Totals so far: ${counted(state.delivered)} delivered, ${counted(state.errors)} character errors.`);
  renderQueue();
}
async function processQueue(){
  if (state.transmitting) return;
  state.transmitting = true; renderQueue();
  while (state.queue.length){
    const item = state.queue.shift();
    await sendTelegram(item);
  }
  state.transmitting = false;
  if (!state.sending) setStatus("✓", `Relay finished. Line idle — ${counted(state.delivered)} delivered, ${counted(state.errors)} character errors so far.`);
  renderQueue();
}
function enqueue(priority, rawText, announce){
  const { text, dropped } = sanitize(rawText);
  if (!text){
    setStatus("⚠", "Nothing to send: the message has no A–Z, 0–9 or space characters.");
    return null;
  }
  const item = { id: state.nextId++, text, priority };
  if (priority === "urgent"){
    const firstRoutine = state.queue.findIndex((q) => q.priority !== "urgent");
    if (firstRoutine === -1) state.queue.push(item);
    else state.queue.splice(firstRoutine, 0, item);
  } else {
    state.queue.push(item);
  }
  renderQueue();
  if (announce){
    const note = dropped ? ` ${counted(dropped)} unsupported character(s) dropped.` : "";
    setStatus(priority === "urgent" ? "⚑" : "○",
      priority === "urgent"
        ? `Urgent telegram “${text}” queued ahead of ${counted(state.queue.length - 1)} waiting telegram(s).${note}`
        : `Routine telegram “${text}” queued at position ${counted(state.queue.length)}.${note}`);
  }
  return item;
}

/* ---------- manual key ---------- */
function renderManual(){
  els.manualOutput.textContent = state.manualText || "(nothing keyed yet)";
  els.pendingCode.textContent = state.pending || "—";
  els.pendingGuess.textContent = state.pending
    ? (REVERSE[state.pending] ? `= ${REVERSE[state.pending]}` : "= no such letter (yet)")
    : "";
}
function flushPendingLetter(){
  if (!state.pending) return;
  state.manualText += REVERSE[state.pending] || "?";
  state.pending = "";
  renderManual();
  clearTimeout(wordTimer);
  wordTimer = setTimeout(() => {
    if (state.manualText && !state.manualText.endsWith(" ")){
      state.manualText += " "; renderManual();
    }
  }, 1100);
}
function keyDown(){
  if (state.keyHeld) return;
  if (state.transmitting){
    setStatus("⚠", "Line busy: a telegram is being relayed — wait for it to finish before keying by hand.");
    return;
  }
  state.keyHeld = true;
  state.keyDownAt = performance.now();
  clearTimeout(letterTimer); clearTimeout(wordTimer);
  setSignal(true);
}
function keyUp(){
  if (!state.keyHeld) return;
  state.keyHeld = false;
  setSignal(false);
  const held = performance.now() - state.keyDownAt;
  state.pending += held < 260 ? "." : "-";
  renderManual();
  clearTimeout(letterTimer);
  letterTimer = setTimeout(flushPendingLetter, 700);
}

/* ---------- wiring ---------- */
els.key.addEventListener("pointerdown", (e) => { e.preventDefault(); els.key.setPointerCapture(e.pointerId); keyDown(); });
els.key.addEventListener("pointerup", keyUp);
els.key.addEventListener("pointercancel", keyUp);
els.key.addEventListener("keydown", (e) => {
  if ((e.key === " " || e.key === "Enter") && !e.repeat){ e.preventDefault(); keyDown(); }
});
els.key.addEventListener("keyup", (e) => {
  if (e.key === " " || e.key === "Enter"){ e.preventDefault(); keyUp(); }
});
document.addEventListener("keydown", (e) => {
  const tag = document.activeElement && document.activeElement.tagName;
  if ((e.key === "k" || e.key === "K") && !e.repeat && tag !== "INPUT" && tag !== "SELECT" && tag !== "TEXTAREA") keyDown();
});
document.addEventListener("keyup", (e) => { if (e.key === "k" || e.key === "K") keyUp(); });

$("clear-manual").addEventListener("click", () => {
  state.manualText = ""; state.pending = ""; renderManual();
  setStatus("●", "Keyed text cleared. Line idle — ready to key.");
});
$("send-now").addEventListener("click", () => {
  if (state.transmitting){
    setStatus("⚠", "Line busy: queue this telegram instead, or wait for the relay to finish.");
    return;
  }
  if (enqueue("routine", els.message.value, false)) processQueue();
});
$("queue-routine").addEventListener("click", () => enqueue("routine", els.message.value, true));
$("queue-urgent").addEventListener("click", () => enqueue("urgent", els.message.value, true));
$("demo-queue").addEventListener("click", () => {
  enqueue("routine", "WEATHER REPORT FOLLOWS", false);
  enqueue("routine", "TRAIN ARRIVES AT NOON", false);
  enqueue("routine", "SUPPLIES REQUESTED", false);
  enqueue("urgent", "SOS URGENT", false);
  setStatus("⚑", "Demo queue loaded: three routine telegrams, then an urgent one that jumped to the front. Press “Start relay”.");
  renderQueue();
});
$("start-queue").addEventListener("click", processQueue);
$("clear-queue").addEventListener("click", () => {
  const n = state.queue.length;
  state.queue = []; renderQueue();
  setStatus("●", `Cleared ${counted(n)} waiting telegram(s). Anything already sending was not interrupted.`);
});
$("reset-counters").addEventListener("click", () => {
  state.delivered = state.errors = state.charsReceived = state.charsSent = state.unitsSent = 0;
  els.decoded.textContent = "(nothing received yet)";
  renderCounters();
  setStatus("●", "Counters reset to zero. Line idle — ready to key.");
});
els.message.addEventListener("input", renderCompare);
els.noise.addEventListener("input", renderEffectiveError);
els.operator.addEventListener("change", renderEffectiveError);
els.reduced.addEventListener("change", () => {
  setStatus("●", els.reduced.checked
    ? "Reduced motion on: waveform updates in steps and sending runs fast, without flashing."
    : "Reduced motion off: waveform scrolls and the key flashes as it sends.");
  drawWave();
});

/* ---------- init ---------- */
if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) els.reduced.checked = true;
renderManual(); renderCompare(); renderEffectiveError(); renderQueue(); drawWave();
requestAnimationFrame(waveLoop);
window.__telegraph = { state, MORSE, morseUnits, sanitize }; // for headless checks
setTimeout(() => {
  els.loading.classList.add("done");
  setStatus("●", "Line idle — ready to key. Simulation loaded; no external resources were fetched.");
}, reducedMotion() ? 0 : 350);
