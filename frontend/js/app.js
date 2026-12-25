/* Core App Shell, Navigation, Dashboard & Settings Controller */

window.SBC = {
  jobs: [],
  activeJobId: null,
  banks: [],
  preferences: {},
  apiReady: false,
};

const VIEW_META = {
  dashboard: {
    title: "Dashboard",
    subtitle: "Overview of local conversions, supported bank parsers, and history",
  },
  upload: {
    title: "Upload & Process Statements",
    subtitle: "Drop digital, scanned, or hybrid bank statement PDFs for automatic extraction",
  },
  preview: {
    title: "Preview & Edit Transactions",
    subtitle: "Inspect single-line narrations, verify balances, and resolve flagged rows",
  },
  export: {
    title: "Export to Excel",
    subtitle: "Choose bank-specific or universal templates and save formatted .xlsx files",
  },
  settings: {
    title: "Settings & OCR Preferences",
    subtitle: "Configure Tesseract OCR, export folders, themes, and local privacy cleanup",
  },
};

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 4200);
}

function escapeHtml(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function navigateTo(viewName) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `view-${viewName}`);
  });
  const meta = VIEW_META[viewName] || VIEW_META.dashboard;
  document.getElementById("topbar-heading").textContent = meta.title;
  document.getElementById("topbar-subtitle").textContent = meta.subtitle;

  if (viewName === "dashboard") {
    refreshDashboard();
  } else if (viewName === "preview" && window.refreshPreviewScreen) {
    window.refreshPreviewScreen();
  } else if (viewName === "export" && window.refreshExportScreen) {
    window.refreshExportScreen();
  } else if (viewName === "settings") {
    loadSettingsIntoForm();
  }
}

async function loadPages() {
  const host = document.getElementById("page-host");
  const pages = ["dashboard", "upload", "preview", "export", "settings"];
  const fragments = await Promise.all(
    pages.map((p) => fetch(`pages/${p}.html`).then((r) => r.text()))
  );
  host.innerHTML = fragments.join("\n");
}

function applyTheme(theme) {
  document.body.classList.toggle("theme-slate", theme === "slate");
}

async function refreshDashboard() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const data = await window.pywebview.api.get_dashboard_data();
    const stats = data.stats || {};
    document.getElementById("kpi-total-pdfs").textContent = stats.total_pdfs || 0;
    document.getElementById("kpi-total-txns").textContent = stats.total_transactions || 0;
    document.getElementById("kpi-success").textContent = stats.successful_conversions || 0;
    document.getElementById("kpi-failed").textContent = stats.failed_conversions || 0;

    window.SBC.banks = data.banks || [];
    renderSupportedBanks(window.SBC.banks);
    renderHistoryTable(data.history || []);
  } catch (err) {
    console.error("Dashboard load error:", err);
  }
}

function renderSupportedBanks(banks) {
  const grid = document.getElementById("supported-banks-grid");
  const countBadge = document.getElementById("supported-banks-count");
  if (!grid) return;
  if (countBadge) countBadge.textContent = `${banks.length} Formats`;
  grid.innerHTML = banks
    .map(
      (b) => `
      <div class="bank-chip">
        <span class="bank-dot"></span>
        <span>${escapeHtml(b.bank_name)}</span>
      </div>`
    )
    .join("");
}

function renderHistoryTable(rows) {
  const tbody = document.getElementById("history-table-body");
  const clearAllBtn = document.getElementById("btn-dashboard-clear-history");
  if (clearAllBtn) {
    clearAllBtn.disabled = !rows.length;
    clearAllBtn.dataset.confirm = "";
    clearAllBtn.textContent = "Clear All";
  }
  if (!tbody) return;
  if (!rows.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="text-align:center; padding: 28px; color: var(--text-muted);">
          No conversions yet. Click Quick Upload to convert your first bank statement PDF.
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const badgeCls =
        r.status === "success"
          ? "badge-success"
          : r.status === "partial"
          ? "badge-warning"
          : "badge-danger";
      const tooltip = r.error_message ? `${r.file_name} — ${r.error_message}` : r.file_name;
      return `
        <tr>
          <td title="${escapeHtml(tooltip)}"><strong class="history-filename">${escapeHtml(r.file_name)}</strong></td>
          <td>${escapeHtml(r.bank_name)}</td>
          <td><span class="badge badge-info">${escapeHtml(r.pdf_type)}</span></td>
          <td>${r.transaction_count}</td>
          <td><span class="badge ${badgeCls}">${escapeHtml(r.status)}</span></td>
          <td style="white-space:nowrap; font-size:12px;">${escapeHtml(r.processing_date)}</td>
          <td>
            <div class="history-actions">
              <button class="btn btn-danger-outline btn-sm" onclick="deleteHistoryRow(${r.id})">Delete</button>
            </div>
          </td>
        </tr>`;
    })
    .join("");
}

async function deleteHistoryRow(id) {
  if (!window.pywebview || !window.pywebview.api) return;
  const res = await window.pywebview.api.delete_history_item(id);
  if (res.ok) {
    showToast("History entry deleted.", "success");
    await refreshDashboard();
  } else {
    showToast("Could not delete history entry.", "error");
  }
}

async function loadSettingsIntoForm() {
  if (!window.pywebview || !window.pywebview.api) return;
  const prefs = await window.pywebview.api.get_preferences();
  window.SBC.preferences = prefs;
  applyTheme(prefs.theme);

  document.getElementById("set-export-dir").value = prefs.default_export_dir || "";
  document.getElementById("set-default-template").value = prefs.default_template || "bank_specific";
  document.getElementById("set-ocr-dpi").value = String(prefs.ocr_dpi || 300);
  document.getElementById("set-ocr-lang").value = prefs.ocr_language || "eng";
  document.getElementById("set-tesseract-cmd").value = prefs.tesseract_cmd || "";
  document.getElementById("set-theme").value = prefs.theme || "light";
  document.getElementById("set-deskew").checked = Boolean(prefs.enable_deskew);
  document.getElementById("set-denoise").checked = Boolean(prefs.enable_denoise);
  document.getElementById("set-contrast").checked = Boolean(prefs.enable_contrast_enhance);
  document.getElementById("set-auto-cleanup").checked = Boolean(prefs.auto_cleanup_temp);
}

function bindGlobalEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => navigateTo(btn.dataset.view));
  });

  document.getElementById("topbar-upload-btn").addEventListener("click", () => navigateTo("upload"));
  document.getElementById("btn-quick-upload")?.addEventListener("click", () => navigateTo("upload"));
  document.getElementById("btn-refresh-dashboard")?.addEventListener("click", refreshDashboard);

  let clearAllTimer = null;
  document.getElementById("btn-dashboard-clear-history")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    if (btn.dataset.confirm !== "yes") {
      btn.dataset.confirm = "yes";
      btn.textContent = "Confirm Clear?";
      if (clearAllTimer) clearTimeout(clearAllTimer);
      clearAllTimer = setTimeout(() => {
        btn.dataset.confirm = "";
        btn.textContent = "Clear All";
      }, 4000);
      return;
    }
    if (clearAllTimer) clearTimeout(clearAllTimer);
    await window.pywebview.api.clear_history();
    showToast("All conversion history cleared.", "success");
    await refreshDashboard();
  });

  document.getElementById("btn-browse-default-dir")?.addEventListener("click", async () => {
    const res = await window.pywebview.api.pick_folder();
    if (res.ok && res.path) {
      document.getElementById("set-export-dir").value = res.path;
    }
  });

  document.getElementById("btn-test-tesseract")?.addEventListener("click", async () => {
    const customCmd = document.getElementById("set-tesseract-cmd").value.trim();
    const res = await window.pywebview.api.test_tesseract(customCmd);
    const el = document.getElementById("tesseract-status-text");
    el.textContent = res.message;
    el.style.color = res.ok ? "var(--success)" : "var(--danger)";
  });

  document.getElementById("btn-save-settings")?.addEventListener("click", async () => {
    const payload = {
      default_export_dir: document.getElementById("set-export-dir").value.trim(),
      default_template: document.getElementById("set-default-template").value,
      ocr_dpi: parseInt(document.getElementById("set-ocr-dpi").value, 10) || 300,
      ocr_language: document.getElementById("set-ocr-lang").value.trim() || "eng",
      tesseract_cmd: document.getElementById("set-tesseract-cmd").value.trim(),
      theme: document.getElementById("set-theme").value,
      enable_deskew: document.getElementById("set-deskew").checked,
      enable_denoise: document.getElementById("set-denoise").checked,
      enable_contrast_enhance: document.getElementById("set-contrast").checked,
      auto_cleanup_temp: document.getElementById("set-auto-cleanup").checked,
    };
    const updated = await window.pywebview.api.save_preferences(payload);
    window.SBC.preferences = updated;
    applyTheme(updated.theme);
    showToast("Settings saved.", "success");
  });

  document.getElementById("btn-clear-temp")?.addEventListener("click", async () => {
    const res = await window.pywebview.api.clear_temp_files();
    showToast(`Cleared ${res.removed} temporary items.`, "success");
  });

  document.getElementById("btn-clear-history")?.addEventListener("click", async () => {
    await window.pywebview.api.clear_history();
    showToast("Conversion history cleared.", "success");
    refreshDashboard();
  });
}

async function initApplication() {
  await loadPages();
  bindGlobalEvents();
  if (window.initUploadModule) window.initUploadModule();
  if (window.initPreviewModule) window.initPreviewModule();
  if (window.initExportModule) window.initExportModule();

  const startApp = async () => {
    window.SBC.apiReady = true;
    await loadSettingsIntoForm();
    await refreshDashboard();
  };

  if (window.pywebview && window.pywebview.api) {
    await startApp();
  } else {
    window.addEventListener("pywebviewready", startApp, { once: true });
  }
}

document.addEventListener("DOMContentLoaded", initApplication);
