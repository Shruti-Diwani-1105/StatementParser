/* Interactive Transaction Preview, Search, Inline Editing & Validation Controller */

(function () {
  const PREVIEW_COLUMNS = [
    { key: "row_index", label: "#", editable: false, type: "index" },
    { key: "transaction_date", label: "Date", editable: true, type: "date" },
    { key: "value_date", label: "Value Date", editable: true, type: "date" },
    { key: "narration", label: "Narration", editable: true, type: "text" },
    { key: "reference_number", label: "Ref / Chq No.", editable: true, type: "mono" },
    { key: "branch_code", label: "Branch", editable: true, type: "text" },
    { key: "debit", label: "Debit", editable: true, type: "num" },
    { key: "credit", label: "Credit", editable: true, type: "num" },
    { key: "balance", label: "Balance", editable: true, type: "num" },
    { key: "validation_status", label: "Status", editable: false, type: "status" },
    { key: "actions", label: "Action", editable: false, type: "actions" },
  ];

  let visibleCols = new Set([
    "row_index",
    "transaction_date",
    "narration",
    "reference_number",
    "debit",
    "credit",
    "balance",
    "validation_status",
    "actions",
  ]);
  let currentPage = 1;
  let pageSize = "all";

  function getActiveJob() {
    return window.SBC.jobs.find((j) => j.job_id === window.SBC.activeJobId) || null;
  }

  function populateSelectors() {
    const jobSel = document.getElementById("preview-job-select");
    const bankSel = document.getElementById("prev-bank-override");
    if (!jobSel || !bankSel) return;

    jobSel.innerHTML = window.SBC.jobs.length
      ? window.SBC.jobs
          .map(
            (j) =>
              `<option value="${escapeHtml(j.job_id)}" ${
                j.job_id === window.SBC.activeJobId ? "selected" : ""
              }>${escapeHtml(j.file_name)} (${j.transactions?.length || 0} txns)</option>`
          )
          .join("")
      : `<option value="">No processed statements</option>`;

    const active = getActiveJob();
    const genericOpt =
      active && active.bank_code === "GENERIC"
        ? `<option value="GENERIC" selected>Auto (Generic Parser)</option>`
        : "";
    bankSel.innerHTML =
      genericOpt +
      (window.SBC.banks || [])
        .map(
          (b) =>
            `<option value="${escapeHtml(b.bank_code)}" ${
              active && active.bank_code === b.bank_code ? "selected" : ""
            }>${escapeHtml(b.bank_name)}</option>`
        )
        .join("");
  }

  function renderColumnToggles() {
    const container = document.getElementById("prev-column-toggles");
    if (!container) return;
    container.innerHTML = PREVIEW_COLUMNS.map(
      (col) => `
      <label class="checkbox-row">
        <input type="checkbox" data-col="${col.key}" ${visibleCols.has(col.key) ? "checked" : ""} />
        <span>${escapeHtml(col.label)}</span>
      </label>`
    ).join("");

    container.querySelectorAll("input[type=checkbox]").forEach((cb) => {
      cb.addEventListener("change", () => {
        if (cb.checked) visibleCols.add(cb.dataset.col);
        else visibleCols.delete(cb.dataset.col);
        renderPreviewTable();
      });
    });
  }

  function renderSummary(job) {
    if (!job) return;
    document.getElementById("prev-bank-name").textContent = job.bank_name || "Unknown";
    document.getElementById("prev-bank-conf").textContent = `${Math.round((job.bank_confidence || 0) * 100)}%`;
    document.getElementById("prev-ext-conf").textContent = `${Math.round((job.extraction_confidence || 0) * 100)}%`;
    document.getElementById("prev-pdf-type").textContent = (job.pdf_type || "unknown").toUpperCase();

    const vs = job.validation_summary || {};
    document.getElementById("prev-total-debit").textContent = Number(vs.total_debit || 0).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    document.getElementById("prev-total-credit").textContent = Number(vs.total_credit || 0).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });

    document.getElementById("prev-validation-badges").innerHTML = `
      <span class="badge badge-success">Valid: ${vs.valid_count || 0}</span>
      <span class="badge badge-warning">Review: ${vs.review_count || 0}</span>
      <span class="badge badge-danger">Failed: ${vs.failed_count || 0}</span>
    `;
  }

  function renderPreviewTable() {
    const job = getActiveJob();
    const thead = document.getElementById("preview-thead");
    const tbody = document.getElementById("preview-tbody");
    const pageInfo = document.getElementById("prev-page-info");
    if (!thead || !tbody) return;

    const cols = PREVIEW_COLUMNS.filter((c) => visibleCols.has(c.key));
    thead.innerHTML = `<tr>${cols.map((c) => `<th>${escapeHtml(c.label)}</th>`).join("")}</tr>`;

    if (!job || !job.transactions?.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="${cols.length}" style="text-align:center; padding: 30px; color: var(--text-muted);">
            ${job ? escapeHtml(job.error_message || "No transactions extracted.") : "Upload and process a PDF to preview transactions."}
          </td>
        </tr>`;
      pageInfo.textContent = "Showing 0 of 0 transactions";
      return;
    }

    const q = (document.getElementById("prev-search")?.value || "").trim().toLowerCase();
    const statusFilter = document.getElementById("prev-status-filter")?.value || "all";

    const filtered = job.transactions.filter((t) => {
      if (statusFilter !== "all" && t.validation_status !== statusFilter) return false;
      if (!q) return true;
      return (
        (t.narration || "").toLowerCase().includes(q) ||
        (t.reference_number || "").toLowerCase().includes(q) ||
        (t.transaction_date || "").toLowerCase().includes(q)
      );
    });

    const showAll = pageSize === "all";
    const effectiveSize = showAll ? Math.max(1, filtered.length) : pageSize;
    const totalPages = showAll ? 1 : Math.max(1, Math.ceil(filtered.length / effectiveSize));
    if (currentPage > totalPages) currentPage = totalPages;
    const startIdx = showAll ? 0 : (currentPage - 1) * effectiveSize;
    const pageRows = showAll ? filtered : filtered.slice(startIdx, startIdx + effectiveSize);

    tbody.innerHTML = pageRows
      .map((txn) => {
        const rowCls =
          txn.validation_status === "failed"
            ? "row-failed"
            : txn.validation_status === "review"
            ? "row-review"
            : "";
        const flagsTitle = (txn.validation_flags || []).join(" | ");
        const cells = cols
          .map((c) => {
            if (c.key === "row_index") {
              return `<td>${txn.row_index}</td>`;
            }
            if (c.key === "validation_status") {
              const bCls =
                txn.validation_status === "valid"
                  ? "badge-success"
                  : txn.validation_status === "review"
                  ? "badge-warning"
                  : "badge-danger";
              return `<td title="${escapeHtml(flagsTitle)}"><span class="badge ${bCls}">${escapeHtml(
                txn.validation_status
              )}</span></td>`;
            }
            if (c.key === "actions") {
              return `<td><button type="button" class="btn btn-danger-outline btn-sm" onclick="window._deleteTxnRow('${escapeHtml(
                txn.id
              )}')" title="Delete this row">Delete</button></td>`;
            }
            const rawVal = txn[c.key] === null || txn[c.key] === undefined ? "" : txn[c.key];
            const inputCls = c.type === "num" ? "cell-input num" : c.type === "mono" ? "cell-input mono" : "cell-input";
            const style = c.key === "narration" ? "min-width: 280px;" : "";
            return `<td><input class="${inputCls}" style="${style}" value="${escapeHtml(
              rawVal
            )}" onchange="window._editTxnCell('${escapeHtml(txn.id)}', '${c.key}', this.value, '${c.type}')" /></td>`;
          })
          .join("");
        return `<tr class="${rowCls}" title="${escapeHtml(flagsTitle)}">${cells}</tr>`;
      })
      .join("");

    pageInfo.textContent = showAll
      ? `Showing all ${filtered.length} transactions`
      : `Showing ${filtered.length ? startIdx + 1 : 0}–${Math.min(
          startIdx + effectiveSize,
          filtered.length
        )} of ${filtered.length} transactions (Page ${currentPage}/${totalPages})`;

    const prevBtn = document.getElementById("btn-prev-page");
    const nextBtn = document.getElementById("btn-next-page");
    if (prevBtn) prevBtn.disabled = showAll || currentPage <= 1;
    if (nextBtn) nextBtn.disabled = showAll || currentPage >= totalPages;
  }

  window._editTxnCell = function (txnId, key, value, type) {
    const job = getActiveJob();
    if (!job) return;
    const txn = job.transactions.find((t) => t.id === txnId);
    if (!txn) return;
    if (type === "num") {
      const trimmed = value.trim();
      txn[key] = trimmed === "" ? null : parseFloat(trimmed.replace(/,/g, ""));
    } else {
      txn[key] = value.trim();
    }
  };

  window._deleteTxnRow = async function (txnId) {
    const job = getActiveJob();
    if (!job) return;
    const beforeCount = job.transactions.length;
    const remaining = job.transactions
      .filter((t) => t.id !== txnId)
      .map((t, idx) => ({ ...t, row_index: idx + 1 }));
    if (remaining.length === beforeCount) return;

    job.transactions = remaining;
    if (window.pywebview?.api?.save_transaction_edits) {
      try {
        const updated = await window.pywebview.api.save_transaction_edits(job.job_id, remaining);
        if (updated) {
          const idx = window.SBC.jobs.findIndex((j) => j.job_id === job.job_id);
          if (idx >= 0) window.SBC.jobs[idx] = updated;
        }
      } catch (_err) {
        /* keep local deletion if backend call fails */
      }
    }
    showToast("Transaction row deleted.", "success");
    window.refreshPreviewScreen();
  };

  window.refreshPreviewScreen = async function () {
    if ((!window.SBC.banks || !window.SBC.banks.length) && window.pywebview?.api?.get_dashboard_data) {
      try {
        const data = await window.pywebview.api.get_dashboard_data();
        if (data?.banks?.length) window.SBC.banks = data.banks;
      } catch (_err) {
        /* ignore */
      }
    }
    populateSelectors();
    const job = getActiveJob();
    if (job) {
      // Auto-enable columns detected in this bank statement
      if ((job.detected_columns || []).includes("value_date")) visibleCols.add("value_date");
      if ((job.detected_columns || []).includes("branch_code")) visibleCols.add("branch_code");
      renderSummary(job);
    }
    renderColumnToggles();
    renderPreviewTable();
  };

  window.initPreviewModule = function () {
    document.getElementById("preview-job-select")?.addEventListener("change", (e) => {
      window.SBC.activeJobId = e.target.value;
      currentPage = 1;
      window.refreshPreviewScreen();
    });

    document.getElementById("prev-bank-override")?.addEventListener("change", async (e) => {
      const job = getActiveJob();
      if (!job) return;
      const updated = await window.pywebview.api.reparse_with_bank(job.job_id, e.target.value);
      if (updated) {
        const idx = window.SBC.jobs.findIndex((j) => j.job_id === job.job_id);
        if (idx >= 0) window.SBC.jobs[idx] = updated;
        showToast(`Re-parsed statement using ${updated.bank_name} parser.`, "success");
        window.refreshPreviewScreen();
      }
    });

    document.getElementById("prev-search")?.addEventListener("input", () => {
      currentPage = 1;
      renderPreviewTable();
    });

    document.getElementById("prev-status-filter")?.addEventListener("change", () => {
      currentPage = 1;
      renderPreviewTable();
    });

    document.getElementById("prev-page-size")?.addEventListener("change", (e) => {
      const val = e.target.value;
      pageSize = val === "all" ? "all" : parseInt(val, 10) || 50;
      currentPage = 1;
      renderPreviewTable();
    });

    document.getElementById("btn-prev-page")?.addEventListener("click", () => {
      if (currentPage > 1) {
        currentPage -= 1;
        renderPreviewTable();
      }
    });

    document.getElementById("btn-next-page")?.addEventListener("click", () => {
      currentPage += 1;
      renderPreviewTable();
    });

    document.getElementById("btn-save-edits")?.addEventListener("click", async () => {
      const job = getActiveJob();
      if (!job) return;
      const updated = await window.pywebview.api.save_transaction_edits(job.job_id, job.transactions);
      if (updated) {
        const idx = window.SBC.jobs.findIndex((j) => j.job_id === job.job_id);
        if (idx >= 0) window.SBC.jobs[idx] = updated;
        showToast("Edits saved and transactions re-validated.", "success");
        window.refreshPreviewScreen();
      }
    });

    document.getElementById("btn-go-export")?.addEventListener("click", () => navigateTo("export"));
  };
})();
