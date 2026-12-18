(() => {
  "use strict";

  const PRESET_HINTS = {
    original: "Hanya ubah format — kualitas & dimensi tetap asli",
    light: "Kualitas nyaris identik, ukuran turun halus",
    balanced: "Keseimbangan terbaik antara ukuran kecil & kejernihan",
    maximum: "Kompresi agresif untuk ukuran sekecil mungkin",
  };

  const IMAGE_FORMAT_LABELS = {
    original: "Asli",
    jpg: "JPG",
    png: "PNG",
    webp: "WebP",
    avif: "AVIF",
    bmp: "BMP",
    tiff: "TIFF",
    gif: "GIF",
    ico: "ICO",
    pdf: "PDF",
  };

  const PDF_FORMAT_LABELS = {
    original: "Asli",
    jpg: "JPG",
    png: "PNG",
    webp: "WebP",
    avif: "AVIF",
    bmp: "BMP",
    tiff: "TIFF",
    gif: "GIF",
    ico: "ICO",
  };

  const THEME_STORAGE_KEY = "celeris_theme";
  const TOAST_LIFETIME_MS = 3200;
  const AUTO_UPDATE_CHECK_DELAY_MS = 1500;

  const state = {
    files: [],
    isRunning: false,
    preset: "balanced",
    targetEnabled: false,
    targetUnit: "KB",
    targetFormat: "original",
    fileFormatOverrides: {},
    outputMode: "same",
    archiveFormat: "zip",
    lastOutputDir: "",
    update: {
      isChecking: false,
      isManualCheck: false,
      isDownloading: false,
      isInstalling: false,
      isReady: false,
      info: null,
    },
  };

  const dom = {};

  document.addEventListener("DOMContentLoaded", initializeApp);

  function initializeApp() {
    cacheDomReferences();
    restoreSavedTheme();
    bindUiEvents();
    bindWindowDragEffects();
    waitForPywebviewApi();
  }

  function cacheDomReferences() {
    dom.versionPill = document.getElementById("versionPill");
    dom.headerStats = document.getElementById("headerStats");
    dom.btnCheckUpdate = document.getElementById("btnCheckUpdate");
    dom.updateDot = document.getElementById("updateDot");
    dom.updateBanner = document.getElementById("updateBanner");
    dom.updateBannerTitle = document.getElementById("updateBannerTitle");
    dom.updateSizePill = document.getElementById("updateSizePill");
    dom.updateBannerSub = document.getElementById("updateBannerSub");
    dom.updateProgressTrack = document.getElementById("updateProgressTrack");
    dom.updateProgressFill = document.getElementById("updateProgressFill");
    dom.btnReleaseNotes = document.getElementById("btnReleaseNotes");
    dom.btnUpdateNow = document.getElementById("btnUpdateNow");
    dom.btnCancelUpdate = document.getElementById("btnCancelUpdate");
    dom.btnDismissUpdate = document.getElementById("btnDismissUpdate");
    dom.themeToggle = document.getElementById("themeToggle");
    dom.dropzone = document.getElementById("dropzone");
    dom.btnPickFiles = document.getElementById("btnPickFiles");
    dom.btnPickFolder = document.getElementById("btnPickFolder");
    dom.btnEmptyPickFiles = document.getElementById("btnEmptyPickFiles");
    dom.btnEmptyPickFolder = document.getElementById("btnEmptyPickFolder");
    dom.presetSegmented = document.getElementById("presetSegmented");
    dom.presetHint = document.getElementById("presetHint");
    dom.targetToggle = document.getElementById("targetToggle");
    dom.targetValue = document.getElementById("targetValue");
    dom.unitButtons = Array.from(document.querySelectorAll(".unit-btn"));
    dom.quickChips = Array.from(document.querySelectorAll(".chip"));
    dom.targetFormatSegmented = document.getElementById("targetFormatSegmented");
    dom.extraFormatSelect = document.getElementById("extraFormatSelect");
    dom.targetFormatHint = document.getElementById("targetFormatHint");
    dom.outputSegmented = document.getElementById("outputSegmented");
    dom.customDirBox = document.getElementById("customDirBox");
    dom.outputDirInput = document.getElementById("outputDirInput");
    dom.btnPickOutput = document.getElementById("btnPickOutput");
    dom.archiveSegmented = document.getElementById("archiveSegmented");
    dom.queueBadge = document.getElementById("queueBadge");
    dom.btnClearAll = document.getElementById("btnClearAll");
    dom.fileList = document.getElementById("fileList");
    dom.emptyState = document.getElementById("emptyState");
    dom.overallProgress = document.getElementById("overallProgress");
    dom.footerSummary = document.getElementById("footerSummary");
    dom.btnOpenOutput = document.getElementById("btnOpenOutput");
    dom.btnCancel = document.getElementById("btnCancel");
    dom.btnStart = document.getElementById("btnStart");
    dom.btnStartLabel = document.getElementById("btnStartLabel");
    dom.toastContainer = document.getElementById("toastContainer");
  }

  function waitForPywebviewApi() {
    if (window.pywebview && window.pywebview.api) {
      hydrateInitialState();
      return;
    }
    window.addEventListener("pywebviewready", hydrateInitialState, { once: true });
  }

  async function hydrateInitialState() {
    const initial = await window.pywebview.api.get_initial_state();
    dom.versionPill.textContent = `v${initial.appVersion}`;
    state.files = initial.files || [];
    state.lastOutputDir = initial.lastOutputDir || "";
    renderAll();
    window.setTimeout(checkUpdatesSilently, AUTO_UPDATE_CHECK_DELAY_MS);
  }

  function bindUiEvents() {
    dom.btnCheckUpdate.addEventListener("click", checkUpdatesManually);
    dom.btnReleaseNotes.addEventListener("click", handleOpenReleaseNotes);
    dom.btnUpdateNow.addEventListener("click", handleUpdateNowClick);
    dom.btnCancelUpdate.addEventListener("click", handleCancelUpdate);
    dom.btnDismissUpdate.addEventListener("click", dismissUpdateBanner);
    dom.themeToggle.addEventListener("click", toggleTheme);
    dom.dropzone.addEventListener("click", handleDropzoneClick);
    dom.btnPickFiles.addEventListener("click", handlePickFiles);
    dom.btnPickFolder.addEventListener("click", handlePickFolder);
    dom.btnEmptyPickFiles.addEventListener("click", handlePickFiles);
    dom.btnEmptyPickFolder.addEventListener("click", handlePickFolder);
    dom.btnPickOutput.addEventListener("click", handlePickOutputFolder);
    dom.btnClearAll.addEventListener("click", handleClearAll);
    dom.btnStart.addEventListener("click", handleStartCompression);
    dom.btnCancel.addEventListener("click", handleCancelCompression);
    dom.btnOpenOutput.addEventListener("click", () => window.pywebview.api.open_last_output_folder());

    dom.presetSegmented.addEventListener("click", handlePresetClick);
    dom.targetFormatSegmented.addEventListener("click", handleTargetFormatClick);
    dom.extraFormatSelect.addEventListener("change", handleExtraFormatChange);
    dom.outputSegmented.addEventListener("click", handleOutputModeClick);
    dom.archiveSegmented.addEventListener("click", handleArchiveClick);
    dom.targetToggle.addEventListener("change", syncTargetControls);

    dom.unitButtons.forEach((button) => {
      button.addEventListener("click", () => selectTargetUnit(button.dataset.unit));
    });

    dom.quickChips.forEach((chip) => {
      chip.addEventListener("click", () => applyQuickTarget(chip.dataset.quickValue, chip.dataset.quickUnit));
    });
  }

  function bindWindowDragEffects() {
    let dragDepth = 0;

    window.addEventListener("dragenter", (event) => {
      event.preventDefault();
      dragDepth += 1;
      dom.dropzone.classList.add("drag-active");
    });

    window.addEventListener("dragover", (event) => {
      event.preventDefault();
    });

    window.addEventListener("dragleave", () => {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) {
        dom.dropzone.classList.remove("drag-active");
      }
    });

    window.addEventListener("drop", (event) => {
      event.preventDefault();
      dragDepth = 0;
      dom.dropzone.classList.remove("drag-active");
    });
  }

  window.__celerisReceive = function receiveBackendEvent(eventName, payload) {
    if (eventName === "files_added") {
      mergeAddedFiles(payload.files || []);
      return;
    }
    if (eventName === "file_start") {
      handleFileStart(payload);
      return;
    }
    if (eventName === "file_done") {
      handleFileDone(payload);
      return;
    }
    if (eventName === "batch_done") {
      handleBatchDone(payload);
      return;
    }
    if (eventName === "update_checked") {
      handleUpdateChecked(payload);
      return;
    }
    if (eventName === "update_progress") {
      handleUpdateProgress(payload);
      return;
    }
    if (eventName === "update_ready") {
      handleUpdateReady(payload);
      return;
    }
    if (eventName === "update_cancelled") {
      handleUpdateCancelled();
      return;
    }
    if (eventName === "update_error") {
      handleUpdateError(payload);
    }
  };

  function isBridgeReady() {
    return Boolean(window.pywebview && window.pywebview.api);
  }

  function handleDropzoneClick(event) {
    if (state.isRunning || state.files.length > 0) return;
    if (event.target.closest("button, select, input, .address-bar, .details-header")) return;
    handlePickFiles();
  }

  async function handlePickFiles() {
    if (!isBridgeReady()) return;
    try {
      const response = await window.pywebview.api.pick_files();
      handlePickResponse(response, "Gagal membuka dialog pilih file.");
    } catch (error) {
      showToast(`Gagal membuka dialog pilih file: ${error.message || error}`, "error");
    }
  }

  async function handlePickFolder() {
    if (!isBridgeReady()) return;
    try {
      const response = await window.pywebview.api.pick_folder();
      handlePickResponse(response, "Gagal membuka dialog pilih folder.");
    } catch (error) {
      showToast(`Gagal membuka dialog pilih folder: ${error.message || error}`, "error");
    }
  }

  function handlePickResponse(response, fallbackError) {
    if (!response) return;
    if (response.error) {
      showToast(`${fallbackError} (${response.error})`, "error");
      return;
    }
    const added = response.added || [];
    if (added.length > 0) {
      mergeAddedFiles(added);
      return;
    }
    if ((response.skippedDuplicates || 0) > 0) {
      showToast("File yang dipilih sudah ada di daftar antrean.", "info");
    }
  }

  async function handlePickOutputFolder() {
    if (!isBridgeReady()) return;
    try {
      const response = await window.pywebview.api.pick_output_folder();
      if (response && response.error) {
        showToast(`Gagal memilih folder output: ${response.error}`, "error");
        return;
      }
      if (response && response.path) {
        dom.outputDirInput.value = response.path;
      }
    } catch (error) {
      showToast(`Gagal memilih folder output: ${error.message || error}`, "error");
    }
  }

  async function handleClearAll() {
    const response = await window.pywebview.api.clear_files();
    if (!response.cleared) return;
    state.files = [];
    state.fileFormatOverrides = {};
    dom.overallProgress.style.width = "0%";
    dom.footerSummary.textContent = "Antrean dibersihkan.";
    renderAll();
  }

  async function handleRemoveFile(path) {
    const response = await window.pywebview.api.remove_file(path);
    if (!response.removed) return;
    delete state.fileFormatOverrides[path];
    state.files = state.files.filter((file) => file.path !== path);
    renderAll();
  }

  async function handleStartCompression() {
    if (!isBridgeReady() || state.isRunning) return;
    const config = collectOptionsPayload();
    enterRunningState();
    try {
      const response = await window.pywebview.api.start_compression(config);
      if (!response || !response.started) {
        revertRunningState();
        showToast((response && response.error) || "Gagal memulai proses.", "error");
      }
    } catch (error) {
      revertRunningState();
      showToast(`Gagal memulai proses: ${error.message || error}`, "error");
    }
  }

  function revertRunningState() {
    state.isRunning = false;
    state.files.forEach((file) => {
      if (file.status === "pending") {
        file.detail = "Siap diproses";
      }
    });
    dom.footerSummary.textContent = "Siap memproses file.";
    renderAll();
  }

  async function handleCancelCompression() {
    await window.pywebview.api.cancel_compression();
    dom.btnCancel.disabled = true;
    dom.footerSummary.textContent = "Membatalkan setelah file saat ini selesai...";
  }

  function mergeAddedFiles(addedFiles) {
    if (!addedFiles.length) return;
    const existing = new Set(state.files.map((item) => item.path));
    let newlyAdded = 0;

    addedFiles.forEach((file) => {
      if (!existing.has(file.path)) {
        state.files.push(file);
        existing.add(file.path);
        newlyAdded += 1;
      }
    });

    if (newlyAdded > 0) {
      renderAll();
      showToast(`${newlyAdded} file ditambahkan ke antrean.`, "info");
    }
  }

  function enterRunningState() {
    state.isRunning = true;
    state.files.forEach((file) => {
      file.status = "pending";
      file.detail = "Menunggu giliran...";
      file.compressedBytes = null;
      file.compressedLabel = "";
      file.savingsPercent = 0;
      file.converted = false;
      file.outputName = "";
      file.outputExtension = "";
      file.outputPath = "";
    });
    dom.overallProgress.style.width = "0%";
    dom.footerSummary.textContent = `Memproses 0 / ${state.files.length} file...`;
    renderAll();
  }

  function handleFileStart({ path, index, total }) {
    const target = state.files.find((item) => item.path === path);
    if (target) {
      target.status = "running";
      target.detail = isFileConverting(target) ? "Sedang mengonversi..." : "Sedang mengompresi...";
    }
    dom.footerSummary.textContent = `Memproses ${index} / ${total} file...`;
    renderFileList();
  }

  function handleFileDone({ index, total, result }) {
    const target = state.files.find((item) => item.path === result.path);
    if (target) {
      Object.assign(target, result);
    }
    const pct = total > 0 ? Math.round((index / total) * 100) : 0;
    dom.overallProgress.style.width = `${pct}%`;
    renderFileList();
  }

  function handleBatchDone(summary) {
    state.isRunning = false;
    if (summary.lastOutputDir) {
      state.lastOutputDir = summary.lastOutputDir;
    }

    const convertedCount = state.files.filter((item) => item.converted && item.status === "success").length;
    dom.footerSummary.textContent = formatBatchSummaryText(summary, convertedCount);

    renderAll();
    const toastTone = summary.failedCount > 0 ? "error" : "success";
    showToast(buildBatchToastMessage(summary, convertedCount), toastTone);
  }

  function formatBatchSummaryText(summary, convertedCount) {
    const prefix = summary.cancelled ? "Dibatalkan" : "Selesai";
    if (summary.processedCount === 0) {
      return `${prefix} — Tidak ada file yang diproses.`;
    }
    if (summary.savedBytes > 0) {
      return (
        `${prefix} — ${summary.processedCount} file | ` +
        `${summary.totalBeforeLabel} → ${summary.totalAfterLabel} ` +
        `(Hemat ${summary.savedLabel} / ${summary.savingsPercent}%)`
      );
    }
    if (convertedCount > 0) {
      return (
        `${prefix} — ${convertedCount} file berhasil diubah format | ` +
        `${summary.totalBeforeLabel} → ${summary.totalAfterLabel}`
      );
    }
    return `${prefix} — ${summary.processedCount} file | ${summary.totalBeforeLabel} → ${summary.totalAfterLabel}`;
  }

  function buildBatchToastMessage(summary, convertedCount) {
    if (summary.cancelled) return "Proses dibatalkan.";
    if (summary.savedBytes > 0) {
      return `Selesai! Total hemat ${summary.savedLabel} (${summary.savingsPercent}%).`;
    }
    if (convertedCount > 0) {
      return `Selesai! ${convertedCount} file berhasil diubah format.`;
    }
    return `Selesai memproses ${summary.processedCount} file.`;
  }

  function collectOptionsPayload() {
    const pdfFormat = state.targetFormat === "pdf" ? "original" : state.targetFormat;
    return {
      preset: state.preset,
      targetEnabled: state.targetEnabled,
      targetValue: dom.targetValue.value,
      targetUnit: state.targetUnit,
      imageFormat: state.targetFormat,
      pdfFormat,
      fileFormatOverrides: { ...state.fileFormatOverrides },
      outputMode: state.outputMode,
      outputDir: dom.outputDirInput.value,
      archiveFormat: state.archiveFormat,
    };
  }

  function handlePresetClick(event) {
    const btn = event.target.closest(".seg-btn");
    if (!btn || state.isRunning) return;
    state.preset = btn.dataset.preset;
    activateSegment(dom.presetSegmented, btn);
    dom.presetHint.textContent = PRESET_HINTS[state.preset] || "";
    renderControlStates();
  }

  function handleTargetFormatClick(event) {
    const btn = event.target.closest(".seg-btn");
    if (!btn || state.isRunning) return;
    state.targetFormat = btn.dataset.targetFormat;
    activateSegment(dom.targetFormatSegmented, btn);
    dom.extraFormatSelect.value = "";
    dom.extraFormatSelect.classList.remove("active");
    updateTargetFormatHint();
    renderAll();
  }

  function handleExtraFormatChange() {
    if (state.isRunning) return;
    const chosen = dom.extraFormatSelect.value;
    if (!chosen) {
      const originalBtn = dom.targetFormatSegmented.querySelector('[data-target-format="original"]');
      state.targetFormat = "original";
      activateSegment(dom.targetFormatSegmented, originalBtn);
      dom.extraFormatSelect.classList.remove("active");
    } else {
      state.targetFormat = chosen;
      activateSegment(dom.targetFormatSegmented, null);
      dom.extraFormatSelect.classList.add("active");
    }
    updateTargetFormatHint();
    renderAll();
  }

  function updateTargetFormatHint() {
    if (state.targetFormat === "original") {
      dom.targetFormatHint.textContent = "Tetap sesuai tipe file asli";
      return;
    }
    if (state.targetFormat === "pdf") {
      dom.targetFormatHint.textContent = "Semua gambar akan diubah ke PDF";
      return;
    }
    const label = IMAGE_FORMAT_LABELS[state.targetFormat] || state.targetFormat.toUpperCase();
    dom.targetFormatHint.textContent = `Semua gambar & PDF akan diubah ke ${label}`;
  }

  function handleOutputModeClick(event) {
    const btn = event.target.closest(".seg-btn");
    if (!btn || state.isRunning) return;
    state.outputMode = btn.dataset.output;
    activateSegment(dom.outputSegmented, btn);
    dom.customDirBox.classList.toggle("hidden", state.outputMode !== "custom");
  }

  function handleArchiveClick(event) {
    const btn = event.target.closest(".seg-btn");
    if (!btn || state.isRunning) return;
    state.archiveFormat = btn.dataset.archive;
    activateSegment(dom.archiveSegmented, btn);
    renderFileList();
  }

  function syncTargetControls() {
    state.targetEnabled = dom.targetToggle.checked;
    const disabled = !state.targetEnabled || state.isRunning;
    dom.targetValue.disabled = disabled;
    dom.unitButtons.forEach((btn) => {
      btn.disabled = disabled;
    });
    updateStartButtonLabel();
  }

  function selectTargetUnit(unit) {
    if (state.isRunning) return;
    state.targetUnit = unit;
    dom.unitButtons.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.unit === unit);
    });
  }

  function applyQuickTarget(value, unit) {
    if (state.isRunning) return;
    dom.targetToggle.checked = true;
    dom.targetValue.value = value;
    selectTargetUnit(unit);
    syncTargetControls();
  }

  function activateSegment(container, activeButton) {
    container.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn === activeButton);
    });
  }

  function renderAll() {
    renderHeaderStats();
    renderFileList();
    renderControlStates();
  }

  function renderHeaderStats() {
    const totalBytes = state.files.reduce((sum, item) => sum + (item.originalBytes || 0), 0);
    dom.headerStats.textContent = `${state.files.length} file · ${formatBytes(totalBytes)}`;
    dom.queueBadge.textContent = String(state.files.length);
  }

  function renderControlStates() {
    const hasFiles = state.files.length > 0;
    dom.btnPickFiles.disabled = state.isRunning;
    dom.btnPickFolder.disabled = state.isRunning;
    dom.btnClearAll.disabled = state.isRunning || !hasFiles;
    dom.btnPickOutput.disabled = state.isRunning;
    dom.targetToggle.disabled = state.isRunning;
    dom.extraFormatSelect.disabled = state.isRunning;
    dom.quickChips.forEach((chip) => {
      chip.disabled = state.isRunning;
    });
    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.disabled = state.isRunning;
    });
    syncTargetControls();

    dom.btnStart.disabled = state.isRunning || !hasFiles;
    updateStartButtonLabel();
    dom.btnCancel.classList.toggle("hidden", !state.isRunning);
    dom.btnCancel.disabled = !state.isRunning;
    dom.btnOpenOutput.classList.toggle("hidden", state.isRunning || !state.lastOutputDir);
  }

  function updateStartButtonLabel() {
    if (state.isRunning) {
      dom.btnStartLabel.textContent = "Memproses...";
      return;
    }
    const convertingAny = hasAnyConversionActive();
    if (!convertingAny) {
      dom.btnStartLabel.textContent = "Kompres Semua";
      return;
    }
    const isConvertOnly = state.preset === "original" && !state.targetEnabled;
    dom.btnStartLabel.textContent = isConvertOnly ? "Konversi Semua" : "Kompres & Konversi";
  }

  function hasAnyConversionActive() {
    if (state.files.length > 0) {
      return state.files.some((file) => isFileConverting(file));
    }
    return state.targetFormat !== "original";
  }

  function getGlobalFormatForCategory(categoryCode) {
    if (categoryCode === "IMG") return state.targetFormat;
    if (categoryCode === "PDF") {
      return state.targetFormat === "pdf" ? "original" : state.targetFormat;
    }
    return "original";
  }

  function getEffectiveFormat(file) {
    const override = state.fileFormatOverrides[file.path];
    if (override) return override;
    return getGlobalFormatForCategory(file.categoryCode);
  }

  function isFileConverting(file) {
    const targetFormat = getEffectiveFormat(file);
    if (targetFormat === "original") return false;
    return targetFormat !== (file.extension || "").toLowerCase();
  }

  function renderFileList() {
    dom.fileList.innerHTML = "";
    if (state.files.length === 0) {
      dom.fileList.appendChild(dom.emptyState);
      return;
    }

    const fragment = document.createDocumentFragment();
    state.files.forEach((file) => fragment.appendChild(createExplorerFileRow(file)));
    dom.fileList.appendChild(fragment);
  }

  function createExplorerFileRow(file) {
    const row = document.createElement("div");
    row.className = `file-row status-${file.status}`;
    row.setAttribute("role", "row");

    row.append(
      buildNameCell(file),
      buildFormatCell(file),
      buildSizeCell(file),
      buildResultCell(file),
      buildStatusCell(file),
      buildFileActions(file)
    );
    return row;
  }

  function buildNameCell(file) {
    const cell = document.createElement("div");
    cell.className = "file-cell-name";

    const badge = document.createElement("div");
    badge.className = `file-icon-box type-${file.categoryCode}`;
    badge.textContent = file.categoryCode;

    const stack = document.createElement("div");
    stack.className = "file-name-stack";

    const nameEl = document.createElement("div");
    nameEl.className = "file-name";
    nameEl.textContent = file.name;
    nameEl.title = file.path;

    const subEl = document.createElement("div");
    subEl.className = "file-subpath";
    subEl.textContent = formatRowSubtitle(file);
    subEl.title = subEl.textContent;

    stack.append(nameEl, subEl);
    cell.append(badge, stack);
    return cell;
  }

  function formatRowSubtitle(file) {
    if (file.status === "failed" && file.detail) {
      return file.detail;
    }
    if (file.outputName) {
      return `Hasil: ${file.outputName}`;
    }
    return `${file.category} · .${(file.extension || "file").toUpperCase()}`;
  }

  function buildFormatCell(file) {
    const cell = document.createElement("div");
    cell.className = "file-cell-format";
    const formatMap = getFormatMapForCategory(file.categoryCode);
    if (formatMap) {
      cell.appendChild(createCardFormatSelect(file, formatMap));
      return cell;
    }
    const label = document.createElement("span");
    label.className = "format-static-label";
    label.textContent = file.categoryCode === "DOC" ? "Office (Asli)" : state.archiveFormat.toUpperCase();
    cell.appendChild(label);
    return cell;
  }

  function createCardFormatSelect(file, formatMap) {
    const select = document.createElement("select");
    select.className = "card-format-select";
    select.title = "Pilih format hasil khusus untuk file ini";
    select.disabled = state.isRunning;

    populateCardFormatOptions(select, file, formatMap);
    select.value = state.fileFormatOverrides[file.path] || "";
    select.classList.toggle("converting", isFileConverting(file));
    select.addEventListener("change", () => handleCardFormatOverride(file, select));
    return select;
  }

  function populateCardFormatOptions(select, file, formatMap) {
    const globalFormat = getGlobalFormatForCategory(file.categoryCode);
    const globalLabel = formatMap[globalFormat] || "Asli";
    const defaultOpt = document.createElement("option");
    defaultOpt.value = "";
    defaultOpt.textContent = globalFormat === "original" ? "Asli" : `${globalLabel} (Global)`;
    select.appendChild(defaultOpt);

    Object.entries(formatMap).forEach(([key, label]) => {
      if (key === "original" && globalFormat === "original") return;
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = label;
      select.appendChild(opt);
    });
  }

  function handleCardFormatOverride(file, select) {
    if (select.value) {
      state.fileFormatOverrides[file.path] = select.value;
    } else {
      delete state.fileFormatOverrides[file.path];
    }
    select.classList.toggle("converting", isFileConverting(file));
    updateStartButtonLabel();
  }

  function getFormatMapForCategory(categoryCode) {
    if (categoryCode === "IMG") return IMAGE_FORMAT_LABELS;
    if (categoryCode === "PDF") return PDF_FORMAT_LABELS;
    return null;
  }

  function buildSizeCell(file) {
    const cell = document.createElement("div");
    cell.className = "file-cell-size";
    cell.textContent = file.originalLabel;
    return cell;
  }

  function buildResultCell(file) {
    const cell = document.createElement("div");
    cell.className = "file-cell-result";

    if (file.status === "failed") {
      cell.appendChild(createSavingsPill("Gagal", "error"));
      return cell;
    }

    if (!file.compressedLabel) {
      const dash = document.createElement("span");
      dash.className = "result-placeholder";
      dash.textContent = "—";
      cell.appendChild(dash);
      return cell;
    }

    const sizeEl = document.createElement("span");
    sizeEl.className = "result-size";
    sizeEl.textContent = file.compressedLabel;
    cell.appendChild(sizeEl);

    if (file.savingsPercent > 0) {
      cell.appendChild(createSavingsPill(`-${file.savingsPercent}%`, ""));
    } else if (file.converted && file.outputExtension) {
      cell.appendChild(createSavingsPill(file.outputExtension.toUpperCase(), "converted"));
    } else {
      cell.appendChild(createSavingsPill("0%", "neutral"));
    }
    return cell;
  }

  function createSavingsPill(text, modifier) {
    const pill = document.createElement("span");
    pill.className = modifier ? `savings-pill ${modifier}` : "savings-pill";
    pill.textContent = text;
    return pill;
  }

  function buildStatusCell(file) {
    const cell = document.createElement("div");
    cell.className = "file-cell-status";

    const line = document.createElement("div");
    line.className = "status-line";

    const dot = document.createElement("span");
    dot.className = "status-dot";

    const label = document.createElement("span");
    label.textContent = formatStatusLabel(file);
    label.title = file.detail || label.textContent;

    line.append(dot, label);
    cell.appendChild(line);

    if (file.status === "running") {
      const track = document.createElement("div");
      track.className = "row-progress";
      const fill = document.createElement("div");
      fill.className = "row-progress-fill";
      track.appendChild(fill);
      cell.appendChild(track);
    }

    return cell;
  }

  function formatStatusLabel(file) {
    if (file.status === "running") return "Memproses...";
    if (file.status === "success") return file.converted ? "Terkonversi" : "Selesai";
    if (file.status === "optimal") return "Sudah optimal";
    if (file.status === "failed") return "Gagal";
    return "Siap";
  }

  function buildFileActions(file) {
    const container = document.createElement("div");
    container.className = "file-actions";

    if (file.outputPath) {
      const revealBtn = document.createElement("button");
      revealBtn.type = "button";
      revealBtn.className = "card-action-btn";
      revealBtn.title = "Tampilkan file hasil di Explorer";
      revealBtn.innerHTML =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 19a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1M5 19h14a2 2 0 0 0 2-2l1-5H7l-2 7z"/></svg>';
      revealBtn.addEventListener("click", () => window.pywebview.api.reveal_in_explorer(file.outputPath));
      container.appendChild(revealBtn);
    }

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "card-action-btn remove";
    removeBtn.title = "Hapus dari daftar";
    removeBtn.disabled = state.isRunning;
    removeBtn.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6L6 18M6 6l12 12" stroke-linecap="round"/></svg>';
    removeBtn.addEventListener("click", () => handleRemoveFile(file.path));
    container.appendChild(removeBtn);

    return container;
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme") || "light";
    const next = current === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem(THEME_STORAGE_KEY, next);
  }

  function restoreSavedTheme() {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  }

  function showToast(message, tone = "info") {
    const toast = document.createElement("div");
    toast.className = `toast ${tone}`;
    toast.textContent = message;
    dom.toastContainer.appendChild(toast);
    window.setTimeout(() => toast.remove(), TOAST_LIFETIME_MS);
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }

  async function checkUpdatesSilently() {
    if (!isBridgeReady() || state.update.isChecking || state.update.isDownloading) return;
    state.update.isManualCheck = false;
    await startUpdateCheckRequest();
  }

  async function checkUpdatesManually() {
    if (!isBridgeReady() || state.update.isChecking || state.update.isDownloading) return;
    state.update.isManualCheck = true;
    await startUpdateCheckRequest();
  }

  async function startUpdateCheckRequest() {
    state.update.isChecking = true;
    dom.btnCheckUpdate.classList.add("checking");
    dom.btnCheckUpdate.disabled = true;
    try {
      const response = await window.pywebview.api.check_for_updates();
      if (!response || !response.started) {
        finishUpdateCheckIndicator();
      }
    } catch (error) {
      finishUpdateCheckIndicator();
      if (state.update.isManualCheck) {
        showToast(`Gagal mengecek pembaruan: ${error.message || error}`, "error");
      }
    }
  }

  function finishUpdateCheckIndicator() {
    state.update.isChecking = false;
    dom.btnCheckUpdate.classList.remove("checking");
    dom.btnCheckUpdate.disabled = false;
  }

  function handleUpdateChecked(payload) {
    finishUpdateCheckIndicator();
    const isManual = state.update.isManualCheck;
    state.update.isManualCheck = false;

    if (payload.status === "update_available") {
      state.update.info = payload;
      state.update.isReady = false;
      dom.updateDot.classList.remove("hidden");
      showUpdateAvailableBanner(payload);
      if (isManual) {
        showToast(`Pembaruan Celeris v${payload.latestVersion} tersedia!`, "info");
      }
      return;
    }

    dom.updateDot.classList.add("hidden");
    if (!isManual) return;

    if (payload.status === "up_to_date") {
      showToast(`Celeris sudah versi terbaru (v${payload.currentVersion}).`, "success");
      return;
    }
    showToast(payload.error || "Gagal mengecek pembaruan.", "error");
  }

  function showUpdateAvailableBanner(info) {
    dom.updateBannerTitle.textContent = `Celeris v${info.latestVersion} tersedia`;
    if (info.assetSizeLabel) {
      dom.updateSizePill.textContent = info.assetSizeLabel;
      dom.updateSizePill.classList.remove("hidden");
    } else {
      dom.updateSizePill.classList.add("hidden");
    }
    dom.updateBannerSub.textContent =
      info.releaseNotes || "Klik Update & Restart untuk memperbarui langsung dari aplikasi.";
    dom.updateProgressTrack.classList.add("hidden");
    dom.updateProgressFill.style.width = "0%";
    dom.btnUpdateNow.textContent = "Update & Restart";
    dom.btnUpdateNow.disabled = false;
    dom.btnUpdateNow.classList.remove("hidden");
    dom.btnCancelUpdate.classList.add("hidden");
    dom.btnDismissUpdate.classList.remove("hidden");
    dom.updateBanner.classList.remove("hidden");
  }

  async function handleUpdateNowClick() {
    if (!isBridgeReady() || state.update.isDownloading || state.update.isInstalling) return;
    if (state.update.isReady) {
      await launchDownloadedUpdate();
      return;
    }
    await startUpdateDownload();
  }

  async function startUpdateDownload() {
    const response = await window.pywebview.api.start_update_download();
    if (!response || !response.started) {
      showToast((response && response.error) || "Gagal memulai unduhan update.", "error");
      return;
    }
    state.update.isDownloading = true;
    dom.updateBannerSub.textContent = "Menghubungkan dan mengunduh pembaruan...";
    dom.updateProgressTrack.classList.remove("hidden");
    dom.updateProgressFill.style.width = "0%";
    dom.btnUpdateNow.classList.add("hidden");
    dom.btnCancelUpdate.classList.remove("hidden");
    dom.btnCancelUpdate.disabled = false;
    dom.btnDismissUpdate.classList.add("hidden");
  }

  function handleUpdateProgress(progress) {
    const pct = Math.max(0, Math.min(100, progress.percent || 0));
    dom.updateProgressFill.style.width = `${pct}%`;
    const sizeText = progress.totalLabel
      ? `${progress.downloadedLabel} / ${progress.totalLabel}`
      : progress.downloadedLabel;
    dom.updateBannerSub.textContent = `Mengunduh pembaruan... ${Math.round(pct)}% (${sizeText})`;
  }

  async function handleUpdateReady(payload) {
    state.update.isDownloading = false;
    state.update.isReady = true;
    dom.updateProgressFill.style.width = "100%";
    dom.btnCancelUpdate.classList.add("hidden");
    dom.updateBannerSub.textContent = `Unduhan v${payload.version || ""} selesai. Memasang & memulai ulang...`;
    await launchDownloadedUpdate();
  }

  async function launchDownloadedUpdate() {
    state.update.isInstalling = true;
    dom.btnUpdateNow.classList.add("hidden");
    try {
      const response = await window.pywebview.api.install_downloaded_update();
      if (!response || !response.launched) {
        state.update.isInstalling = false;
        dom.btnUpdateNow.textContent = "Pasang Sekarang";
        dom.btnUpdateNow.classList.remove("hidden");
        dom.btnDismissUpdate.classList.remove("hidden");
        showToast((response && response.error) || "Gagal menjalankan installer update.", "error");
      }
    } catch (error) {
      state.update.isInstalling = false;
      dom.btnUpdateNow.textContent = "Pasang Sekarang";
      dom.btnUpdateNow.classList.remove("hidden");
      dom.btnDismissUpdate.classList.remove("hidden");
      showToast(`Gagal memasang update: ${error.message || error}`, "error");
    }
  }

  async function handleCancelUpdate() {
    if (!isBridgeReady() || !state.update.isDownloading) return;
    dom.btnCancelUpdate.disabled = true;
    dom.updateBannerSub.textContent = "Membatalkan unduhan...";
    await window.pywebview.api.cancel_update_download();
  }

  function handleUpdateCancelled() {
    state.update.isDownloading = false;
    if (state.update.info) {
      showUpdateAvailableBanner(state.update.info);
    }
    showToast("Unduhan pembaruan dibatalkan.", "info");
  }

  function handleUpdateError(payload) {
    state.update.isDownloading = false;
    state.update.isInstalling = false;
    if (state.update.info) {
      showUpdateAvailableBanner(state.update.info);
    }
    showToast((payload && payload.message) || "Gagal mengunduh pembaruan.", "error");
  }

  function dismissUpdateBanner() {
    if (state.update.isDownloading || state.update.isInstalling) return;
    dom.updateBanner.classList.add("hidden");
  }

  function handleOpenReleaseNotes() {
    if (!isBridgeReady()) return;
    window.pywebview.api.open_release_page();
  }
})();
