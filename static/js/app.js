(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const toast = $("[data-toast-region]");
  let toastTimer;

  function announce(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.classList.remove("is-visible");
      toast.textContent = "";
    }, 3200);
  }

  // Light mode is the default. A deliberate user choice is saved locally.
  const themeButton = $("[data-theme-toggle]");
  function setTheme(theme, notify = false) {
    document.documentElement.dataset.theme = theme;
    if (themeButton) {
      const isLight = theme === "light";
      themeButton.setAttribute("aria-pressed", String(!isLight));
      themeButton.setAttribute("aria-label", isLight ? "Ativar tema escuro" : "Ativar tema claro");
      themeButton.innerHTML = isLight
        ? '<svg viewBox="0 0 24 24" aria-hidden="true" data-theme-icon><path d="M12 3v2m0 14v2M3 12h2m14 0h2M5.64 5.64l1.42 1.42m9.88 9.88 1.42 1.42m0-12.72-1.42 1.42m-9.88 9.88-1.42 1.42"/><circle cx="12" cy="12" r="4"/></svg>'
        : '<svg viewBox="0 0 24 24" aria-hidden="true" data-theme-icon><path d="M20.2 15.2A8.5 8.5 0 0 1 8.8 3.8 8.6 8.6 0 1 0 20.2 15.2Z"/></svg>';
    }
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.content = theme === "light" ? "#FAF9F6" : "#111513";
    if (notify) announce(theme === "light" ? "Tema claro ativado." : "Tema escuro ativado.");
  }

  try {
    const savedTheme = localStorage.getItem("jobmatch.theme");
    setTheme(savedTheme === "dark" ? "dark" : "light");
  } catch {
    setTheme("light");
  }

  themeButton?.addEventListener("click", () => {
    const nextTheme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem("jobmatch.theme", nextTheme); } catch { /* Preferência opcional. */ }
    setTheme(nextTheme, true);
  });

  // Responsive top navigation.
  const menuButton = $("[data-menu-toggle]");
  const sidebar = $("#app-sidebar");
  const sidebarOverlay = $("[data-sidebar-overlay]");
  function closeSidebar() {
    sidebar?.classList.remove("is-open");
    sidebarOverlay?.classList.remove("is-visible");
    menuButton?.setAttribute("aria-expanded", "false");
    menuButton?.setAttribute("aria-label", "Abrir navegação");
  }
  menuButton?.addEventListener("click", () => {
    const open = sidebar?.classList.toggle("is-open") || false;
    menuButton.setAttribute("aria-expanded", String(open));
    menuButton.setAttribute("aria-label", open ? "Fechar navegação" : "Abrir navegação");
    sidebarOverlay?.classList.toggle("is-visible", open);
  });
  sidebarOverlay?.addEventListener("click", closeSidebar);
  $$("#app-sidebar a").forEach(link => link.addEventListener("click", closeSidebar));

  // Global command palette; it performs navigation or local UI actions only.
  const commandDialog = $("[data-command-dialog]");
  const commandSearch = $("[data-command-search]");
  const commandItems = $$("[data-command-item]");
  const commandOpen = $("[data-command-open]");
  const commandClose = $("[data-command-close]");
  let commandFocusIndex = 0;
  function visibleCommandItems() { return commandItems.filter(item => !item.hidden); }
  function openCommandPalette() {
    closeSidebar();
    if (!commandDialog) return;
    if (!commandDialog.open) commandDialog.showModal();
    if (commandSearch) {
      commandSearch.value = "";
      commandSearch.dispatchEvent(new Event("input"));
      commandSearch.focus();
    }
  }
  function closeCommandPalette() {
    if (commandDialog?.open) commandDialog.close();
    commandOpen?.focus();
  }
  commandOpen?.addEventListener("click", openCommandPalette);
  commandClose?.addEventListener("click", closeCommandPalette);
  commandDialog?.addEventListener("close", () => commandOpen?.focus());
  commandDialog?.addEventListener("click", event => {
    if (event.target === commandDialog) closeCommandPalette();
  });
  commandSearch?.addEventListener("input", () => {
    const query = commandSearch.value.trim().toLocaleLowerCase("pt-BR");
    commandItems.forEach(item => {
      const searchable = (item.dataset.commandLabel || item.textContent || "").toLocaleLowerCase("pt-BR");
      item.hidden = Boolean(query) && !searchable.includes(query);
    });
    commandFocusIndex = 0;
  });
  commandItems.forEach(item => item.addEventListener("click", () => {
    const action = item.dataset.commandAction;
    if (action === "focus-matches") {
      closeCommandPalette();
      $("[data-match-search]")?.focus();
    } else if (action === "filter-sources-pending") {
      closeCommandPalette();
      const pending = $("[data-source-status-choice='pending']");
      if (pending) pending.click();
      else window.location.href = "/sources?status=pending";
    }
  }));
  document.addEventListener("keydown", event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openCommandPalette();
      return;
    }
    if (commandDialog?.open && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      const visible = visibleCommandItems();
      if (!visible.length) return;
      event.preventDefault();
      commandFocusIndex = (commandFocusIndex + (event.key === "ArrowDown" ? 1 : -1) + visible.length) % visible.length;
      visible[commandFocusIndex].focus();
    }
    if (event.key === "Escape") closeSidebar();
  });

  // Existing match rows are searched and filtered entirely in the browser.
  const matchCards = $$("[data-match-card]");
  const matchFilters = $$("[data-match-filter]");
  const matchEmpty = $("[data-match-empty]");
  let activeMatchFilter = "all";

  function applyMatchFilters() {
    if (!matchCards.length) return;
    const query = (matchSearch?.value || "").trim().toLocaleLowerCase("pt-BR");
    let visible = 0;

    matchCards.forEach(card => {
      const searchableText = (card.dataset.matchSearch || card.textContent || "").toLocaleLowerCase("pt-BR");
      const textMatches = !query || searchableText.includes(query);
      const scoreMatches = activeMatchFilter === "all" || card.dataset.matchLevel === activeMatchFilter;
      const shouldShow = textMatches && scoreMatches;
      card.hidden = !shouldShow;
      if (shouldShow) visible += 1;
    });

    if (matchEmpty) matchEmpty.hidden = visible > 0;
    const totalLabel = $("[data-match-visible-count]");
    if (totalLabel) totalLabel.textContent = String(visible);
  }

  matchSearch?.addEventListener("input", applyMatchFilters);
  matchFilters.forEach(button => button.addEventListener("click", () => {
    activeMatchFilter = button.dataset.matchFilter || "all";
    matchFilters.forEach(filter => {
      const selected = filter === button;
      filter.classList.toggle("is-active", selected);
      filter.setAttribute("aria-pressed", String(selected));
    });
    applyMatchFilters();
  }));

  $("[data-reset-match-filters]")?.addEventListener("click", () => {
    if (matchSearch) matchSearch.value = "";
    activeMatchFilter = "all";
    matchFilters.forEach(filter => {
      const selected = filter.dataset.matchFilter === "all";
      filter.classList.toggle("is-active", selected);
      filter.setAttribute("aria-pressed", String(selected));
    });
    applyMatchFilters();
    matchSearch?.focus();
  });

  // Resume upload: validate before submit; never copy the file into localStorage.
  const resumeInput = $("[data-resume-input]");
  const filePanel = $("[data-file-selected]");
  const fileError = $("#resume-error");
  const maxResumeBytes = 10 * 1024 * 1024;

  function setResumeError(message) {
    if (fileError) {
      fileError.textContent = message;
      fileError.hidden = !message;
    }
    if (resumeInput) {
      resumeInput.setAttribute("aria-invalid", String(Boolean(message)));
      resumeInput.setCustomValidity(message);
    }
  }

  function showSelectedFile(file) {
    if (!file) {
      if (filePanel) filePanel.hidden = true;
      const name = $("[data-file-name]");
      const size = $("[data-file-size]");
      if (name) name.textContent = "";
      if (size) size.textContent = "";
      return;
    }

    const extension = file.name.split(".").pop()?.toLowerCase();
    if (!["pdf", "docx"].includes(extension)) {
      setResumeError("Formato inválido. Selecione um arquivo PDF ou DOCX.");
      resumeInput.value = "";
      if (filePanel) filePanel.hidden = true;
      return;
    }
    if (file.size > maxResumeBytes) {
      setResumeError("O arquivo excede 10 MB. Escolha um currículo menor.");
      resumeInput.value = "";
      if (filePanel) filePanel.hidden = true;
      return;
    }

    setResumeError("");
    const name = $("[data-file-name]");
    const size = $("[data-file-size]");
    if (name) name.textContent = file.name;
    if (size) size.textContent = file.size < 1048576
      ? Math.round(file.size / 1024) + " KB"
      : (file.size / 1048576).toFixed(2) + " MB";
    if (filePanel) filePanel.hidden = false;
  }

  resumeInput?.addEventListener("change", () => { showSelectedFile(resumeInput.files?.[0]); updateDossier(); });
  $("[data-clear-file]")?.addEventListener("click", () => {
    if (resumeInput) resumeInput.value = "";
    showSelectedFile(null);
    updateDossier();
    setResumeError("Selecione um currículo PDF ou DOCX para continuar.");
    resumeInput?.focus();
  });

  const dropzone = $("[data-dropzone]");
  if (dropzone && resumeInput) {
    ["dragenter", "dragover"].forEach(type => dropzone.addEventListener(type, event => {
      event.preventDefault();
      dropzone.classList.add("is-dragging");
    }));
    ["dragleave", "drop"].forEach(type => dropzone.addEventListener(type, event => {
      event.preventDefault();
      dropzone.classList.remove("is-dragging");
    }));
    dropzone.addEventListener("drop", event => {
      const file = event.dataTransfer?.files?.[0];
      if (!file) return;
      try {
        const transfer = new DataTransfer();
        transfer.items.add(file);
        resumeInput.files = transfer.files;
        showSelectedFile(file);
        updateDossier();
      } catch {
        setResumeError("Não foi possível anexar o arquivo arrastado. Use o botão para selecioná-lo.");
      }
    });
  }

  // Existing three-step profile form and its backend contract are preserved.
  const profileForm = $("[data-profile-form]");
  const stepPanels = $$("[data-step-panel]");
  const stepIndicators = $$("[data-step-indicator]");
  const stepCount = $("[data-step-count]");
  let currentStep = 0;

  function fieldErrorTarget(control) {
    if (control.name) {
      const target = $('[data-error-for="' + control.name + '"]');
      if (target) return target;
    }
    return control.id === "github_url" ? $("#github-error") : null;
  }

  function setFieldError(control, message) {
    control.setAttribute("aria-invalid", String(Boolean(message)));
    const target = fieldErrorTarget(control);
    if (target) {
      target.textContent = message;
      target.hidden = !message;
    }
    control.setCustomValidity(message || "");
  }

  function validateProfileControl(control) {
    if (control === resumeInput) {
      const file = control.files?.[0];
      let message = "";
      if (!file) message = "Selecione seu currículo em PDF ou DOCX.";
      else {
        const extension = file.name.split(".").pop()?.toLowerCase();
        if (!["pdf", "docx"].includes(extension)) message = "Formato inválido. Use PDF ou DOCX.";
        else if (file.size > maxResumeBytes) message = "O arquivo excede o limite de 10 MB.";
      }
      setResumeError(message);
      return !message;
    }

    if (control.matches("[data-github-profile]")) {
      let message = "";
      const value = control.value.trim();
      if (!value) message = "Informe o endereço do seu perfil público do GitHub.";
      else {
        try {
          const url = new URL(value);
          const pathParts = url.pathname.split("/").filter(Boolean);
          if (url.protocol !== "https:" || url.hostname.toLowerCase() !== "github.com" ||
              pathParts.length !== 1 || url.search || url.hash) {
            message = "Use o endereço do perfil, como https://github.com/seu-usuario — não o link de um repositório.";
          }
        } catch {
          message = "Informe uma URL válida do perfil do GitHub.";
        }
      }
      setFieldError(control, message);
      return !message;
    }

    const valid = control.checkValidity();
    let message = "";
    if (!valid) {
      if (control.validity.valueMissing) message = "Preencha este campo obrigatório.";
      else if (control.validity.typeMismatch) message = "Confira o formato informado.";
      else message = "Confira este valor.";
    }
    setFieldError(control, message);
    return valid;
  }

  function controlsInPanel(panel) {
    return $$("input, select, textarea", panel).filter(control =>
      control.type !== "hidden" && !control.disabled
    );
  }

  function renderStep() {
    stepPanels.forEach((panel, index) => { panel.hidden = index !== currentStep; });
    stepIndicators.forEach((item, index) => {
      item.classList.toggle("is-current", index === currentStep);
      item.classList.toggle("is-complete", index < currentStep);
      if (index === currentStep) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    if (stepCount) {
      stepCount.innerHTML = String(currentStep + 1).padStart(2, "0") + " <span>/</span> 03";
    }
  }

  function goToStep(nextStep, focus = true) {
    currentStep = Math.max(0, Math.min(stepPanels.length - 1, nextStep));
    renderStep();
    if (focus && stepPanels[currentStep]) {
      const legend = $("legend", stepPanels[currentStep]);
      legend?.setAttribute("tabindex", "-1");
      legend?.focus();
    }
  }

  function validatePanel(panel) {
    let firstInvalid = null;
    controlsInPanel(panel).forEach(control => {
      if (!validateProfileControl(control) && !firstInvalid) firstInvalid = control;
    });
    if (firstInvalid) {
      firstInvalid.focus();
      firstInvalid.reportValidity?.();
      return false;
    }
    return true;
  }

  $$("[data-step-next]").forEach(button => button.addEventListener("click", () => {
    if (validatePanel(stepPanels[currentStep])) goToStep(currentStep + 1);
  }));
  $$("[data-step-prev]").forEach(button => button.addEventListener("click", () => goToStep(currentStep - 1)));
  $$("[data-step-jump]").forEach(button => button.addEventListener("click", () => {
    const target = Number(button.dataset.stepJump);
    if (!Number.isInteger(target) || target < 0 || target >= stepPanels.length) return;
    if (target > currentStep) {
      for (let index = currentStep; index < target; index += 1) {
        if (!validatePanel(stepPanels[index])) {
          goToStep(index, false);
          const invalid = controlsInPanel(stepPanels[index]).find(control => !validateProfileControl(control));
          invalid?.focus();
          return;
        }
      }
    }
    goToStep(target);
  }));

  profileForm?.addEventListener("submit", event => {
    for (let index = 0; index < stepPanels.length; index += 1) {
      const invalid = controlsInPanel(stepPanels[index]).find(control => !validateProfileControl(control));
      if (invalid) {
        event.preventDefault();
        goToStep(index, false);
        invalid.focus();
        invalid.reportValidity?.();
        return;
      }
    }
  });

  // Suggested values extend the text instead of overwriting it.
  $$("[data-suggest]").forEach(button => button.addEventListener("click", () => {
    const target = document.getElementById(button.dataset.suggest);
    if (!target) return;
    const suggestion = button.dataset.value || "";
    const current = target.value.trim();
    const separator = target.tagName === "TEXTAREA" ? "\n" : "; ";
    const existing = current.toLowerCase().split(/[;\n]/).map(item => item.trim());
    if (!existing.includes(suggestion.toLowerCase())) {
      target.value = current ? current + separator + suggestion : suggestion;
    }
    target.dispatchEvent(new Event("input", { bubbles: true }));
    target.focus();
  }));

  // Decimal salary normalization used by the existing form.
  const salaryInput = $("#salary_min");
  function normalizeSalary(value) {
    let normalized = value.replace(/[^\d,.]/g, "").replace(/\./g, "");
    const commaIndex = normalized.indexOf(",");
    if (commaIndex >= 0) {
      normalized = normalized.slice(0, commaIndex) + "," +
        normalized.slice(commaIndex + 1).replace(/,/g, "").slice(0, 2);
    }
    return normalized;
  }
  salaryInput?.addEventListener("input", () => {
    salaryInput.value = normalizeSalary(salaryInput.value);
  });
  if (salaryInput?.value) salaryInput.value = normalizeSalary(salaryInput.value.replace(".", ","));

  function updateCounter() {
    const field = $("[data-counter]");
    const counter = $("[data-counter-value]");
    if (field && counter) counter.textContent = String(field.value.length);
  }
  updateCounter();

  // Text-only draft storage; resume bytes are never saved in localStorage.
  const draftKey = "jobmatch.profile.draft.v1";
  const draftStatus = $("[data-draft-status]");
  const draftFields = ["github_url", "career_goal", "desired_level", "work_mode", "locations", "salary_min", "priorities"];

  function setDraftStatus(message) {
    if (draftStatus) draftStatus.textContent = message;
  }

  function saveDraft() {
    if (!profileForm) return;
    const values = {};
    draftFields.forEach(name => {
      const field = profileForm.elements.namedItem(name);
      if (field) values[name] = field.value;
    });
    const savedAt = new Date();
    try {
      localStorage.setItem(draftKey, JSON.stringify({ values, savedAt: savedAt.toISOString() }));
      setDraftStatus("Rascunho salvo às " + savedAt.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) + ".");
    } catch {
      setDraftStatus("Não foi possível salvar o rascunho neste navegador.");
    }
  }

  if (profileForm) {
    try {
      const draft = JSON.parse(localStorage.getItem(draftKey) || "null");
      if (draft?.values) {
        draftFields.forEach(name => {
          const field = profileForm.elements.namedItem(name);
          if (field && Object.prototype.hasOwnProperty.call(draft.values, name)) field.value = draft.values[name];
        });
        const date = draft.savedAt ? new Date(draft.savedAt) : null;
        const time = date && !Number.isNaN(date.getTime())
          ? date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })
          : "";
        setDraftStatus(time ? "Rascunho salvo às " + time + "." : "Rascunho local recuperado.");
      }
    } catch {
      setDraftStatus("Não foi possível recuperar o rascunho local.");
    }
  }

  function updateDossier() {
    if (!profileForm) return;
    const selectedResume = resumeInput?.files?.[0];
    const initialResume = $("[data-dossier-resume]")?.dataset.initialValue || "";
    const resumeName = selectedResume?.name || initialResume;
    const goal = $("#career_goal")?.value.trim() || "";
    const levelField = $("#desired_level");
    const modeField = $("#work_mode");
    const level = levelField?.value ? levelField.selectedOptions?.[0]?.textContent.trim() || "" : "";
    const mode = modeField?.value ? modeField.selectedOptions?.[0]?.textContent.trim() || "" : "";
    const github = $("#github_url")?.value.trim() || "";
    const items = [
      { key:"resume", value:selectedResume ? "Selecionado · " + resumeName : resumeName, empty:"Aguardando arquivo PDF ou DOCX", complete:Boolean(resumeName) },
      { key:"preferences", value:[goal,level,mode].filter(Boolean).join(" · "), empty:"Área, nível e modalidade", complete:Boolean(goal && level && mode) },
      { key:"github", value:github, empty:"Perfil público ainda não informado", complete:Boolean(github) }
    ];
    items.forEach(item => {
      const display = $("[data-dossier-" + item.key + "]");
      const indicator = $("[data-dossier-" + item.key + "-state]");
      const row = $("[data-dossier-row='" + item.key + "']");
      if (display) display.textContent = item.value || item.empty;
      if (indicator) indicator.textContent = item.complete ? "✓" : "—";
      row?.classList.toggle("is-complete", item.complete);
    });
    const completed = items.filter(item => item.complete).length;
    const progress = $("[data-dossier-progress]");
    if (progress) progress.innerHTML = String(completed).padStart(2,"0") + "<small> / 03</small>";
    const status = $("[data-dossier-status]");
    if (status) status.textContent = completed === 3 ? "PRONTO PARA REVISÃO" : completed > 0 ? "EM CONSTRUÇÃO" : "AGUARDANDO DADOS";
  }
  updateDossier();

  ["input", "change"].forEach(type => profileForm?.addEventListener(type, event => {
    const control = event.target;
    if (control.matches("input, select, textarea")) {
      if (control.getAttribute("aria-invalid") === "true") validateProfileControl(control);
      saveDraft();
      updateCounter();
      updateDossier();
    }
  }));

  $("[data-clear-draft]")?.addEventListener("click", () => {
    try {
      localStorage.removeItem(draftKey);
      setDraftStatus("Rascunho local removido. Os campos preenchidos continuam nesta página.");
      announce("Rascunho local removido.");
    } catch {
      setDraftStatus("Não foi possível remover o rascunho local.");
    }
  });

  if (new URLSearchParams(window.location.search).has("saved")) {
    try { localStorage.removeItem(draftKey); } catch { /* Storage is optional. */ }
  }

  // Source ledger filters: status, risk and name are processed in this browser.
  const sourceStatusButtons = $$("[data-source-status-choice]");
  const sourceRiskButtons = $$("[data-source-risk-choice]");
  const sourceSearch = $("[data-source-search]");
  const sourceCards = $$("[data-source-card]");
  const sourceCount = $("[data-source-count]");
  const sourceEmpty = $("[data-source-empty]");
  let activeSourceStatus = "all";
  let activeSourceRisk = "all";

  function filterSources() {
    const query = (sourceSearch?.value || "").trim().toLocaleLowerCase("pt-BR");
    let visible = 0;
    sourceCards.forEach(card => {
      const statusMatches = activeSourceStatus === "all" || card.dataset.sourceStatus === activeSourceStatus;
      const riskMatches = activeSourceRisk === "all" || card.dataset.sourceRisk === activeSourceRisk;
      const nameMatches = !query || (card.dataset.sourceName || card.textContent || "").toLocaleLowerCase("pt-BR").includes(query);
      const show = statusMatches && riskMatches && nameMatches;
      card.hidden = !show;
      if (!show) card.open = false;
      if (show) visible += 1;
    });
    if (sourceCount) sourceCount.textContent = visible + (visible === 1 ? " fonte" : " fontes");
    if (sourceEmpty) sourceEmpty.hidden = visible !== 0;
  }
  sourceStatusButtons.forEach(button => button.addEventListener("click", () => {
    activeSourceStatus = button.dataset.sourceStatusChoice || "all";
    sourceStatusButtons.forEach(item => {
      const selected = item === button;
      item.classList.toggle("is-active", selected);
      item.setAttribute("aria-pressed", String(selected));
    });
    filterSources();
  }));
  sourceRiskButtons.forEach(button => button.addEventListener("click", () => {
    activeSourceRisk = button.dataset.sourceRiskChoice || "all";
    sourceRiskButtons.forEach(item => {
      const selected = item === button;
      item.classList.toggle("is-active", selected);
      item.setAttribute("aria-pressed", String(selected));
    });
    filterSources();
  }));
  sourceSearch?.addEventListener("input", filterSources);
  const initialSourceStatus = new URLSearchParams(window.location.search).get("status");
  const initialSourceButton = initialSourceStatus ? $("[data-source-status-choice='" + initialSourceStatus + "']") : null;
  if (initialSourceButton) initialSourceButton.click();
  else filterSources();

  // Native details preserve keyboard operation; the body is presented as a slide-over.
  function closeSourceDrawer(details) {
    if (!details) return;
    details.open = false;
    $("summary", details)?.focus();
  }
  $$("[data-source-close]").forEach(button => button.addEventListener("click", () => {
    closeSourceDrawer(button.closest("details.source-card"));
  }));
  sourceCards.forEach(card => card.addEventListener("toggle", () => {
    if (card.open) {
      sourceCards.forEach(other => { if (other !== card) other.open = false; });
      $("[data-source-close]:not(.source-drawer-backdrop)", card)?.focus();
    }
  }));
  document.addEventListener("keydown", event => {
    const openDrawer = sourceCards.find(card => card.open);
    if (event.key === "Escape" && openDrawer) {
      event.preventDefault();
      closeSourceDrawer(openDrawer);
      return;
    }
    if (event.key === "Tab" && openDrawer) {
      const panel = $(".source-card-body", openDrawer);
      const focusable = $("a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex='-1'])", panel)
        .filter(element => !element.hidden && element.getAttribute("aria-hidden") !== "true");
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  });

  // Copy exact endpoint shown in the source catalog.
  $$("[data-copy-target]").forEach(button => button.addEventListener("click", async () => {
    const target = document.getElementById(button.dataset.copyTarget);
    const value = target?.textContent?.trim();
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      announce("Endpoint copiado.");
    } catch {
      announce("Não foi possível copiar. Selecione o endpoint e copie manualmente.");
    }
  }));

  // Confirm existing POST actions; do not change routes or request payloads.
  $$("form").forEach(form => form.addEventListener("submit", event => {
    const message = event.submitter?.dataset.confirm || form.dataset.confirm;
    if (message && !window.confirm(message)) event.preventDefault();
  }));

  $$("form[data-loading-form]").forEach(form => form.addEventListener("submit", () => {
    const button = $("button[type='submit']", form);
    const label = button?.dataset.loadingLabel;
    if (button && label) {
      button.textContent = label;
      button.setAttribute("aria-busy", "true");
    }
  }));

  if (stepPanels.length) renderStep();
  applyMatchFilters();
})();