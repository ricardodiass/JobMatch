(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const syncSelectUI = select => window.JobMatchUI?.syncSelect(select);
  const toast = $("[data-toast-region]");
  let toastTimer;

  function syncTopbarScrollState() {
    document.documentElement.dataset.scrolled = String(window.scrollY > 0);
  }
  syncTopbarScrollState();
  window.addEventListener("scroll", syncTopbarScrollState, { passive: true });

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

  // Dark mode is the default. A deliberate user choice is saved locally.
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
    if (meta) meta.content = theme === "light" ? "#f1f3f8" : "#0d1422";
    if (notify) announce(theme === "light" ? "Tema claro ativado." : "Tema escuro ativado.");
  }

  try {
    const savedTheme = localStorage.getItem("jobmatch.theme");
    setTheme(savedTheme === "light" ? "light" : "dark");
  } catch {
    setTheme("dark");
  }

  themeButton?.addEventListener("click", () => {
    const nextTheme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem("jobmatch.theme", nextTheme); } catch { /* Preferência opcional. */ }
    setTheme(nextTheme, true);
  });

  // Responsive mobile drawer and collapsible desktop sidebar.
  const menuButton = $("[data-menu-toggle]");
  const sidebar = $("#app-sidebar");
  const sidebarOverlay = $("[data-sidebar-overlay]");
  const collapseButton = $("[data-sidebar-collapse-toggle]");
  let lastSidebarFocus = null;
  let desktopSidebarCollapsed = false;
  const isMobileSidebar = () => window.matchMedia("(max-width: 820px)").matches;

  try {
    desktopSidebarCollapsed = localStorage.getItem("jobmatch.sidebar") === "collapsed";
  } catch {
    desktopSidebarCollapsed = false;
  }

  function applySidebarLayout() {
    const activeState = desktopSidebarCollapsed && !isMobileSidebar() ? "collapsed" : "expanded";
    document.documentElement.dataset.sidebar = activeState;
    collapseButton?.setAttribute("aria-pressed", String(activeState === "collapsed"));
    collapseButton?.setAttribute("aria-label", activeState === "collapsed" ? "Expandir menu" : "Recolher menu");
    collapseButton?.setAttribute("title", activeState === "collapsed" ? "Expandir menu" : "Recolher menu");
    if (collapseButton) collapseButton.hidden = isMobileSidebar();
  }

  function setSidebarCollapsed(collapsed, persist = true) {
    desktopSidebarCollapsed = Boolean(collapsed);
    applySidebarLayout();
    if (!persist) return;
    try {
      localStorage.setItem("jobmatch.sidebar", desktopSidebarCollapsed ? "collapsed" : "expanded");
    } catch {
      // A preferência de largura é opcional quando o armazenamento não está disponível.
    }
  }

  applySidebarLayout();
  collapseButton?.addEventListener("click", () => setSidebarCollapsed(!desktopSidebarCollapsed));

  function closeSidebar(restoreFocus = false) {
    sidebar?.classList.remove("is-open");
    sidebarOverlay?.classList.remove("is-visible");
    menuButton?.setAttribute("aria-expanded", "false");
    menuButton?.setAttribute("aria-label", "Abrir menu");
    document.body.classList.remove("sidebar-drawer-open");
    if (restoreFocus && lastSidebarFocus instanceof HTMLElement) {
      lastSidebarFocus.focus({ preventScroll: true });
    }
  }

  menuButton?.addEventListener("click", () => {
    const isOpen = sidebar?.classList.contains("is-open") || false;
    if (!isOpen) lastSidebarFocus = menuButton;
    sidebar?.classList.toggle("is-open", !isOpen);
    sidebarOverlay?.classList.toggle("is-visible", !isOpen);
    document.body.classList.toggle("sidebar-drawer-open", !isOpen);
    menuButton.setAttribute("aria-expanded", String(!isOpen));
    menuButton.setAttribute("aria-label", isOpen ? "Abrir menu" : "Fechar menu");
    if (!isOpen) sidebar?.querySelector("a[href]")?.focus({ preventScroll: true });
    else menuButton.focus({ preventScroll: true });
  });
  sidebarOverlay?.addEventListener("click", () => closeSidebar(true));
  $$("#main-nav a").forEach(link => link.addEventListener("click", () => closeSidebar(false)));
  sidebar?.addEventListener("keydown", event => {
    if (event.key !== "Tab" || !isMobileSidebar() || !sidebar.classList.contains("is-open")) return;
    const focusables = Array.from(sidebar.querySelectorAll('a[href], button:not([disabled]), [tabindex="0"]'))
      .filter(element => !element.hidden);
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });
  window.addEventListener("resize", () => {
    applySidebarLayout();
    if (!isMobileSidebar()) closeSidebar(false);
  });

  // Command palette: navigation and the existing local vacancy filter.
  const matchSearch = $("[data-match-search-filter]");
  const topbarMatchSearch = $('input[data-match-search]');
  const commandRoot = $("[data-command-palette]");
  const commandInput = $("[data-command-input]");
  const commandOpenButtons = $$("[data-command-open]");
  const commandCloseButton = $("[data-command-close]");
  const commandItems = commandRoot ? $$("#command-palette-options [data-command-item]", commandRoot) : [];
  const commandSearchAction = $("[data-command-search-action]");
  const commandSearchLabel = $("[data-command-search-label]");
  const commandEmpty = $("[data-command-empty]");
  let commandReturnFocus = null;

  function normalizeCommandText(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("pt-BR");
  }

  function visibleCommandActions() {
    return [
      ...commandItems.filter(item => !item.hidden),
      ...(commandSearchAction && !commandSearchAction.hidden ? [commandSearchAction] : [])
    ];
  }

  function filterCommandActions() {
    const query = normalizeCommandText(commandInput?.value);
    let visibleCount = 0;
    commandItems.forEach(item => {
      const searchable = normalizeCommandText(item.dataset.commandKeywords + " " + item.textContent);
      const visible = !query || searchable.includes(query);
      item.hidden = !visible;
      if (visible) visibleCount += 1;
    });
    if (commandSearchAction) commandSearchAction.hidden = !query;
    if (commandSearchLabel) commandSearchLabel.textContent = query ? "“" + commandInput.value.trim() + "”" : "";
    if (commandEmpty) commandEmpty.hidden = visibleCount > 0 || !query;
  }

  function openCommandPalette() {
    if (!commandRoot || !commandInput) return;
    commandReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    commandRoot.hidden = false;
    document.body.classList.add("command-palette-open");
    commandInput.value = "";
    filterCommandActions();
    window.requestAnimationFrame(() => commandInput.focus({ preventScroll: true }));
  }

  function closeCommandPalette(restoreFocus = true) {
    if (!commandRoot || commandRoot.hidden) return;
    commandRoot.hidden = true;
    document.body.classList.remove("command-palette-open");
    if (restoreFocus && commandReturnFocus instanceof HTMLElement) commandReturnFocus.focus({ preventScroll: true });
  }

  commandOpenButtons.forEach(button => button.addEventListener("click", openCommandPalette));
  commandCloseButton?.addEventListener("click", () => closeCommandPalette(true));
  commandInput?.addEventListener("input", filterCommandActions);
  commandRoot?.addEventListener("click", event => {
    if (event.target === commandRoot) closeCommandPalette(true);
  });
  commandItems.forEach(item => item.addEventListener("click", () => closeCommandPalette(false)));

  function executeCommandSearch() {
    const query = commandInput?.value.trim();
    if (!query) return;
    closeCommandPalette(false);
    if (matchSearch) {
      matchSearch.value = query;
      matchSearch.dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector("#matches")?.scrollIntoView({ behavior: "smooth", block: "start" });
      matchSearch.focus({ preventScroll: true });
      return;
    }
    try {
      sessionStorage.setItem("jobmatch.command.search", query);
    } catch {
      // A busca poderá ser digitada manualmente caso o armazenamento de sessão esteja indisponível.
    }
    window.location.assign("/dashboard#matches");
  }

  commandSearchAction?.addEventListener("click", executeCommandSearch);
  commandRoot?.addEventListener("keydown", event => {
    const actions = visibleCommandActions();
    if (event.key === "ArrowDown" && actions.length) {
      event.preventDefault();
      const currentIndex = actions.indexOf(document.activeElement);
      actions[(currentIndex + 1 + actions.length) % actions.length].focus();
      return;
    }
    if (event.key === "ArrowUp" && actions.length) {
      event.preventDefault();
      const currentIndex = actions.indexOf(document.activeElement);
      actions[(currentIndex <= 0 ? actions.length : currentIndex) - 1].focus();
      return;
    }
    if (event.key === "Enter" && document.activeElement === commandInput && actions.length) {
      event.preventDefault();
      actions[0].click();
      return;
    }
    if (event.key !== "Tab") return;
    const focusables = [commandInput, ...actions, commandCloseButton].filter(Boolean);
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });

  document.addEventListener("keydown", event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (commandRoot?.hidden !== false) openCommandPalette();
      else closeCommandPalette(true);
      return;
    }
    if (event.key === "Escape") {
      if (moreMatchFilters?.open) {
        event.preventDefault();
        closeMatchFilterDrawer(true);
      } else if (commandRoot && !commandRoot.hidden) {
        event.preventDefault();
        closeCommandPalette(true);
      } else {
        closeSidebar(true);
      }
    }
  });

  // Manual search lives in a native modal dialog so focus and Escape are handled consistently.
  let manualSearchReturnFocus = null;

  function openManualSearchDrawer() {
    const dialog = $("[data-manual-search-dialog]");
    if (!dialog || dialog.open) return;
    manualSearchReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.showModal();
    document.body.classList.add("manual-search-drawer-open");
    window.requestAnimationFrame(() => {
      const primaryField = $("[data-search-primary]", dialog);
      if (primaryField) primaryField.focus({ preventScroll: true });
      else dialog.querySelector("[data-manual-search-close]")?.focus({ preventScroll: true });
    });
  }

  function closeManualSearchDrawer() {
    const dialog = $("[data-manual-search-dialog]");
    if (dialog?.open) dialog.close();
    document.body.classList.remove("manual-search-drawer-open");
    if (manualSearchReturnFocus instanceof HTMLElement && manualSearchReturnFocus.isConnected) {
      manualSearchReturnFocus.focus({ preventScroll: true });
    }
    manualSearchReturnFocus = null;
  }

  $$("[data-manual-search-open]").forEach(button => button.addEventListener("click", openManualSearchDrawer));
  $$("[data-manual-search-close]").forEach(button => button.addEventListener("click", closeManualSearchDrawer));
  const manualSearchDialog = $("[data-manual-search-dialog]");
  manualSearchDialog?.addEventListener("click", event => {
    if (event.target === manualSearchDialog) closeManualSearchDrawer();
  });
  manualSearchDialog?.addEventListener("close", () => {
    document.body.classList.remove("manual-search-drawer-open");
    if (manualSearchReturnFocus instanceof HTMLElement && manualSearchReturnFocus.isConnected) {
      manualSearchReturnFocus.focus({ preventScroll: true });
    }
    manualSearchReturnFocus = null;
  });

  // Activity content is collapsed by default; the modal search remains outside it.
  function setActivityExpanded(expanded) {
    const content = $("[data-activity-content]");
    const toggle = $("[data-activity-toggle]");
    if (!content || !toggle) return;
    content.hidden = !expanded;
    toggle.setAttribute("aria-expanded", String(expanded));
    const label = $("[data-activity-toggle-label]", toggle);
    if (label) label.textContent = expanded ? "Ocultar atividade" : "Ver atividade";
  }

  $("[data-activity-toggle]")?.addEventListener("click", () => {
    const content = $("[data-activity-content]");
    if (content) setActivityExpanded(content.hidden);
  });

  // Activity tabs only switch visible panels; no backend state changes.
  const activityTabs = $$("[data-activity-tab]");
  const activityPanels = $$("[data-activity-panel]");

  function activateActivityTab(name, moveFocus = false) {
    const target = activityTabs.find(tab => tab.dataset.activityTab === name);
    if (!target) return;
    activityTabs.forEach(tab => {
      const selected = tab === target;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      tab.classList.toggle("is-active", selected);
    });
    activityPanels.forEach(panel => {
      panel.hidden = panel.dataset.activityPanel !== name;
    });
    if (moveFocus) target.focus({ preventScroll: true });
  }

  activityTabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activateActivityTab(tab.dataset.activityTab));
    tab.addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % activityTabs.length;
      if (event.key === "ArrowLeft") nextIndex = (index - 1 + activityTabs.length) % activityTabs.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = activityTabs.length - 1;
      activateActivityTab(activityTabs[nextIndex].dataset.activityTab, true);
    });
  });

  $$("[data-activity-open]").forEach(link => {
    link.addEventListener("click", () => {
      setActivityExpanded(true);
      activateActivityTab(link.dataset.activityOpen, false);
    });
  });

  function revealActivityFromHash() {
    if (["#automation", "#activity-panel-automation"].includes(window.location.hash)) {
      setActivityExpanded(true);
      activateActivityTab("automation");
    }
  }
  revealActivityFromHash();
  window.addEventListener("hashchange", revealActivityFromHash);

  // Opportunity filters apply to the 25 server-paginated cards on this page.
    let matchCards = Array.from(document.querySelectorAll(".match-card[data-match-card]"));
  const matchList = $("[data-match-list]");
    const matchViewButtons = Array.from(document.querySelectorAll("[data-match-view]"));
    const matchFilters = Array.from(document.querySelectorAll("[data-match-filter]"));
  const matchEmpty = $("[data-match-empty]");
  const matchLevelFilter = $("[data-match-job-level-filter]");
  const matchModeFilter = $("[data-match-mode-filter]");
  const matchCityFilter = $("[data-match-city-filter]");
  const matchCurrencyFilter = $("[data-match-currency-filter]");
  const matchSalaryMinFilter = $("[data-match-salary-min-filter]");
  const matchSalaryMaxFilter = $("[data-match-salary-max-filter]");
  const matchFilterFeedback = $("[data-match-filter-feedback]");
  const activeFiltersPanel = $("[data-active-match-filters]");
  const activeFilterChips = $("[data-active-match-chips]");
  const resetAllMatchFilters = $("[data-reset-all-match-filters]");
  const moreMatchFilters = $("[data-more-match-filters]");
  const matchFilterDrawerCloseButtons = $$("[data-match-filter-drawer-close]");
  const moreFilterCount = $("[data-more-filter-count]");
  const filterResultCount = $("[data-match-filter-result-count]");
  const moreFilterLabel = $("[data-more-filter-label]");
  const matchResultsToolbar = $("[data-match-results-toolbar]");
  const matchToolbar = $("[data-match-toolbar]");
  const filterSheetPrimarySlot = $("[data-filter-sheet-primary]");
  const filterSheetScoreSlot = $("[data-filter-sheet-score]");
  const filterSheetResultsSlot = $("[data-filter-sheet-results]");
  const filterSheetApplyButton = $("[data-match-filter-apply]");
  const filterSheetMedia = window.matchMedia("(max-width: 1023px)");
  let activeMatchFilter = "all";
  let filterDrawerReturnFocus = null;

  const responsiveFilterNodes = [
    ...$$(".match-primary-select"),
    matchResultsToolbar,
    matchToolbar
  ].filter(Boolean);
  const responsiveFilterPlaceholders = new Map();

  function syncResponsiveMatchFilterLayout() {
    const useSheet = filterSheetMedia.matches;
    responsiveFilterNodes.forEach(node => {
      let placeholder = responsiveFilterPlaceholders.get(node);
      if (!placeholder) {
        placeholder = document.createComment("match-filter-origin");
        node.parentNode?.insertBefore(placeholder, node);
        responsiveFilterPlaceholders.set(node, placeholder);
      }
      if (useSheet) {
        if (node.classList.contains("match-primary-select")) {
          filterSheetPrimarySlot?.append(node);
        } else if (node === matchToolbar) {
          filterSheetScoreSlot?.append(node);
        } else if (node === matchResultsToolbar) {
          filterSheetResultsSlot?.append(node);
        }
      } else if (placeholder.parentNode) {
        placeholder.parentNode.insertBefore(node, placeholder);
      }
    });
    document.body.classList.toggle("match-filter-sheet-layout", useSheet);
    if (moreFilterLabel) {
      moreFilterLabel.textContent = useSheet ? "Filtros" : "Mais filtros";
    }
    if (!useSheet && moreMatchFilters?.open) moreMatchFilters.open = false;
  }

  syncResponsiveMatchFilterLayout();
  if (typeof filterSheetMedia.addEventListener === "function") {
    filterSheetMedia.addEventListener("change", syncResponsiveMatchFilterLayout);
  } else {
    filterSheetMedia.addListener(syncResponsiveMatchFilterLayout);
  }

  function hydrateCompanyAvatars(container = document) {
    container.querySelectorAll("[data-company-name]").forEach(avatar => {
      const name = String(avatar.dataset.companyName || "").trim();
      if (!name) return;
      const words = name.split(/\s+/).filter(Boolean);
      const initials = words.length > 1
        ? (words[0][0] + words[1][0]).toUpperCase()
        : name.slice(0, 2).toUpperCase();
      let hash = 0;
      for (let index = 0; index < name.length; index += 1) {
        hash = (hash * 31 + name.charCodeAt(index)) >>> 0;
      }
      avatar.textContent = initials;
      avatar.setAttribute("data-avatar-tone", String((hash % 8) + 1));
    });
  }

  function hydrateSourceAvatars(container = document) {
    container.querySelectorAll(".source-avatar[data-source-name]").forEach(avatar => {
      const name = String(avatar.dataset.sourceName || "").trim().toLocaleLowerCase("pt-BR");
      let hash = 0;
      for (let index = 0; index < name.length; index += 1) {
        hash = (hash * 31 + name.charCodeAt(index)) >>> 0;
      }
      avatar.setAttribute("data-avatar-tone", String((hash % 8) + 1));
    });
  }

  function hydratePostingFreshness(container = document) {
    const now = Date.now();
    const freshWindow = 48 * 60 * 60 * 1000;
    container.querySelectorAll("[data-posting-freshness]").forEach(badge => {
      const publishedAt = Date.parse(badge.dataset.postingFreshness || "");
      const isFresh = Number.isFinite(publishedAt) &&
        publishedAt <= now &&
        (now - publishedAt) < freshWindow;
      if (badge.hasAttribute("data-freshness-new-only")) {
        badge.hidden = !isFresh;
        if (isFresh) badge.textContent = "Nova";
      } else if (isFresh) {
        badge.textContent = "Nova";
        badge.dataset.freshnessState = "new";
      } else {
        badge.textContent = badge.dataset.freshnessFallback || "";
        badge.dataset.freshnessState = "known";
      }
    });
  }

  function hydrateAvailabilityFreshness(container = document) {
    const now = Date.now();
    container.querySelectorAll("[data-availability-verified]").forEach(label => {
      const verifiedAt = Date.parse(label.dataset.availabilityVerified || "");
      if (!Number.isFinite(verifiedAt)) return;
      const elapsedMinutes = Math.max(0, Math.floor((now - verifiedAt) / 60000));
      let relative;
      if (elapsedMinutes < 1) relative = "agora";
      else if (elapsedMinutes < 60) relative = `há ${elapsedMinutes} min`;
      else if (elapsedMinutes < 1440) relative = `há ${Math.floor(elapsedMinutes / 60)} h`;
      else {
        const days = Math.floor(elapsedMinutes / 1440);
        relative = days === 1 ? "há 1 dia" : `há ${days} dias`;
      }
      label.textContent = `verificada ${relative}`;
    });
  }

  function hydrateSourceCollectionTimes(container = document) {
    const now = Date.now();
    container.querySelectorAll("[data-source-collected-at]").forEach(label => {
      const collectedAt = Date.parse(label.dataset.sourceCollectedAt || "");
      if (!Number.isFinite(collectedAt)) return;
      const elapsedMinutes = Math.max(0, Math.floor((now - collectedAt) / 60000));
      let relative;
      if (elapsedMinutes < 1) relative = "agora";
      else if (elapsedMinutes < 60) relative = `há ${elapsedMinutes} min`;
      else if (elapsedMinutes < 1440) relative = `há ${Math.floor(elapsedMinutes / 60)} h`;
      else {
        const days = Math.floor(elapsedMinutes / 1440);
        relative = days === 1 ? "há 1 dia" : `há ${days} dias`;
      }
      label.textContent = relative;
    });
  }

  function setMatchListLoading(loading) {
    const skeleton = $("[data-match-list-skeleton]");
    const list = $("[data-match-list]");
    if (skeleton) skeleton.hidden = !loading;
    if (list) {
      if (loading) list.setAttribute("aria-busy", "true");
      else list.removeAttribute("aria-busy");
    }
  }

  function closeMatchFilterDrawer(restoreFocus = true) {
    if (!moreMatchFilters?.open) return;
    moreMatchFilters.open = false;
    document.body.classList.remove("match-filter-drawer-open");
    if (restoreFocus && filterDrawerReturnFocus instanceof HTMLElement) {
      filterDrawerReturnFocus.focus({ preventScroll: true });
    }
  }

  moreMatchFilters?.addEventListener("toggle", () => {
    if (moreMatchFilters.open) {
      filterDrawerReturnFocus = moreMatchFilters.querySelector("summary");
      document.body.classList.add("match-filter-drawer-open");
      window.requestAnimationFrame(() => matchFilterDrawerCloseButtons[0]?.focus({ preventScroll: true }));
    } else {
      document.body.classList.remove("match-filter-drawer-open");
    }
  });
  matchFilterDrawerCloseButtons.forEach(button => {
    button.addEventListener("click", () => closeMatchFilterDrawer(true));
  });
  moreMatchFilters?.addEventListener("click", event => {
    if (event.target === moreMatchFilters) closeMatchFilterDrawer(true);
  });
  moreMatchFilters?.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeMatchFilterDrawer(true);
      return;
    }
    if (event.key !== "Tab" || !moreMatchFilters.open) return;
    const focusables = Array.from(moreMatchFilters.querySelectorAll(
      '.match-filter-drawer-panel button:not([disabled]), .match-filter-drawer-panel input:not([disabled]), .match-filter-drawer-panel a[href], .match-filter-drawer-panel .ds-select-trigger'
    )).filter(element => !element.hidden);
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });

  hydrateCompanyAvatars();
  hydrateSourceAvatars();
  hydratePostingFreshness();
  hydrateAvailabilityFreshness();
  hydrateSourceCollectionTimes();

  function setMatchView(view) {
    if (!matchList || !["grid", "list"].includes(view)) return;
    matchList.classList.toggle("is-compact", view === "list");
    matchViewButtons.forEach(button => {
      const selected = button.dataset.matchView === view;
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  }

  matchViewButtons.forEach(button => {
    button.addEventListener("click", () => setMatchView(button.dataset.matchView));
  });

  function normalizeMatchText(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase("pt-BR")
      .trim();
  }

  function normalizeJobLevel(value) {
    const level = normalizeMatchText(value);
    if (/intern|estagio|trainee/.test(level)) return "internship";
    if (/entry|junior|jr/.test(level)) return "junior";
    if (/mid|pleno/.test(level)) return "midweight";
    if (/senior|sr/.test(level)) return "senior";
    if (/director|diretor|head/.test(level)) return "director";
    return "";
  }

  function normalizeJobMode(value) {
    const mode = normalizeMatchText(value);
    if (/remote|remoto|home office/.test(mode)) return "remote";
    if (/hybrid|hibrido/.test(mode)) return "hybrid";
    if (/onsite|on-site|on site|presencial/.test(mode)) return "onsite";
    return "";
  }

  function parseOptionalNumber(value) {
    if (value === undefined || value === null || String(value).trim() === "") return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
  }

  function selectedOptionLabel(control, fallback = "") {
    if (!control || !control.value) return fallback;
    return control.selectedOptions?.[0]?.textContent.trim() || fallback;
  }

  function renderActiveMatchFilters(activeFilters) {
    if (!activeFilterChips || !activeFiltersPanel) return;
    activeFilterChips.replaceChildren();

    activeFilters.forEach(({ key, label }) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "match-active-chip";
      chip.dataset.removeMatchFilter = key;
      chip.setAttribute("aria-label", "Remover filtro: " + label);

      const text = document.createElement("span");
      text.textContent = label;
      const close = document.createElement("span");
      close.setAttribute("aria-hidden", "true");
      close.textContent = "×";
      chip.append(text, close);
      activeFilterChips.append(chip);
    });

    activeFiltersPanel.hidden = activeFilters.length === 0;
    if (resetAllMatchFilters) {
      resetAllMatchFilters.disabled = activeFilters.length === 0;
      resetAllMatchFilters.hidden = activeFilters.length === 0;
    }
  }

  function buildActiveMatchFilters({
    query,
    selectedLevel,
    selectedMode,
    cityQuery,
    salaryFilterActive,
    selectedCurrency,
    rawRequestedMin,
    rawRequestedMax
  }) {
    const active = [];
    if (query) active.push({ key: "search", label: "Busca: " + matchSearch.value.trim() });
    if (selectedMode) {
      active.push({ key: "mode", label: "Modalidade: " + selectedOptionLabel(matchModeFilter) });
    }
    if (selectedLevel) {
      active.push({ key: "level", label: "Nível: " + selectedOptionLabel(matchLevelFilter) });
    }
    if (activeMatchFilter !== "all") {
      const labels = {
        excellent: "Compatibilidade: 85%+",
        good: "Compatibilidade: 65–84%",
        regular: "Compatibilidade: abaixo de 65%"
      };
      active.push({ key: "score", label: labels[activeMatchFilter] || "Compatibilidade" });
    }
    if (cityQuery) active.push({ key: "city", label: "Local: " + matchCityFilter.value.trim() });
    if (salaryFilterActive) {
      const salaryParts = [selectedCurrency];
      if (rawRequestedMin) salaryParts.push("mín. " + rawRequestedMin);
      if (rawRequestedMax) salaryParts.push("máx. " + rawRequestedMax);
      active.push({ key: "salary", label: "Salário: " + salaryParts.join(" · ") });
    }
    return active;
  }

  function updateMoreFiltersState(activeCount) {
    if (moreFilterCount) {
      moreFilterCount.textContent = String(activeCount);
      moreFilterCount.hidden = activeCount === 0 && !filterSheetMedia.matches;
    }
    if (moreMatchFilters) {
      moreMatchFilters.classList.toggle("has-active-filters", activeCount > 0);
    }
  }

  function applyMatchFilters() {
    const query = normalizeMatchText(matchSearch?.value);
    const selectedLevel = matchLevelFilter?.value || "";
    const selectedMode = matchModeFilter?.value || "";
    const cityQuery = normalizeMatchText(matchCityFilter?.value);
    const selectedCurrency = (matchCurrencyFilter?.value || "BRL").toUpperCase();
    const currencyPrefixes = {
      BRL: "R$",
      USD: "US$",
      EUR: "€",
      GBP: "£",
      CAD: "CA$",
      AUD: "AU$"
    };
    document.querySelectorAll("[data-salary-currency-prefix]").forEach(prefix => {
      prefix.textContent = currencyPrefixes[selectedCurrency] || selectedCurrency;
    });
    const rawRequestedMin = matchSalaryMinFilter?.value?.trim() || "";
    const rawRequestedMax = matchSalaryMaxFilter?.value?.trim() || "";
    const requestedMin = parseOptionalNumber(rawRequestedMin);
    const requestedMax = parseOptionalNumber(rawRequestedMax);
    const salaryInputInvalid =
      Boolean(matchSalaryMinFilter?.validity.badInput || matchSalaryMaxFilter?.validity.badInput) ||
      (rawRequestedMin !== "" && requestedMin === null) ||
      (rawRequestedMax !== "" && requestedMax === null);
    const salaryFilterActive =
      requestedMin !== null ||
      requestedMax !== null ||
      salaryInputInvalid ||
      selectedCurrency !== "BRL";
    const salaryRangeInvalid = salaryInputInvalid ||
      (requestedMin !== null && requestedMax !== null && requestedMin > requestedMax);

    const salaryFeedback = $("[data-match-salary-feedback]");
    if (filterSheetApplyButton) filterSheetApplyButton.disabled = salaryRangeInvalid;
    [matchSalaryMinFilter, matchSalaryMaxFilter].filter(Boolean).forEach(control => {
      control.setAttribute("aria-invalid", String(salaryRangeInvalid));
    });
    if (matchFilterFeedback) {
      matchFilterFeedback.textContent = salaryInputInvalid
        ? "Informe valores salariais válidos e não negativos."
        : salaryRangeInvalid
          ? "O salário mínimo não pode ser maior que o salário máximo."
          : "A faixa salarial compara apenas anúncios com salário informado na moeda selecionada.";
      matchFilterFeedback.dataset.state = salaryRangeInvalid ? "error" : "hint";
      if (salaryFeedback) {
        salaryFeedback.textContent = matchFilterFeedback.textContent;
        salaryFeedback.dataset.state = matchFilterFeedback.dataset.state;
      }
    }

    const matchingCards = matchCards.filter(card => {
      const searchableText = normalizeMatchText(card.dataset.matchSearch || card.textContent);
      const textMatches = !query || searchableText.includes(query);
      const scoreMatches = activeMatchFilter === "all" || card.dataset.matchLevel === activeMatchFilter;
      const levelMatches = !selectedLevel || normalizeJobLevel(card.dataset.matchJobLevel) === selectedLevel;
      const modeMatches = !selectedMode || normalizeJobMode(card.dataset.matchWorkMode) === selectedMode;
      const location = normalizeMatchText(card.dataset.matchLocation);
      const cityMatches = !cityQuery || location.includes(cityQuery);

      let salaryMatches = true;
      if (salaryFilterActive) {
        const jobMin = parseOptionalNumber(card.dataset.matchSalaryMin);
        const jobMax = parseOptionalNumber(card.dataset.matchSalaryMax);
        const currency = (card.dataset.matchCurrency || "").toUpperCase();
        const hasSalary = jobMin !== null || jobMax !== null;
        salaryMatches = !salaryRangeInvalid &&
          hasSalary &&
          currency === selectedCurrency &&
          (requestedMin === null || jobMax === null || jobMax >= requestedMin) &&
          (requestedMax === null || jobMin === null || jobMin <= requestedMax);
      }

      return textMatches && scoreMatches && levelMatches && modeMatches && cityMatches && salaryMatches;
    });

    // Results are rendered by the server; do not hide only the current page while editing.
    if (filterResultCount) {
      const formattedCount = new Intl.NumberFormat("pt-BR").format(matchingCards.length);
      filterResultCount.textContent = formattedCount + (
        matchingCards.length === 1 ? " resultado nesta página" : " resultados nesta página"
      );
    }
    if (filterSheetApplyButton) {
      filterSheetApplyButton.textContent = "Aplicar filtros";
    }

    const activeFilters = buildActiveMatchFilters({
      query,
      selectedLevel,
      selectedMode,
      cityQuery,
      salaryFilterActive,
      selectedCurrency,
      rawRequestedMin,
      rawRequestedMax
    });
    renderActiveMatchFilters(activeFilters);
    updateMoreFiltersState(activeFilters.length);
  }

  function resetMatchFilters() {
    if (matchSearch) matchSearch.value = "";
    if (matchLevelFilter) { matchLevelFilter.value = ""; syncSelectUI(matchLevelFilter); }
    if (matchModeFilter) { matchModeFilter.value = ""; syncSelectUI(matchModeFilter); }
    if (matchCityFilter) { matchCityFilter.value = ""; syncSelectUI(matchCityFilter); }
    if (matchCurrencyFilter) { matchCurrencyFilter.value = "BRL"; syncSelectUI(matchCurrencyFilter); }
    if (matchSalaryMinFilter) matchSalaryMinFilter.value = "";
    if (matchSalaryMaxFilter) matchSalaryMaxFilter.value = "";
    if (topbarMatchSearch) topbarMatchSearch.value = "";
    activeMatchFilter = "all";
    matchFilters.forEach(filter => {
      const selected = filter.dataset.matchFilter === "all";
      filter.classList.toggle("is-active", selected);
      filter.setAttribute("aria-pressed", String(selected));
    });
    if (moreMatchFilters) moreMatchFilters.open = false;
    applyMatchFilters();
  }

  // The server applies filters before pagination. Keep the URL as the source of truth.
  const overviewParams = new URLSearchParams(window.location.search);
  const filterKeys = ["q", "mode", "level", "score", "city", "currency", "salary_min", "salary_max"];
  const restoreOverviewFilters = () => {
    const controls = [
      [matchSearch, "q"], [matchModeFilter, "mode"], [matchLevelFilter, "level"],
      [matchCityFilter, "city"], [matchCurrencyFilter, "currency"],
      [matchSalaryMinFilter, "salary_min"], [matchSalaryMaxFilter, "salary_max"]
    ];
    controls.forEach(([control, key]) => {
      if (!control || !overviewParams.has(key)) return;
      control.value = overviewParams.get(key);
      if (control instanceof HTMLSelectElement) syncSelectUI(control);
    });
    activeMatchFilter = ["excellent", "good", "regular"].includes(overviewParams.get("score"))
      ? overviewParams.get("score") : "all";
    matchFilters.forEach(button => {
      const selected = button.dataset.matchFilter === activeMatchFilter;
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    if (topbarMatchSearch && matchSearch) topbarMatchSearch.value = matchSearch.value;
  };
  function navigateOverviewFilters(clear = false) {
    const params = new URLSearchParams(window.location.search);
    filterKeys.forEach(key => params.delete(key));
    if (!clear) {
      const values = [
        ["q", matchSearch?.value], ["mode", matchModeFilter?.value],
        ["level", matchLevelFilter?.value], ["city", matchCityFilter?.value],
        ["salary_min", matchSalaryMinFilter?.value], ["salary_max", matchSalaryMaxFilter?.value]
      ];
      values.forEach(([key, value]) => {
        if (value?.trim()) params.set(key, value.trim());
      });
      if (activeMatchFilter !== "all") params.set("score", activeMatchFilter);
      if (matchCurrencyFilter && (matchCurrencyFilter.value !== "BRL" ||
          matchSalaryMinFilter?.value || matchSalaryMaxFilter?.value)) {
        params.set("currency", matchCurrencyFilter.value);
      }
    }
    params.set("page", "1");
    window.location.assign("/dashboard?" + params.toString() + "#matches");
  }
  restoreOverviewFilters();
  matchSearch?.addEventListener("input", () => {
    if (topbarMatchSearch) topbarMatchSearch.value = matchSearch.value;
    applyMatchFilters();
  });
  topbarMatchSearch?.addEventListener("input", () => {
    if (matchSearch) matchSearch.value = topbarMatchSearch.value;
    applyMatchFilters();
  });
  [matchSearch, topbarMatchSearch].filter(Boolean).forEach(control => {
    control.addEventListener("keydown", event => {
      if (event.key === "Enter") {
        event.preventDefault();
        navigateOverviewFilters();
      }
    });
  });
  matchFilters.forEach(button => button.addEventListener("click", () => {
    activeMatchFilter = button.dataset.matchFilter || "all";
    navigateOverviewFilters();
  }));
  [matchLevelFilter, matchModeFilter].filter(Boolean).forEach(control => {
    control.addEventListener("change", () => navigateOverviewFilters());
  });
  [matchCurrencyFilter, matchCityFilter, matchSalaryMinFilter, matchSalaryMaxFilter]
    .filter(Boolean).forEach(control => {
      control.addEventListener("input", applyMatchFilters);
      control.addEventListener("change", applyMatchFilters);
    });

  activeFilterChips?.addEventListener("click", event => {
    const chip = event.target.closest("[data-remove-match-filter]");
    if (!chip) return;
    switch (chip.dataset.removeMatchFilter) {
      case "search":
        if (matchSearch) matchSearch.value = "";
        if (topbarMatchSearch) topbarMatchSearch.value = "";
        break;
      case "level":
        if (matchLevelFilter) { matchLevelFilter.value = ""; syncSelectUI(matchLevelFilter); }
        matchLevelFilter?.focus({ preventScroll: true });
        break;
      case "mode":
        if (matchModeFilter) { matchModeFilter.value = ""; syncSelectUI(matchModeFilter); }
        matchModeFilter?.focus({ preventScroll: true });
        break;
      case "city":
        if (matchCityFilter) { matchCityFilter.value = ""; syncSelectUI(matchCityFilter); }
        if (moreMatchFilters) moreMatchFilters.open = true;
        matchCityFilter?.focus({ preventScroll: true });
        break;
      case "salary":
        if (matchSalaryMinFilter) matchSalaryMinFilter.value = "";
        if (matchSalaryMaxFilter) matchSalaryMaxFilter.value = "";
        if (matchCurrencyFilter) { matchCurrencyFilter.value = "BRL"; syncSelectUI(matchCurrencyFilter); }
        if (moreMatchFilters) moreMatchFilters.open = true;
        matchSalaryMinFilter?.focus({ preventScroll: true });
        break;
      case "score":
        activeMatchFilter = "all";
        matchFilters.forEach(filter => {
          const selected = filter.dataset.matchFilter === "all";
          filter.classList.toggle("is-active", selected);
          filter.setAttribute("aria-pressed", String(selected));
        });
        break;
      default:
        return;
    }
    navigateOverviewFilters();
  });

  $("[data-reset-match-filters]")?.addEventListener("click", () => navigateOverviewFilters(true));
  resetAllMatchFilters?.addEventListener("click", () => navigateOverviewFilters(true));
  filterSheetApplyButton?.addEventListener("click", () => navigateOverviewFilters());
  applyMatchFilters();
  try {
    const pendingCommandSearch = sessionStorage.getItem("jobmatch.command.search");
    if (pendingCommandSearch && matchSearch) {
      matchSearch.value = pendingCommandSearch;
      sessionStorage.removeItem("jobmatch.command.search");
      applyMatchFilters();
    }
  } catch {
    // O usuário pode digitar a consulta manualmente se o armazenamento de sessão estiver indisponível.
  }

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

  resumeInput?.addEventListener("change", () => showSelectedFile(resumeInput.files?.[0]));
  $("[data-clear-file]")?.addEventListener("click", () => {
    if (resumeInput) resumeInput.value = "";
    showSelectedFile(null);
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
      } catch {
        setResumeError("Não foi possível anexar o arquivo arrastado. Use o botão para selecioná-lo.");
      }
    });
  }

  // Existing three-step profile form and its backend contract are preserved.
  const profileForm = $("[data-profile-form]");
  const stepPanels = $$("[data-step-panel]");
  const stepIndicators = document.querySelectorAll("[data-step-indicator]");
  const stepAsideIndicators = document.querySelectorAll("[data-step-aside]");
  const stepCount = $("[data-step-count]");
  const profileProgressNumber = $("[data-profile-progress-number]");
  const profileProgressCaption = $("[data-profile-progress-caption]");
  const profileProgressFill = $("[data-profile-progress-fill]");
  const profileProgressLabel = $("[data-profile-progress-label]");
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
      const hasExistingResume = profileForm?.dataset.hasExistingResume === "true";
      let message = "";
      if (!file && !hasExistingResume) {
        message = "Selecione seu currículo em PDF ou DOCX.";
      } else if (file) {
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
    const stepNumber = currentStep + 1;
    const formattedStep = String(stepNumber).padStart(2, "0");
    const progressCaptions = [
      "Comece pelo currículo",
      "Defina suas preferências",
      "Conecte seu GitHub"
    ];

    stepPanels.forEach((panel, index) => { panel.hidden = index !== currentStep; });
    stepIndicators.forEach((item, index) => {
      const isCurrent = index === currentStep;
      const isComplete = index < currentStep;
      const jumpButton = $("button[data-step-jump]", item);
      item.classList.toggle("is-current", isCurrent);
      item.classList.toggle("is-complete", isComplete);
      if (isCurrent) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
      if (jumpButton) {
        jumpButton.disabled = index > currentStep;
        if (isCurrent) jumpButton.setAttribute("aria-current", "step");
        else jumpButton.removeAttribute("aria-current");
      }
    });
    stepAsideIndicators.forEach((item, index) => {
      const isCurrent = index === currentStep;
      const isComplete = index < currentStep;
      item.classList.toggle("is-active", isCurrent);
      item.classList.toggle("is-complete", isComplete);
      const state = $(".profile-guide-step-state", item);
      if (state) state.textContent = isComplete ? "✓" : isCurrent ? "●" : "";
    });

    if (stepCount) {
      stepCount.innerHTML = formattedStep + " <span>/</span> " +
        String(stepPanels.length).padStart(2, "0");
    }
    if (profileProgressNumber) profileProgressNumber.textContent = formattedStep;
    if (profileProgressCaption) {
      profileProgressCaption.textContent = progressCaptions[currentStep] || "Etapa do perfil";
    }
    if (profileProgressFill) {
      profileProgressFill.style.width = (stepNumber / stepPanels.length) * 100 + "%";
    }
    if (profileProgressLabel) {
      profileProgressLabel.textContent = formattedStep + " de " +
        String(stepPanels.length).padStart(2, "0");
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

  document.querySelectorAll("[data-step-jump]").forEach(button => button.addEventListener("click", () => {
    const targetStep = Number(button.dataset.stepJump);
    if (Number.isInteger(targetStep) && targetStep < currentStep) {
      goToStep(targetStep);
    }
  }));

  $$("[data-step-next]").forEach(button => button.addEventListener("click", () => {
    if (validatePanel(stepPanels[currentStep])) goToStep(currentStep + 1);
  }));
  $$("[data-step-prev]").forEach(button => button.addEventListener("click", () => goToStep(currentStep - 1)));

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

  ["input", "change"].forEach(type => profileForm?.addEventListener(type, event => {
    const control = event.target;
    if (control.matches("input, select, textarea")) {
      if (control.getAttribute("aria-invalid") === "true") validateProfileControl(control);
      saveDraft();
      updateCounter();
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

  // Source status counters are also the primary status filters.
    const sourceStatusTabs = Array.from(document.querySelectorAll("[data-source-status-tab]"));
  const sourceRiskFilter = $("[data-source-risk-filter]");
    const sourceCards = Array.from(document.querySelectorAll("[data-source-card]"));
  const sourceCount = $("[data-source-count]");
  const sourceEmpty = $("[data-source-empty]");

  function activeSourceStatus() {
    return sourceStatusTabs.find(tab => tab.getAttribute("aria-pressed") === "true")
      ?.dataset.sourceStatusTab || "all";
  }

  function filterSources() {
    const status = activeSourceStatus();
    const risk = sourceRiskFilter?.value || "all";
    let visible = 0;
    sourceCards.forEach(card => {
      const statusMatches = status === "all" || card.dataset.sourceStatus === status;
      const riskMatches = risk === "all" || card.dataset.sourceRisk === risk;
      const show = statusMatches && riskMatches;
      card.hidden = !show;
      if (!show) card.open = false;
      if (show) visible += 1;
    });
    if (sourceCount) {
      const formattedCount = new Intl.NumberFormat("pt-BR").format(visible);
      sourceCount.textContent = formattedCount + (
        visible === 1 ? " fonte exibida" : " fontes exibidas"
      );
    }
    if (sourceEmpty) sourceEmpty.hidden = visible !== 0;
  }

  sourceStatusTabs.forEach(tab => {
    tab.addEventListener("click", () => {
      sourceStatusTabs.forEach(item => {
        const selected = item === tab;
        item.setAttribute("aria-pressed", String(selected));
        item.classList.toggle("is-active", selected);
      });
      filterSources();
    });
  });
  sourceRiskFilter?.addEventListener("change", filterSources);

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

  // Update server-rendered markup without replacing the live DOM tree.
  // Keeping existing nodes prevents flicker and preserves listeners, focus and disclosure state.
  function nodeIdentity(node) {
    if (!node || node.nodeType !== Node.ELEMENT_NODE) return "";
    if (node.id) return "id:" + node.id;
    if (node.hasAttribute("data-automation-history")) return "automation-history";
    if (node.hasAttribute("data-dashboard-live-fragment")) {
      return "dashboard-fragment:" + (node.id || "");
    }
    return "";
  }

  function sameNodeKind(current, fresh) {
    if (!current || !fresh || current.nodeType !== fresh.nodeType) return false;
    if (current.nodeType !== Node.ELEMENT_NODE) return true;
    return current.tagName === fresh.tagName;
  }

  function syncElementAttributes(current, fresh) {
    const preservedOpen = current.tagName === "DETAILS" ? current.open : null;
    const preserveCustomSelect = current.tagName === "SELECT" && current.dataset.dsEnhanced === "true";
    Array.from(current.attributes).forEach(attribute => {
      if (!fresh.hasAttribute(attribute.name)) current.removeAttribute(attribute.name);
    });
    Array.from(fresh.attributes).forEach(attribute => {
      if (current.getAttribute(attribute.name) !== attribute.value) {
        current.setAttribute(attribute.name, attribute.value);
      }
    });
    if (preserveCustomSelect) {
      current.classList.add("ds-select-native");
      current.dataset.dsEnhanced = "true";
      current.setAttribute("aria-hidden", "true");
      current.tabIndex = -1;
    }
    if (preservedOpen !== null) current.open = preservedOpen;
  }

  function morphNode(current, fresh) {
    if (!sameNodeKind(current, fresh)) return fresh.cloneNode(true);
    if (current.nodeType === Node.TEXT_NODE || current.nodeType === Node.COMMENT_NODE) {
      if (current.nodeValue !== fresh.nodeValue) current.nodeValue = fresh.nodeValue;
      return current;
    }

    const keepValue = current === document.activeElement;
    const tag = current.tagName;
    const preservedOpen = tag === "DETAILS" ? current.open : null;
    syncElementAttributes(current, fresh);
    morphChildren(current, fresh);

    if (tag === "INPUT" && current.type !== "file") {
      if (!keepValue) {
        current.value = fresh.value;
        current.checked = fresh.checked;
      }
    } else if (tag === "TEXTAREA") {
      if (!keepValue) current.value = fresh.value;
    } else if (tag === "SELECT") {
      if (!keepValue) current.value = fresh.value;
    } else if (tag === "BUTTON") {
      current.disabled = fresh.disabled;
    }

    if (preservedOpen !== null) current.open = preservedOpen;
    return current;
  }

  function morphChildren(currentParent, freshParent) {
    const existing = Array.from(currentParent.childNodes);
    const used = new Set();
    let cursor = currentParent.firstChild;

    Array.from(freshParent.childNodes).forEach(freshChild => {
      const identity = nodeIdentity(freshChild);
      let candidate = identity
        ? existing.find(node =>
          !used.has(node) && nodeIdentity(node) === identity && sameNodeKind(node, freshChild)
        )
        : null;

      if (!candidate && cursor && !used.has(cursor) && !nodeIdentity(cursor) &&
          sameNodeKind(cursor, freshChild)) {
        candidate = cursor;
      }
      if (!candidate && !identity) {
        candidate = existing.find(node =>
          !used.has(node) && !nodeIdentity(node) && sameNodeKind(node, freshChild)
        );
      }

      if (candidate) {
        used.add(candidate);
        if (candidate !== cursor) currentParent.insertBefore(candidate, cursor);
        morphNode(candidate, freshChild);
        cursor = candidate.nextSibling;
      } else {
        const clone = freshChild.cloneNode(true);
        currentParent.insertBefore(clone, cursor);
        cursor = clone.nextSibling;
      }
    });

    existing.forEach(node => {
      if (node.nodeType !== Node.ELEMENT_NODE || !node.hasAttribute("data-ui-preserve")) return;
      const ownerId = node.dataset.uiOwnerId || "";
      const ownerName = node.dataset.uiOwnerName || "";
      const owner = Array.from(currentParent.children).find(child =>
        child.tagName === "SELECT" &&
        ((ownerId && child.id === ownerId) || (!ownerId && ownerName && child.name === ownerName))
      );
      if (!owner) return;
      currentParent.insertBefore(node, owner.nextSibling);
      used.add(node);
      syncSelectUI(owner);
    });

    existing.forEach(node => {
      if (!used.has(node) && node.parentNode === currentParent) node.remove();
    });
  }

  function patchElementInPlace(current, fresh) {
    if (!current || !fresh) return;
    morphNode(current, fresh);
  }

  function keepViewportAt(scrollY) {
    const root = document.documentElement;
    const previousBehavior = root.style.scrollBehavior;
    root.style.scrollBehavior = "auto";
    window.scrollTo(0, scrollY);
    root.style.scrollBehavior = previousBehavior;
  }

  function pageFeedback(parsed, landingUrl) {
    const error = parsed.querySelector("#main-content [role='alert'], #main-content .notice.error");
    if (error?.textContent.trim()) return error.textContent.trim();
    const success = parsed.querySelector("#main-content .notice.success[role='status'], #main-content .notice.success");
    if (success?.textContent.trim()) return success.textContent.trim();

    const params = landingUrl.searchParams;
    for (const [key, value] of params.entries()) {
      if (/(^|_)error$/.test(key) && value) return value;
      if (/(^|_)message$/.test(key) && value) return value;
    }
    if (params.has("recalculated")) return "Compatibilidade recalculada para " + params.get("recalculated") + " vaga(s).";
    if (params.has("search_run_id") || params.has("search_batch_id")) return "Busca concluída. Os resultados foram atualizados.";
    if (params.has("availability_run_id")) return "Verificação de disponibilidade concluída.";
    return "Ação concluída e tela atualizada.";
  }

  async function fetchAndPatchPage(url, options = {}) {
    const currentUrl = new URL(window.location.href);
    const targetUrl = new URL(url, currentUrl.href);
    if (targetUrl.origin !== currentUrl.origin) return { navigate: targetUrl.href };

    const response = await fetch(targetUrl.href, {
      method: options.method || "GET",
      body: options.body || undefined,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept": "text/html",
        "X-Requested-With": "XMLHttpRequest"
      }
    });
    if (!response.ok) throw new Error("O servidor respondeu com HTTP " + response.status + ".");
    const contentType = response.headers.get("content-type") || "";
    if (!contentType.includes("text/html")) {
      throw new Error("O servidor retornou uma resposta inesperada.");
    }

    const landingUrl = new URL(response.url || targetUrl.href, currentUrl.href);
    if (landingUrl.origin !== currentUrl.origin || landingUrl.pathname !== currentUrl.pathname) {
      return { navigate: landingUrl.href };
    }

    const markup = await response.text();
    const parsed = new DOMParser().parseFromString(markup, "text/html");
    const currentMain = document.querySelector("#main-content");
    const freshMain = parsed.querySelector("#main-content");
    if (!currentMain || !freshMain) throw new Error("Não foi possível atualizar o conteúdo da página.");

    const previousScrollY = window.scrollY;
    const uiState = {
      activityExpanded: !($("[data-activity-content]")?.hidden ?? true),
      matchSearch: matchSearch?.value ?? null,
      topbarSearch: topbarMatchSearch?.value ?? null,
      matchFilter: activeMatchFilter,
      matchView: matchViewButtons.find(button => button.getAttribute("aria-pressed") === "true")?.dataset.matchView || null,
      matchLevel: matchLevelFilter?.value ?? null,
      matchMode: matchModeFilter?.value ?? null,
      matchCity: matchCityFilter?.value ?? null,
      matchCurrency: matchCurrencyFilter?.value ?? null,
      matchSalaryMin: matchSalaryMinFilter?.value ?? null,
      matchSalaryMax: matchSalaryMaxFilter?.value ?? null,
      sourceStatus: sourceStatusTabs.find(tab => tab.getAttribute("aria-pressed") === "true")?.dataset.sourceStatusTab || null,
      sourceRisk: sourceRiskFilter?.value ?? null
    };
    patchElementInPlace(currentMain, freshMain);
    window.JobMatchUI?.enhanceSelects(currentMain);
    setActivityExpanded(uiState.activityExpanded);
    hydrateCompanyAvatars(currentMain);
    hydratePostingFreshness(currentMain);
    hydrateAvailabilityFreshness(currentMain);
    hydrateSourceCollectionTimes(currentMain);
    if (parsed.title) document.title = parsed.title;

    if (options.historyMode === "push") {
      history.pushState({}, "", landingUrl.pathname + landingUrl.search + landingUrl.hash);
    } else if (options.historyMode === "replace") {
      history.replaceState({}, "", landingUrl.pathname + landingUrl.search + landingUrl.hash);
    }

    matchCards = Array.from(document.querySelectorAll("[data-match-card]"));
    if (matchSearch && uiState.matchSearch !== null) matchSearch.value = uiState.matchSearch;
    if (topbarMatchSearch && uiState.topbarSearch !== null) topbarMatchSearch.value = uiState.topbarSearch;
    activeMatchFilter = uiState.matchFilter;
    matchFilters.forEach(button => {
      const selected = button.dataset.matchFilter === activeMatchFilter;
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    if (uiState.matchView) setMatchView(uiState.matchView);
    if (matchLevelFilter && uiState.matchLevel !== null) { matchLevelFilter.value = uiState.matchLevel; syncSelectUI(matchLevelFilter); }
    if (matchModeFilter && uiState.matchMode !== null) { matchModeFilter.value = uiState.matchMode; syncSelectUI(matchModeFilter); }
    if (matchCityFilter && uiState.matchCity !== null) { matchCityFilter.value = uiState.matchCity; syncSelectUI(matchCityFilter); }
    if (matchCurrencyFilter && uiState.matchCurrency !== null) { matchCurrencyFilter.value = uiState.matchCurrency; syncSelectUI(matchCurrencyFilter); }
    if (matchSalaryMinFilter && uiState.matchSalaryMin !== null) matchSalaryMinFilter.value = uiState.matchSalaryMin;
    if (matchSalaryMaxFilter && uiState.matchSalaryMax !== null) matchSalaryMaxFilter.value = uiState.matchSalaryMax;
    if (sourceRiskFilter && uiState.sourceRisk !== null) { sourceRiskFilter.value = uiState.sourceRisk; syncSelectUI(sourceRiskFilter); }
    if (uiState.sourceStatus) {
      sourceStatusTabs.forEach(tab => {
        const selected = tab.dataset.sourceStatusTab === uiState.sourceStatus;
        tab.classList.toggle("is-active", selected);
        tab.setAttribute("aria-pressed", String(selected));
      });
    }
    applyMatchFilters();
    filterSources();

    if (options.scrollToHash && landingUrl.hash) {
      const anchorId = decodeURIComponent(landingUrl.hash.slice(1));
      const anchor = document.getElementById(anchorId);
      if (anchor) {
        window.requestAnimationFrame(() => {
          const root = document.documentElement;
          const previousBehavior = root.style.scrollBehavior;
          root.style.scrollBehavior = "auto";
          anchor.scrollIntoView({ behavior: "auto", block: "start" });
          root.style.scrollBehavior = previousBehavior;
        });
      } else {
        keepViewportAt(previousScrollY);
      }
    } else {
      keepViewportAt(previousScrollY);
    }

    if (options.notify) announce(pageFeedback(parsed, landingUrl));
    return { updated: true, url: landingUrl.href };
  }

  // Sorting is a same-page update: preserve the viewport instead of reloading and restoring it later.
  document.addEventListener("click", async event => {
    const link = event.target.closest("a[data-preserve-scroll]");
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
        (link.target && link.target !== "_self") || link.hasAttribute("download")) return;

    const target = new URL(link.href, window.location.href);
    if (target.origin !== window.location.origin || target.pathname !== window.location.pathname) return;
    event.preventDefault();
    link.setAttribute("aria-busy", "true");
    setMatchListLoading(true);
    try {
      const result = await fetchAndPatchPage(target.href, {
        historyMode: "push",
        preserveScroll: true
      });
      if (result.navigate) window.location.assign(result.navigate);
    } catch (error) {
      announce(error instanceof Error ? error.message : "Não foi possível atualizar a ordenação.");
    } finally {
      link.removeAttribute("aria-busy");
      setMatchListLoading(false);
    }
  });

  window.addEventListener("popstate", async () => {
    setMatchListLoading(true);
    try {
      const result = await fetchAndPatchPage(window.location.href, { historyMode: "none" });
      if (result.navigate) window.location.assign(result.navigate);
    } catch {
      window.location.reload();
    } finally {
      setMatchListLoading(false);
    }
  });

  // Same-page POST actions update only the content area and always give visible feedback.
  document.addEventListener("submit", async event => {
    const form = event.target.closest("form[data-ajax-form]");
    if (!form || event.defaultPrevented || form.dataset.ajaxBusy === "true") return;

    const submitter = event.submitter;
    const method = (submitter?.formMethod || form.method || "POST").toUpperCase();
    if (method !== "POST") return;

    let formData;
    try {
      formData = new FormData(form, submitter || undefined);
    } catch {
      formData = new FormData(form);
      if (submitter?.name) formData.set(submitter.name, submitter.value);
    }

    event.preventDefault();
    form.dataset.ajaxBusy = "true";
    const buttons = Array.from(form.querySelectorAll("button[type='submit'], input[type='submit']"));
    const originalLabels = new Map(buttons.map(button => [button, button.tagName === "INPUT" ? button.value : button.textContent]));
    buttons.forEach(button => {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
    });
    if (submitter?.dataset.loadingLabel) {
      if (submitter.tagName === "INPUT") submitter.value = submitter.dataset.loadingLabel;
      else submitter.textContent = submitter.dataset.loadingLabel;
    }

    try {
      const action = submitter?.formAction || form.action || window.location.href;
      const result = await fetchAndPatchPage(action, {
        method,
        body: formData,
        historyMode: "push",
        notify: true,
        scrollToHash: true
      });
      if (result.navigate) {
        window.location.assign(result.navigate);
        return;
      }
      if (form.matches("[data-manual-search-form]")) closeManualSearchDrawer();
    } catch (error) {
      announce(error instanceof Error ? error.message : "Não foi possível concluir esta ação.");
      buttons.forEach(button => {
        const original = originalLabels.get(button);
        if (button.tagName === "INPUT") button.value = original;
        else button.textContent = original;
      });
    } finally {
      delete form.dataset.ajaxBusy;
      buttons.forEach(button => {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      });
    }
  });

  // Refresh only the automatic-search history; keep the rest of the dashboard untouched.
  let refreshAutomationHistory = null;
  let automationHistoryCard = $("[data-automation-history]");
  if (automationHistoryCard) {
    const refreshUrl = automationHistoryCard.dataset.refreshUrl;
    const refreshInterval = Number(automationHistoryCard.dataset.refreshInterval) || 60000;
    let historyRefreshInFlight = false;

    refreshAutomationHistory = async () => {
      if (!refreshUrl || historyRefreshInFlight || document.visibilityState !== "visible") return;
      historyRefreshInFlight = true;
      try {
        const response = await fetch(refreshUrl, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: {
            "Accept": "text/html",
            "X-Requested-With": "XMLHttpRequest"
          }
        });
        if (!response.ok) return;
        const markup = await response.text();
        const parsed = new DOMParser().parseFromString(markup, "text/html");
        const refreshedCard = parsed.querySelector("[data-automation-history]");
        if (!refreshedCard) return;

        if (refreshedCard.dataset.historySignature !== automationHistoryCard.dataset.historySignature) {
          patchElementInPlace(automationHistoryCard, refreshedCard);
        } else {
          const currentTimestamp = $("[data-automation-history-updated]", automationHistoryCard);
          const refreshedTimestamp = $("[data-automation-history-updated]", refreshedCard);
          if (currentTimestamp && refreshedTimestamp) {
            currentTimestamp.textContent = refreshedTimestamp.textContent;
          }
        }
      } catch {
        // A temporary refresh failure must not disturb the last successful history.
      } finally {
        historyRefreshInFlight = false;
      }
    };

    window.setInterval(() => {
      void refreshAutomationHistory();
    }, refreshInterval);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") void refreshAutomationHistory();
    });
  }

  // Show the exact remaining cooldown before the next automatic availability check.
  function updateAvailabilityCountdowns() {
    $$("[data-availability-countdown]").forEach(element => {
      const nextCheckAt = Date.parse(element.dataset.nextCheckAt || "");
      const value = $("[data-availability-countdown-value]", element);
      const label = $("[data-availability-countdown-label]", element);
      const hint = $("[data-availability-countdown-hint]", element);
      const state = $("[data-availability-countdown-state]", element);
      if (!Number.isFinite(nextCheckAt) || !value || !label || !hint || !state) return;

      const remaining = Math.max(0, Math.ceil((nextCheckAt - Date.now()) / 1000));
      const enabled = element.dataset.automationEnabled === "true";
      if (remaining > 0) {
        const hours = Math.floor(remaining / 3600);
        const minutes = Math.floor((remaining % 3600) / 60);
        const seconds = remaining % 60;
        value.textContent = String(hours).padStart(2, "0") + "h "
          + String(minutes).padStart(2, "0") + "min "
          + String(seconds).padStart(2, "0") + "s";
        label.textContent = "Próxima janela automática em";
        hint.textContent = enabled
          ? "Ao completar 24 horas, o JobMatch tentará novamente no próximo ciclo horário."
          : "A automação está pausada. Ao reativar, aguardará o fim deste intervalo.";
        state.textContent = "INTERVALO ATIVO";
        element.classList.remove("is-ready");
      } else {
        value.textContent = "Liberada";
        label.textContent = enabled ? "Janela liberada" : "Pronta para reativar";
        hint.textContent = enabled
          ? "O próximo ciclo horário pode iniciar a verificação (o agendador consulta a cada hora)."
          : "Intervalo cumprido. Ative a verificação diária para retomar as consultas.";
        state.textContent = enabled ? "LIBERADA" : "PAUSADA";
        element.classList.add("is-ready");
      }
    });
  }

  updateAvailabilityCountdowns();
  window.setInterval(updateAvailabilityCountdowns, 1000);

  // Update the automatic-search countdown using the persisted one-hour cooldown.
  function updateSearchCountdowns() {
    $$("[data-search-countdown]").forEach(element => {
      const nextCheckAt = Date.parse(element.dataset.nextCheckAt || "");
      const value = $("[data-search-countdown-value]", element);
      const label = $("[data-search-countdown-label]", element);
      const hint = $("[data-search-countdown-hint]", element);
      const state = $("[data-search-countdown-state]", element);
      if (!Number.isFinite(nextCheckAt) || !value || !label || !hint || !state) return;

      const remaining = Math.max(0, Math.ceil((nextCheckAt - Date.now()) / 1000));
      const enabled = element.dataset.automationEnabled === "true";
      if (remaining > 0) {
        const hours = Math.floor(remaining / 3600);
        const minutes = Math.floor((remaining % 3600) / 60);
        const seconds = remaining % 60;
        value.textContent = String(hours).padStart(2, "0") + "h "
          + String(minutes).padStart(2, "0") + "min "
          + String(seconds).padStart(2, "0") + "s";
        label.textContent = "Próxima pesquisa automática em";
        hint.textContent = enabled
          ? "Ao completar uma hora, o JobMatch tentará novamente no próximo ciclo do agendador (consulta a cada minuto)."
          : "A automação está pausada. Ao reativar, aguardará o fim deste intervalo.";
        state.textContent = enabled ? "INTERVALO ATIVO" : "PAUSADA";
        element.classList.remove("is-ready");
      } else {
        value.textContent = "Liberada";
        label.textContent = enabled ? "Janela liberada" : "Pronta para reativar";
        hint.textContent = enabled
          ? "O agendador consulta a cada minuto e tentará iniciar o próximo ciclo."
          : "Intervalo cumprido. Ative a pesquisa automática para retomar os ciclos.";
        state.textContent = enabled ? "LIBERADA" : "PAUSADA";
        element.classList.add("is-ready");
      }
    });
  }

  updateSearchCountdowns();
  window.setInterval(updateSearchCountdowns, 1000);

  // Keep the dashboard counters and availability panel synchronized with background jobs.
  let refreshDashboardOverview = null;
  const dashboardLiveFragments = document.querySelectorAll("[data-dashboard-live-fragment]");
  if (dashboardLiveFragments.length) {
    const liveOverviewUrl = "/dashboard/live-overview";
    let dashboardRefreshInFlight = false;

    refreshDashboardOverview = async () => {
      if (dashboardRefreshInFlight || document.visibilityState !== "visible") return;
      dashboardRefreshInFlight = true;
      try {
        const response = await fetch(liveOverviewUrl, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: {
            "Accept": "text/html",
            "X-Requested-With": "XMLHttpRequest"
          }
        });
        if (!response.ok) return;
        const markup = await response.text();
        const parsed = new DOMParser().parseFromString(markup, "text/html");

        document.querySelectorAll("[data-dashboard-live-fragment]").forEach(currentFragment => {
          if (!currentFragment.id || currentFragment.contains(document.activeElement)) return;
          const freshFragment = parsed.getElementById(currentFragment.id);
          if (!freshFragment) return;

          if (currentFragment.dataset.liveSignature !== freshFragment.dataset.liveSignature) {
            patchElementInPlace(currentFragment, freshFragment);
            return;
          }

          const currentTimestamp = $("[data-live-updated]", currentFragment);
          const freshTimestamp = $("[data-live-updated]", freshFragment);
          if (currentTimestamp && freshTimestamp) {
            currentTimestamp.textContent = freshTimestamp.textContent;
          }
        });
      } catch {
        // Retain the last rendered dashboard values if a background refresh is unavailable.
      } finally {
        dashboardRefreshInFlight = false;
      }
    };

    window.setInterval(() => {
      void refreshDashboardOverview();
    }, 60000);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") void refreshDashboardOverview();
    });
    void refreshDashboardOverview();
  }

  // Manage scheduled-search terms as removable chips while keeping the server payload newline-separated.
  // Save automatic-search preferences in place; never navigate or change scroll position.
  const automationForm = $("[data-automation-form]");
  let renderAutomationKeywordChips = () => {};
  if (automationForm) {
    const keywordsField = $("textarea[name='keywords']", automationForm);
    const keywordInput = $("[data-automation-keyword-input]", automationForm);
    const addKeywordButton = $("[data-automation-keyword-add]", automationForm);
    const keywordChips = $("[data-automation-keyword-chips]", automationForm);
    const keywordCount = $("[data-automation-keyword-count]", automationForm);
    const keywordFeedback = $("[data-automation-keyword-feedback]", automationForm);
    const maxKeywords = Number(keywordsField?.dataset.maxKeywords) || 6;
    let keywords = (keywordsField?.value || "")
      .split(/\r?\n/)
      .map(value => value.replace(/\s+/g, " ").trim())
      .filter(Boolean);

    const showKeywordFeedback = (message, state = "") => {
      if (!keywordFeedback) return;
      keywordFeedback.textContent = message;
      keywordFeedback.dataset.state = state;
    };

    renderAutomationKeywordChips = nextKeywords => {
      if (Array.isArray(nextKeywords)) keywords = nextKeywords.slice(0, maxKeywords);
      if (keywordsField) keywordsField.value = keywords.join("\n");
      if (keywordChips) {
        keywordChips.replaceChildren();
        keywords.forEach(keyword => {
          const chip = document.createElement("span");
          chip.className = "automation-keyword-chip";

          const label = document.createElement("span");
          label.textContent = keyword;

          const remove = document.createElement("button");
          remove.type = "button";
          remove.textContent = "×";
          remove.setAttribute("aria-label", "Remover " + keyword);
          remove.addEventListener("click", () => {
            keywords = keywords.filter(value => value.toLocaleLowerCase() !== keyword.toLocaleLowerCase());
            renderAutomationKeywordChips();
            showKeywordFeedback('Termo "' + keyword + '" removido.', "success");
            keywordInput?.focus();
          });

          chip.append(label, remove);
          keywordChips.append(chip);
        });
      }
      if (keywordCount) keywordCount.textContent = keywords.length + " de " + maxKeywords;
      if (addKeywordButton) addKeywordButton.disabled = keywords.length >= maxKeywords;
    };

    const addKeyword = () => {
      const value = (keywordInput?.value || "").replace(/\s+/g, " ").trim();
      if (!value) {
        showKeywordFeedback("Digite um termo de busca antes de adicionar.", "error");
        keywordInput?.focus();
        return;
      }
      if (value.length < 2 || value.length > 80) {
        showKeywordFeedback("Cada termo deve ter entre 2 e 80 caracteres.", "error");
        keywordInput?.focus();
        return;
      }
      if (keywords.length >= maxKeywords) {
        showKeywordFeedback("Você já adicionou o limite de " + maxKeywords + " termos. Remova um para incluir outro.", "error");
        return;
      }
      if (keywords.some(keyword => keyword.toLocaleLowerCase() === value.toLocaleLowerCase())) {
        showKeywordFeedback("Esse termo já está na lista.", "error");
        keywordInput?.select();
        return;
      }

      keywords.push(value);
      renderAutomationKeywordChips();
      if (keywordInput) keywordInput.value = "";
      showKeywordFeedback('Termo "' + value + '" adicionado.', "success");
      keywordInput?.focus();
    };

    addKeywordButton?.addEventListener("click", addKeyword);
    keywordInput?.addEventListener("keydown", event => {
      if (event.key === "Enter") {
        event.preventDefault();
        addKeyword();
      }
    });
    renderAutomationKeywordChips();
    $$("button[type='submit']", automationForm).forEach(button => {
      button.addEventListener("click", () => {
        automationForm.dataset.action = button.value;
      });
    });
  }
  automationForm?.addEventListener("submit", async event => {
    event.preventDefault();

    const submitter = event.submitter;
    const action = submitter?.value || automationForm.dataset.action || "enable";
    delete automationForm.dataset.action;
    const formData = new FormData(automationForm);
    formData.set("action", action);

    const buttons = $$("button[type='submit']", automationForm);
    buttons.forEach(button => {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
    });
    if (submitter) {
      submitter.textContent = action === "disable" ? "Pausando…" : "Salvando…";
    }

    const feedback = $("[data-automation-feedback]", automationForm);
    const showFeedback = (message, success) => {
      if (!feedback) return;
      feedback.textContent = message;
      feedback.hidden = false;
      feedback.classList.toggle("success", success);
      feedback.classList.toggle("error", !success);
    };

    try {
      const endpoint = automationForm.getAttribute("action");
      if (!endpoint) throw new Error("O formulário de automação não possui um destino configurado.");
      const response = await fetch(endpoint, {
        method: "POST",
        body: formData,
        credentials: "same-origin",
        headers: {
          "Accept": "application/json",
          "X-Requested-With": "XMLHttpRequest"
        }
      });
      const contentType = response.headers.get("content-type") || "";
      let payload = {};
      if (contentType.includes("application/json")) {
        payload = await response.json();
      } else {
        const body = (await response.text()).replace(/\s+/g, " ").slice(0, 180);
        throw new Error(`Resposta inesperada do servidor (HTTP ${response.status}): ${body || "corpo vazio"}`);
      }
      if (!response.ok || payload.success !== true) {
        const detail = Array.isArray(payload.detail)
          ? payload.detail.map(item => item.msg || JSON.stringify(item)).join("; ")
          : (typeof payload.detail === "string" ? payload.detail : "");
        throw new Error(payload.message || detail || `Falha ao salvar automação (HTTP ${response.status}).`);
      }

      const enabled = Boolean(payload.enabled);
      const state = $("[data-automation-state]");
      const stateLabel = $("[data-automation-state-label]");
      if (state) {
        state.classList.toggle("automation-state-on", enabled);
        state.classList.toggle("automation-state-off", !enabled);
      }
      if (stateLabel) stateLabel.textContent = enabled ? "Ativa" : "Pausada";

      const statusLabels = $$("[data-automation-status]");
      statusLabels.forEach(label => {
        label.textContent = enabled ? "Ativa · ciclo horário" : "Pausada até ativação";
      });
      const automationNote = $("[data-automation-note]");
      if (automationNote) {
        automationNote.textContent = enabled
          ? "Configurada no painel abaixo."
          : "Configure os termos e ative no painel abaixo.";
      }
      const enableButton = $("[data-automation-enable]", automationForm);
      const disableButton = $("[data-automation-disable]", automationForm);
      if (enableButton) {
        enableButton.textContent = enabled
          ? "Salvar termos e manter ativa"
          : "Ativar pesquisa automática ↗";
      }
      if (disableButton) disableButton.hidden = !enabled;

      if (Array.isArray(payload.keywords)) {
        renderAutomationKeywordChips(payload.keywords);
      }
      showFeedback(payload.message, true);
      announce(payload.message);
      if (refreshAutomationHistory) void refreshAutomationHistory();
      if (refreshDashboardOverview) void refreshDashboardOverview();
    } catch (error) {
      showFeedback(
        error instanceof Error ? error.message : "Falha de comunicação ao salvar a automação.",
        false
      );
    } finally {
      buttons.forEach(button => {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      });
      const isEnabled = automationForm.querySelector("[data-automation-state]")?.classList.contains("automation-state-on");
      const enableButton = $("[data-automation-enable]", automationForm);
      const disableButton = $("[data-automation-disable]", automationForm);
      if (enableButton) enableButton.textContent = isEnabled
        ? "Salvar termos e manter ativa"
        : "Ativar pesquisa automática ↗";
      if (disableButton) disableButton.textContent = "Pausar automação";
    }
  });

  // Accessible confirmation dialog for destructive and source-approval actions.
  const confirmationRoot = $("[data-confirm-dialog]");
  const confirmationPanel = confirmationRoot?.querySelector(".confirm-dialog");
  const confirmationTitle = confirmationRoot?.querySelector("[data-confirm-title]");
  const confirmationMessage = confirmationRoot?.querySelector("[data-confirm-message]");
  const confirmationNote = confirmationRoot?.querySelector("[data-confirm-note]");
  const confirmationAccept = confirmationRoot?.querySelector("[data-confirm-accept]");
  const confirmationCancel = confirmationRoot?.querySelector("[data-confirm-cancel]");
  let confirmationResolver = null;
  let confirmationReturnFocus = null;

  function finishConfirmation(accepted) {
    if (!confirmationResolver || !confirmationRoot) return;
    const resolve = confirmationResolver;
    confirmationResolver = null;
    confirmationRoot.hidden = true;
    confirmationPanel?.classList.remove("is-danger");
    confirmationAccept?.classList.remove("button-danger");
    confirmationAccept?.classList.add("button-primary");
    document.body.classList.remove("confirm-dialog-open");
    document.removeEventListener("keydown", handleConfirmationKeydown);
    if (confirmationReturnFocus?.isConnected) {
      confirmationReturnFocus.focus({ preventScroll: true });
    }
    confirmationReturnFocus = null;
    resolve(accepted);
  }

  function handleConfirmationKeydown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      finishConfirmation(false);
      return;
    }
    if (event.key !== "Tab" || !confirmationPanel) return;

    const focusable = $$(
      'button:not([disabled]), [href], input:not([disabled]), [tabindex]:not([tabindex="-1"])',
      confirmationPanel
    ).filter(element => !element.hidden);
    if (!focusable.length) {
      event.preventDefault();
      confirmationPanel.focus();
      return;
    }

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

  function openConfirmationDialog({ message, title, confirmLabel, note, danger = false }) {
    if (!confirmationRoot || !confirmationPanel || confirmationResolver) {
      return Promise.resolve(false);
    }

    confirmationTitle.textContent = title;
    confirmationMessage.textContent = message;
    confirmationNote.textContent = note;
    confirmationAccept.textContent = confirmLabel;
    confirmationPanel.classList.toggle("is-danger", danger);
    confirmationAccept.classList.toggle("button-danger", danger);
    confirmationAccept.classList.toggle("button-primary", !danger);
    confirmationReturnFocus = document.activeElement;
    confirmationRoot.hidden = false;
    document.body.classList.add("confirm-dialog-open");
    document.addEventListener("keydown", handleConfirmationKeydown);
    window.requestAnimationFrame(() => confirmationCancel?.focus());

    return new Promise(resolve => {
      confirmationResolver = resolve;
    });
  }

  confirmationCancel?.addEventListener("click", () => finishConfirmation(false));
  $("[data-confirm-close]")?.addEventListener("click", () => finishConfirmation(false));
  confirmationAccept?.addEventListener("click", () => finishConfirmation(true));
  confirmationRoot?.addEventListener("click", event => {
    if (event.target === confirmationRoot) finishConfirmation(false);
  });

  document.addEventListener("submit", event => {
    const form = event.target.closest("form");
    if (!form) return;
    const submitter = event.submitter;
    const message = submitter?.dataset.confirm || form.dataset.confirm;
    if (!message) return;

    if (form.dataset.confirmationAccepted === "true") {
      delete form.dataset.confirmationAccepted;
      return;
    }
    event.preventDefault();
    if (form.dataset.confirmationPending === "true") return;
    form.dataset.confirmationPending = "true";

    const action = form.getAttribute("action") || "";
    const isApproval = /\/approve(?:$|[?#])/.test(action);
    const isDisabling = /\/disable(?:$|[?#])/.test(action);
    const sourceCard = form.closest(".source-card");
    const sourceName = sourceCard
      ? $(".source-identity strong", sourceCard)?.textContent.trim()
      : "";
    const subject = sourceName || "esta fonte";
    const title = isApproval
      ? `Habilitar ${subject}?`
      : isDisabling
        ? `Desabilitar ${subject}?`
        : "Confirmar ação";
    const confirmLabel = isApproval
      ? "Sim, habilitar fonte"
      : isDisabling
        ? "Desabilitar fonte"
        : "Confirmar";
    const note = isApproval
      ? "A fonte será liberada para as consultas permitidas. A pesquisa automática continuará respeitando as regras específicas de cada integração."
      : isDisabling
        ? "Novas consultas deixarão de usar esta fonte. As vagas e execuções já registradas permanecerão no histórico."
        : "Revise a ação antes de continuar.";

    void openConfirmationDialog({
      message,
      title,
      confirmLabel,
      note,
      danger: isDisabling,
    }).then(accepted => {
      delete form.dataset.confirmationPending;
      if (!accepted) return;
      form.dataset.confirmationAccepted = "true";
      if (submitter?.form === form) form.requestSubmit(submitter);
      else form.requestSubmit();
    });
  }, true);

  document.addEventListener("submit", event => {
    const form = event.target.closest("form[data-loading-form]");
    if (!form || event.defaultPrevented || form.matches("[data-ajax-form]")) return;
    const button = event.submitter || $("button[type='submit']", form);
    const label = button?.dataset.loadingLabel;
    if (button && label) {
      if (button.tagName === "INPUT") button.value = label;
      else button.textContent = label;
      button.setAttribute("aria-busy", "true");
    }
  });

  // Application kanban: every move uses the existing CSRF-protected update form.
  let draggedApplicationCard = null;
  const getApplicationBoard = () => $("[data-application-board]");

  function clearApplicationDropTargets() {
    $$("[data-application-dropzone].is-drop-target").forEach(zone => zone.classList.remove("is-drop-target"));
  }

  function hasUnsavedApplicationEdits(form) {
    const notes = form.querySelector('textarea[name="notes"]');
    const defaultSelection = select => Array.from(select?.options || [])
      .find(option => option.defaultSelected)?.value || "";
    const priority = form.querySelector('select[name="priority"]');
    const status = form.querySelector('select[name="status"]');

    return Boolean(
      (notes && notes.value !== notes.defaultValue) ||
      (priority && priority.value !== defaultSelection(priority)) ||
      (status && status.value !== defaultSelection(status))
    );
  }

  function moveApplicationCard(card, targetStatus) {
    if (!card || !targetStatus || targetStatus === card.dataset.applicationStatus) return;
    const form = card.querySelector("[data-application-update-form]");
    const statusControl = form?.querySelector('select[name="status"]');
    if (!form || !statusControl) {
      announce("Não foi possível localizar o formulário desta candidatura.");
      return;
    }
    if (form.dataset.ajaxBusy === "true") {
      announce("Esta candidatura já está sendo atualizada.");
      return;
    }
    if (hasUnsavedApplicationEdits(form)) {
      announce("Salve ou descarte as alterações em Editar detalhes antes de mover o cartão.");
      return;
    }

    statusControl.value = targetStatus;
    statusControl.dispatchEvent(new Event("change", { bubbles: true }));
    form.requestSubmit();
  }

  document.addEventListener("dragstart", event => {
    const handle = event.target instanceof Element ? event.target.closest("[data-application-drag-handle]") : null;
    const board = getApplicationBoard();
    if (!handle || !board?.contains(handle)) return;

    const card = handle.closest("[data-application-card]");
    if (!card || card.querySelector("form[data-ajax-busy='true']")) {
      event.preventDefault();
      return;
    }
    draggedApplicationCard = card;
    card.classList.add("is-dragging");
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", card.dataset.applicationId || "");
    }
  });

  document.addEventListener("dragover", event => {
    const zone = event.target instanceof Element ? event.target.closest("[data-application-dropzone]") : null;
    const board = getApplicationBoard();
    if (!zone || !board?.contains(zone) || !draggedApplicationCard) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
    clearApplicationDropTargets();
    zone.classList.add("is-drop-target");
  });

  document.addEventListener("dragleave", event => {
    const zone = event.target instanceof Element ? event.target.closest("[data-application-dropzone]") : null;
    if (zone && !zone.contains(event.relatedTarget)) zone.classList.remove("is-drop-target");
  });

  document.addEventListener("drop", event => {
    const zone = event.target instanceof Element ? event.target.closest("[data-application-dropzone]") : null;
    const board = getApplicationBoard();
    if (!zone || !board?.contains(zone) || !draggedApplicationCard) return;
    event.preventDefault();

    const droppedId = event.dataTransfer?.getData("text/plain");
    const card = droppedId
      ? Array.from(board.querySelectorAll("[data-application-card]")).find(item => item.dataset.applicationId === droppedId)
      : draggedApplicationCard;
    clearApplicationDropTargets();
    if (card) moveApplicationCard(card, zone.dataset.applicationDropzone);
  });

  document.addEventListener("dragend", () => {
    draggedApplicationCard?.classList.remove("is-dragging");
    draggedApplicationCard = null;
    clearApplicationDropTargets();
  });

  // Keyboard alternative: move the focused card one stage left or right.
  document.addEventListener("keydown", event => {
    const handle = event.target instanceof Element ? event.target.closest("[data-application-drag-handle]") : null;
    const board = getApplicationBoard();
    if (!handle || !board?.contains(handle) || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    const card = handle.closest("[data-application-card]");
    if (!card) return;

    const columns = Array.from(board.querySelectorAll("[data-application-column]"));
    const currentIndex = columns.findIndex(column => column.dataset.applicationColumn === card.dataset.applicationStatus);
    const nextIndex = currentIndex + (event.key === "ArrowRight" ? 1 : -1);
    event.preventDefault();
    if (currentIndex < 0 || nextIndex < 0 || nextIndex >= columns.length) {
      announce("Não há outra etapa nessa direção.");
      return;
    }
    moveApplicationCard(card, columns[nextIndex].dataset.applicationColumn);
  });

  if (stepPanels.length) renderStep();
  applyMatchFilters();
})();