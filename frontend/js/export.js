/* Export Screen Controller: Template Selection, Column Filtering & Excel Generation */

(function () {
  let lastExportedPath = "";

  function getSelectedJob() {
    const sel = document.getElementById("export-job-select");
    const id = sel?.value || window.SBC.activeJobId;
    return window.SBC.jobs.find((j) => j.job_id === id) || null;
  }

  async function renderExportColumns() {
    const container = document.getElementById("export-column-checkboxes");
    if (!container || !window.pywebview?.api) return;
    const job = getSelectedJob();
    const bankCode = job ? job.bank_code : "GENERIC";
    const templateMode = document.getElementById("export-template-mode")?.value || "bank_specific";

    const cols = await window.pywebview.api.get_export_template_columns(bankCode, templateMode);
    container.innerHTML = cols
      .map(
        (c) => `
      <label class="checkbox-row">
        <input type="checkbox" class="export-col-cb" value="${escapeHtml(c.key)}" checked />
        <span>${escapeHtml(c.label)}</span>
      </label>`
      )
      .join("");
  }

  function getExcludedColumns() {
    const excluded = [];
    document.querySelectorAll(".export-col-cb").forEach((cb) => {
      if (!cb.checked) excluded.push(cb.value);
    });
    return excluded;
  }

  function getSourceFolder(job) {
    if (!job || !job.file_path) return "";
    const normalized = String(job.file_path).replace(/\\/g, "/");
    // Ignore temp staged paths so fallback preference can apply if needed
    if (normalized.includes("/temp/")) {
      return window.SBC.preferences?.default_export_dir || "";
    }
    const idx = Math.max(job.file_path.lastIndexOf("/"), job.file_path.lastIndexOf("\\"));
    return idx > 0 ? job.file_path.slice(0, idx) : "";
  }

  function updateDefaultExportFolderForSelectedJob() {
    const folderInp = document.getElementById("export-folder-input");
    if (!folderInp) return;
    const job = getSelectedJob();
    const srcFolder = getSourceFolder(job);
    if (srcFolder) {
      folderInp.value = srcFolder;
    } else if (window.SBC.preferences?.default_export_dir) {
      folderInp.value = window.SBC.preferences.default_export_dir;
    }
  }

  window.refreshExportScreen = async function () {
    const jobSel = document.getElementById("export-job-select");
    const tmplSel = document.getElementById("export-template-mode");
    if (!jobSel) return;

    jobSel.innerHTML = window.SBC.jobs.length
      ? window.SBC.jobs
          .map(
            (j) =>
              `<option value="${escapeHtml(j.job_id)}" ${
                j.job_id === window.SBC.activeJobId ? "selected" : ""
              }>${escapeHtml(j.file_name)} — ${escapeHtml(j.bank_name)}</option>`
          )
          .join("")
      : `<option value="">No statements ready to export</option>`;

    updateDefaultExportFolderForSelectedJob();
    if (tmplSel && window.SBC.preferences?.default_template) {
      tmplSel.value = window.SBC.preferences.default_template;
    }

    const hasMulti = window.SBC.jobs.length > 1;
    const multiBtn = document.getElementById("btn-export-all-multi");
    if (multiBtn) multiBtn.style.display = hasMulti ? "inline-flex" : "none";

    await renderExportColumns();
  };

  window.initExportModule = function () {
    document.getElementById("export-job-select")?.addEventListener("change", () => {
      updateDefaultExportFolderForSelectedJob();
      renderExportColumns();
    });
    document.getElementById("export-template-mode")?.addEventListener("change", renderExportColumns);

    document.getElementById("btn-choose-export-folder")?.addEventListener("click", async () => {
      const res = await window.pywebview.api.pick_folder();
      if (res.ok && res.path) {
        document.getElementById("export-folder-input").value = res.path;
      }
    });

    document.getElementById("btn-export-single")?.addEventListener("click", async () => {
      const job = getSelectedJob();
      if (!job) {
        showToast("Please upload and process a statement first.", "warning");
        return;
      }
      const res = await window.pywebview.api.export_to_excel({
        job_id: job.job_id,
        output_dir: document.getElementById("export-folder-input").value.trim(),
        template_mode: document.getElementById("export-template-mode").value,
        excluded_columns: getExcludedColumns(),
        custom_filename: document.getElementById("export-filename-input").value.trim(),
      });

      if (!res.ok) {
        showToast(res.error || "Excel export failed.", "error");
        return;
      }
      lastExportedPath = res.output_path;
      document.getElementById("export-post-actions").style.display = "flex";
      const banner = document.getElementById("export-result-banner");
      banner.style.display = "flex";
      banner.innerHTML = `<strong>Excel Generated:</strong> <span>${escapeHtml(lastExportedPath)}</span>`;
      showToast("Excel file exported successfully!", "success");
    });

    document.getElementById("btn-export-all-multi")?.addEventListener("click", async () => {
      if (!window.SBC.jobs.length) return;
      const res = await window.pywebview.api.export_multi_to_excel({
        output_dir: document.getElementById("export-folder-input").value.trim(),
        template_mode: document.getElementById("export-template-mode").value,
        excluded_columns: getExcludedColumns(),
        custom_filename: document.getElementById("export-filename-input").value.trim(),
      });
      if (!res.ok) {
        showToast(res.error || "Multi-sheet export failed.", "error");
        return;
      }
      lastExportedPath = res.output_path;
      document.getElementById("export-post-actions").style.display = "flex";
      const banner = document.getElementById("export-result-banner");
      banner.style.display = "flex";
      banner.innerHTML = `<strong>Multi-Sheet Workbook Generated:</strong> <span>${escapeHtml(lastExportedPath)}</span>`;
      showToast("Multi-sheet Excel workbook saved!", "success");
    });

    document.getElementById("btn-open-excel-file")?.addEventListener("click", async () => {
      if (lastExportedPath) {
        const res = await window.pywebview.api.open_file(lastExportedPath);
        if (!res.ok) showToast(res.message, "error");
      }
    });

    document.getElementById("btn-open-output-folder")?.addEventListener("click", async () => {
      const target = lastExportedPath || document.getElementById("export-folder-input").value.trim();
      if (target) {
        const res = await window.pywebview.api.open_folder(target);
        if (!res.ok) showToast(res.message, "error");
      }
    });
  };
})();
