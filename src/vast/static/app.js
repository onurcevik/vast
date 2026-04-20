/**
 * VAST web UI — vanilla JS, same-origin API.
 */
(function () {
  "use strict";

  const POLL_MS = 2000;
  const LIST_LIMIT = 50;
  const pollTimers = new Map();
  /** @type {ReturnType<typeof setTimeout> | null} */
  let toastHideTimer = null;

  /** @type {string | null} */
  let selectedJobId = null;
  /** @type {Array<Record<string, unknown>>} */
  let jobsCache = [];

  const el = (id) => document.getElementById(id);

  const stageLabels = {
    fetching: "Fetching source…",
    normalizing: "Normalizing audio…",
    transcribing: "Transcribing…",
  };

  function escapeHtml(s) {
    const d = document.createElement("div");
    d.textContent = s;
    return d.innerHTML;
  }

  /** @param {number} ms */
  function formatDuration(ms) {
    if (!Number.isFinite(ms) || ms < 0) return "0s";
    const s = Math.floor(ms / 1000);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    if (h > 0) {
      return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
    }
    if (m > 0) {
      return `${m}m ${String(sec).padStart(2, "0")}s`;
    }
    return `${sec}s`;
  }

  /** Build the visible elapsed/duration label for a job row. */
  function jobTimeLabel(job) {
    const started = Date.parse(String(job.started_at || ""));
    if (!Number.isFinite(started)) return "—";

    const status = String(job.status || "");
    if (status === "running") {
      return `Elapsed ${formatDuration(Math.max(0, Date.now() - started))}`;
    }

    if (status === "succeeded" || status === "failed" || status === "cancelled") {
      const finished = Date.parse(String(job.finished_at || ""));
      if (!Number.isFinite(finished)) return "—";
      return `Duration ${formatDuration(Math.max(0, finished - started))}`;
    }

    return "—";
  }

  /** Refresh running timers once per second. */
  function updateLiveTimers() {
    jobsCache.forEach((job) => {
      if (String(job.status || "") !== "running") return;
      const id = String(job.id || "");
      if (!id) return;
      const row = document.querySelector(`tr[data-job-id="${CSS.escape(id)}"]`);
      if (!row) return;
      const span = row.querySelector(".job-time");
      if (!(span instanceof HTMLElement)) return;
      span.textContent = jobTimeLabel(job);
    });
  }

  let elapsedTimer = null;
  function ensureElapsedTimer() {
    if (elapsedTimer != null) return;
    elapsedTimer = window.setInterval(updateLiveTimers, 1000);
  }

  /** Show or hide the inline form error message. */
  function showFormError(msg) {
    const box = el("form-error");
    if (!box) return;
    if (!msg) {
      box.textContent = "";
      box.classList.add("hidden");
      return;
    }
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  /** Best-effort FastAPI / JSON error `detail` from response body. */
  function parseErrorDetail(text) {
    try {
      const j = JSON.parse(text);
      if (j.detail == null) return text;
      if (Array.isArray(j.detail)) {
        return j.detail
          .map((e) => {
            if (e !== null && typeof e === "object" && "msg" in e) {
              return String(/** @type {{ msg: unknown }} */ (e).msg);
            }
            return String(e);
          })
          .join("; ");
      }
      return String(j.detail);
    } catch {
      return text;
    }
  }

  /** Toggle between URL and upload tabs. */
  function setTabs(mode) {
    const urlTab = el("tab-url");
    const upTab = el("tab-upload");
    const urlPanel = el("panel-url");
    const upPanel = el("panel-upload");
    const isUrl = mode === "url";
    urlTab.classList.toggle("tab-active", isUrl);
    upTab.classList.toggle("tab-active", !isUrl);
    urlTab.setAttribute("aria-selected", isUrl);
    upTab.setAttribute("aria-selected", !isUrl);
    if (isUrl) {
      urlPanel.removeAttribute("hidden");
      upPanel.setAttribute("hidden", "");
    } else {
      upPanel.removeAttribute("hidden");
      urlPanel.setAttribute("hidden", "");
    }
  }

  /** Map job status to badge CSS class. */
  function badgeClass(status) {
    const m = {
      queued: "badge-queued",
      running: "badge-running",
      succeeded: "badge-succeeded",
      failed: "badge-failed",
      cancelled: "badge-cancelled",
    };
    return m[status] || "badge-queued";
  }

  /** Toggle loading state while refreshing the jobs list. */
  function setJobsLoading(loading) {
    const loadEl = el("jobs-loading");
    const empty = el("jobs-empty");
    const tableWrap = el("jobs-table-wrap");
    const tbody = el("job-table-body");
    if (!loadEl) return;
    loadEl.classList.toggle("hidden", !loading);
    loadEl.setAttribute("aria-busy", loading ? "true" : "false");
    if (loading) {
      if (empty) empty.classList.add("hidden");
      if (tableWrap) tableWrap.classList.add("hidden");
      if (tbody) tbody.innerHTML = "";
    }
  }

  /** Show a short-lived toast message. */
  function showToast(message) {
    const t = el("toast");
    if (!t) return;
    if (toastHideTimer != null) {
      clearTimeout(toastHideTimer);
      toastHideTimer = null;
    }
    t.textContent = message;
    t.classList.remove("hidden");
    toastHideTimer = window.setTimeout(() => {
      t.classList.add("hidden");
      toastHideTimer = null;
    }, 2200);
  }

  /** Copy text to clipboard with a fallback for older browsers.
   *  @param {string} text
   */
  async function copyTextToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  }

  /**
   * @param {Record<string, unknown>} job
   * @param {boolean} isSelected
   */
  function renderJobTableRow(job, isSelected) {
    const id = String(job.id);
    const status = String(job.status);
    const ref = String(job.source_ref || "");
    const srcLabel = job.source_type === "url" ? `URL · ${ref}` : `Upload · ${ref}`;

    const timeCell = `<span class="job-time">${jobTimeLabel(job)}</span>`;

    let actionCell;
    if (status === "queued" || status === "running") {
      actionCell = `<button type="button" class="btn btn-danger btn-sm btn-cancel" data-job-id="${escapeHtml(id)}" aria-label="Cancel job">Cancel</button>`;
    } else {
      actionCell = `<span class="action-dash" aria-hidden="true">—</span>`;
    }

    const rowClass = [isSelected ? "job-row-selected" : "", status === "failed" ? "job-row-failed" : ""]
      .filter(Boolean)
      .join(" ");
    const tabIdx = isSelected ? "0" : "-1";

    return `<tr class="${rowClass}" data-job-id="${escapeHtml(id)}" aria-selected="${isSelected ? "true" : "false"}" tabindex="${tabIdx}">
      <td><span class="badge ${badgeClass(status)}">${escapeHtml(status)}</span></td>
      <td>${timeCell}</td>
      <td class="col-source"><div class="source-cell" title="${escapeHtml(srcLabel)}">${escapeHtml(srcLabel)}</div></td>
      <td class="col-action">${actionCell}</td>
    </tr>`;
  }

  /**
   * @param {Record<string, unknown> | null} job
   */
  function renderDetailContent(job) {
    const container = el("job-detail-inner");
    if (!container) return;
    if (!job) {
      if (jobsCache.length === 0) {
        container.innerHTML =
          '<p class="job-detail-empty">No jobs yet. Create one in <strong>New job</strong> above.</p>';
      } else {
        container.innerHTML =
          '<p class="job-detail-empty">No job selected. Click a row in the table.</p>';
      }
      return;
    }

    const id = String(job.id);
    const status = String(job.status);
    const ref = String(job.source_ref || "");
    const srcLabel = job.source_type === "url" ? `URL · ${ref}` : `Upload · ${ref}`;
    const metaTitle = escapeHtml(srcLabel);

    const isTerminal = ["succeeded", "failed", "cancelled"].includes(status);
    /** Duration in detail for finished jobs only; running jobs show elapsed in the table only. */
    let durationInDetail = "";
    if (isTerminal) {
      durationInDetail = `<span class="job-time">${jobTimeLabel(job)}</span>`;
    }

    let progressHtml = "";
    if (status === "queued" || status === "running") {
      const pct =
        typeof job.progress === "number" && job.progress >= 0 && job.progress <= 100
          ? job.progress
          : null;
      const rawStage = job.stage;
      const stageText =
        typeof rawStage === "string" && rawStage in stageLabels
          ? stageLabels[/** @type {keyof typeof stageLabels} */ (rawStage)]
          : status === "queued"
            ? "Queued…"
            : "Processing…";
      const indeterminate = pct === null;
      const valueAttr = indeterminate ? "" : ` value="${pct}"`;
      const runningHint =
        status === "running"
          ? `<p class="job-running-hint">Working… this may take a while.</p>`
          : "";
      progressHtml = `
        <div class="processing-row">
          <progress class="progress" max="100"${valueAttr}></progress>
          <span class="progress-pct">${indeterminate ? "—" : `${pct}%`}</span>
        </div>
        <p class="job-stage">${escapeHtml(stageText)}</p>${runningHint}`;
    }

    let bodyHtml = "";
    if (status === "succeeded" && job.transcript != null) {
      bodyHtml = `<div class="detail-body"><div class="transcript-block">${escapeHtml(String(job.transcript))}</div></div>`;
    }
    if (status === "failed") {
      const errText = job.error != null && String(job.error).length > 0 ? String(job.error) : "";
      bodyHtml += `<div class="detail-body detail-failed" role="alert">
        <h3 class="failed-heading">Job failed</h3>
        <p class="failed-hint">If this keeps happening, check that the URL is reachable, the file format is supported, and the file is within size limits.</p>
        ${
          errText
            ? `<div class="error-block">${escapeHtml(errText)}</div>`
            : `<p class="failed-generic">No error details were returned.</p>`
        }
      </div>`;
    } else if (status === "cancelled" && job.error) {
      bodyHtml += `<div class="detail-body"><div class="error-block">${escapeHtml(String(job.error))}</div></div>`;
    }

    let cancelHtml = "";
    if (status === "queued" || status === "running") {
      cancelHtml = `<button type="button" class="btn btn-danger btn-cancel" data-job-id="${escapeHtml(id)}" aria-label="Cancel job">Cancel job</button>`;
    }

    let copyHtml = "";
    if (status === "succeeded" && job.transcript != null && String(job.transcript).length > 0) {
      copyHtml = `<button type="button" class="btn btn-secondary btn-copy-transcript" data-job-id="${escapeHtml(id)}" aria-label="Copy transcript to clipboard">Copy transcript</button>`;
    }

    const deleteHtml = `<button type="button" class="btn btn-danger btn-delete" data-job-id="${escapeHtml(id)}" aria-label="Delete job">Delete job</button>`;

    container.innerHTML = `
      <div class="job-detail-header">
        <span class="job-detail-id" title="${escapeHtml(id)}">${escapeHtml(id)}</span>
        <span class="badge ${badgeClass(status)}">${escapeHtml(status)}</span>
      </div>
      <p class="job-detail-meta" title="${metaTitle}">${escapeHtml(srcLabel)}</p>
      <div class="job-detail-actions">
        ${durationInDetail}
        ${copyHtml}
        ${cancelHtml}
        ${deleteHtml}
      </div>
      ${progressHtml}
      ${bodyHtml}`;
    updateLiveTimers();
  }

  /**
   * @param {Array<Record<string, unknown>>} jobs
   */
  function updateJobListDom(jobs) {
    jobsCache = jobs.slice();
    const tbody = el("job-table-body");
    const empty = el("jobs-empty");
    const tableWrap = el("jobs-table-wrap");

    if (!jobs.length) {
      tbody.innerHTML = "";
      empty.classList.remove("hidden");
      tableWrap.classList.add("hidden");
      selectedJobId = null;
      renderDetailContent(null);
      return;
    }

    empty.classList.add("hidden");
    tableWrap.classList.remove("hidden");

    if (!selectedJobId || !jobs.some((j) => String(j.id) === String(selectedJobId))) {
      selectedJobId = String(jobs[0].id);
    }

    tbody.innerHTML = jobs
      .map((j) => renderJobTableRow(j, String(j.id) === String(selectedJobId)))
      .join("");
    updateLiveTimers();

    const selected = jobs.find((j) => String(j.id) === String(selectedJobId));
    renderDetailContent(selected || null);
  }

  /** Fetch the latest jobs page. */
  async function fetchJobs() {
    const res = await fetch(`/jobs?limit=${LIST_LIMIT}`);
    if (!res.ok) throw new Error(`List jobs failed (${res.status})`);
    return res.json();
  }

  /** Fetch one job by id. */
  async function fetchJob(jobId) {
    const res = await fetch(`/jobs/${jobId}`);
    if (!res.ok) throw new Error(`Get job failed (${res.status})`);
    return res.json();
  }

  /** Replace one row in-place after polling updates.
   *  @param {Record<string, unknown>} job
   */
  function replaceJobRow(job) {
    const id = String(job.id);
    const idx = jobsCache.findIndex((j) => String(j.id) === id);
    if (idx >= 0) {
      jobsCache[idx] = job;
    } else {
      jobsCache.push(job);
    }

    const tbody = el("job-table-body");
    const tr = tbody.querySelector(`tr[data-job-id="${CSS.escape(id)}"]`);
    if (!tr) return;
    const wrap = document.createElement("tbody");
    wrap.innerHTML = renderJobTableRow(job, id === String(selectedJobId)).trim();
    const next = wrap.firstElementChild;
    if (next) tr.replaceWith(next);
    updateLiveTimers();
    if (id === String(selectedJobId)) {
      renderDetailContent(job);
    }
  }

  /** Stop polling a specific job id. */
  function stopPoll(jobId) {
    const t = pollTimers.get(jobId);
    if (t != null) {
      clearInterval(t);
      pollTimers.delete(jobId);
    }
  }

  /** Poll a single job until it reaches terminal state. */
  function startPoll(jobId) {
    const pollJobId = String(jobId);
    if (pollTimers.has(pollJobId)) return;
    const timer = setInterval(async () => {
      try {
        const job = await fetchJob(pollJobId);
        replaceJobRow(job);
        if (
          job.status === "succeeded" ||
          job.status === "failed" ||
          job.status === "cancelled"
        ) {
          stopPoll(pollJobId);
        }
      } catch (e) {
        // Stop only on 404 (job gone).
        if (e instanceof Error && e.message.includes("404")) stopPoll(pollJobId);
      }
    }, POLL_MS);
    pollTimers.set(pollJobId, timer);
  }

  /** Refresh table data and restart per-job pollers. */
  async function refreshList() {
    setJobsLoading(true);
    try {
      for (const id of [...pollTimers.keys()]) {
        stopPoll(id);
      }
      const jobs = await fetchJobs();
      updateJobListDom(jobs);
      jobs.forEach((j) => {
        if (j.status === "queued" || j.status === "running") startPoll(j.id);
      });
    } catch (e) {
      showFormError(e instanceof Error ? e.message : "Failed to load jobs");
    } finally {
      setJobsLoading(false);
    }
  }

  /** Cancel a running/queued job from either panel. */
  async function cancelJob(jobId, btn) {
    btn.disabled = true;
    showFormError("");
    try {
      const res = await fetch(`/jobs/${jobId}/cancel`, { method: "POST" });
      if (!res.ok) {
        throw new Error(parseErrorDetail(await res.text()));
      }
      const job = await res.json();
      replaceJobRow(job);
      stopPoll(String(jobId));
    } catch (e) {
      showFormError(e instanceof Error ? e.message : "Cancel failed");
    } finally {
      btn.disabled = false;
    }
  }

  /**
   * @param {string} jobId
   * @param {HTMLButtonElement} btn
   */
  async function copyTranscriptForJob(jobId, btn) {
    let job = jobsCache.find((j) => String(j.id) === jobId);
    let text = job && job.transcript != null ? String(job.transcript) : "";
    if (!text) {
      try {
        const fresh = await fetchJob(jobId);
        const tr = fresh.transcript;
        text = tr != null ? String(tr) : "";
        const idx = jobsCache.findIndex((j) => String(j.id) === jobId);
        if (idx >= 0 && tr != null) {
          jobsCache[idx] = { ...jobsCache[idx], transcript: tr };
        }
      } catch {
        /* fall through */
      }
    }
    if (!text) {
      showFormError("Nothing to copy.");
      return;
    }
    btn.disabled = true;
    try {
      await copyTextToClipboard(text);
      showToast("Copied!");
    } catch {
      showFormError("Could not copy to clipboard.");
    } finally {
      btn.disabled = false;
    }
  }

  /** Delete a job and refresh the list view.
   *  @param {string} jobId
   *  @param {HTMLButtonElement} btn
   */
  async function deleteJob(jobId, btn) {
    if (
      !window.confirm(
        "Delete this job permanently? The transcript will be removed from the server.",
      )
    ) {
      return;
    }
    btn.disabled = true;
    showFormError("");
    try {
      const res = await fetch(`/jobs/${jobId}`, { method: "DELETE" });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(parseErrorDetail(text));
      }
      stopPoll(String(jobId));
      if (String(selectedJobId) === String(jobId)) {
        selectedJobId = null;
      }
      await refreshList();
    } catch (e) {
      showFormError(e instanceof Error ? e.message : "Delete failed");
    } finally {
      btn.disabled = false;
    }
  }

  /** Submit a URL job from the form. */
  async function submitUrl(ev) {
    ev.preventDefault();
    showFormError("");
    const input = el("url-input");
    const btn = el("url-submit");
    const url = input.value.trim();
    if (!url) {
      showFormError("Enter a URL.");
      return;
    }
    btn.disabled = true;
    try {
      const res = await fetch("/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_type: "url", source_ref: url }),
      });
      if (!res.ok) {
        throw new Error(parseErrorDetail(await res.text()));
      }
      const job = await res.json();
      selectedJobId = String(job.id);
      input.value = "";
      await refreshList();
    } catch (e) {
      showFormError(e instanceof Error ? e.message : "Request failed");
    } finally {
      btn.disabled = false;
    }
  }

  /** Upload one file and report progress updates.
   *  @param {File} file
   *  @param {(loaded: number, total: number) => void} onProgress
   */
  function uploadOneFile(file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/jobs/upload");
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          onProgress(e.loaded, e.total);
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText));
          } catch {
            reject(new Error("Invalid response from server."));
          }
        } else {
          const raw = xhr.responseText || `Upload failed (${xhr.status})`;
          reject(new Error(parseErrorDetail(raw)));
        }
      };
      xhr.onerror = () => reject(new Error("Network error during upload."));
      const fd = new FormData();
      fd.append("file", file);
      xhr.send(fd);
    });
  }

  /** Upload all selected files sequentially and create jobs. */
  async function submitUpload(ev) {
    ev.preventDefault();
    showFormError("");
    const fileInput = el("file-input");
    const btn = el("upload-submit");
    const wrap = el("upload-progress-wrap");
    const progress = el("upload-progress");
    const pctLabel = el("upload-pct");
    const labelEl = el("upload-progress-label");
    const files = fileInput.files ? Array.from(fileInput.files) : [];
    if (!files.length) {
      showFormError("Choose one or more files.");
      return;
    }
    btn.disabled = true;
    wrap.classList.remove("hidden");
    progress.max = 100;
    const total = files.length;
    /** @type {Array<Record<string, unknown>>} */
    const created = [];
    try {
      for (let i = 0; i < files.length; i++) {
        const f = files[i];
        if (labelEl) {
          labelEl.textContent = total > 1 ? `Uploading file ${i + 1} of ${total}` : "Uploading";
        }
        progress.value = 0;
        if (pctLabel) pctLabel.textContent = "0%";
        const job = await uploadOneFile(f, (loaded, tot) => {
          if (tot > 0) {
            const p = Math.round((100 * loaded) / tot);
            progress.value = p;
            if (pctLabel) pctLabel.textContent = `${p}%`;
          }
        });
        created.push(job);
      }
      if (created.length) {
        selectedJobId = String(created[created.length - 1].id);
      }
      fileInput.value = "";
      await refreshList();
      if (created.length > 1) {
        showToast(`Created ${created.length} jobs.`);
      }
    } catch (e) {
      showFormError(e instanceof Error ? e.message : "Upload failed.");
      if (created.length) {
        await refreshList();
      }
    } finally {
      wrap.classList.add("hidden");
      if (labelEl) labelEl.textContent = "Uploading";
      btn.disabled = false;
    }
  }

  function initFileUploadControls() {
    const fileInput = el("file-input");
    if (!(fileInput instanceof HTMLInputElement)) return;
    fileInput.addEventListener("change", () => {
      showFormError("");
    });
  }

  /** Bind top tab click handlers. */
  function initTabs() {
    el("tab-url").addEventListener("click", () => setTabs("url"));
    el("tab-upload").addEventListener("click", () => setTabs("upload"));
  }

  /** Mark a row selected and render its detail panel.
   *  @param {string} jobId
   */
  function selectJobById(jobId) {
    selectedJobId = jobId;
    el("job-table-body").querySelectorAll("tr[data-job-id]").forEach((row) => {
      const id = row.getAttribute("data-job-id");
      const sel = id === selectedJobId;
      row.classList.toggle("job-row-selected", sel);
      row.setAttribute("aria-selected", sel ? "true" : "false");
      row.setAttribute("tabindex", sel ? "0" : "-1");
    });
    const job = jobsCache.find((j) => String(j.id) === jobId);
    renderDetailContent(job || null);
  }

  /** Register click/keyboard handlers for table rows and buttons. */
  function initTableInteractions() {
    el("job-table-body").addEventListener("click", (ev) => {
      const t = ev.target;
      if (!(t instanceof HTMLElement)) return;
      const cancelBtn = t.closest(".btn-cancel");
      if (cancelBtn instanceof HTMLButtonElement) {
        ev.stopPropagation();
        const jobId = cancelBtn.getAttribute("data-job-id");
        if (jobId) cancelJob(jobId, cancelBtn);
        return;
      }
      const tr = t.closest("tr[data-job-id]");
      if (!tr) return;
      const jobId = tr.getAttribute("data-job-id");
      if (!jobId) return;
      selectJobById(jobId);
    });

    el("job-table-body").addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      const t = ev.target;
      if (!(t instanceof HTMLElement)) return;
      if (t.closest(".btn-cancel")) return;
      const tr = t.closest("tr[data-job-id]");
      if (!tr) return;
      ev.preventDefault();
      const jobId = tr.getAttribute("data-job-id");
      if (jobId) selectJobById(jobId);
    });
  }

  /** Register action buttons in the detail panel. */
  function initDetailPanelActions() {
    el("job-detail").addEventListener("click", (ev) => {
      const t = ev.target;
      if (!(t instanceof HTMLElement)) return;
      const cancelBtn = t.closest(".btn-cancel");
      if (cancelBtn instanceof HTMLButtonElement) {
        const jobId = cancelBtn.getAttribute("data-job-id");
        if (jobId) cancelJob(jobId, cancelBtn);
        return;
      }
      const copyBtn = t.closest(".btn-copy-transcript");
      if (copyBtn instanceof HTMLButtonElement) {
        const jobId = copyBtn.getAttribute("data-job-id");
        if (jobId) copyTranscriptForJob(jobId, copyBtn);
        return;
      }
      const delBtn = t.closest(".btn-delete");
      if (delBtn instanceof HTMLButtonElement) {
        const jobId = delBtn.getAttribute("data-job-id");
        if (jobId) deleteJob(jobId, delBtn);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const foot = el("footer-jobs-limit");
    if (foot) {
      foot.textContent = `Showing up to ${LIST_LIMIT} recent jobs.`;
    }
    initTabs();
    initFileUploadControls();
    initTableInteractions();
    initDetailPanelActions();
    ensureElapsedTimer();
    el("form-url").addEventListener("submit", submitUrl);
    el("form-upload").addEventListener("submit", submitUpload);
    refreshList();
  });
})();
