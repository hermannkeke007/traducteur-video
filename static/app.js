const dropzone = document.getElementById("dropzone");
const videoInput = document.getElementById("video-input");
const dropzoneLabel = document.getElementById("dropzone-label");
const fileMeta = document.getElementById("file-meta");
const form = document.getElementById("translate-form");
const submitBtn = document.getElementById("submit-btn");
const cancelBtn = document.getElementById("cancel-btn");

const sourceLangSel = document.getElementById("source-lang");
const targetLangSel = document.getElementById("target-lang");
const swapLangsBtn = document.getElementById("swap-langs-btn");
const outputModeSel = document.getElementById("output-mode");
const videoQualitySel = document.getElementById("video-quality");
const qualityField = document.getElementById("quality-field");
const whisperModelSel = document.getElementById("whisper-model");
const voiceIdSel = document.getElementById("voice-id");
const voiceField = document.getElementById("voice-field");
const previewVoiceBtn = document.getElementById("preview-voice-btn");
const voicePreviewStatus = document.getElementById("voice-preview-status");
const voicePreviewAudio = document.getElementById("voice-preview-audio");
const outputDirInput = document.getElementById("output-dir");
const browseFolderBtn = document.getElementById("browse-folder-btn");
const openFolderBtn = document.getElementById("open-folder-btn");
const outputNamePreview = document.getElementById("output-name-preview");
const dubExtraRow = document.getElementById("dub-extra-row");
const bgVolumeSel = document.getElementById("bg-volume");
const subtitleModeSel = document.getElementById("subtitle-mode");
const domainGlossarySel = document.getElementById("domain-glossary");
const glossTermInput = document.getElementById("gloss-term");
const glossTranslationInput = document.getElementById("gloss-translation");
const glossPronunciationInput = document.getElementById("gloss-pronunciation");
const glossAddBtn = document.getElementById("gloss-add-btn");
const customGlossaryList = document.getElementById("custom-glossary-list");
const customGlossaryBadge = document.getElementById("custom-glossary-badge");
const customGlossaryStatus = document.getElementById("custom-glossary-status");

const emptyState = document.getElementById("empty-state");
const selectedFilesBox = document.getElementById("selected-files-box");
const selectedFilesCount = document.getElementById("selected-files-count");
const selectedFilesList = document.getElementById("selected-files-list");
const clearFilesBtn = document.getElementById("clear-files-btn");
const progressPanel = document.getElementById("progress-panel");
const stageBadge = document.getElementById("stage-badge");
const progressMsg = document.getElementById("progress-message");
const progressPct = document.getElementById("progress-pct");
const progressBar = document.getElementById("progress-bar");
const batchQueueEl = document.getElementById("batch-queue");
const logsPre = document.getElementById("logs-pre");
const errorBox = document.getElementById("error-box");

const resultPanel = document.getElementById("result-panel");
const downloadLinks = document.getElementById("download-links");
const savedPathBanner = document.getElementById("saved-path-banner");
const savedPathText = document.getElementById("saved-path-text");
const resultOpenFolderBtn = document.getElementById("result-open-folder-btn");
const playerWrap = document.getElementById("player-wrap");
const resultVideo = document.getElementById("result-video");
const resultTrack = document.getElementById("result-track");
const segmentsList = document.getElementById("segments-list");
const rerenderBtn = document.getElementById("rerender-btn");

let selectedFiles = [];
let currentJobId = null;
let currentBatchId = null;
let pollTimer = null;
let currentSegments = [];
let lastOutputDir = "";
let allVoices = [];
let isPublicMode = false;
let latestBatchJobs = [];
let customGlossaryEntries = [];

function renderCustomGlossary() {
  const count = customGlossaryEntries.length;
  customGlossaryBadge.textContent = `${count} terme${count > 1 ? "s" : ""}`;
  if (count === 0) {
    customGlossaryList.innerHTML = "";
    return;
  }
  customGlossaryList.innerHTML = customGlossaryEntries
    .map((e, idx) => {
      const parts = [];
      if (e.translation) parts.push(`→ ${escapeHtml(e.translation)}`);
      if (e.pronunciation) parts.push(`🔊 "${escapeHtml(e.pronunciation)}"`);
      const meta = parts.length ? `<span class="glossary-entry-meta">${parts.join(" · ")}</span>` : "";
      return `<div class="glossary-entry-row">
        <div class="glossary-entry-main">
          <strong>${escapeHtml(e.term)}</strong>
          ${meta}
        </div>
        <button type="button" class="remove-file-btn" data-gloss-remove="${idx}" title="Supprimer">✕</button>
      </div>`;
    })
    .join("");

  customGlossaryList.querySelectorAll("[data-gloss-remove]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.glossRemove);
      customGlossaryEntries.splice(idx, 1);
      await persistCustomGlossary();
    });
  });
}

async function persistCustomGlossary() {
  try {
    localStorage.setItem("customGlossaryEntries", JSON.stringify(customGlossaryEntries));
  } catch {
    // Stockage navigateur indisponible
  }
  renderCustomGlossary();

  if (isPublicMode) {
    customGlossaryStatus.textContent = "Enregistré dans ton navigateur pour tes prochains traitements.";
    return;
  }
  try {
    const res = await fetch("/api/glossary", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ entries: customGlossaryEntries }),
    });
    if (res.ok) {
      const payload = await res.json();
      customGlossaryEntries = payload.entries || customGlossaryEntries;
      renderCustomGlossary();
      customGlossaryStatus.textContent = "Dictionnaire sauvegardé localement.";
    }
  } catch {
    customGlossaryStatus.textContent = "Enregistré dans le navigateur.";
  }
}

async function addCustomGlossaryEntry() {
  const term = glossTermInput.value.trim();
  const translation = glossTranslationInput.value.trim();
  const pronunciation = glossPronunciationInput.value.trim();
  if (!term) {
    customGlossaryStatus.textContent = "Saisis d'abord un mot ou un sigle.";
    glossTermInput.focus();
    return;
  }
  const existingIdx = customGlossaryEntries.findIndex(
    (e) => e.term.toLowerCase() === term.toLowerCase()
  );
  const entry = { term, translation, pronunciation };
  if (existingIdx >= 0) {
    customGlossaryEntries[existingIdx] = entry;
  } else {
    customGlossaryEntries.push(entry);
  }
  glossTermInput.value = "";
  glossTranslationInput.value = "";
  glossPronunciationInput.value = "";
  await persistCustomGlossary();
  glossTermInput.focus();
}

glossAddBtn.addEventListener("click", addCustomGlossaryEntry);
[glossTermInput, glossTranslationInput, glossPronunciationInput].forEach((input) => {
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addCustomGlossaryEntry();
    }
  });
});

async function loadConfig() {
  const res = await fetch("/api/config");
  const data = await res.json();

  isPublicMode = Boolean(data.public_mode);
  const outputDirField = outputDirInput.closest(".field");
  if (outputDirField) {
    outputDirField.classList.toggle("hidden", isPublicMode);
  }
  if (resultOpenFolderBtn) {
    resultOpenFolderBtn.classList.toggle("hidden", isPublicMode);
  }

  allVoices = data.voices || [];
  sourceLangSel.innerHTML = (data.source_languages || [])
    .map((l) => `<option value="${l.code}" ${l.code === "en" ? "selected" : ""}>${l.label}</option>`)
    .join("");
  targetLangSel.innerHTML = (data.target_languages || [])
    .map((l) => `<option value="${l.code}" ${l.code === "fr" ? "selected" : ""}>${l.label}</option>`)
    .join("");

  outputModeSel.innerHTML = data.output_modes
    .map((m) => `<option value="${m.id}">${m.label}</option>`)
    .join("");
  videoQualitySel.innerHTML = (data.quality_presets || [])
    .map((q) => `<option value="${q.id}" ${q.id === "high" ? "selected" : ""}>${q.label}</option>`)
    .join("");
  whisperModelSel.innerHTML = data.whisper_models
    .map((m) => `<option value="${m.id}" ${m.id === "base" ? "selected" : ""}>${m.label}</option>`)
    .join("");
  domainGlossarySel.innerHTML = (data.domain_glossaries || [])
    .map((g) => `<option value="${g.id}" ${g.id === "network_telecom" ? "selected" : ""}>${g.label}</option>`)
    .join("");

  const savedDir = localStorage.getItem("preferredOutputDir");
  outputDirInput.value = savedDir || data.default_output_dir || "";

  let localEntries = [];
  try {
    localEntries = JSON.parse(localStorage.getItem("customGlossaryEntries") || "[]");
    if (!Array.isArray(localEntries)) localEntries = [];
  } catch {
    localEntries = [];
  }
  if (!isPublicMode && Array.isArray(data.custom_glossary) && data.custom_glossary.length > 0) {
    customGlossaryEntries = data.custom_glossary;
  } else {
    customGlossaryEntries = localEntries;
  }
  renderCustomGlossary();

  updateVoicesForTarget();
  updateModeVisibility();
}

function updateVoicesForTarget() {
  const tgt = targetLangSel.value || "fr";
  const matching = allVoices.filter((v) => v.lang === tgt);
  const list = matching.length > 0 ? matching : allVoices;
  voiceIdSel.innerHTML = list
    .map((v) => `<option value="${v.id}">${v.label}</option>`)
    .join("");
  voicePreviewAudio.pause();
  voicePreviewAudio.classList.add("hidden");
  voicePreviewStatus.classList.add("hidden");
  submitBtn.textContent = `Lancer la traduction (${tgt.toUpperCase()})`;
  updateOutputNamePreview();
}

targetLangSel.addEventListener("change", updateVoicesForTarget);

swapLangsBtn.addEventListener("click", () => {
  const src = sourceLangSel.value;
  const tgt = targetLangSel.value;
  if (src === "auto") return;
  const hasTgtAsSource = Array.from(sourceLangSel.options).some((o) => o.value === tgt);
  const hasSrcAsTarget = Array.from(targetLangSel.options).some((o) => o.value === src);
  if (hasTgtAsSource && hasSrcAsTarget) {
    sourceLangSel.value = tgt;
    targetLangSel.value = src;
    updateVoicesForTarget();
  }
});

function updateOutputNamePreview() {
  const tgt = (targetLangSel.value || "fr").toLowerCase();
  if (selectedFiles.length === 0) {
    outputNamePreview.innerHTML = `La vidéo traduite et ses sous-titres seront enregistrés avec le suffixe <code>_${escapeHtml(tgt)}</code>.`;
    return;
  }
  const mode = outputModeSel.value;
  if (selectedFiles.length === 1) {
    const first = selectedFiles[0];
    const dot = first.name.lastIndexOf(".");
    const stem = dot > 0 ? first.name.slice(0, dot) : first.name;
    const suffix = `_${tgt}`;
    const outStem = stem.toLowerCase().endsWith(suffix) || stem.toLowerCase().endsWith(` ${tgt}`) ? stem : `${stem}${suffix}`;
    if (mode === "srt_only") {
      outputNamePreview.innerHTML = `Fichier généré : <strong>${escapeHtml(outStem)}.srt</strong>`;
    } else {
      outputNamePreview.innerHTML = `Fichiers générés : <strong>${escapeHtml(outStem)}.mp4</strong> et <strong>${escapeHtml(outStem)}.srt</strong>`;
    }
    return;
  }
  const extDesc = mode === "srt_only" ? `_${escapeHtml(tgt)}.srt` : `_${escapeHtml(tgt)}.mp4 &amp; _${escapeHtml(tgt)}.srt`;
  outputNamePreview.innerHTML = `Lot de <strong>${selectedFiles.length} vidéos</strong> → nommage automatique <code>*${extDesc}</code>`;
}

outputDirInput.addEventListener("change", () => {
  localStorage.setItem("preferredOutputDir", outputDirInput.value.trim());
});

const folderModal = document.getElementById("folder-modal");
const folderCloseBtn = document.getElementById("folder-close-btn");
const folderIsolatedNote = document.getElementById("folder-isolated-note");
const folderShortcuts = document.getElementById("folder-shortcuts");
const folderUpBtn = document.getElementById("folder-up-btn");
const folderCurrentInput = document.getElementById("folder-current-input");
const folderList = document.getElementById("folder-list");
const folderNewNameInput = document.getElementById("folder-new-name");
const folderCreateBtn = document.getElementById("folder-create-btn");
const folderCancelBtn = document.getElementById("folder-cancel-btn");
const folderSelectBtn = document.getElementById("folder-select-btn");

let modalCurrentPath = "";
let modalParentPath = "";

async function loadFolderModal(targetPath) {
  const res = await fetch(`/api/folders?path=${encodeURIComponent(targetPath || "")}`);
  if (!res.ok) return;
  const data = await res.json();

  modalCurrentPath = data.current || "";
  modalParentPath = data.parent || "";
  folderCurrentInput.value = modalCurrentPath;
  folderUpBtn.disabled = !modalParentPath;

  folderShortcuts.innerHTML = (data.shortcuts || [])
    .map((s) => `<button type="button" class="shortcut-chip" data-path="${escapeHtml(s.path)}">${escapeHtml(s.label)}</button>`)
    .join("");
  folderShortcuts.querySelectorAll(".shortcut-chip").forEach((btn) => {
    btn.addEventListener("click", () => loadFolderModal(btn.dataset.path));
  });

  const folders = data.folders || [];
  if (folders.length === 0) {
    folderList.innerHTML = `<div class="folder-empty">Aucun sous-dossier ici.</div>`;
  } else {
    folderList.innerHTML = folders
      .map((f) => `<button type="button" class="folder-item" data-path="${escapeHtml(f.path)}">📁 ${escapeHtml(f.name)}</button>`)
      .join("");
    folderList.querySelectorAll(".folder-item").forEach((btn) => {
      btn.addEventListener("click", () => loadFolderModal(btn.dataset.path));
    });
  }
}

function closeFolderModal() {
  folderModal.classList.add("hidden");
}

folderUpBtn.addEventListener("click", () => {
  if (modalParentPath) loadFolderModal(modalParentPath);
});

async function createSubfolderInModal() {
  const name = folderNewNameInput.value.trim();
  if (!name) return;
  folderCreateBtn.disabled = true;
  try {
    const res = await fetch("/api/folders/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ parent: modalCurrentPath, name }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Impossible de créer le dossier.");
    }
    const data = await res.json();
    folderNewNameInput.value = "";
    await loadFolderModal(data.path);
  } catch (err) {
    showError(err.message);
  } finally {
    folderCreateBtn.disabled = false;
  }
}

folderCreateBtn.addEventListener("click", createSubfolderInModal);
folderNewNameInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    createSubfolderInModal();
  }
});

folderSelectBtn.addEventListener("click", () => {
  if (modalCurrentPath) {
    outputDirInput.value = modalCurrentPath;
    localStorage.setItem("preferredOutputDir", modalCurrentPath);
  }
  closeFolderModal();
});

folderCloseBtn.addEventListener("click", closeFolderModal);
folderCancelBtn.addEventListener("click", closeFolderModal);
folderModal.addEventListener("click", (e) => {
  if (e.target === folderModal) closeFolderModal();
});

browseFolderBtn.addEventListener("click", async () => {
  browseFolderBtn.disabled = true;
  const oldText = browseFolderBtn.textContent;
  browseFolderBtn.textContent = "⏳ Ouverture...";
  try {
    const res = await fetch("/api/browse-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: outputDirInput.value.trim() }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Erreur lors de l'ouverture de l'explorateur Windows.");
    }
    const data = await res.json();
    if (data.isolated_desktop) {
      folderIsolatedNote.classList.remove("hidden");
      folderModal.classList.remove("hidden");
      await loadFolderModal(outputDirInput.value.trim());
    } else if (data.path) {
      outputDirInput.value = data.path;
      localStorage.setItem("preferredOutputDir", data.path);
    }
  } catch (err) {
    showError(err.message);
  } finally {
    browseFolderBtn.disabled = false;
    browseFolderBtn.textContent = oldText;
  }
});

async function openDirectoryInExplorer(dirPath) {
  await fetch("/api/open-folder", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path: dirPath }),
  });
}

openFolderBtn.addEventListener("click", () => {
  openDirectoryInExplorer(outputDirInput.value.trim());
});

resultOpenFolderBtn.addEventListener("click", () => {
  openDirectoryInExplorer(lastOutputDir || outputDirInput.value.trim());
});

previewVoiceBtn.addEventListener("click", async () => {
  const voiceId = voiceIdSel.value;
  if (!voiceId) return;

  previewVoiceBtn.disabled = true;
  voicePreviewStatus.classList.remove("hidden");
  voicePreviewStatus.textContent = "Préparation de l'extrait audio (téléchargement si première écoute)...";

  try {
    const url = `/api/voices/${encodeURIComponent(voiceId)}/preview?t=${Date.now()}`;
    const res = await fetch(url);
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Erreur lors de la synthèse.");
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    voicePreviewAudio.src = objUrl;
    voicePreviewAudio.classList.remove("hidden");
    voicePreviewStatus.textContent = `Aperçu prêt : ${voiceIdSel.options[voiceIdSel.selectedIndex].text}`;
    await voicePreviewAudio.play();
  } catch (err) {
    voicePreviewStatus.textContent = err.message;
  } finally {
    previewVoiceBtn.disabled = false;
  }
});

voiceIdSel.addEventListener("change", () => {
  voicePreviewAudio.pause();
  voicePreviewStatus.classList.add("hidden");
});

function updateModeVisibility() {
  const mode = outputModeSel.value;
  const needsDub = mode === "dub_and_burn_subs" || mode === "dub_only";
  voiceField.classList.toggle("hidden", !needsDub);
  bgVolumeSel.parentElement.classList.toggle("hidden", !needsDub);
  const hasVideo = mode !== "srt_only";
  qualityField.classList.toggle("hidden", !hasVideo);
  subtitleModeSel.parentElement.classList.toggle("hidden", mode === "srt_only" || mode === "dub_only");
  dubExtraRow.classList.toggle("hidden", !hasVideo && !needsDub);
  updateOutputNamePreview();
}

outputModeSel.addEventListener("change", updateModeVisibility);

function renderSelectedFiles() {
  const count = selectedFiles.length;
  submitBtn.disabled = count === 0;
  if (count === 0) {
    dropzoneLabel.innerHTML = `Glisse une ou plusieurs vidéos ici ou <span>clique pour choisir</span>`;
    fileMeta.textContent = "MP4, MKV, MOV, AVI, WebM, TS · Lot multi-vidéos accepté";
    selectedFilesBox.classList.add("hidden");
    selectedFilesList.innerHTML = "";
    updateOutputNamePreview();
    return;
  }

  const totalMb = selectedFiles.reduce((acc, f) => acc + f.size, 0) / (1024 * 1024);
  if (count === 1) {
    dropzoneLabel.innerHTML = `<strong>${escapeHtml(selectedFiles[0].name)}</strong>`;
    fileMeta.textContent = `${totalMb.toFixed(1)} Mo · Clique ou glisse pour ajouter d'autres vidéos`;
  } else {
    dropzoneLabel.innerHTML = `<strong>${count} vidéos prêtes pour le lot</strong>`;
    fileMeta.textContent = `${totalMb.toFixed(1)} Mo au total · Traitement séquentiel automatique`;
  }

  selectedFilesCount.textContent = `${count} vidéo${count > 1 ? "s" : ""} dans le lot`;
  selectedFilesBox.classList.remove("hidden");
  selectedFilesList.innerHTML = selectedFiles
    .map((f, i) => {
      const mb = (f.size / (1024 * 1024)).toFixed(1);
      return `<div class="selected-file-row">
        <span class="selected-file-name" title="${escapeHtml(f.name)}">${i + 1}. ${escapeHtml(f.name)}</span>
        <span class="selected-file-size">${mb} Mo</span>
        <button type="button" class="remove-file-btn" data-remove-idx="${i}" title="Retirer">✕</button>
      </div>`;
    })
    .join("");

  selectedFilesList.querySelectorAll(".remove-file-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.removeIdx);
      selectedFiles.splice(idx, 1);
      renderSelectedFiles();
    });
  });
  updateOutputNamePreview();
}

function addSelectedFiles(fileList) {
  const incoming = Array.from(fileList || []);
  for (const f of incoming) {
    const exists = selectedFiles.some((x) => x.name === f.name && x.size === f.size);
    if (!exists) selectedFiles.push(f);
  }
  renderSelectedFiles();
}

clearFilesBtn.addEventListener("click", () => {
  selectedFiles = [];
  videoInput.value = "";
  renderSelectedFiles();
});

dropzone.addEventListener("click", () => videoInput.click());
dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") videoInput.click();
});
videoInput.addEventListener("change", () => {
  if (videoInput.files.length > 0) {
    addSelectedFiles(videoInput.files);
    videoInput.value = "";
  }
});
dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files.length > 0) addSelectedFiles(e.dataTransfer.files);
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (selectedFiles.length === 0) return;

  stopPolling();
  errorBox.classList.add("hidden");
  resultPanel.classList.add("hidden");
  emptyState.classList.add("hidden");
  progressPanel.classList.remove("hidden");
  batchQueueEl.classList.add("hidden");
  batchQueueEl.innerHTML = "";
  currentJobId = null;
  currentBatchId = null;
  latestBatchJobs = [];
  submitBtn.disabled = true;
  cancelBtn.classList.remove("hidden");

  stageBadge.textContent = "Envoi";
  progressMsg.textContent =
    selectedFiles.length > 1
      ? `Envoi de ${selectedFiles.length} vidéos vers la file locale...`
      : "Envoi de la vidéo vers le moteur local...";
  progressPct.textContent = "0%";
  progressBar.style.width = "0%";
  logsPre.textContent = "";

  const formData = new FormData();
  for (const file of selectedFiles) {
    formData.append("videos", file);
  }
  formData.append("source_lang", sourceLangSel.value);
  formData.append("target_lang", targetLangSel.value);
  formData.append("output_mode", outputModeSel.value);
  formData.append("video_quality", videoQualitySel.value);
  formData.append("whisper_model", whisperModelSel.value);
  formData.append("voice_id", voiceIdSel.value);
  const bgChoice = bgVolumeSel.value;
  if (bgChoice.startsWith("separate:")) {
    formData.append("separate_vocals", "true");
    formData.append("background_volume", bgChoice.split(":")[1] || "0.75");
  } else {
    formData.append("separate_vocals", "false");
    formData.append("background_volume", bgChoice);
  }
  formData.append("subtitle_mode", subtitleModeSel.value);
  formData.append("domain_glossary", domainGlossarySel.value);
  formData.append("custom_glossary", JSON.stringify(customGlossaryEntries));
  formData.append("output_dir", outputDirInput.value.trim());

  try {
    const res = await fetch("/api/batches", { method: "POST", body: formData });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Erreur lors de la création du lot.");
    }
    const { batch_id, job_ids } = await res.json();
    currentBatchId = batch_id;
    currentJobId = job_ids[0] || null;
    localStorage.setItem("lastBatchId", batch_id);
    localStorage.removeItem("lastJobId");
    startBatchPolling(batch_id);
  } catch (err) {
    showError(err.message);
    submitBtn.disabled = false;
    cancelBtn.classList.add("hidden");
  }
});

cancelBtn.addEventListener("click", async () => {
  if (currentBatchId) {
    await fetch(`/api/batches/${currentBatchId}/cancel`, { method: "POST" });
  } else if (currentJobId) {
    await fetch(`/api/jobs/${currentJobId}/cancel`, { method: "POST" });
  }
  cancelBtn.disabled = true;
});

function startPolling(jobId) {
  stopPolling();
  pollTimer = setInterval(() => fetchJobStatus(jobId), 900);
  fetchJobStatus(jobId);
}

function startBatchPolling(batchId) {
  stopPolling();
  pollTimer = setInterval(() => fetchBatchStatus(batchId), 900);
  fetchBatchStatus(batchId);
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

const STATUS_LABELS = {
  queued: "En file",
  running: "En cours",
  completed: "Terminé",
  failed: "Erreur",
  cancelled: "Annulé",
};

function renderBatchQueue(batch) {
  const jobs = batch.jobs || [];
  latestBatchJobs = jobs;
  if (jobs.length <= 1) {
    batchQueueEl.classList.add("hidden");
    return;
  }

  batchQueueEl.classList.remove("hidden");
  batchQueueEl.innerHTML = jobs
    .map((j, idx) => {
      const files = j.files || {};
      const statusTxt = STATUS_LABELS[j.status] || j.status;
      const isSelected = j.job_id === currentJobId && !resultPanel.classList.contains("hidden");
      const actions = [];
      if (j.status === "completed") {
        actions.push(`<button type="button" class="btn-secondary btn-compact batch-preview-btn" data-job-id="${j.job_id}">👁 Aperçu</button>`);
        if (files.video) {
          actions.push(`<a class="btn-dl" href="${files.video}?download=true">⬇ .mp4</a>`);
        }
        if (files.srt_fr) {
          actions.push(`<a class="btn-dl" href="${files.srt_fr}?download=true">⬇ .srt</a>`);
        }
      }
      const errLine = j.error ? `<div class="mini-status" style="color:#fca5a5;">${escapeHtml(j.error)}</div>` : "";
      return `
        <div class="batch-item ${isSelected ? "active-preview" : ""}">
          <div class="batch-item-top">
            <span class="batch-item-name">${idx + 1}. ${escapeHtml(j.filename)}</span>
            <span class="batch-pill ${j.status}">${statusTxt} · ${Math.round(j.progress)}%</span>
          </div>
          ${errLine}
          ${actions.length ? `<div class="batch-item-actions">${actions.join("")}</div>` : ""}
        </div>`;
    })
    .join("");

  batchQueueEl.querySelectorAll(".batch-preview-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = latestBatchJobs.find((x) => x.job_id === btn.dataset.jobId);
      if (target) {
        currentJobId = target.job_id;
        renderResults(target);
        renderBatchQueue(batch);
      }
    });
  });
}

async function fetchBatchStatus(batchId) {
  try {
    const res = await fetch(`/api/batches/${batchId}`);
    if (!res.ok) return;
    const batch = await res.json();
    const jobs = batch.jobs || [];

    const activeJob = jobs.find((j) => j.job_id === currentJobId) || jobs.find((j) => j.status === "running") || jobs[jobs.length - 1];
    if (batch.total > 1) {
      stageBadge.textContent = `Lot ${Math.min(batch.done_count + (batch.running ? 1 : 0), batch.total)}/${batch.total}`;
      progressMsg.textContent = batch.active_filename
        ? `${batch.active_filename} — ${batch.active_message}`
        : batch.active_message;
      progressPct.textContent = `${Math.round(batch.overall_progress)}%`;
      progressBar.style.width = `${batch.overall_progress}%`;
    } else if (activeJob) {
      stageBadge.textContent = activeJob.stage;
      progressMsg.textContent = activeJob.message;
      progressPct.textContent = `${Math.round(activeJob.progress)}%`;
      progressBar.style.width = `${activeJob.progress}%`;
    }

    const logSource = jobs.find((j) => j.status === "running") || activeJob;
    if (logSource) {
      logsPre.textContent = (logSource.logs || []).join("\n");
      logsPre.scrollTop = logsPre.scrollHeight;
    }

    const firstDone = jobs.find((j) => j.status === "completed");
    if (firstDone && resultPanel.classList.contains("hidden")) {
      currentJobId = firstDone.job_id;
      renderResults(firstDone);
    }

    renderBatchQueue(batch);

    if (batch.status !== "running") {
      stopPolling();
      submitBtn.disabled = selectedFiles.length === 0;
      cancelBtn.classList.add("hidden");
      cancelBtn.disabled = false;
      const shown = jobs.find((j) => j.job_id === currentJobId && j.status === "completed") || firstDone;
      if (shown) {
        currentJobId = shown.job_id;
        renderResults(shown);
        renderBatchQueue(batch);
      }
      const failedJob = jobs.find((j) => j.status === "failed" && j.error);
      if (failedJob && batch.completed === 0) {
        showError(failedJob.error);
      }
    }
  } catch (err) {
    console.error(err);
  }
}

async function fetchJobStatus(jobId) {
  try {
    const res = await fetch(`/api/jobs/${jobId}`);
    if (!res.ok) return;
    const job = await res.json();

    stageBadge.textContent = job.stage;
    progressMsg.textContent = job.message;
    progressPct.textContent = `${Math.round(job.progress)}%`;
    progressBar.style.width = `${job.progress}%`;
    logsPre.textContent = (job.logs || []).join("\n");
    logsPre.scrollTop = logsPre.scrollHeight;

    if (job.status === "completed") {
      stopPolling();
      submitBtn.disabled = selectedFiles.length === 0;
      cancelBtn.classList.add("hidden");
      cancelBtn.disabled = false;
      renderResults(job);
    } else if (job.status === "failed" || job.status === "cancelled") {
      stopPolling();
      submitBtn.disabled = selectedFiles.length === 0;
      cancelBtn.classList.add("hidden");
      cancelBtn.disabled = false;
      if (job.error) showError(job.error);
    }
  } catch (err) {
    console.error(err);
  }
}

function renderResults(job) {
  resultPanel.classList.remove("hidden");
  const files = job.files || {};
  lastOutputDir = job.output_dir || "";

  const savedTarget = job.output_video_path || job.output_srt_path || lastOutputDir;
  if (!isPublicMode && savedTarget) {
    savedPathBanner.classList.remove("hidden");
    savedPathText.textContent = savedTarget;
  } else {
    savedPathBanner.classList.add("hidden");
  }

  const tgt = (job.target_lang || "fr").toUpperCase();
  const src = (job.source_lang || "en").toUpperCase();
  const buttons = [];
  if (files.video) {
    buttons.push(`<a class="btn-dl" href="${files.video}?download=true">⬇ Télécharger Vidéo ${tgt} (.mp4)</a>`);
  }
  if (files.srt_fr) {
    buttons.push(`<a class="btn-dl" href="${files.srt_fr}?download=true">⬇ Sous-titres ${tgt} (.srt)</a>`);
  }
  if (files.srt_bilingual) {
    buttons.push(`<a class="btn-dl" href="${files.srt_bilingual}?download=true">⬇ Bilingue (.srt)</a>`);
  }
  if (files.srt_en) {
    buttons.push(`<a class="btn-dl" href="${files.srt_en}?download=true">⬇ Original ${src} (.srt)</a>`);
  }
  downloadLinks.innerHTML = buttons.join("");

  if (files.video) {
    const bust = `?t=${Date.now()}`;
    playerWrap.classList.remove("hidden");
    resultVideo.src = files.video + bust;
    if (files.vtt_fr) {
      resultTrack.src = files.vtt_fr + bust;
    }
    resultVideo.load();
  } else {
    playerWrap.classList.add("hidden");
  }

  currentSegments = job.segments || [];
  segmentsList.innerHTML = currentSegments
    .map(
      (seg, idx) => `
      <div class="segment-item">
        <div class="segment-time">#${seg.index} · ${fmtTime(seg.start)} → ${fmtTime(seg.end)}</div>
        <div class="segment-en">${escapeHtml(seg.text_en)}</div>
        <textarea class="segment-fr" data-idx="${idx}">${escapeHtml(seg.text_fr)}</textarea>
      </div>`
    )
    .join("");
}

rerenderBtn.addEventListener("click", async () => {
  if (!currentJobId || currentSegments.length === 0) return;

  const textareas = segmentsList.querySelectorAll(".segment-fr");
  textareas.forEach((ta) => {
    const i = Number(ta.dataset.idx);
    currentSegments[i].text_fr = ta.value.trim();
  });

  rerenderBtn.disabled = true;
  errorBox.classList.add("hidden");

  try {
    const res = await fetch(`/api/jobs/${currentJobId}/rerender`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ segments: currentSegments }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Échec de la régénération.");
    }
    startPolling(currentJobId);
  } catch (err) {
    showError(err.message);
  } finally {
    rerenderBtn.disabled = false;
  }
});

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function fmtTime(sec) {
  const m = Math.floor(sec / 60);
  const s = (sec % 60).toFixed(1).padStart(4, "0");
  return `${String(m).padStart(2, "0")}:${s}`;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function restoreLastJob() {
  const savedBatchId = localStorage.getItem("lastBatchId");
  if (savedBatchId) {
    try {
      const res = await fetch(`/api/batches/${savedBatchId}`);
      if (res.ok) {
        currentBatchId = savedBatchId;
        emptyState.classList.add("hidden");
        progressPanel.classList.remove("hidden");
        await fetchBatchStatus(savedBatchId);
        const batch = await res.json();
        if (batch.status === "running") {
          cancelBtn.classList.remove("hidden");
          startBatchPolling(savedBatchId);
        }
        return;
      }
      localStorage.removeItem("lastBatchId");
    } catch (err) {
      console.error(err);
    }
  }

  const savedId = localStorage.getItem("lastJobId");
  if (!savedId) return;
  try {
    const res = await fetch(`/api/jobs/${savedId}`);
    if (!res.ok) {
      localStorage.removeItem("lastJobId");
      return;
    }
    const job = await res.json();
    currentJobId = savedId;
    emptyState.classList.add("hidden");
    progressPanel.classList.remove("hidden");
    stageBadge.textContent = job.stage;
    progressMsg.textContent = job.message;
    progressPct.textContent = `${Math.round(job.progress)}%`;
    progressBar.style.width = `${job.progress}%`;
    logsPre.textContent = (job.logs || []).join("\n");

    if (job.status === "running" || job.status === "queued") {
      cancelBtn.classList.remove("hidden");
      startPolling(savedId);
    } else if (job.status === "completed") {
      renderResults(job);
    } else if (job.error) {
      showError(job.error);
    }
  } catch (err) {
    console.error(err);
  }
}

loadConfig().then(restoreLastJob);
