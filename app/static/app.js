const state = {
  projects: [],
  activeProjectId: null,
  imports: [],
  activeImportId: null,
  messages: [],
  messageOffset: 0,
  messageTotal: 0,
  messageLimit: 100,
  selectedMessageIds: new Set(),
  profiles: [],
  workflows: [],
  selectedWorkflowId: null,
  workflowRuns: [],
  workflowRunOffset: 0,
  workflowRunLimit: 10,
  workflowRunTotal: 0,
  activeWorkflowRun: null,
  activeWorkflowNodeId: null,
  workflowPoll: null,
  analyses: [],
  findings: [],
  findingFacets: null,
  findingView: localStorage.getItem("tg-ai-insights-view") || "cards",
  findingOffset: 0,
  findingLimit: 25,
  findingTotal: 0,
  expandedFindingIds: new Set(),
  openrouterModels: [],
  openrouterConfigured: false,
  previewTimer: null,
  previewRequest: 0,
  authPoll: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function escapeHtml(value = "") {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function enhanceMarkdownReport(container) {
  if (!container || container.dataset.spoilersReady === "true") return;
  const nodes = [...container.children];
  if (!nodes.some((node) => /^H[2-4]$/.test(node.tagName))) return;

  const content = document.createDocumentFragment();
  const sections = [];
  nodes.forEach((node) => {
    if (/^H[2-4]$/.test(node.tagName)) {
      const level = Number(node.tagName.slice(1));
      while (sections.length && sections.at(-1).level >= level) sections.pop();

      const details = document.createElement("details");
      details.className = `report-section report-section-level-${level}`;
      details.open = level === 2;
      const summary = document.createElement("summary");
      summary.append(node.cloneNode(true));
      const body = document.createElement("div");
      body.className = "report-section-body";
      details.append(summary, body);
      (sections.at(-1)?.body || content).append(details);
      sections.push({ level, body });
      return;
    }
    (sections.at(-1)?.body || content).append(node);
  });

  const toolbar = document.createElement("div");
  toolbar.className = "report-spoiler-toolbar";
  toolbar.innerHTML = `
    <span>Секції звіту</span>
    <button type="button" data-report-sections="expand">Розгорнути все</button>
    <button type="button" data-report-sections="collapse">Згорнути все</button>
  `;
  toolbar.addEventListener("click", (event) => {
    const button = event.target.closest("[data-report-sections]");
    if (!button) return;
    const open = button.dataset.reportSections === "expand";
    container.querySelectorAll("details.report-section").forEach((section) => {
      section.open = open;
    });
  });
  container.replaceChildren(toolbar, content);
  container.dataset.spoilersReady = "true";
}

function showToast(message, error = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.className = error ? "show error" : "show";
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { toast.className = ""; }, 4200);
}

function setBusy(active, text = "Працюю…") {
  $("#busy-text").textContent = text;
  $("#busy").classList.toggle("hidden", !active);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      detail = formatApiDetail(body.detail) || detail;
    } catch {
      detail = await response.text() || detail;
    }
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

async function loadProjects() {
  const payload = await api("/api/projects");
  state.projects = payload.items;
  state.activeProjectId = payload.active_project_id;
  const select = $("#project-select");
  select.innerHTML = state.projects.map((project) => `
    <option value="${project.id}" ${project.id === state.activeProjectId ? "selected" : ""}>
      ${escapeHtml(project.name)}
    </option>
  `).join("");
  const active = state.projects.find((project) => project.id === state.activeProjectId);
  $("#project-picker-value").textContent = active?.name || "—";
  $("#project-menu").innerHTML = state.projects.map((project) => `
    <button
      class="project-menu-option"
      type="button"
      role="option"
      data-project-id="${escapeHtml(project.id)}"
      aria-selected="${project.id === state.activeProjectId}"
    >
      <span class="project-menu-option-accent" style="background:${escapeHtml(project.color || "#9cff57")}"></span>
      <span class="project-menu-option-name">${escapeHtml(project.name)}</span>
      <span class="project-menu-option-check" aria-hidden="true">✓</span>
    </button>
  `).join("");
  $("#project-accent").style.background = active?.color || "#9cff57";
  $("#project-meta").textContent = active
    ? `${active.import_count} імпортів · ${active.analysis_count} аналізів`
    : "Локальний проєкт";
}

function setProjectMenuOpen(open, focusSelected = false) {
  const button = $("#project-picker-button");
  const menu = $("#project-menu");
  button.setAttribute("aria-expanded", String(open));
  menu.classList.toggle("hidden", !open);
  if (open && focusSelected) {
    requestAnimationFrame(() => (
      menu.querySelector('[aria-selected="true"]') || menu.querySelector(".project-menu-option")
    )?.focus());
  }
}

async function activateProject(projectId) {
  if (!projectId || projectId === state.activeProjectId) {
    setProjectMenuOpen(false);
    return;
  }
  try {
    setProjectMenuOpen(false);
    setBusy(true, "Перемикаю проєкт…");
    await api(`/api/projects/${projectId}/activate`, { method: "POST" });
    await loadProjects();
    await reloadProjectScope();
    showToast("Проєкт перемкнено — дані та запуски ізольовано");
  } catch (error) {
    showToast(error.message, true);
    await loadProjects();
  } finally {
    setBusy(false);
  }
}

async function reloadProjectScope() {
  clearTimeout(state.workflowPoll);
  state.activeImportId = null;
  state.messages = [];
  state.messageTotal = 0;
  state.selectedMessageIds.clear();
  state.messageOffset = 0;
  state.workflowRunOffset = 0;
  state.workflowRuns = [];
  state.activeWorkflowRun = null;
  state.activeWorkflowNodeId = null;
  state.findingFacets = null;
  $("#messages-list").className = "messages-list empty-state";
  $("#messages-list").textContent = "Оберіть імпорт у цьому проєкті.";
  $("#live-result").className = "live-result markdown-body empty-state";
  $("#live-result").textContent = "Результат аналізу зʼявиться тут.";
  await Promise.all([
    loadImports(),
    loadWorkflows(),
    loadWorkflowRuns(),
    loadHistory(),
  ]);
  await loadFindingFacets();
  await loadInsights();
}

function formatApiDetail(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (typeof item === "string") return item;
      const location = Array.isArray(item?.loc)
        ? item.loc.filter((part) => part !== "body").join(".")
        : "";
      return `${location ? `${location}: ` : ""}${item?.msg || JSON.stringify(item)}`;
    }).join("; ");
  }
  if (detail && typeof detail === "object") {
    return detail.message || JSON.stringify(detail);
  }
  return "";
}

function switchView(name) {
  $$(".view").forEach((node) => node.classList.toggle("active", node.id === `view-${name}`));
  $$(".nav-item").forEach((node) => node.classList.toggle("active", node.dataset.view === name));
  const labels = { setup: "Підключення", import: "Імпорт", messages: "Повідомлення", analysis: "Аналіз", workflows: "Workflow", insights: "Insights", history: "Результати" };
  $("#view-title").textContent = labels[name];
  if (name === "messages") loadMessages();
  if (name === "analysis") schedulePreview();
  if (name === "workflows") {
    loadWorkflows();
    loadWorkflowRuns();
  }
  if (name === "insights") loadInsights();
  if (name === "history") loadHistory();
}

async function loadConfig() {
  const config = await api("/api/config");
  state.openrouterConfigured = config.openrouter_configured;
  $("#default-model").value = config.default_model;
  $("#analysis-model").value = config.default_model;
  $("#tg-config-badge").textContent = config.telegram_configured ? "Налаштовано" : "Не налаштовано";
  $("#tg-config-badge").classList.toggle("good", config.telegram_configured);
  $("#or-mini").textContent = config.openrouter_configured ? "OpenRouter готовий" : "OpenRouter не налаштовано";
  $("#or-dot").classList.toggle("on", config.openrouter_configured);
  if (config.openrouter_configured && !state.openrouterModels.length) {
    loadOpenRouterModels({ notify: false }).catch(() => {});
  }
  return config;
}

function normalizedCatalogModelId(modelId) {
  const match = String(modelId || "").match(
    /^(.*):(free|nitro|floor|thinking|extended|online)$/i,
  );
  return match ? match[1] : String(modelId || "");
}

function selectedModelMetadata() {
  const modelId = $("#analysis-model").value.trim();
  const catalogId = normalizedCatalogModelId(modelId);
  return state.openrouterModels.find(
    (item) => item.id === modelId || item.id === catalogId,
  ) || null;
}

function renderModelLimits(limits) {
  const hint = $("#model-limits-hint");
  if (!limits?.available) {
    hint.textContent = limits?.warning
      ? `Метадані моделі недоступні: ${limits.warning}`
      : "Модель не знайдена в каталозі OpenRouter; застосовано ручні ліміти.";
    return;
  }
  const context = Number(limits.context_length || 0);
  const maxOutput = Number(limits.max_completion_tokens || 0);
  const effectiveOutput = Number(limits.effective_max_tokens || 0);
  const maxInput = Number(limits.max_input_tokens || 0);
  hint.textContent = [
    context ? `контекст ${context.toLocaleString("uk-UA")} токенів` : null,
    maxInput ? `доступно для input ≈ ${maxInput.toLocaleString("uk-UA")}` : null,
    maxOutput ? `max output ${maxOutput.toLocaleString("uk-UA")}` : null,
    limits.clamped
      ? `output автоматично обмежено до ${effectiveOutput.toLocaleString("uk-UA")}`
      : null,
  ].filter(Boolean).join(" · ");
}

function applySelectedModelMetadata() {
  const metadata = selectedModelMetadata();
  if (!metadata) {
    renderModelLimits(null);
    return false;
  }
  const context = Number(
    metadata.top_provider?.context_length || metadata.context_length || 0,
  );
  const providerMaxOutput = Number(
    metadata.top_provider?.max_completion_tokens || 0,
  );
  const safety = context
    ? Math.max(512, Math.min(4096, Math.ceil(context * 0.02)))
    : 0;
  const contextOutputMax = context
    ? Math.max(64, context - safety - 1024)
    : 1000000;
  const maxOutput = providerMaxOutput
    ? Math.min(providerMaxOutput, contextOutputMax)
    : contextOutputMax;
  const outputInput = $("#max-tokens");
  outputInput.max = String(maxOutput || 1000000);
  let requested = Number(outputInput.value || 2000);
  const effective = Math.max(64, Math.min(requested, maxOutput || requested));
  const changed = effective !== requested;
  if (changed) outputInput.value = String(effective);
  renderModelLimits({
    available: true,
    context_length: context || null,
    max_completion_tokens: providerMaxOutput || null,
    effective_max_tokens: effective,
    max_input_tokens: context ? Math.max(0, context - effective - safety) : null,
    clamped: changed,
  });
  return changed;
}

async function loadOpenRouterModels({ notify = true } = {}) {
  const models = await api("/api/openrouter/models");
  state.openrouterModels = models;
  $("#analysis-model").setAttribute("list", "models-list");
  $("#models-list").innerHTML = models.map((model) =>
    `<option value="${escapeHtml(model.id)}">${escapeHtml(model.name)}</option>`
  ).join("");
  const changed = applySelectedModelMetadata();
  if (changed) schedulePreview();
  if (notify) showToast(`Завантажено ${models.length} моделей`);
  return models;
}

function renderAuth(auth) {
  ["#auth-idle", "#auth-qr", "#twofa-form", "#auth-ready"].forEach((id) => $(id).classList.add("hidden"));
  const status = auth.status;
  const badge = $("#auth-badge");
  badge.className = "badge";
  if (status === "authorized") {
    $("#auth-ready").classList.remove("hidden");
    const user = auth.user || {};
    $("#auth-user").textContent = `${user.title || "Telegram"}${user.username ? ` (@${user.username})` : ""}`;
    badge.textContent = "Підключено";
    badge.classList.add("good");
    $("#tg-mini").textContent = user.title || "Telegram підключено";
    $("#tg-dot").classList.add("on");
    clearInterval(state.authPoll);
  } else if (status === "waiting_for_scan") {
    $("#auth-qr").classList.remove("hidden");
    $("#qr-image").src = auth.qr_data_url;
    badge.textContent = "Очікує сканування";
    badge.classList.add("warn");
    startAuthPolling();
  } else if (status === "password_required") {
    $("#twofa-form").classList.remove("hidden");
    badge.textContent = "Потрібна 2FA";
    badge.classList.add("warn");
    clearInterval(state.authPoll);
  } else {
    $("#auth-idle").classList.remove("hidden");
    badge.textContent = status === "qr_expired" ? "QR протерміновано" : "Не підключено";
    $("#tg-mini").textContent = "Telegram не підключено";
    $("#tg-dot").classList.remove("on");
    if (auth.error && status !== "qr_expired") showToast(auth.error, true);
  }
}

async function refreshAuth() {
  try { renderAuth(await api("/api/telegram/status")); }
  catch (error) { showToast(error.message, true); }
}

function startAuthPolling() {
  clearInterval(state.authPoll);
  state.authPoll = setInterval(refreshAuth, 1800);
}

async function createQr() {
  try {
    setBusy(true, "Створюю QR-код…");
    renderAuth(await api("/api/telegram/qr", { method: "POST" }));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    setBusy(false);
  }
}

async function loadImports(selectId = null) {
  state.imports = await api("/api/imports");
  if (selectId) state.activeImportId = selectId;
  if (!state.activeImportId && state.imports.length) state.activeImportId = state.imports[0].id;
  if (state.activeImportId && !state.imports.some((item) => item.id === state.activeImportId)) {
    state.activeImportId = state.imports[0]?.id || null;
  }
  renderImports();
  syncImportSelects();
}

function renderImports() {
  const root = $("#imports-list");
  if (!state.imports.length) {
    root.className = "imports-list empty-state";
    root.textContent = "Ще немає імпортів.";
    return;
  }
  root.className = "imports-list";
  root.innerHTML = state.imports.map((item) => `
    <div class="import-item">
      <div>
        <h3>${escapeHtml(item.chat_title)}</h3>
        <p>${item.imported_count} повідомлень · ${new Date(item.created_at).toLocaleString("uk-UA")} · ID ${item.chat_id}</p>
      </div>
      <div class="import-actions">
        <button data-open="${item.id}" type="button">Переглянути</button>
        <button data-analyze="${item.id}" type="button">Аналіз</button>
        <button data-delete="${item.id}" type="button" title="Видалити">×</button>
      </div>
    </div>
  `).join("");
}

function syncImportSelects() {
  const options = state.imports.map((item) =>
    `<option value="${item.id}">${escapeHtml(item.chat_title)} (${item.imported_count})</option>`
  ).join("");
  ["#message-import-select", "#analysis-import-select", "#workflow-import-select"].forEach((selector) => {
    const select = $(selector);
    select.innerHTML = options || '<option value="">Немає імпортів</option>';
    if (state.activeImportId) select.value = state.activeImportId;
  });
  const insightsImport = $("#insights-import");
  if (insightsImport) {
    const previous = insightsImport.value;
    insightsImport.innerHTML = `<option value="">Усі імпорти</option>${options}`;
    insightsImport.value = previous || state.activeImportId || "";
  }
  updateAnalysisScope();
}

async function loadMessages(reset = false) {
  if (reset) state.messageOffset = 0;
  const importId = $("#message-import-select").value || state.activeImportId;
  if (!importId) return;
  state.activeImportId = importId;
  const search = $("#message-search").value.trim();
  const params = new URLSearchParams({
    limit: state.messageLimit,
    offset: state.messageOffset,
  });
  if (search) params.set("search", search);
  try {
    const result = await api(`/api/imports/${importId}/messages?${params}`);
    state.messages = result.items;
    state.messageTotal = result.total;
    renderMessages();
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderMessages() {
  const root = $("#messages-list");
  const currentImport = state.imports.find((item) => item.id === state.activeImportId);
  $("#messages-title").textContent = currentImport?.chat_title || "Повідомлення";
  if (!state.messages.length) {
    root.className = "messages-list empty-state";
    root.textContent = "За цим фільтром повідомлень немає.";
  } else {
    root.className = "messages-list";
    root.innerHTML = state.messages.map((message) => `
      <article class="message-item">
        <input class="message-check" type="checkbox" data-id="${message.id}" ${state.selectedMessageIds.has(message.id) ? "checked" : ""} aria-label="Вибрати повідомлення">
        <div class="message-meta">
          <strong>${escapeHtml(message.sender_name || "Невідомий автор")}</strong>
          <small>${new Date(message.date).toLocaleString("uk-UA")}</small>
          <small>${message.sender_username ? `@${escapeHtml(message.sender_username)}` : `ID ${message.sender_id || "—"}`}</small>
        </div>
        <div class="message-text">${escapeHtml(message.text || (message.has_media ? "Медіа без тексту" : "Порожнє повідомлення"))}</div>
        <div class="message-tags">
          <span>#${message.telegram_message_id}</span>
          ${message.has_media ? `<span>${escapeHtml(message.media_type || "media")}</span>` : ""}
        </div>
      </article>
    `).join("");
  }
  const start = state.messageTotal ? state.messageOffset + 1 : 0;
  const end = Math.min(state.messageOffset + state.messageLimit, state.messageTotal);
  $("#messages-page").textContent = `${start}–${end} з ${state.messageTotal}`;
  $("#messages-prev").disabled = state.messageOffset === 0;
  $("#messages-next").disabled = end >= state.messageTotal;
  $("#select-all").checked = !!state.messages.length && state.messages.every((m) => state.selectedMessageIds.has(m.id));
  updateSelectionCount();
}

function updateSelectionCount() {
  const count = state.selectedMessageIds.size;
  $("#selection-count").textContent = `${count} вибрано для аналізу`;
  updateAnalysisScope();
}

function updateAnalysisScope() {
  const count = state.selectedMessageIds.size;
  const limit = Number($("#analysis-message-count")?.value || 500);
  const limitMessages = $("#limit-messages")?.checked ?? true;
  $("#analysis-scope").textContent = count
    ? (limitMessages
      ? `Вибрано ${count}; до запиту піде щонайбільше ${Math.min(count, limit)}`
      : `До запиту підуть усі ${count} вибраних повідомлень`)
    : (limitMessages
      ? `До запиту підуть найновіші ${limit} повідомлень`
      : "До запиту підуть усі повідомлення вибраного імпорту");
  schedulePreview();
}

function syncLimitControls() {
  if ($("#limit-messages").checked) {
    const field = $("#analysis-message-count");
    const value = Number(field.value);
    if (!Number.isFinite(value) || value < 1) field.value = "1";
    if (value > 10000) field.value = "10000";
  }
  if ($("#limit-chars").checked) {
    const field = $("#max-chars");
    const value = Number(field.value);
    if (!Number.isFinite(value) || value < 2000) field.value = "2000";
    if (value > 1000000) field.value = "1000000";
  }
  $("#analysis-message-count").disabled = !$("#limit-messages").checked;
  $("#max-chars").disabled = !$("#limit-chars").checked;
  updateAnalysisScope();
}

function buildAnalysisPayload() {
  const importId = $("#analysis-import-select").value;
  const instruction = $("#instruction").value.trim();
  if (!importId || !instruction) return null;
  return {
    import_id: importId,
    profile_id: $("#analysis-profile-select").value || null,
    model: $("#analysis-model").value.trim(),
    system_prompt: $("#system-prompt").value,
    instruction,
    options: {
      include_text: $("#include-text").checked,
      include_sender: $("#include-sender").checked,
      include_date: $("#include-date").checked,
      include_message_id: $("#include-id").checked,
      include_engagement: $("#include-engagement").checked,
      include_reply_context: $("#include-reply").checked,
      include_media_type: $("#include-media").checked,
    },
    message_ids: state.selectedMessageIds.size ? [...state.selectedMessageIds] : null,
    limit_messages: $("#limit-messages").checked,
    message_count: Number($("#analysis-message-count").value),
    limit_chars: $("#limit-chars").checked,
    max_input_chars: Number($("#max-chars").value),
    temperature: Number($("#temperature").value),
    max_tokens: Number($("#max-tokens").value),
    output_mode: $("#analysis-output-mode").value,
  };
}

function profilePayload() {
  const instruction = $("#instruction").value.trim();
  if (!instruction) throw new Error("Вкажіть текст завдання");
  return {
    name: $("#analysis-profile-name").value.trim(),
    description: $("#profile-meta").dataset.description || "",
    category: $("#profile-meta").dataset.category || "custom",
    model: $("#analysis-model").value.trim(),
    system_prompt: $("#system-prompt").value,
    instruction,
    options: {
      include_text: $("#include-text").checked,
      include_sender: $("#include-sender").checked,
      include_date: $("#include-date").checked,
      include_message_id: $("#include-id").checked,
      include_engagement: $("#include-engagement").checked,
      include_reply_context: $("#include-reply").checked,
      include_media_type: $("#include-media").checked,
    },
    limit_messages: $("#limit-messages").checked,
    message_count: Number($("#analysis-message-count").value),
    limit_chars: $("#limit-chars").checked,
    max_input_chars: Number($("#max-chars").value),
    temperature: Number($("#temperature").value),
    max_tokens: Number($("#max-tokens").value),
    output_mode: $("#analysis-output-mode").value,
    evidence_rules: $("#evidence-rules").value,
    relevance_rules: $("#relevance-rules").value,
    role: $("#profile-meta").dataset.role || "extractor",
    input_kind: $("#profile-meta").dataset.inputKind || "message_collection",
    output_kind: $("#profile-meta").dataset.outputKind || "analysis_collection",
    output_schema_id: $("#profile-meta").dataset.outputSchemaId || "telegram_analysis.v1",
  };
}

async function loadProfiles(selectedId = null) {
  state.profiles = await api("/api/analysis-profiles");
  const select = $("#analysis-profile-select");
  const selectableProfiles = state.profiles.filter((profile) => profile.role !== "synthesizer");
  select.innerHTML = '<option value="">Без профілю / новий</option>' +
    selectableProfiles.map((profile) =>
      `<option value="${profile.id}">${profile.is_builtin ? "◆ " : ""}${escapeHtml(profile.name)}</option>`
    ).join("");
  if (selectedId && selectableProfiles.some((profile) => profile.id === selectedId)) {
    select.value = selectedId;
  }
  const selected = state.profiles.find((item) => item.id === select.value);
  $("#profile-delete").classList.toggle("hidden", !selected || selected.is_builtin);
  $("#profile-duplicate").classList.toggle("hidden", !selected || selected.is_builtin);
}

function applyProfile(profileId) {
  const profile = state.profiles.find((item) => item.id === profileId);
  $("#profile-delete").classList.toggle("hidden", !profile || profile.is_builtin);
  $("#profile-duplicate").classList.toggle("hidden", !profile || profile.is_builtin);
  $("#profile-save").textContent = profile?.is_builtin ? "Зберегти копію" : "Зберегти";
  $("#analysis-profile-name").disabled = Boolean(profile?.is_builtin);
  if (!profile) {
    $("#analysis-profile-name").value = "";
    $("#profile-meta").textContent = "Новий власний профіль.";
    $("#profile-meta").dataset.description = "";
    $("#profile-meta").dataset.category = "custom";
    $("#profile-meta").dataset.role = "extractor";
    $("#profile-meta").dataset.inputKind = "message_collection";
    $("#profile-meta").dataset.outputKind = "analysis_collection";
    $("#profile-meta").dataset.outputSchemaId = "telegram_analysis.v1";
    schedulePreview();
    return;
  }
  $("#analysis-profile-name").value = profile.name;
  $("#analysis-model").value = profile.model;
  $("#system-prompt").value = profile.system_prompt;
  $("#instruction").value = profile.instruction;
  $("#limit-messages").checked = profile.limit_messages !== false;
  $("#analysis-message-count").value = profile.message_count;
  $("#limit-chars").checked = profile.limit_chars !== false;
  $("#max-chars").value = profile.max_input_chars;
  $("#temperature").value = profile.temperature;
  $("#max-tokens").value = profile.max_tokens;
  $("#analysis-output-mode").value = profile.output_mode || "markdown";
  $("#evidence-rules").value = profile.evidence_rules || "";
  $("#relevance-rules").value = profile.relevance_rules || "";
  $("#profile-meta").textContent = `${profile.is_builtin ? "Вбудований, read-only" : "Власний"} · ${profile.category || "custom"} · ${profile.role || "extractor"} · ${profile.output_schema_id || "telegram_analysis.v1"} · ${profile.description || "Без опису"}`;
  $("#profile-meta").dataset.description = profile.description || "";
  $("#profile-meta").dataset.category = profile.category || "custom";
  $("#profile-meta").dataset.role = profile.role || "extractor";
  $("#profile-meta").dataset.inputKind = profile.input_kind || "message_collection";
  $("#profile-meta").dataset.outputKind = profile.output_kind || "analysis_collection";
  $("#profile-meta").dataset.outputSchemaId = profile.output_schema_id || "telegram_analysis.v1";
  const optionMap = {
    "#include-text": "include_text",
    "#include-sender": "include_sender",
    "#include-date": "include_date",
    "#include-id": "include_message_id",
    "#include-engagement": "include_engagement",
    "#include-reply": "include_reply_context",
    "#include-media": "include_media_type",
  };
  Object.entries(optionMap).forEach(([selector, key]) => {
    $(selector).checked = Boolean(profile.options[key]);
  });
  applySelectedModelMetadata();
  syncLimitControls();
}

function schedulePreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(runPreview, 550);
}

async function runPreview() {
  const payload = buildAnalysisPayload();
  if (!payload) {
    $("#preview-note").textContent = "Заповніть завдання, щоб оцінити корпус до відправлення.";
    return;
  }
  const requestNumber = ++state.previewRequest;
  $("#preview-note").textContent = "Рахую розмір корпусу…";
  try {
    const preview = await api("/api/analyses/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (requestNumber !== state.previewRequest) return;
    const values = [
      preview.included_count.toLocaleString("uk-UA"),
      preview.request_chars.toLocaleString("uk-UA"),
      preview.estimated_tokens.toLocaleString("uk-UA"),
    ];
    $$("#preview-stats strong").forEach((node, index) => {
      node.textContent = values[index];
    });
    renderModelLimits(preview.model_limits);
    if (preview.model_limits?.clamped) {
      $("#max-tokens").value = String(preview.effective_max_tokens);
    }
    const cost = preview.estimated_cost == null ? "" : ` Орієнтовна верхня вартість: $${preview.estimated_cost.toFixed(4)}.`;
    const activeLimits = [
      payload.limit_messages ? "повідомлень" : null,
      payload.limit_chars ? "символів" : null,
      preview.model_limits?.available ? "контекстного вікна моделі" : null,
    ].filter(Boolean).join(" і ");
    $("#preview-note").textContent = (preview.truncated
      ? `Відібрано ${preview.candidate_count} повідомлень; корпус обрізано через ліміт ${activeLimits}. Оцінка через ${preview.encoding}.`
      : `Доступно ${preview.available_count}, відібрано ${preview.candidate_count}. Оцінка через ${preview.encoding}; для не-OpenAI моделей вона приблизна.`) + cost;
  } catch (error) {
    if (requestNumber === state.previewRequest) {
      $("#preview-note").textContent = error.message;
    }
  }
}

const workflowNodeLabels = {
  telegram_source: ["Source", "Telegram"],
  message_filter: ["Process", "Filter"],
  analysis_profile: ["Analyze", "Profile"],
  synthesis_profile: ["Synthesize", "Profile"],
  merge_findings: ["Transform", "Merge"],
  verify_evidence: ["Verify", "Evidence"],
  render_report: ["Output", "Report"],
};

function renderWorkflowCanvas(workflow, run = null) {
  const root = $("#workflow-canvas");
  if (!workflow) {
    root.className = "workflow-canvas empty-state";
    root.textContent = "Оберіть workflow з каталогу.";
    return;
  }
  const statuses = Object.fromEntries((run?.nodes || []).map((node) => [node.node_id, node]));
  root.className = "workflow-canvas";
  root.innerHTML = workflow.definition.nodes.map((node, index) => {
    const label = workflowNodeLabels[node.type] || ["Node", node.type];
    const source = node.type === "telegram_source"
      ? state.imports.find((item) => item.id === node.config?.import_id)
      : null;
    const status = statuses[node.id];
    return `${index ? '<span class="workflow-arrow">→</span>' : ""}
      <button class="pipeline-node ${status?.status || ""} ${status?.cache_hit ? "cached" : ""}" type="button" data-workflow-node="${node.id}">
        <small>${escapeHtml(label[0])}</small>
        <strong>${escapeHtml(node.label || source?.chat_title || label[1])}</strong>
        <em>${status ? `${status.status}${status.cache_hit ? " · cache" : ""}` : (source?.chat_username ? `@${source.chat_username}` : node.id)}</em>
      </button>`;
  }).join("");
}

async function loadWorkflows(selectedId = null) {
  try {
    state.workflows = await api("/api/workflows");
    if (selectedId) state.selectedWorkflowId = selectedId;
    if (!state.selectedWorkflowId && state.workflows.length) {
      state.selectedWorkflowId = state.workflows[0].id;
    }
    const root = $("#workflow-list");
    if (!state.workflows.length) {
      root.className = "workflow-list empty-state";
      root.textContent = "Workflow ще немає.";
      return;
    }
    root.className = "workflow-list";
    root.innerHTML = state.workflows.map((workflow) => `
      <button class="workflow-list-item ${workflow.id === state.selectedWorkflowId ? "active" : ""}" type="button" data-workflow-select="${workflow.id}">
        <span><strong>${escapeHtml(workflow.name)}</strong><small>${escapeHtml(workflow.description)}</small></span>
        <em>${workflow.is_builtin ? "template" : `v${workflow.version}`}</em>
      </button>
    `).join("");
    selectWorkflow(state.selectedWorkflowId);
  } catch (error) {
    showToast(error.message, true);
  }
}

function selectWorkflow(workflowId) {
  state.selectedWorkflowId = workflowId;
  const workflow = state.workflows.find((item) => item.id === workflowId);
  $$(".workflow-list-item").forEach((item) => item.classList.toggle("active", item.dataset.workflowSelect === workflowId));
  if (!workflow) return renderWorkflowCanvas(null);
  $("#workflow-title").textContent = workflow.name;
  $("#workflow-description").textContent = workflow.description;
  $("#workflow-kind").textContent = workflow.is_builtin ? "Вбудований шаблон" : `Власний v${workflow.version}`;
  $("#workflow-kind").classList.toggle("good", workflow.is_builtin);
  renderWorkflowCanvas(workflow);
  $("#workflow-estimate").textContent = "Натисніть «Оцінити», щоб перевірити DAG, токени та бюджет.";
}

function workflowRunPayload() {
  return {
    workflow_id: state.selectedWorkflowId,
    import_id: $("#workflow-import-select").value,
    message_count: Number($("#workflow-message-count").value),
    max_input_chars: 120000,
    reuse_cache: true,
    max_cost_usd: $("#workflow-max-cost").value ? Number($("#workflow-max-cost").value) : null,
  };
}

async function previewWorkflow() {
  const payload = workflowRunPayload();
  if (!payload.workflow_id || !payload.import_id) {
    return showToast("Оберіть workflow та імпорт", true);
  }
  try {
    $("#workflow-estimate").textContent = "Компілюю DAG і рахую токени…";
    const preview = await api("/api/workflow-runs/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const cost = preview.estimated_cost_high == null
      ? "вартість недоступна до завантаження каталогу моделей"
      : `≈ $${preview.estimated_cost_low.toFixed(4)}`;
    $("#workflow-estimate").innerHTML = `<strong>${preview.selected_messages.toLocaleString("uk-UA")}</strong> повідомлень · <strong>≈ ${preview.estimated_tokens.toLocaleString("uk-UA")}</strong> input tokens · <strong>${preview.analyzer_nodes}</strong> LLM node(s) · ${cost}`;
  } catch (error) {
    $("#workflow-estimate").textContent = error.message;
    showToast(error.message, true);
  }
}

function statusLabel(status) {
  return {
    pending: "очікує",
    running: "виконується",
    completed: "готово",
    failed: "помилка",
    interrupted: "перервано",
  }[status] || status;
}

async function loadWorkflowRuns() {
  try {
    const preservedRunId = state.activeWorkflowRun?.id || null;
    const preservedNodeId = state.activeWorkflowNodeId;
    const payload = await api(
      `/api/workflow-runs?limit=${state.workflowRunLimit}&offset=${state.workflowRunOffset}`,
    );
    state.workflowRuns = payload.items;
    state.workflowRunTotal = payload.total;
    const root = $("#workflow-runs");
    if (!state.workflowRuns.length) {
      root.className = "workflow-runs empty-state";
      root.innerHTML = state.workflowRunOffset
        ? `<p>На цій сторінці запусків немає.</p><button type="button" class="secondary" data-runs-prev>Назад</button>`
        : "Запусків ще немає.";
      return;
    }
    root.className = "workflow-runs";
    const page = Math.floor(state.workflowRunOffset / state.workflowRunLimit) + 1;
    const pages = Math.max(1, Math.ceil(state.workflowRunTotal / state.workflowRunLimit));
    root.innerHTML = `
      <div class="table-scroll">
        <table class="runs-table">
          <thead><tr>
            <th>Запуск</th><th>Workflow</th><th>Джерело</th><th>Статус</th>
            <th>Ноди</th><th>Вартість</th><th></th>
          </tr></thead>
          <tbody>
            ${state.workflowRuns.map((run) => `
              <tr class="${run.status}">
                <td><strong>${new Date(run.created_at).toLocaleDateString("uk-UA")}</strong><small>${new Date(run.created_at).toLocaleTimeString("uk-UA")}</small></td>
                <td>${escapeHtml(run.workflow_name)}</td>
                <td>${escapeHtml(run.import_title || "Telegram import")}</td>
                <td><span class="badge ${run.status === "completed" ? "good" : run.status === "failed" ? "error-badge" : "warn"}">${statusLabel(run.status)}</span></td>
                <td>${Number(run.completed_node_count || 0)}/${Number(run.node_count || 0)}</td>
                <td>${run.actual_cost != null ? `$${Number(run.actual_cost).toFixed(4)}` : "—"}</td>
                <td><button type="button" class="text-button" data-run-open="${run.id}">Деталі</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
      <div class="runs-pagination">
        <button type="button" class="secondary" data-runs-prev ${state.workflowRunOffset === 0 ? "disabled" : ""}>← Назад</button>
        <span>Сторінка ${page} з ${pages} · ${state.workflowRunTotal} запусків</span>
        <button type="button" class="secondary" data-runs-next ${state.workflowRunOffset + state.workflowRunLimit >= state.workflowRunTotal ? "disabled" : ""}>Далі →</button>
      </div>
      <div id="workflow-run-detail" class="workflow-run-detail hidden"></div>
    `;
    if (
      preservedRunId
      && state.workflowRuns.some((run) => run.id === preservedRunId)
    ) {
      await openWorkflowRun(preservedRunId, {
        restoreNodeId: preservedNodeId,
      });
    }
    const active = state.workflowRuns.some((run) => ["pending", "running"].includes(run.status));
    clearTimeout(state.workflowPoll);
    if (active) state.workflowPoll = setTimeout(loadWorkflowRuns, 1400);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function openWorkflowRun(runId, {restoreNodeId = null} = {}) {
  const root = $("#workflow-run-detail");
  if (!root) return;
  try {
    const run = await api(`/api/workflow-runs/${runId}`);
    state.activeWorkflowRun = run;
    const labels = Object.fromEntries(
      run.definition_snapshot.nodes.map((node) => [node.id, node.label || node.id]),
    );
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="workflow-run-detail-head">
        <div>
          <p class="step">Node inspector</p>
          <h3>${escapeHtml(run.workflow_name)} · ${escapeHtml(run.import_title || "")}</h3>
        </div>
        <button type="button" class="icon-button" data-run-close aria-label="Закрити">×</button>
      </div>
      <div class="node-run-strip">
        ${run.nodes.map((node, index) => `
          ${index ? "<span>→</span>" : ""}
          <button type="button" class="node-run ${node.status} ${node.cache_hit ? "cached" : ""}" data-inspect-run="${run.id}" data-inspect-node="${node.node_id}">
            <small>${escapeHtml(node.node_type)}</small>
            <strong>${escapeHtml(labels[node.node_id] || node.node_id)}</strong>
            <em>${node.cache_hit ? "cache hit" : `${Number(node.metrics.duration_seconds || 0).toFixed(2)}s`}</em>
          </button>
        `).join("")}
      </div>
      ${run.error ? `<p class="run-error">${escapeHtml(run.error)}</p>` : ""}
      <div class="node-inspector hidden" data-node-inspector="${run.id}"></div>
    `;
    if (restoreNodeId) {
      await inspectWorkflowNode(runId, restoreNodeId);
    }
  } catch (error) {
    showToast(error.message, true);
  }
}

async function inspectWorkflowNode(runId, nodeId) {
  state.activeWorkflowNodeId = nodeId;
  const run = state.activeWorkflowRun?.id === runId
    ? state.activeWorkflowRun
    : await api(`/api/workflow-runs/${runId}`);
  const node = run?.nodes.find((item) => item.node_id === nodeId);
  const root = $(`[data-node-inspector="${runId}"]`);
  if (!node || !root) return;
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="inspector-head"><strong>${escapeHtml(nodeId)}</strong><button type="button" data-retry-run="${runId}" data-retry-node="${nodeId}">Перезапустити з цієї ноди</button></div>
    <p>${escapeHtml(JSON.stringify(node.metrics))}</p>
    <pre>Завантажую artifact…</pre>`;
  if (!node.output_artifact_ids.length) {
    root.querySelector("pre").textContent = node.error || "Нода не створила artifact.";
    return;
  }
  try {
    const artifact = await api(`/api/workflow-artifacts/${node.output_artifact_ids[0]}`);
    root.querySelector("pre").textContent = JSON.stringify({
      kind: artifact.kind,
      content_hash: artifact.content_hash,
      provenance: artifact.provenance,
      payload: artifact.payload,
    }, null, 2);
  } catch (error) {
    root.querySelector("pre").textContent = error.message;
  }
}

async function showSimpleRun(runId) {
  try {
    const run = await api(`/api/workflow-runs/${runId}`);
    $("#pipeline-run-id").textContent = `run ${runId.slice(0, 8)}`;
    $$("[data-simple-node]").forEach((node) => {
      const status = run.nodes.find((item) => item.node_id === node.dataset.simpleNode);
      node.classList.remove("completed", "failed", "running", "cached");
      if (status) {
        node.classList.add(status.status);
        node.classList.toggle("cached", status.cache_hit);
        node.title = JSON.stringify(status.metrics);
      }
    });
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderInsightDetails(details = {}) {
  const rows = [];
  if (details.context) rows.push(`<p><strong>Контекст:</strong> ${escapeHtml(details.context)}</p>`);
  if (details.recommendation) rows.push(`<p><strong>Рекомендація:</strong> ${escapeHtml(details.recommendation)}</p>`);
  if (details.significance) rows.push(`<p><strong>Значущість:</strong> ${escapeHtml(details.significance)}</p>`);
  if (details.limitations) rows.push(`<p><strong>Обмеження:</strong> ${escapeHtml(details.limitations)}</p>`);
  if (details.time_horizon) rows.push(`<p><strong>Горизонт:</strong> ${escapeHtml(details.time_horizon)}</p>`);
  if (Array.isArray(details.alternative_explanations) && details.alternative_explanations.length) {
    rows.push(`<p><strong>Альтернативи:</strong> ${details.alternative_explanations.map(escapeHtml).join("; ")}</p>`);
  }
  if (Array.isArray(details.verification_needs) && details.verification_needs.length) {
    rows.push(`<p><strong>Що перевірити:</strong> ${details.verification_needs.map(escapeHtml).join("; ")}</p>`);
  }
  return rows.length ? `<div class="insight-details">${rows.join("")}</div>` : "";
}

function renderInsightScores(scores) {
  if (!scores || typeof scores !== "object") return "";
  const labels = {
    usefulness: "Корисність",
    novelty: "Новизна",
    evidence_strength: "Доказовість",
    actionability: "Практичність",
  };
  const items = Object.entries(labels)
    .filter(([key]) => Number.isFinite(Number(scores[key])))
    .map(([key, label]) => `
      <div class="insight-score">
        <span>${label}</span>
        <strong>${Math.round(Number(scores[key]) * 100)}%</strong>
      </div>
    `).join("");
  return items ? `<div class="insight-scores">${items}</div>` : "";
}

function renderFindings() {
  const root = $("#insights-list");
  if (!state.findings.length) {
    root.className = "insights-list empty-state";
    root.textContent = "За цими фільтрами findings не знайдено.";
    renderInsightsPagination();
    return;
  }
  if (state.findingView === "table") {
    root.className = "insights-table-wrap";
    root.innerHTML = `
      <div class="table-scroll">
        <table class="insights-table">
          <thead>
            <tr>
              <th>Дата</th>
              <th>Finding</th>
              <th>Schema / тип</th>
              <th>Джерело / профіль</th>
              <th>Confidence</th>
              <th>Теги / сутності</th>
              <th>Дії</th>
            </tr>
          </thead>
          <tbody>
            ${state.findings.map((finding) => {
              const expanded = state.expandedFindingIds.has(finding.id);
              const labels = [...(finding.tags || []), ...(finding.entities || [])].slice(0, 6);
              return `
                <tr>
                  <td class="insight-date">${new Date(finding.analysis_created_at).toLocaleString("uk-UA")}</td>
                  <td class="insight-main-cell">
                    <strong>${escapeHtml(finding.title)}</strong>
                    <span>${escapeHtml(finding.summary)}</span>
                  </td>
                  <td>
                    <span class="insight-chip schema">${escapeHtml(finding.schema_id)}</span>
                    <span class="insight-chip type">${escapeHtml(finding.finding_type)}</span>
                  </td>
                  <td>
                    <strong>${escapeHtml(finding.import_title)}</strong>
                    <span>${escapeHtml(finding.profile_name || "Без профілю")}</span>
                  </td>
                  <td><strong>${Math.round(Number(finding.confidence) * 100)}%</strong></td>
                  <td><div class="insight-chip-row">${labels.map((item) =>
                    `<span class="insight-chip">${escapeHtml(item)}</span>`
                  ).join("")}</div></td>
                  <td class="insight-table-actions">
                    <button type="button" data-finding-toggle="${finding.id}">
                      ${expanded ? "Згорнути" : "Деталі"}
                    </button>
                    <button type="button" data-finding-sources="${finding.id}">Джерела</button>
                  </td>
                </tr>
                ${expanded ? `
                  <tr class="insight-expanded-row">
                    <td colspan="7">
                      ${renderInsightDetails(finding.details)}
                      ${renderInsightScores(finding.details?.scores)}
                      <p class="muted">${escapeHtml(finding.evidence_type)} · ${(finding.source_refs || []).length} source ref(s)</p>
                    </td>
                  </tr>
                ` : ""}
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
    renderInsightsPagination();
    return;
  }
  root.className = "insights-list";
  root.innerHTML = state.findings.map((finding) => {
    const chips = [
      `<span class="insight-chip schema">${escapeHtml(finding.schema_id)}</span>`,
      `<span class="insight-chip type">${escapeHtml(finding.finding_type)}</span>`,
      ...(finding.validation?.warning_count
        ? [`<span class="insight-chip">validator warnings: ${finding.validation.warning_count}</span>`]
        : []),
      ...(finding.tags || []).map((tag) => `<span class="insight-chip">${escapeHtml(tag)}</span>`),
      ...(finding.entities || []).slice(0, 8).map((entity) => `<span class="insight-chip">${escapeHtml(entity)}</span>`),
    ].join("");
    return `
      <article class="insight-card">
        <div class="insight-card-head">
          <div>
            <h3>${escapeHtml(finding.title)}</h3>
            <p>${escapeHtml(finding.import_title)} · ${escapeHtml(finding.profile_name || "Без профілю")} · ${new Date(finding.analysis_created_at).toLocaleString("uk-UA")}</p>
          </div>
          <div class="confidence-meter">
            <strong>${Math.round(Number(finding.confidence) * 100)}%</strong>
            <span>confidence</span>
          </div>
        </div>
        <p class="insight-summary">${escapeHtml(finding.summary)}</p>
        <div class="insight-chip-row">${chips}</div>
        ${renderInsightDetails(finding.details)}
        ${renderInsightScores(finding.details?.scores)}
        <div class="insight-card-actions">
          <button type="button" data-finding-sources="${finding.id}">Відкрити джерела</button>
          <span class="insight-chip">${escapeHtml(finding.evidence_type)}</span>
          <span class="source-count">${finding.source_refs.length} source ref(s)</span>
        </div>
      </article>
    `;
  }).join("");
  renderInsightsPagination();
}

function renderInsightsPagination() {
  const root = $("#insights-pagination");
  if (!root) return;
  const totalPages = Math.max(1, Math.ceil(state.findingTotal / state.findingLimit));
  const currentPage = Math.min(totalPages, Math.floor(state.findingOffset / state.findingLimit) + 1);
  root.innerHTML = `
    <button type="button" data-insights-page="prev" ${currentPage <= 1 ? "disabled" : ""}>← Назад</button>
    <span>Сторінка ${currentPage} з ${totalPages} · ${state.findingTotal.toLocaleString("uk-UA")} findings</span>
    <button type="button" data-insights-page="next" ${currentPage >= totalPages ? "disabled" : ""}>Далі →</button>
  `;
}

async function loadFindingFacets() {
  state.findingFacets = await api("/api/intelligence-findings/facets");
  const schemaSelect = $("#insights-schema");
  const typeSelect = $("#insights-type");
  const selectedSchema = schemaSelect.value;
  const selectedType = typeSelect.value;
  schemaSelect.innerHTML = '<option value="">Усі схеми</option>' +
    state.findingFacets.schema_ids.map((item) =>
      `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`
    ).join("");
  typeSelect.innerHTML = '<option value="">Усі типи</option>' +
    state.findingFacets.finding_types.map((item) =>
      `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`
    ).join("");
  schemaSelect.value = selectedSchema;
  typeSelect.value = selectedType;
}

async function loadInsights() {
  const params = new URLSearchParams({
    limit: String(state.findingLimit),
    offset: String(state.findingOffset),
  });
  const fields = {
    import_id: $("#insights-import").value,
    schema_id: $("#insights-schema").value,
    finding_type: $("#insights-type").value,
    min_confidence: $("#insights-confidence").value,
    search: $("#insights-search").value.trim(),
  };
  Object.entries(fields).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  try {
    if (!state.findingFacets) await loadFindingFacets();
    const result = await api(`/api/intelligence-findings?${params}`);
    state.findings = result.items;
    state.findingTotal = result.total;
    const shownFrom = result.items.length ? state.findingOffset + 1 : 0;
    const shownTo = state.findingOffset + result.items.length;
    $("#insights-summary").textContent =
      `${result.total.toLocaleString("uk-UA")} findings · показано ${shownFrom.toLocaleString("uk-UA")}–${shownTo.toLocaleString("uk-UA")}`;
    renderFindings();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function reloadInsightsFromStart() {
  state.findingOffset = 0;
  await loadInsights();
}

function setFindingView(view) {
  state.findingView = view;
  localStorage.setItem("tg-ai-insights-view", view);
  $("#insights-view-cards").classList.toggle("active", view === "cards");
  $("#insights-view-table").classList.toggle("active", view === "table");
  renderFindings();
}

async function openFindingSources(findingId) {
  const dialog = $("#finding-sources-dialog");
  const root = $("#finding-sources-list");
  root.className = "source-messages empty-state";
  root.textContent = "Завантажую джерельні повідомлення…";
  dialog.showModal();
  try {
    const result = await api(`/api/intelligence-findings/${findingId}/sources`);
    $("#finding-sources-title").textContent = result.finding.title;
    if (!result.items.length) {
      root.className = "source-messages empty-state";
      root.textContent = "Валідних локальних повідомлень для цих source refs не знайдено.";
      return;
    }
    root.className = "source-messages";
    root.innerHTML = result.items.map((message) => `
      <article class="source-message">
        <div class="source-message-meta">
          <strong>${escapeHtml(message.sender_name || "Невідомий автор")}</strong>
          <span>${new Date(message.date).toLocaleString("uk-UA")}</span>
          <span>msg:${message.id} · Telegram ID ${message.telegram_message_id}</span>
          ${message.link ? `<a href="${escapeHtml(message.link)}" target="_blank" rel="noreferrer">Відкрити в Telegram ↗</a>` : ""}
        </div>
        <div class="source-message-text">${escapeHtml(message.text || "<media without text>")}</div>
      </article>
    `).join("");
  } catch (error) {
    root.className = "source-messages empty-state";
    root.textContent = error.message;
  }
}

async function loadHistory() {
  try {
    const items = await api("/api/analyses");
    state.analyses = items;
    const root = $("#history-list");
    if (!items.length) {
      root.className = "history-list empty-state";
      root.textContent = "Ще немає результатів.";
      return;
    }
    root.className = "history-list";
    root.innerHTML = items.map((item) => {
      return `
        <article class="history-item">
          <div class="history-head">
            <div>
              <strong>${escapeHtml(item.import_title)}</strong>
              <p>${escapeHtml(item.model)} · ${item.included_count} повідомлень${item.truncated ? " · обрізано лімітом" : ""} · ${new Date(item.created_at).toLocaleString("uk-UA")}</p>
            </div>
            <div class="report-actions">
              ${item.workflow_run_id ? `<button data-analysis-run="${item.workflow_run_id}" type="button">Pipeline</button>` : ""}
              <button data-report-mode="${item.id}" type="button">Raw Markdown</button>
              <button data-report-copy="${item.id}" type="button">Копіювати</button>
              <a href="/api/analyses/${item.id}/export?format=md">Зберегти .md</a>
              <a href="/api/analyses/${item.id}/export?format=html">HTML</a>
              <a href="/api/analyses/${item.id}/export?format=json">JSON</a>
            </div>
          </div>
          <div class="history-result markdown-body" data-rendered="${item.id}">${item.result_html}</div>
          <pre class="report-raw hidden" data-raw="${item.id}">${escapeHtml(item.result)}</pre>
        </article>
      `;
    }).join("");
    root.querySelectorAll(".history-result").forEach(enhanceMarkdownReport);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function init() {
  $$(".nav-item").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
  await loadProjects();
  await Promise.all([loadConfig(), refreshAuth(), loadImports(), loadProfiles(), loadWorkflows()]);

  $("#project-select").addEventListener("change", (event) => activateProject(event.target.value));
  $("#project-picker-button").addEventListener("click", () => {
    const open = $("#project-picker-button").getAttribute("aria-expanded") !== "true";
    setProjectMenuOpen(open, open);
  });
  $("#project-menu").addEventListener("click", (event) => {
    const option = event.target.closest("[data-project-id]");
    if (option) activateProject(option.dataset.projectId);
  });
  $("#project-menu").addEventListener("keydown", (event) => {
    const options = $$("#project-menu .project-menu-option");
    const current = options.indexOf(document.activeElement);
    if (event.key === "Escape") {
      event.preventDefault();
      setProjectMenuOpen(false);
      $("#project-picker-button").focus();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      options[(current + step + options.length) % options.length]?.focus();
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      document.activeElement?.click();
    }
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".project-picker")) setProjectMenuOpen(false);
  });
  $("#project-new").addEventListener("click", () => {
    $("#project-form").reset();
    $("#project-dialog").showModal();
  });
  $("#project-dialog-close").addEventListener("click", () => $("#project-dialog").close());
  $("#project-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      setBusy(true, "Створюю ізольований проєкт…");
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          name: $("#project-name").value.trim(),
          description: $("#project-description").value.trim(),
          color: $("#project-color").value,
        }),
      });
      $("#project-dialog").close();
      await loadProjects();
      await reloadProjectScope();
      showToast("Проєкт створено й активовано");
    } catch (error) {
      showToast(error.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("#config-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      telegram_api_id: $("#api-id").value ? Number($("#api-id").value) : null,
      telegram_api_hash: $("#api-hash").value || null,
      openrouter_api_key: $("#openrouter-key").value || null,
      default_model: $("#default-model").value || null,
    };
    try {
      setBusy(true, "Зберігаю налаштування…");
      await api("/api/config", { method: "POST", body: JSON.stringify(payload) });
      $("#api-hash").value = "";
      $("#openrouter-key").value = "";
      await loadConfig();
      showToast("Налаштування збережено локально й персистентно");
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });

  $("#qr-start").addEventListener("click", createQr);
  $("#qr-refresh").addEventListener("click", createQr);
  $("#twofa-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      setBusy(true, "Перевіряю 2FA…");
      renderAuth(await api("/api/telegram/2fa", {
        method: "POST",
        body: JSON.stringify({ password: $("#twofa-password").value }),
      }));
      $("#twofa-password").value = "";
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });
  $("#logout").addEventListener("click", async () => {
    if (!confirm("Вийти з Telegram і видалити локальну сесію?")) return;
    try {
      await api("/api/telegram/logout", { method: "POST" });
      await refreshAuth();
      showToast("Telegram-сесію видалено");
    } catch (error) { showToast(error.message, true); }
  });

  $("#dialog-search").addEventListener("click", async () => {
    const root = $("#dialog-results");
    try {
      setBusy(true, "Завантажую список чатів…");
      const q = $("#chat-input").value.trim();
      const items = await api(`/api/telegram/dialogs?limit=50${q ? `&q=${encodeURIComponent(q)}` : ""}`);
      root.classList.remove("hidden");
      root.innerHTML = items.length ? items.map((item) => `
        <button type="button" data-dialog="${escapeHtml(item.username ? `@${item.username}` : item.id)}">
          <strong>${escapeHtml(item.title)}</strong><br><small>${escapeHtml(item.username ? `@${item.username}` : String(item.id))}</small>
        </button>
      `).join("") : "<p class='empty-state'>Нічого не знайдено.</p>";
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });
  $("#dialog-results").addEventListener("click", (event) => {
    const button = event.target.closest("[data-dialog]");
    if (!button) return;
    $("#chat-input").value = button.dataset.dialog;
    $("#dialog-results").classList.add("hidden");
  });

  $("#import-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      chat: $("#chat-input").value.trim(),
      count: Number($("#message-count").value),
      sender: $("#sender-filter").value.trim() || null,
      date_from: $("#date-from").value ? new Date($("#date-from").value).toISOString() : null,
      date_to: $("#date-to").value ? new Date($("#date-to").value).toISOString() : null,
    };
    try {
      setBusy(true, "Стягую повідомлення з Telegram…");
      const imported = await api("/api/imports", { method: "POST", body: JSON.stringify(payload) });
      state.selectedMessageIds.clear();
      await loadImports(imported.id);
      await loadProjects();
      showToast(`Імпортовано ${imported.imported_count} повідомлень`);
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });

  $("#imports-refresh").addEventListener("click", () => loadImports());
  $("#imports-list").addEventListener("click", async (event) => {
    const open = event.target.closest("[data-open]");
    const analyze = event.target.closest("[data-analyze]");
    const remove = event.target.closest("[data-delete]");
    if (open) {
      if (state.activeImportId !== open.dataset.open) state.selectedMessageIds.clear();
      state.activeImportId = open.dataset.open;
      syncImportSelects();
      switchView("messages");
    } else if (analyze) {
      if (state.activeImportId !== analyze.dataset.analyze) state.selectedMessageIds.clear();
      state.activeImportId = analyze.dataset.analyze;
      syncImportSelects();
      switchView("analysis");
    } else if (remove) {
      if (!confirm("Видалити імпорт, його повідомлення й результати аналізів?")) return;
      try {
        await api(`/api/imports/${remove.dataset.delete}`, { method: "DELETE" });
        state.selectedMessageIds.clear();
        await loadImports();
        await loadProjects();
        showToast("Імпорт видалено");
      } catch (error) { showToast(error.message, true); }
    }
  });

  $("#message-import-select").addEventListener("change", (event) => {
    state.activeImportId = event.target.value;
    state.messageOffset = 0;
    state.selectedMessageIds.clear();
    $("#analysis-import-select").value = state.activeImportId;
    loadMessages();
  });
  $("#message-search-button").addEventListener("click", () => loadMessages(true));
  $("#message-search").addEventListener("keydown", (event) => {
    if (event.key === "Enter") loadMessages(true);
  });
  $("#messages-prev").addEventListener("click", () => {
    state.messageOffset = Math.max(0, state.messageOffset - state.messageLimit);
    loadMessages();
  });
  $("#messages-next").addEventListener("click", () => {
    state.messageOffset += state.messageLimit;
    loadMessages();
  });
  $("#messages-list").addEventListener("change", (event) => {
    if (!event.target.matches(".message-check")) return;
    const id = Number(event.target.dataset.id);
    if (event.target.checked) state.selectedMessageIds.add(id);
    else state.selectedMessageIds.delete(id);
    updateSelectionCount();
  });
  $("#select-all").addEventListener("change", (event) => {
    state.messages.forEach((message) => {
      if (event.target.checked) state.selectedMessageIds.add(message.id);
      else state.selectedMessageIds.delete(message.id);
    });
    renderMessages();
  });
  $$(".exports button").forEach((button) => button.addEventListener("click", () => {
    if (!state.activeImportId) return showToast("Спершу оберіть імпорт", true);
    window.location.href = `/api/imports/${state.activeImportId}/export?format=${button.dataset.export}`;
  }));

  $("#analysis-import-select").addEventListener("change", (event) => {
    state.activeImportId = event.target.value;
    $("#message-import-select").value = state.activeImportId;
    state.selectedMessageIds.clear();
    updateAnalysisScope();
  });
  $("#analysis-profile-select").addEventListener("change", (event) => {
    applyProfile(event.target.value);
  });
  $("#profile-save").addEventListener("click", async () => {
    try {
      const payload = profilePayload();
      if (!payload.name) throw new Error("Вкажіть назву профілю");
      const profileId = $("#analysis-profile-select").value;
      const selected = state.profiles.find((item) => item.id === profileId);
      if (selected?.is_builtin) {
        const copyName = prompt("Назва власної копії", `${selected.name} — копія`);
        if (!copyName) return;
        const saved = await api(`/api/analysis-profiles/${profileId}/duplicate?name=${encodeURIComponent(copyName)}`, { method: "POST" });
        await loadProfiles(saved.id);
        applyProfile(saved.id);
        showToast("Створено редаговану копію вбудованого профілю");
        return;
      }
      const saved = await api(
        profileId ? `/api/analysis-profiles/${profileId}` : "/api/analysis-profiles",
        {
          method: profileId ? "PUT" : "POST",
          body: JSON.stringify(payload),
        },
      );
      await loadProfiles(saved.id);
      showToast(profileId ? "Профіль оновлено" : "Профіль створено");
    } catch (error) { showToast(error.message, true); }
  });
  $("#profile-duplicate").addEventListener("click", async () => {
    const profileId = $("#analysis-profile-select").value;
    const selected = state.profiles.find((item) => item.id === profileId);
    if (!selected) return;
    const copyName = prompt("Назва копії", `${selected.name} — копія`);
    if (!copyName) return;
    try {
      const saved = await api(`/api/analysis-profiles/${profileId}/duplicate?name=${encodeURIComponent(copyName)}`, { method: "POST" });
      await loadProfiles(saved.id);
      applyProfile(saved.id);
      showToast("Профіль дубльовано");
    } catch (error) { showToast(error.message, true); }
  });
  $("#profile-delete").addEventListener("click", async () => {
    const profileId = $("#analysis-profile-select").value;
    if (!profileId || !confirm("Архівувати цей профіль аналізу?")) return;
    try {
      await api(`/api/analysis-profiles/${profileId}`, { method: "DELETE" });
      await loadProfiles();
      applyProfile("");
      showToast("Профіль архівовано");
    } catch (error) { showToast(error.message, true); }
  });
  $("#load-models").addEventListener("click", async () => {
    try {
      setBusy(true, "Завантажую моделі OpenRouter…");
      await loadOpenRouterModels();
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });
  $("#analysis-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = buildAnalysisPayload();
    if (!payload) return showToast("Спершу оберіть імпорт і заповніть завдання", true);
    try {
      setBusy(true, "OpenRouter аналізує корпус…");
      const result = await api("/api/analyses", { method: "POST", body: JSON.stringify(payload) });
      $("#live-result").className = "live-result markdown-body";
      $("#live-result").innerHTML = result.result_html;
      delete $("#live-result").dataset.spoilersReady;
      enhanceMarkdownReport($("#live-result"));
      if (result.workflow_run_id) await showSimpleRun(result.workflow_run_id);
      state.findingFacets = null;
      await loadProjects();
      showToast(`Готово: ${result.included_count} повідомлень${result.truncated ? ", корпус обрізано" : ""}`);
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });
  $("#preview-refresh").addEventListener("click", runPreview);
  [
    "#analysis-model", "#system-prompt", "#instruction", "#temperature",
    "#max-tokens", "#limit-messages", "#analysis-message-count",
    "#limit-chars", "#max-chars",
    "#analysis-output-mode", "#evidence-rules", "#relevance-rules",
    "#include-text", "#include-sender", "#include-date", "#include-id",
    "#include-engagement", "#include-reply", "#include-media",
  ].forEach((selector) => {
    $(selector).addEventListener("input", () => {
      if (selector === "#analysis-model" || selector === "#max-tokens") {
        applySelectedModelMetadata();
      }
      if (selector === "#analysis-message-count") updateAnalysisScope();
      else schedulePreview();
    });
    $(selector).addEventListener("change", () => {
      if (selector === "#limit-messages" || selector === "#limit-chars") {
        syncLimitControls();
      } else {
        schedulePreview();
      }
    });
  });
  $("#insights-refresh").addEventListener("click", async () => {
    state.findingFacets = null;
    await loadFindingFacets();
    await reloadInsightsFromStart();
  });
  $("#insights-view-cards").addEventListener("click", () => setFindingView("cards"));
  $("#insights-view-table").addEventListener("click", () => setFindingView("table"));
  setFindingView(state.findingView === "table" ? "table" : "cards");
  $("#insights-page-size").value = String(state.findingLimit);
  $("#insights-page-size").addEventListener("change", async (event) => {
    state.findingLimit = Number(event.target.value);
    await reloadInsightsFromStart();
  });
  $("#insights-search-button").addEventListener("click", reloadInsightsFromStart);
  $("#insights-search").addEventListener("keydown", (event) => {
    if (event.key === "Enter") reloadInsightsFromStart();
  });
  ["#insights-import", "#insights-schema", "#insights-type", "#insights-confidence"]
    .forEach((selector) => $(selector).addEventListener("change", reloadInsightsFromStart));
  $("#insights-list").addEventListener("click", (event) => {
    const sourceButton = event.target.closest("[data-finding-sources]");
    if (sourceButton) {
      openFindingSources(sourceButton.dataset.findingSources);
      return;
    }
    const toggleButton = event.target.closest("[data-finding-toggle]");
    if (toggleButton) {
      const id = toggleButton.dataset.findingToggle;
      if (state.expandedFindingIds.has(id)) state.expandedFindingIds.delete(id);
      else state.expandedFindingIds.add(id);
      renderFindings();
    }
  });
  $("#insights-pagination").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-insights-page]");
    if (!button || button.disabled) return;
    state.findingOffset = button.dataset.insightsPage === "next"
      ? state.findingOffset + state.findingLimit
      : Math.max(0, state.findingOffset - state.findingLimit);
    await loadInsights();
  });
  $("#finding-sources-close").addEventListener("click", () => {
    $("#finding-sources-dialog").close();
  });
  $("#history-refresh").addEventListener("click", loadHistory);
  $("#workflows-refresh").addEventListener("click", () => loadWorkflows());
  $("#workflow-runs-refresh").addEventListener("click", loadWorkflowRuns);
  $("#workflow-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-workflow-select]");
    if (button) selectWorkflow(button.dataset.workflowSelect);
  });
  $("#workflow-preview").addEventListener("click", previewWorkflow);
  $("#workflow-run-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = workflowRunPayload();
    if (!payload.workflow_id || !payload.import_id) return showToast("Оберіть workflow та імпорт", true);
    try {
      setBusy(true, "Створюю workflow run…");
      const run = await api("/api/workflow-runs", { method: "POST", body: JSON.stringify(payload) });
      showToast(`Workflow запущено: ${run.id.slice(0, 8)}`);
      await loadWorkflowRuns();
    } catch (error) { showToast(error.message, true); }
    finally { setBusy(false); }
  });
  $("#workflow-runs").addEventListener("click", async (event) => {
    const openRun = event.target.closest("[data-run-open]");
    const closeRun = event.target.closest("[data-run-close]");
    const previous = event.target.closest("[data-runs-prev]");
    const next = event.target.closest("[data-runs-next]");
    const inspect = event.target.closest("[data-inspect-node]");
    const retry = event.target.closest("[data-retry-node]");
    if (previous && !previous.disabled) {
      state.activeWorkflowRun = null;
      state.activeWorkflowNodeId = null;
      state.workflowRunOffset = Math.max(0, state.workflowRunOffset - state.workflowRunLimit);
      await loadWorkflowRuns();
      return;
    }
    if (next && !next.disabled) {
      state.activeWorkflowRun = null;
      state.activeWorkflowNodeId = null;
      state.workflowRunOffset += state.workflowRunLimit;
      await loadWorkflowRuns();
      return;
    }
    if (openRun) {
      state.activeWorkflowNodeId = null;
      await openWorkflowRun(openRun.dataset.runOpen);
      return;
    }
    if (closeRun) {
      $("#workflow-run-detail")?.classList.add("hidden");
      state.activeWorkflowRun = null;
      state.activeWorkflowNodeId = null;
      return;
    }
    if (retry) {
      try {
        const run = await api(`/api/workflow-runs/${retry.dataset.retryRun}/nodes/${retry.dataset.retryNode}/retry`, { method: "POST" });
        showToast(`Retry створено: ${run.id.slice(0, 8)}`);
        await loadWorkflowRuns();
      } catch (error) { showToast(error.message, true); }
      return;
    }
    if (inspect) await inspectWorkflowNode(inspect.dataset.inspectRun, inspect.dataset.inspectNode);
  });
  $("#history-list").addEventListener("click", async (event) => {
    const modeButton = event.target.closest("[data-report-mode]");
    const copyButton = event.target.closest("[data-report-copy]");
    const pipelineButton = event.target.closest("[data-analysis-run]");
    if (pipelineButton) {
      switchView("workflows");
      await loadWorkflowRuns();
      const run = state.workflowRuns.find((item) => item.id === pipelineButton.dataset.analysisRun);
      if (run) {
        const workflow = state.workflows.find((item) => item.name === run.workflow_name);
        if (workflow) {
          selectWorkflow(workflow.id);
          renderWorkflowCanvas(workflow, run);
        }
      }
      return;
    }
    if (modeButton) {
      const id = modeButton.dataset.reportMode;
      const rendered = $(`[data-rendered="${id}"]`);
      const raw = $(`[data-raw="${id}"]`);
      const showingRaw = !raw.classList.contains("hidden");
      raw.classList.toggle("hidden", showingRaw);
      rendered.classList.toggle("hidden", !showingRaw);
      modeButton.textContent = showingRaw ? "Raw Markdown" : "Перегляд";
    }
    if (copyButton) {
      const item = state.analyses.find((analysis) => analysis.id === copyButton.dataset.reportCopy);
      if (!item) return;
      try {
        await navigator.clipboard.writeText(item.result);
        showToast("Markdown скопійовано");
      } catch {
        showToast("Браузер не дозволив доступ до буфера обміну", true);
      }
    }
  });
}

init().catch((error) => showToast(error.message, true));
