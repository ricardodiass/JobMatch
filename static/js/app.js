(() => {
  "use strict";
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
  const toast = $("[data-toast-region]");
  let toastTimer;
  function announce(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.classList.remove("is-visible"); toast.textContent = ""; }, 3200);
  }

  // Tema do sistema, com preferência manual persistida.
  const themeButton = $("[data-theme-toggle]");
  const themeMedia = window.matchMedia("(prefers-color-scheme: dark)");
  let manualTheme = false;
  function setTheme(theme, notify = false) {
    document.documentElement.dataset.theme = theme;
    if (themeButton) {
      const dark = theme === "dark";
      themeButton.setAttribute("aria-pressed", String(dark));
      themeButton.setAttribute("aria-label", dark ? "Ativar tema claro" : "Ativar tema escuro");
      $("[data-theme-label]", themeButton).textContent = dark ? "Tema escuro" : "Tema claro";
      $("[data-theme-icon]", themeButton).textContent = dark ? "☼" : "◐";
    }
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.content = theme === "dark" ? "#111b16" : "#17251f";
    if (notify) announce(theme === "dark" ? "Tema escuro ativado." : "Tema claro ativado.");
  }
  try {
    const saved = localStorage.getItem("jobmatch.theme");
    if (saved === "light" || saved === "dark") { manualTheme = true; setTheme(saved); }
    else setTheme(themeMedia.matches ? "dark" : "light");
  } catch { setTheme(themeMedia.matches ? "dark" : "light"); }
  themeButton?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    manualTheme = true;
    try { localStorage.setItem("jobmatch.theme", next); } catch { /* Preferência opcional. */ }
    setTheme(next, true);
  });
  themeMedia.addEventListener?.("change", event => { if (!manualTheme) setTheme(event.matches ? "dark" : "light"); });

  // Menu móvel e fechamento por Escape.
  const menuButton = $("[data-menu-toggle]");
  const nav = $("#main-nav");
  function closeMenu() {
    if (!menuButton || !nav) return;
    nav.classList.remove("is-open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", "Abrir navegação");
  }
  menuButton?.addEventListener("click", () => {
    const open = menuButton.getAttribute("aria-expanded") === "true";
    menuButton.setAttribute("aria-expanded", String(!open));
    menuButton.setAttribute("aria-label", open ? "Abrir navegação" : "Fechar navegação");
    nav?.classList.toggle("is-open", !open);
  });
  $$("#main-nav a").forEach(link => link.addEventListener("click", closeMenu));
  document.addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });

  // Upload de currículo: valida extensão e limite sem persistir o arquivo localmente.
  const resume = $("[data-resume-input]");
  const filePanel = $("[data-file-selected]");
  const fileError = $("#resume-error");
  const maxBytes = 10 * 1024 * 1024;
  function setFileError(message) {
    if (fileError) { fileError.textContent = message; fileError.hidden = !message; }
    if (resume) {
      resume.setAttribute("aria-invalid", String(Boolean(message)));
      resume.setCustomValidity(message);
    }
  }
  function showFile(file) {
    if (!file) {
      if (filePanel) filePanel.hidden = true;
      if ($("[data-file-name]")) $("[data-file-name]").textContent = "";
      if ($("[data-file-size]")) $("[data-file-size]").textContent = "";
      return;
    }
    const ext = file.name.split(".").pop().toLowerCase();
    if (ext !== "pdf" && ext !== "docx") {
      setFileError("Formato inválido. Selecione um arquivo PDF ou DOCX.");
      resume.value = "";
      if (filePanel) filePanel.hidden = true;
      return;
    }
    if (file.size > maxBytes) {
      setFileError("O arquivo excede 10 MB. Escolha um currículo menor.");
      resume.value = "";
      if (filePanel) filePanel.hidden = true;
      return;
    }
    setFileError("");
    $("[data-file-name]").textContent = file.name;
    $("[data-file-size]").textContent = file.size < 1048576
      ? Math.round(file.size / 1024) + " KB"
      : (file.size / 1048576).toFixed(2) + " MB";
    filePanel.hidden = false;
  }
  resume?.addEventListener("change", () => showFile(resume.files?.[0]));
  $("[data-clear-file]")?.addEventListener("click", () => {
    resume.value = "";
    showFile(null);
    setFileError("Selecione um currículo PDF ou DOCX para continuar.");
    resume.focus();
  });
  const dropzone = $("[data-dropzone]");
  if (dropzone && resume) {
    ["dragenter", "dragover"].forEach(type => dropzone.addEventListener(type, event => {
      event.preventDefault(); dropzone.classList.add("is-dragging");
    }));
    ["dragleave", "drop"].forEach(type => dropzone.addEventListener(type, event => {
      event.preventDefault(); dropzone.classList.remove("is-dragging");
    }));
    dropzone.addEventListener("drop", event => {
      const file = event.dataTransfer?.files?.[0];
      if (!file) return;
      try {
        const transfer = new DataTransfer();
        transfer.items.add(file);
        resume.files = transfer.files;
        showFile(file);
      } catch { setFileError("Não foi possível anexar o arquivo arrastado. Use o botão para selecioná-lo."); }
    });
  }

  // Stepper com validação progressiva e submissão única para a rota atual.
  const form = $("[data-profile-form]");
  const panels = $$("[data-step-panel]");
  const indicators = $$("[data-step-indicator]");
  const countLabel = $("[data-step-count]");
  let currentStep = 0;
  function errorFor(control) {
    if (control.name) return $('[data-error-for="' + control.name + '"]');
    return control.id === "github_url" ? $("#github-error") : null;
  }
  function setFieldError(control, message) {
    control.setAttribute("aria-invalid", String(Boolean(message)));
    const target = errorFor(control);
    if (target) { target.textContent = message; target.hidden = !message; }
    control.setCustomValidity(message || "");
  }
  function validateControl(control) {
    if (control === resume) {
      const file = control.files?.[0];
      let message = "";
      if (!file) message = "Selecione seu currículo em PDF ou DOCX.";
      else {
        const ext = file.name.split(".").pop().toLowerCase();
        if (ext !== "pdf" && ext !== "docx") message = "Formato inválido. Use PDF ou DOCX.";
        else if (file.size > maxBytes) message = "O arquivo excede o limite de 10 MB.";
      }
      setFileError(message);
      return !message;
    }
    if (control.matches("[data-github-profile]")) {
      let message = "";
      if (!control.value.trim()) message = "Informe o endereço do seu perfil público do GitHub.";
      else {
        try {
          const url = new URL(control.value.trim());
          const parts = url.pathname.split("/").filter(Boolean);
          if (url.protocol !== "https:" || url.hostname.toLowerCase() !== "github.com" ||
              parts.length !== 1 || url.search || url.hash) {
            message = "Use o endereço do perfil, como https://github.com/seu-usuario — não o link de um repositório.";
          }
        } catch { message = "Informe uma URL válida do perfil do GitHub."; }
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
  function panelControls(panel) {
    return $$("input, select, textarea", panel).filter(control => control.type !== "hidden" && !control.disabled);
  }
  function renderStep() {
    panels.forEach((panel, index) => { panel.hidden = index !== currentStep; });
    indicators.forEach((item, index) => {
      item.classList.toggle("is-current", index === currentStep);
      item.classList.toggle("is-complete", index < currentStep);
      if (index === currentStep) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    if (countLabel) countLabel.innerHTML = String(currentStep + 1).padStart(2, "0") + " <span>/</span> 03";
  }
  function goToStep(next, focus = true) {
    currentStep = Math.max(0, Math.min(panels.length - 1, next));
    renderStep();
    if (focus && panels[currentStep]) {
      const legend = $("legend", panels[currentStep]);
      legend?.setAttribute("tabindex", "-1");
      legend?.focus();
    }
  }
  function validatePanel(panel) {
    let invalid = null;
    panelControls(panel).forEach(control => {
      if (!validateControl(control) && !invalid) invalid = control;
    });
    if (invalid) { invalid.focus(); invalid.reportValidity?.(); return false; }
    return true;
  }
  $$("[data-step-next]").forEach(button => button.addEventListener("click", () => {
    if (validatePanel(panels[currentStep])) goToStep(currentStep + 1);
  }));
  $$("[data-step-prev]").forEach(button => button.addEventListener("click", () => goToStep(currentStep - 1)));
  form?.addEventListener("submit", event => {
    for (let index = 0; index < panels.length; index += 1) {
      const invalid = panelControls(panels[index]).find(control => !validateControl(control));
      if (invalid) {
        event.preventDefault();
        goToStep(index, false);
        invalid.focus();
        invalid.reportValidity?.();
        return;
      }
    }
  });

  // Sugestões para objetivo e localidade sem apagar o que já foi digitado.
  $$("[data-suggest]").forEach(button => button.addEventListener("click", () => {
    const target = document.getElementById(button.dataset.suggest);
    if (!target) return;
    const value = button.dataset.value || "";
    const current = target.value.trim();
    const separator = target.tagName === "TEXTAREA" ? "\n" : "; ";
    const values = current.toLowerCase().split(/[;\n]/).map(item => item.trim());
    if (!values.includes(value.toLowerCase())) target.value = current ? current + separator + value : value;
    target.dispatchEvent(new Event("input", { bubbles: true }));
    target.focus();
  }));

  // Pretensão salarial em decimal sem separador de milhar, compatível com o backend.
  const salary = $("#salary_min");
  function normalizeSalary(value) {
    let normalized = value.replace(/[^\d,.]/g, "").replace(/\./g, "");
    const comma = normalized.indexOf(",");
    if (comma >= 0) normalized = normalized.slice(0, comma) + "," + normalized.slice(comma + 1).replace(/,/g, "").slice(0, 2);
    return normalized;
  }
  salary?.addEventListener("input", () => { salary.value = normalizeSalary(salary.value); });
  if (salary?.value) salary.value = normalizeSalary(salary.value.replace(".", ","));

  // Contador e rascunho local apenas textual; currículo fica fora do localStorage.
  function updateCounter() {
    const field = $("[data-counter]");
    const value = $("[data-counter-value]");
    if (field && value) value.textContent = String(field.value.length);
  }
  updateCounter();
  const draftKey = "jobmatch.profile.draft.v1";
  const draftStatus = $("[data-draft-status]");
  const fieldNames = ["github_url", "career_goal", "desired_level", "work_mode", "locations", "salary_min", "priorities"];
  function setDraftStatus(message) { if (draftStatus) draftStatus.textContent = message; }
  function saveDraft() {
    if (!form) return;
    const values = {};
    fieldNames.forEach(name => {
      const field = form.elements.namedItem(name);
      if (field) values[name] = field.value;
    });
    const now = new Date();
    try {
      localStorage.setItem(draftKey, JSON.stringify({ values, savedAt: now.toISOString() }));
      setDraftStatus("Rascunho salvo às " + now.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) + ".");
    } catch { setDraftStatus("Não foi possível salvar o rascunho neste navegador."); }
  }
  if (form) {
    try {
      const draft = JSON.parse(localStorage.getItem(draftKey) || "null");
      if (draft?.values) {
        fieldNames.forEach(name => {
          const field = form.elements.namedItem(name);
          if (field && Object.prototype.hasOwnProperty.call(draft.values, name)) field.value = draft.values[name];
        });
        const date = draft.savedAt ? new Date(draft.savedAt) : null;
        const time = date && !Number.isNaN(date.getTime())
          ? date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : "";
        setDraftStatus(time ? "Rascunho salvo às " + time + "." : "Rascunho local recuperado.");
      }
    } catch { setDraftStatus("Não foi possível recuperar o rascunho local."); }
  }
  ["input", "change"].forEach(type => form?.addEventListener(type, event => {
    if (event.target.matches("input, select, textarea")) {
      if (event.target.getAttribute("aria-invalid") === "true") validateControl(event.target);
      saveDraft();
      updateCounter();
    }
  }));
  $("[data-clear-draft]")?.addEventListener("click", () => {
    try {
      localStorage.removeItem(draftKey);
      setDraftStatus("Rascunho local removido. Os campos preenchidos continuam nesta página.");
      announce("Rascunho local removido.");
    } catch { setDraftStatus("Não foi possível remover o rascunho local."); }
  });
  if (new URLSearchParams(window.location.search).has("saved")) {
    try { localStorage.removeItem(draftKey); } catch { /* Armazenamento opcional. */ }
  }

  // Filtros por status e risco no catálogo de fontes.
  const statusFilter = $("[data-source-status-filter]");
  const riskFilter = $("[data-source-risk-filter]");
  const cards = $$("[data-source-card]");
  const sourceCount = $("[data-source-count]");
  const emptyFilter = $("[data-source-empty]");
  function filterSources() {
    let visible = 0;
    cards.forEach(card => {
      const statusOk = !statusFilter || statusFilter.value === "all" || card.dataset.sourceStatus === statusFilter.value;
      const riskOk = !riskFilter || riskFilter.value === "all" || card.dataset.sourceRisk === riskFilter.value;
      const show = statusOk && riskOk;
      card.hidden = !show;
      if (!show) card.open = false;
      if (show) visible += 1;
    });
    if (sourceCount) sourceCount.textContent = String(visible) + (visible === 1 ? " fonte" : " fontes");
    if (emptyFilter) emptyFilter.hidden = visible > 0;
  }
  statusFilter?.addEventListener("change", filterSources);
  riskFilter?.addEventListener("change", filterSources);

  // Copiar endpoint, com anúncio de sucesso ou alternativa manual.
  $$("[data-copy-target]").forEach(button => button.addEventListener("click", async () => {
    const target = document.getElementById(button.dataset.copyTarget);
    const value = target?.textContent?.trim();
    if (!value) return;
    try { await navigator.clipboard.writeText(value); announce("Endpoint copiado."); }
    catch { announce("Não foi possível copiar. Selecione o endpoint e copie manualmente."); }
  }));

  $$("form[data-confirm]").forEach(targetForm => targetForm.addEventListener("submit", event => {
    if (!window.confirm(targetForm.dataset.confirm)) event.preventDefault();
  }));
  $$("form[data-loading-form]").forEach(targetForm => targetForm.addEventListener("submit", () => {
    const button = $("button[type='submit']", targetForm);
    const label = button?.dataset.loadingLabel;
    if (button && label) { button.textContent = label; button.setAttribute("aria-busy", "true"); }
  }));

  if (panels.length) renderStep();
})();