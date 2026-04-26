// booktrans web UI

const PROVIDER_DEFAULTS = {
  openai: "gpt-4o-mini",
  gemini: "gemini-1.5-flash",
  mistral: "mistral-large-latest",
  ollama: "llama3.1:8b",
};

const providerEl = document.getElementById("provider");
const modelEl = document.getElementById("model");

function setDefaultModel() {
  modelEl.placeholder = PROVIDER_DEFAULTS[providerEl.value] || "";
  if (!modelEl.value) modelEl.value = modelEl.placeholder;
}
providerEl.addEventListener("change", () => {
  modelEl.value = "";
  setDefaultModel();
});
setDefaultModel();

document.getElementById("upload-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const log = document.getElementById("upload-log");
  const fd = new FormData(ev.target);
  log.textContent = "uploading...";
  try {
    const r = await fetch("/api/jobs", { method: "POST", body: fd });
    if (!r.ok) throw new Error(`HTTP ${r.status}: ${await r.text()}`);
    const job = await r.json();
    log.textContent = `queued job ${job.id} → ${job.output_path}`;
    refreshJobs();
  } catch (e) {
    log.textContent = `error: ${e.message}`;
  }
});

async function refreshJobs() {
  const tbody = document.getElementById("jobs-body");
  try {
    const r = await fetch("/api/jobs");
    const jobs = await r.json();
    tbody.innerHTML = jobs.map((j) => {
      const fname = (j.source_path || "").split("/").pop();
      const pct = j.percent || 0;
      const dl = j.status === "done"
        ? `<a href="/api/jobs/${j.id}/download">download</a>` : "";
      const cancel = (j.status === "running" || j.status === "pending")
        ? `<button class="secondary" data-cancel="${j.id}">cancel</button>` : "";
      const resume = (j.status === "failed" || j.status === "cancelled")
        ? `<button class="secondary" data-resume="${j.id}">resume</button>` : "";
      return `<tr>
        <td>${j.id}</td>
        <td>${escapeHtml(fname)}<br><small>${j.model}</small></td>
        <td>${escapeHtml(j.target_lang)}</td>
        <td>${escapeHtml(j.provider)}</td>
        <td class="status-${j.status}">${j.status}</td>
        <td>
          <div class="progress"><span style="width:${pct}%"></span></div>
          <small>${j.done_segments}/${j.total_segments} (${pct}%)</small>
          ${j.error ? `<br><small class="status-failed">${escapeHtml(j.error)}</small>` : ""}
        </td>
        <td class="actions">${dl}${cancel}${resume}</td>
      </tr>`;
    }).join("");
  } catch (e) {
    tbody.innerHTML = `<tr><td colspan="7">error: ${e.message}</td></tr>`;
  }
}

document.getElementById("refresh").addEventListener("click", refreshJobs);
document.addEventListener("click", async (ev) => {
  const t = ev.target;
  if (t.dataset.cancel) {
    await fetch(`/api/jobs/${t.dataset.cancel}/cancel`, { method: "POST" });
    refreshJobs();
  } else if (t.dataset.resume) {
    await fetch(`/api/jobs/${t.dataset.resume}/run`, { method: "POST" });
    refreshJobs();
  }
});

function escapeHtml(s) {
  return String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

// Auto-refresh while there are running jobs.
setInterval(async () => {
  try {
    const r = await fetch("/api/jobs");
    const jobs = await r.json();
    if (jobs.some(j => j.status === "running" || j.status === "pending")) {
      refreshJobs();
    }
  } catch (_) {}
}, 2000);

refreshJobs();
