const fileInput = document.getElementById("file");
const filenameEl = document.getElementById("filename");
const explainBtn = document.getElementById("explainBtn");
const dropzone = document.getElementById("dropzone");
const statusEl = document.getElementById("status");
const resultEl = document.getElementById("result");

let selectedFile = null;

function setFile(f) {
  selectedFile = f;
  filenameEl.textContent = f ? f.name : "";
  explainBtn.disabled = !f;
}

fileInput.addEventListener("change", (e) => setFile(e.target.files[0] || null));

["dragenter", "dragover"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  }),
);
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
  }),
);
dropzone.addEventListener("drop", (e) => {
  const f = e.dataTransfer.files[0];
  if (f) setFile(f);
});

explainBtn.addEventListener("click", async () => {
  if (!selectedFile) return;
  explainBtn.disabled = true;
  resultEl.hidden = true;
  statusEl.hidden = false;
  statusEl.textContent = "Parsing and explaining…";

  const fd = new FormData();
  fd.append("file", selectedFile);

  try {
    const res = await fetch("/api/explain", { method: "POST", body: fd });
    if (!res.ok) throw new Error(`Server ${res.status}: ${await res.text()}`);
    const data = await res.json();
    render(data);
    statusEl.hidden = true;
    resultEl.hidden = false;
  } catch (err) {
    statusEl.textContent = "Error: " + err.message;
  } finally {
    explainBtn.disabled = false;
  }
});

function render(data) {
  const ex = data.explanation || {};
  const s = data.summary || {};

  document.getElementById("oneLine").textContent = ex.one_line_summary || "";
  document.getElementById("narrative").textContent = ex.narrative || "";

  const counts = document.getElementById("counts");
  counts.innerHTML = "";
  const pairs = [
    ["Subcatchments", s.n_subcatchments],
    ["Junctions", s.n_junctions],
    ["Outfalls", s.n_outfalls],
    ["Storage", s.n_storage],
    ["Conduits", s.n_conduits],
    ["Pumps", s.n_pumps],
    ["Weirs", s.n_weirs],
    ["Orifices", s.n_orifices],
  ];
  for (const [k, v] of pairs) {
    const div = document.createElement("div");
    div.className = "chip";
    div.innerHTML = `<div class="k">${k}</div><div class="v">${v ?? 0}</div>`;
    counts.appendChild(div);
  }

  const tbody = document.querySelector("#components tbody");
  tbody.innerHTML = "";
  for (const c of ex.key_components || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${escapeHtml(c.component)}</td><td>${c.count}</td><td>${escapeHtml(c.notes || "")}</td>`;
    tbody.appendChild(tr);
  }

  const flags = document.getElementById("flags");
  flags.innerHTML = "";
  if ((ex.unusual_or_flagged || []).length === 0) {
    flags.innerHTML = `<li class="info">Nothing unusual flagged.</li>`;
  } else {
    for (const f of ex.unusual_or_flagged) {
      const li = document.createElement("li");
      li.className = f.severity || "info";
      li.innerHTML = `<strong>${escapeHtml(f.issue)}</strong>
        <div class="where">${escapeHtml(f.where || "")}</div>
        <div>${escapeHtml(f.why_it_matters || "")}</div>`;
      flags.appendChild(li);
    }
  }

  const steps = document.getElementById("nextSteps");
  steps.innerHTML = "";
  for (const s2 of ex.suggested_next_steps || []) {
    const li = document.createElement("li");
    li.textContent = s2;
    steps.appendChild(li);
  }

  document.getElementById("rawJson").textContent = JSON.stringify(data, null, 2);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}
