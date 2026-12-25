/* Upload Queue & Live 8-Stage Processing Screen Controller */

(function () {
  const uploadQueue = []; // { id, name, size, path, password }
  let pollTimer = null;

  function formatBytes(bytes) {
    if (!bytes) return "0 B";
    const k = 1024;
    const sizes = ["B", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
  }

  function renderQueue() {
    const listEl = document.getElementById("upload-file-list");
    const sumEl = document.getElementById("upload-queue-summary");
    const clearBtn = document.getElementById("btn-clear-queue");
    const startBtn = document.getElementById("btn-start-conversion");
    if (!listEl) return;

    if (!uploadQueue.length) {
      listEl.innerHTML = "";
      sumEl.textContent = "No files selected.";
      clearBtn.disabled = true;
      startBtn.disabled = true;
      return;
    }

    clearBtn.disabled = false;
    startBtn.disabled = false;
    sumEl.textContent = `${uploadQueue.length} PDF file(s) ready for conversion.`;

    listEl.innerHTML = uploadQueue
      .map(
        (item, idx) => `
      <div class="file-item">
        <div class="file-meta">
          <div class="file-name">${escapeHtml(item.name)}</div>
          <div class="file-size">${formatBytes(item.size)} &bull; ${escapeHtml(item.path)}</div>
        </div>
        <input
          type="password"
          class="form-control"
          style="width: 175px; padding: 6px 9px;"
          placeholder="PDF Password (optional)"
          value="${escapeHtml(item.password || "")}"
          onchange="window._updateUploadPassword(${idx}, this.value)"
        />
        <button type="button" class="btn btn-danger-outline btn-sm" onclick="window._removeUploadFile(${idx})">Remove</button>
      </div>`
      )
      .join("");
  }

  window._updateUploadPassword = (idx, val) => {
    if (uploadQueue[idx]) uploadQueue[idx].password = val;
  };

  window._removeUploadFile = (idx) => {
    uploadQueue.splice(idx, 1);
    renderQueue();
  };

  async function addLocalPaths(paths) {
    for (const p of paths) {
      if (uploadQueue.some((q) => q.path === p)) continue;
      const meta = await window.pywebview.api.inspect_upload_candidate(p);
      if (!meta.ok) {
        showToast(meta.error || `Invalid PDF: ${p}`, "error");
        continue;
      }
      uploadQueue.push({
        name: meta.name,
        size: meta.size,
        path: meta.path,
        password: "",
      });
    }
    renderQueue();
  }

  async function handleDroppedFiles(fileList) {
    const localPaths = [];
    const fallbackFiles = [];
    for (const file of fileList) {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        showToast(`Skipped '${file.name}': only PDF files are supported.`, "warning");
        continue;
      }
      if (file.path) {
        localPaths.push(file.path);
      } else {
        fallbackFiles.push(file);
      }
    }

    if (localPaths.length) {
      await addLocalPaths(localPaths);
    }

    for (const file of fallbackFiles) {
      // Read file bytes and stage safely in local temp directory when webview hides file.path
      const b64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const result = String(reader.result || "");
          resolve(result.split(",")[1] || "");
        };
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      const res = await window.pywebview.api.stage_dropped_pdf(file.name, b64);
      if (!res.ok) {
        showToast(res.error || `Failed to load ${file.name}`, "error");
        continue;
      }
      if (!uploadQueue.some((q) => q.path === res.path)) {
        uploadQueue.push({
          name: res.name,
          size: res.size,
          path: res.path,
          password: "",
        });
      }
    }
    renderQueue();
  }

  function updateProcessingUI(prog) {
    document.getElementById("proc-percent-badge").textContent = `${prog.progress_percent}%`;
    document.getElementById("proc-progress-bar").style.width = `${prog.progress_percent}%`;
    document.getElementById("proc-file-name").textContent = prog.current_file || "—";
    document.getElementById("proc-stage-label").textContent = prog.stage_name || "Processing...";
    document.getElementById("proc-pages").textContent = `${prog.pages_processed || 0} / ${prog.total_pages || 0}`;
    document.getElementById("proc-txns").textContent = prog.transactions_extracted || 0;

    document.querySelectorAll("#proc-stages-grid .stage-item").forEach((el) => {
      const stageNum = parseInt(el.dataset.stage, 10);
      el.classList.remove("active", "done");
      if (stageNum < prog.stage_index || prog.status === "completed") {
        el.classList.add("done");
      } else if (stageNum === prog.stage_index) {
        el.classList.add("active");
      }
    });
  }

  async function startConversion() {
    if (!uploadQueue.length) return;
    const procCard = document.getElementById("processing-card");
    procCard.style.display = "block";
    document.getElementById("btn-start-conversion").disabled = true;

    const payload = uploadQueue.map((q) => ({ path: q.path, password: q.password || null }));
    await window.pywebview.api.start_conversion(payload);

    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(async () => {
      const prog = await window.pywebview.api.get_conversion_progress();
      updateProcessingUI(prog);

      if (prog.status === "completed" || prog.status === "error") {
        clearInterval(pollTimer);
        pollTimer = null;
        document.getElementById("btn-start-conversion").disabled = false;

        if (prog.status === "error") {
          showToast(prog.error_message || "Batch processing failed.", "error");
          return;
        }

        const results = prog.results || [];
        window.SBC.jobs = results;
        const firstSuccess = results.find((r) => r.status !== "failed") || results[0];
        if (firstSuccess) {
          window.SBC.activeJobId = firstSuccess.job_id;
        }

        const failedList = results.filter((r) => r.status === "failed");
        if (failedList.length) {
          failedList.forEach((f) => showToast(`${f.file_name}: ${f.error_message}`, "error"));
        }
        const okCount = results.length - failedList.length;
        if (okCount > 0) {
          showToast(`Processed ${okCount} statement(s) successfully.`, "success");
          navigateTo("preview");
        }
      }
    }, 300);
  }

  window.initUploadModule = function () {
    const dropzone = document.getElementById("pdf-dropzone");
    const browseBtn = document.getElementById("btn-browse-pdfs");
    const hiddenInput = document.getElementById("hidden-file-input");

    browseBtn?.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (window.pywebview && window.pywebview.api) {
        const res = await window.pywebview.api.pick_pdf_files();
        if (res.ok && res.paths?.length) {
          await addLocalPaths(res.paths);
        }
      } else {
        hiddenInput.click();
      }
    });

    dropzone?.addEventListener("click", () => browseBtn.click());

    dropzone?.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("drag-over");
    });

    dropzone?.addEventListener("dragleave", () => {
      dropzone.classList.remove("drag-over");
    });

    dropzone?.addEventListener("drop", async (e) => {
      e.preventDefault();
      dropzone.classList.remove("drag-over");
      if (e.dataTransfer?.files?.length) {
        await handleDroppedFiles(e.dataTransfer.files);
      }
    });

    hiddenInput?.addEventListener("change", async (e) => {
      if (e.target.files?.length) {
        await handleDroppedFiles(e.target.files);
      }
    });

    document.getElementById("btn-clear-queue")?.addEventListener("click", () => {
      uploadQueue.length = 0;
      renderQueue();
    });

    document.getElementById("btn-start-conversion")?.addEventListener("click", startConversion);
  };
})();
