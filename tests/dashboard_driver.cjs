// Exercise the shipped JS handlers with a DOM test double. HTTP is bridged to the
// real in-process ASGI application by test_dashboard.py.
const assert = require("node:assert/strict");
const readline = require("node:readline");
const vm = require("node:vm");

const responses = readline.createInterface({input: process.stdin});
const pending = new Map();
let sequence = 0;
responses.on("line", line => {
  const result = JSON.parse(line);
  pending.get(result.seq)(result);
  pending.delete(result.seq);
});
async function fetch(path, init = {}) {
  const seq = ++sequence;
  const ready = new Promise(resolve => pending.set(seq, resolve));
  process.stdout.write(JSON.stringify({seq, path, method: init.method || "GET", headers: init.headers, body: init.body}) + "\n");
  const reply = await ready;
  const bytes = Buffer.from(reply.body, "base64");
  return new Response(reply.status === 204 ? null : bytes, {status: reply.status});
}
class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = []; this.listeners = {}; this.dataset = {}; this.value = ""; this.textContent = "";
    this.classList = {add() {}};
  }
  append(...nodes) {
    for (const child of nodes) {
      if (child.tag === "fragment") this.append(...child.children);
      else { child.parent = this; this.children.push(child); }
    }
  }
  remove() { this.parent.children = this.parent.children.filter(n => n !== this); }
  replaceChildren(...children) { this.children = []; this.textContent = ""; this.append(...children); }
  get childElementCount() { return this.children.length; }
  addEventListener(type, callback) { (this.listeners[type] ||= []).push(callback); }
  async fire(type) {
    for (const listener of this.listeners[type] || []) await listener({preventDefault() {}});
  }
  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  focus() {}
  reset() {}
  reportValidity() { return true; }
  click() { if (this.tag === "a") downloads.push(this.download); }
  querySelectorAll(tag) {
    return this.children.flatMap(n => [
      ...(n.tag === tag || (tag === "details[open]" && n.tag === "details" && n.open) ? [n] : []),
      ...n.querySelectorAll(tag)
    ]);
  }
  querySelector(tag) { return this.querySelectorAll(tag)[0]; }
  get text() { return this.textContent + " " + this.children.map(n => n.text).join(" "); }
}
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(predicate) {
  const deadline = Date.now() + 5000;
  while (!predicate()) {
    if (Date.now() >= deadline) throw Error("Dashboard interaction timed out.");
    await wait(20);
  }
}
const downloads = [];
async function test() {
  const html = await (await fetch("/")).text();
  const controls = Object.fromEntries(Array.from(html.matchAll(/<(\w+)[^>]*\bid="([^"]+)"/g), m => [m[2], new Node(m[1])]));
  const views = Array.from(html.matchAll(/<button data-view="([^"]+)"/g), m => {
    const n = new Node("button"); n.dataset.view = m[1]; return n;
  });
  const doc = {
    getElementById(id) { assert.ok(controls[id], "Missing HTML element " + id); return controls[id]; },
    createElement: tag => new Node(tag), createDocumentFragment: () => new Node("fragment"),
    querySelectorAll(selector) { assert.equal(selector,"[data-view]"); return views; }, body: new Node("body")
  };
  const session = new Map();
  const sessionStorage = {getItem: k => session.get(k), setItem: (k,v) => session.set(k,v), removeItem: k => session.delete(k)};
  let lastBlob;
  const urls = {createObjectURL(blob) { lastBlob = blob; return "blob:fixture"; }, revokeObjectURL() {}};
  const context = {document:doc, fetch, setTimeout, clearTimeout, sessionStorage, window:{confirm:() => true}, URL:urls};
  const js = await (await fetch("/static/app.js")).text();
  assert.match(await (await fetch("/static/style.css")).text(), /\.desk/);
  vm.runInNewContext(js, context);
  const c = controls;
  await until(() => c.serviceStatus.textContent === "Service connected");
  assert.ok(Number(c.cataloged.textContent) >= 210);
  await c.catalogNav.fire("click");
  c.catalogFilter.value = "Quora"; await c.catalogFilter.fire("input");
  assert.match(c.catalogBody.text, /Quora/); assert.match(c.catalogBody.text, /catalog only/i);
  await c.workNav.fire("click");
  c.caseRef.value = "GUI-TEST"; c.identifier.value = "tracex-lab"; await c.identifier.fire("input");
  await until(() => c.inputKind.textContent === "username");
  for (const cb of c.providerChoices.querySelectorAll("input")) {
    cb.checked = cb.value === "github"; await cb.fire("change");
  }
  c.authorized.checked = true; await c.authorized.fire("change"); assert.equal(c.run.disabled, false);
  await c.lookup.fire("submit");
  await until(() => c.caseState.textContent === "complete");
  assert.match(c.progressLabel.textContent, /1 \/ 1 completed/);
  assert.match(c.findings.text, /FOUND/);
  await views.find(v => v.dataset.view === "profiles").fire("click");
  assert.match(c.findings.text, /tracex-lab/);
  assert.match(c.findings.text, /candidate/i);
  c.filter.value = "absent-string"; await c.filter.fire("input");
  assert.match(c.findings.text, /No results match/);
  c.filter.value = ""; await c.filter.fire("input");
  const review = c.findings.querySelector("form");
  review.querySelector("select").value = "verified";
  const reviewRefs = review.querySelectorAll("input");
  reviewRefs[0].value = "R1"; reviewRefs[1].value = "PROOF-1";
  await review.fire("submit");
  assert.match(c.findings.text, /Verified by analyst/);
  await views.find(v => v.dataset.view === "evidence").fire("click");
  assert.match(c.findings.text, /SHA-256/); assert.match(c.findings.text, /[0-9a-f]{64}/);
  assert.match(c.findings.text, /PROOF-1/);
  for (const fmt of process.argv.slice(2)) {
    c.exportFormat.value = fmt; await c.exportReport.fire("click"); assert.ok(downloads.at(-1).endsWith("." + fmt));
    const bytes = Buffer.from(await lastBlob.arrayBuffer());
    if (fmt === "json") assert.equal(JSON.parse(bytes).case_ref, "GUI-TEST");
    if (fmt === "csv") assert.match(bytes.toString(), /record_type,case_id/);
    if (fmt === "pdf") assert.equal(bytes.subarray(0, 4).toString(), "%PDF");
  }
  await c.closeCase.fire("click"); assert.equal(c.caseLive.hidden, true);
  c.identifier.value = "+12025550142"; await c.identifier.fire("input");
  await until(() => c.inputKind.textContent === "phone");
  assert.match(c.selectionCount.textContent, /Local case evidence only/);
  c.caseRef.value = "GUI-PHONE"; await c.caseRef.fire("input");
  await c.addAssociation.fire("click");
  assert.equal(c.identifier.readOnly, true);
  const inputs = c.associationRows.querySelectorAll("input");
  for (const input of inputs) input.value = {handle:"lab",platform:"github",reference:"record-1"}[input.name];
  c.authorized.checked = true; await c.authorized.fire("change");
  await c.lookup.fire("submit");
  await until(() => c.caseState.textContent === "complete" && c.findings.text.includes("POSSIBLE MATCH"));
  assert.match(c.progressLabel.textContent, /0 queried/);
  await views.find(v => v.dataset.view === "profiles").fire("click"); assert.match(c.findings.text,/Declared in supplied case evidence/);
  await c.closeCase.fire("click");
}
test().then(() => process.exit(0)).catch(error => {console.error(error);process.exit(1);});
