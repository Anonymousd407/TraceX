"use strict";

const el = (id) => document.getElementById(id);
const state = {
  token: "", catalog: [], chosen: new Set(), identity: null, caseId: null, report: null,
  view: "operations", identifyTimer: null, inputVersion: 0, pollTimer: null,
  chosenKind: null, submitting: false, statusError: false
};
const implemented = (p) => Boolean(p.kinds?.length);
const pretty = (v) => String(v ?? "").replaceAll("_", " ");
const present = (value) => {
  if (value === null || value === undefined || value === "") return "Unavailable";
  if (typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value);
};
function element(tag, content, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (content !== undefined) node.textContent = content;
  return node;
}
function notice(message = "") {
  el("notice").textContent = message;
  el("notice").hidden = !message;
}
async function api(path, method = "GET", body, download = false) {
  const headers = {"X-TraceX-Token": state.token};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin", cache: "no-store"
  });
  if (!response.ok) {
    let message = "Request failed (" + response.status + ").";
    try {
      const error = await response.json();
      if (typeof error.detail === "string") message = error.detail;
      if (Array.isArray(error.detail)) message = error.detail.map(item => item.msg).join(". ");
    } catch { /* Keep the HTTP status when no error document exists. */ }
    const failure = new Error(message);
    failure.status = response.status;
    throw failure;
  }
  if (download) return response.blob();
  if (response.status === 204) return null;
  return response.json();
}
function showCatalog(open) {
  el("catalogPage").hidden = !open;
  el("workspace").hidden = open;
  for (const [id, current] of [["catalogNav", open], ["workNav", !open]]) {
    if (current) el(id).setAttribute("aria-current", "page");
    else el(id).removeAttribute("aria-current");
  }
  if (open) {
    renderCatalog();
    el("catalogFilter").focus();
  } else {
    el("main").focus();
  }
}
function badge(status) {
  const key = String(status || "").toUpperCase();
  let tone = "";
  if (["FOUND", "LIVE_VERIFIED", "TESTED"].includes(key)) tone = "good";
  if (["RATE_LIMITED", "POSSIBLE_MATCH", "AUTHENTICATION_REQUIRED", "TIMEOUT"].includes(key)) tone = "warn";
  if (["ERROR", "PROVIDER_UNAVAILABLE"].includes(key)) tone = "bad";
  return element("span", pretty(status), "tag " + tone);
}
function renderCatalog() {
  const q = el("catalogFilter").value.trim().toLowerCase();
  const status = el("catalogStatus").value;
  const rows = state.catalog.filter(p =>
    (!status || status === p.status) &&
    [p.display_name, p.platform_id, p.category, p.operation, p.aliases].some(v => String(v ?? "").toLowerCase().includes(q))
  );
  el("catalogCount").textContent = rows.length + " of " + state.catalog.length + " sources";
  const body = document.createDocumentFragment();
  for (const p of rows) {
    const tr = element("tr");
    const name = element("td", p.display_name);
    name.append(element("p", p.category || "", "hint"));
    const capability = element("td");
    capability.append(badge(p.status));
    tr.append(name, capability, element("td", p.operation || "—"), element("td", implemented(p) ? (p.configured ? "Ready" : "Configuration needed") : "—"));
    body.append(tr);
  }
  if (!rows.length) {
    const tr = element("tr"), td = element("td", "No catalog entries match the filter.");
    td.colSpan = 4;
    tr.append(td); body.append(tr);
  }
  el("catalogBody").replaceChildren(body);
}
function compatible() {
  return state.catalog.filter(p => implemented(p) &&
    (!state.identity || p.kinds.map(k => String(k).toLowerCase()).includes(String(state.identity.kind).toLowerCase())));
}
function updateForm() {
  const busy = Boolean(state.caseId || state.submitting);
  el("intakeFields").disabled = busy;
  const localContact = ["phone", "email"].includes(state.identity?.kind);
  el("run").disabled = busy || !state.token || !state.identity ||
    !el("authorized").checked || !el("caseRef").value.trim() || (!localContact && !state.chosen.size);
  el("selectionCount").textContent = !state.chosen.size && localContact ? "Local case evidence only" : state.chosen.size + " selected";
  el("activityOption").hidden = !state.chosen.has("bluesky");
  if (el("activityOption").hidden) el("activity").checked = false;
  el("addAssociation").disabled = busy || !state.identity || !el("caseRef").value.trim() || el("associationRows").childElementCount >= 50;
  const preview = el("recipientPreview");
  preview.hidden = !state.identity;
  if (state.identity) {
    const destinations = compatible().filter(p => state.chosen.has(p.platform_id)).map(p => {
      if (p.platform_id === "bluesky" && !state.identity.masked.includes(".")) return "Bluesky (" + state.identity.masked.toLowerCase() + ".bsky.social)";
      if (p.platform_id === "gravatar") return "Gravatar (email hash)";
      return p.display_name;
    });
    preview.textContent = destinations.length ? "Selected sources · " + destinations.join(", ") : "Only supplied case evidence will be examined.";
  }
}
function providerChoices(reset) {
  const providers = compatible();
  if (reset) state.chosen = new Set(providers.filter(p => p.configured && p.default).map(p => p.platform_id));
  const nodes = document.createDocumentFragment();
  for (const p of providers) {
    const label = element("label"), cb = element("input");
    cb.type = "checkbox"; cb.checked = state.chosen.has(p.platform_id);
    cb.value = p.platform_id;
    cb.addEventListener("change", () => {
      if (cb.checked) state.chosen.add(p.platform_id);
      else state.chosen.delete(p.platform_id);
      el("authorized").checked = false;
      updateForm();
    });
    const text = element("span", p.display_name);
    let detail = p.operation || "";
    if (!p.configured) detail += " · requires " + (p.credential || "configuration");
    if (p.platform_id === "gravatar") detail += " · sends an email-derived hash";
    text.append(element("small", detail)); label.append(cb, text); nodes.append(label);
  }
  if (!providers.length) nodes.append(element("p", "No remote provider for this identifier. You can still examine supplied case evidence.", "hint"));
  el("providerChoices").replaceChildren(nodes);
  updateForm();
}
function identify() {
  const seq = ++state.inputVersion;
  clearTimeout(state.identifyTimer);
  const value = el("identifier").value.trim(), region = el("region").value.trim().toUpperCase();
  el("authorized").checked = false;
  state.identity = null;
  el("inputKind").textContent = "Type undetected";
  el("identifierStatus").textContent = "";
  updateForm();
  if (!value || !state.token) return;
  state.identifyTimer = setTimeout(async () => {
    try {
      const info = await api("/api/identify", "POST", {identifier: value, ...(region ? {region} : {})});
      if (seq !== state.inputVersion) return;
      state.identity = info;
      el("inputKind").textContent = pretty(info.kind);
      const details = Object.entries(info.details || {}).map(([key, value]) => pretty(key) + " " + present(value));
      el("identifierStatus").textContent = [info.masked, ...details].filter(Boolean).join(" · ");
      providerChoices(state.chosenKind !== info.kind);
      state.chosenKind = info.kind;
    } catch (error) {
      if (seq !== state.inputVersion) return;
      el("identifierStatus").textContent = error.message;
      state.chosenKind = null;
      providerChoices(true);
    }
  }, 250);
}
function addAssociation() {
  const row = element("div", undefined, "assoc");
  for (const [title, name] of [["Platform", "platform"], ["Handle", "handle"], ["Evidence reference", "reference"]]) {
    const label = element("label", title), input = element("input");
    input.required = true; input.name = name;
    if (name === "platform") {
      input.maxLength = 64; input.pattern = "[a-z0-9\\-]+"; input.placeholder = "Platform ID";
    } else if (name === "reference") {
      input.maxLength = 80; input.pattern = "[A-Za-z0-9_.\\-]+"; input.placeholder = "Evidence ID";
    } else {
      input.maxLength = 253;
    }
    label.append(input); row.append(label);
  }
  const remove = element("button", "Remove", "minor");
  remove.type = "button";
  remove.addEventListener("click", () => {row.remove(); updateAssociations();});
  row.append(remove); el("associationRows").append(row); row.querySelector("input").focus(); updateAssociations();
}
function updateAssociations() {
  const count = el("associationRows").childElementCount;
  el("declarationCount").textContent = count ? String(count) : "";
  for (const id of ["identifier", "region", "caseRef"]) el(id).readOnly = count > 0;
  el("authorized").checked = false;
  updateForm();
}
function readAssociations(identifier) {
  return Array.from(el("associationRows").children).map(row => {
    const item = {identifier};
    for (const input of row.querySelectorAll("input")) item[input.name] = input.value.trim();
    return item;
  });
}
function setStoredCase(id) {
  try {
    if (id) sessionStorage.setItem("tracex-case", id);
    else sessionStorage.removeItem("tracex-case");
  } catch { /* Keep investigations available with browser storage disabled. */ }
}
function getStoredCase() {
  try { return sessionStorage.getItem("tracex-case"); } catch { return null; }
}
function resetCase() {
  clearTimeout(state.pollTimer);
  state.caseId = null; state.report = null; state.statusError = false; setStoredCase(null);
  el("caseLive").hidden = true; el("caseActions").hidden = true;
  el("caseInfo").textContent = "Run an investigation to inspect provider outcomes and attributed evidence.";
  el("formStatus").textContent = ""; el("findings").replaceChildren();
  updateForm();
}
async function collect(event) {
  event.preventDefault();
  if (!el("lookup").reportValidity() || el("run").disabled) return;
  state.submitting = true; updateForm(); notice();
  el("formStatus").textContent = "Submitting case…";
  const identifier = el("identifier").value.trim();
  const region = el("region").value.trim().toUpperCase();
  try {
    const started = await api("/api/cases", "POST", {
      identifier, ...(region ? {region} : {}), case_ref: el("caseRef").value.trim(),
      providers: Array.from(state.chosen), authorized: el("authorized").checked,
      associations: readAssociations(identifier), include_activity: el("activity").checked
    });
    state.caseId = started.id; setStoredCase(started.id); state.view = "operations";
    el("caseInfo").textContent = "Retrieving case status…";
    el("formStatus").textContent = "Case open";
    await poll(started.id);
  } catch (error) {
    notice(error.message); el("formStatus").textContent = "Submission failed.";
  } finally { state.submitting = false; updateForm(); }
}
async function poll(id) {
  if (!id || id !== state.caseId) return;
  try {
    const report = await api("/api/cases/" + encodeURIComponent(id));
    if (id !== state.caseId) return;
    if (state.statusError) { notice(); state.statusError = false; }
    state.report = report;
    renderReport();
    if (!report.finished_at && !["completed", "complete", "failed", "error", "cancelled", "closed"].includes(String(report.state).toLowerCase())) {
      state.pollTimer = setTimeout(() => poll(id), 650);
    }
  } catch (error) {
    if (state.caseId !== id) return;
    if (error.status === 404 || error.status === 410) {
      resetCase(); notice("This case has expired or was closed.");
    } else {
      state.statusError = true;
      notice("Case status unavailable. " + error.message);
      state.pollTimer = setTimeout(() => poll(id), 2500);
    }
  }
}
function renderReport() {
  const r = state.report, coverage = r.coverage || {};
  const count = v => Array.isArray(v) ? v.length : Number(v || 0);
  el("caseLive").hidden = false; el("caseActions").hidden = false;
  el("caseInfo").textContent = [r.case_ref, r.identifier?.masked, r.started_at].filter(Boolean).join(" · ");
  el("caseState").textContent = pretty(r.state);
  const completed = count(coverage.completed), selected = count(coverage.selected);
  const progress = selected ? completed + " / " + selected + " completed" : "Local case evidence";
  el("progressLabel").textContent = progress + " · " + count(coverage.queried) + " queried";
  el("progress").hidden = !selected;
  el("progress").max = Math.max(1, selected); el("progress").value = completed;
  const observed = r.profiles.filter(p => p.record_type === "observed_profile").length;
  const supplied = r.profiles.filter(p => p.record_type === "case_declaration").length;
  const quantity = (n, label) => n + " " + label + (n === 1 ? "" : "s");
  el("caseSummary").textContent = [quantity(observed, "observed profile"), quantity(supplied, "supplied association"), quantity(r.evidence.length, "evidence extract")].join(" · ");
  el("exportReport").disabled = !r.finished_at && ["queued", "pending", "running"].includes(String(r.state).toLowerCase());
  for (const btn of document.querySelectorAll("[data-view]")) btn.setAttribute("aria-pressed", String(btn.dataset.view === state.view));
  renderFindings();
}
function addData(list, title, value, mono = false) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return;
  list.append(element("dt", title), element("dd", present(value), mono ? "mono" : ""));
}
function reviewForm(profile) {
  const form = element("form", undefined, "review-form");
  const heading = element("h3", "Review this association");
  const guide = element("p", "Record a case-specific decision and the reference for independent evidence.", "hint");
  const fields = element("div", undefined, "review-fields");
  const select = element("select");
  for (const [value, title] of [["", "Choose decision"], ["verified", "Verified"], ["rejected", "Rejected"]]) {
    const option = element("option", title); option.value = value; select.append(option);
  }
  select.required = true;
  const decision = element("label", "Decision"); decision.append(select); fields.append(decision);
  const references = {};
  for (const [key, title] of [["reviewer", "Reviewer reference"], ["proof_reference", "Independent evidence reference"]]) {
    const label = element("label", title), input = element("input");
    input.required = true; input.maxLength = 80; input.pattern = "[A-Za-z0-9_.\\-]+";
    input.title = "Use an opaque reference with letters, digits, underscores, dots or hyphens.";
    input.autocomplete = "off"; references[key] = input; label.append(input); fields.append(label);
  }
  const submit = element("button", "Save review", "minor"); submit.type = "submit";
  form.append(heading, guide, fields, submit);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!form.reportValidity() || submit.disabled) return;
    const id = state.caseId;
    submit.disabled = true; notice();
    try {
      const reviewed = await api("/api/cases/" + encodeURIComponent(id) + "/reviews", "POST", {
        provider: profile.provider, account_id: profile.account_id, decision: select.value,
        reviewer: references.reviewer.value.trim(), proof_reference: references.proof_reference.value.trim()
      });
      if (state.caseId === id) { state.report = reviewed; renderReport(); }
    } catch (error) { notice(error.message); }
    finally { submit.disabled = false; }
  });
  return form;
}
function operationTable(rows) {
  const wrap = element("div", undefined, "table-scroll"), table = element("table");
  const head = element("thead"), hr = element("tr"), body = element("tbody");
  for (const label of ["Provider", "Outcome", "Reason / source", "Collected (UTC)"]) hr.append(element("th", label));
  head.append(hr);
  for (const op of rows) {
    const tr = element("tr"), status = element("td"), info = element("td", op.reason || "—");
    status.append(badge(op.outcome)); if (op.source) info.append(element("p", op.source, "hint"));
    if (op.evidence_ids?.length) info.append(element("p", op.evidence_ids.join(" · "), "hint mono"));
    tr.append(element("td", op.provider), status, info, element("td", op.collected_at || "—", "mono")); body.append(tr);
  }
  table.append(head, body); wrap.append(table); return wrap;
}
function findingDetails(row, evidence) {
  const details = element("details");
  details.dataset.key = JSON.stringify([row.provider, evidence ? row.id : (row.account_id || row.handle)]);
  const summary = element("summary", evidence ? row.provider + " · " + row.id : row.provider + " · " + row.handle);
  const list = element("dl", undefined, "data");
  if (evidence) {
    addData(list, "Source", row.source); addData(list, "Collected (UTC)", row.collected_at);
    addData(list, "Adapter version", row.version); addData(list, "SHA-256", row.digest, true);
    addData(list, "Retained fields", row.fields, true);
  } else {
    addData(list, "Record type", pretty(row.record_type));
    addData(list, "Public account ID", row.account_id, true); addData(list, "Profile URL", row.url);
    addData(list, "Account type", row.account_type);
    addData(list, "Description", row.description); addData(list, "Declared links", row.links);
    addData(list, "Created", row.created_at); addData(list, "Activity", row.activity);
    addData(list, "Association assessment", row.association); addData(list, "Evidence IDs", row.evidence_ids, true);
  }
  details.append(summary, list);
  if (!evidence && row.account_id && state.report?.finished_at && row.record_type === "observed_profile") {
    details.append(reviewForm(row));
  }
  return details;
}
function renderFindings() {
  const r = state.report;
  if (!r) return;
  const query = el("filter").value.trim().toLowerCase();
  const source = [...(r[state.view] || [])];
  if (state.view === "operations") {
    for (const id of r.pending || []) source.push({provider: id, outcome: "PENDING", reason: "Awaiting provider result"});
  }
  const rows = source.filter(v => !query || JSON.stringify(v).toLowerCase().includes(query));
  const mode = el("sort").value;
  rows.sort((a, b) => mode === "time" ? String(b.collected_at || b.created_at || "").localeCompare(String(a.collected_at || a.created_at || "")) : String(a.provider).localeCompare(String(b.provider)));
  const target = el("findings");
  const expanded = new Set(Array.from(target.querySelectorAll("details[open]"), d => d.dataset.key));
  if (!rows.length) {
    const empty = {operations: "No provider outcomes available.", profiles: "No attributed profiles in this case.", evidence: "No evidence extracts in this case."};
    target.replaceChildren(element("p", query ? "No results match the filter." : empty[state.view], "empty"));
  } else if (state.view === "operations") {
    target.replaceChildren(operationTable(rows));
  } else {
    const nodes = rows.map(row => {
      const details = findingDetails(row, state.view === "evidence"); details.open = expanded.has(details.dataset.key); return details;
    });
    target.replaceChildren(...nodes);
  }
}
async function downloadReport() {
  if (!state.caseId) return;
  const ext = el("exportFormat").value, id = state.caseId; notice();
  try {
    const blob = await api("/api/cases/" + encodeURIComponent(id) + "/export/" + ext, "GET", undefined, true);
    const anchor = element("a"); const url = URL.createObjectURL(blob);
    anchor.href = url; anchor.download = "tracex-" + id + "." + ext;
    document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) { notice(error.message); }
}
async function closeCase() {
  if (!state.caseId || !window.confirm("Close this case and remove its in-memory findings?")) return;
  const id = state.caseId;
  try {
    await api("/api/cases/" + encodeURIComponent(id), "DELETE");
    resetCase(); el("lookup").reset(); el("associationRows").replaceChildren(); updateAssociations();
    state.identity = null; state.chosenKind = null; providerChoices(true); identify(); notice(); el("identifier").focus();
  } catch (error) { notice(error.message); }
}
async function initialize() {
  try {
    const {token} = await api("/api/session"); state.token = token;
    const data = await api("/api/providers"); state.catalog = data.catalog;
    const {cataloged, implemented, tested, live_verified} = data.stats;
    el("cataloged").textContent = cataloged; el("implemented").textContent = implemented;
    el("tested").textContent = tested; el("liveVerified").textContent = live_verified;
    const statuses = Array.from(new Set(state.catalog.map(p => p.status))).filter(Boolean).sort();
    for (const status of statuses) {
      const option = element("option", pretty(status)); option.value = status; el("catalogStatus").append(option);
    }
    el("serviceStatus").textContent = "Service connected"; el("serviceStatus").classList.add("ready");
    providerChoices(true);
    state.caseId = getStoredCase();
    if (state.caseId) { updateForm(); await poll(state.caseId); }
    else if (el("identifier").value) identify();
  } catch (error) {
    el("serviceStatus").textContent = "Service unavailable";
    notice("Unable to open the local investigation service. " + error.message + " Reload to reconnect.");
  }
}
el("workNav").addEventListener("click", () => showCatalog(false));
for (const id of ["catalogNav", "viewCatalog"]) el(id).addEventListener("click", () => showCatalog(true));
el("catalogFilter").addEventListener("input", renderCatalog); el("catalogStatus").addEventListener("change", renderCatalog);
el("identifier").addEventListener("input", identify); el("region").addEventListener("input", identify);
el("authorized").addEventListener("change", updateForm); el("caseRef").addEventListener("input", updateForm);
el("activity").addEventListener("change", () => { el("authorized").checked = false; updateForm(); });
el("lookup").addEventListener("submit", collect); el("addAssociation").addEventListener("click", addAssociation);
for (const b of document.querySelectorAll("[data-view]")) b.addEventListener("click", () => {
  state.view = b.dataset.view; el("filter").value = ""; renderReport();
});
el("filter").addEventListener("input", renderFindings); el("sort").addEventListener("change", renderFindings);
el("exportReport").addEventListener("click", downloadReport); el("closeCase").addEventListener("click", closeCase);
initialize();
