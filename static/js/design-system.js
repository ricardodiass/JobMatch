(() => {
  "use strict";

  const SELECTOR = "select:not([multiple]):not([data-native-select])";
  let generatedId = 0;
  let typeaheadBuffer = "";
  let typeaheadTimer = null;

  const normalize = value => String(value || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("pt-BR")
    .trim();

  function getLabel(select) {
    const parentLabel = select.closest("label");
    const associatedLabel = parentLabel || select.labels?.[0];
    let labelledSpan = parentLabel?.querySelector(":scope > span");
    if (!labelledSpan && parentLabel) {
      const directText = Array.from(parentLabel.childNodes)
        .filter(node => node.nodeType === Node.TEXT_NODE)
        .map(node => node.nodeValue || "")
        .join(" ")
        .replace(/\s+/g, " ")
        .trim();
      if (directText) {
        labelledSpan = document.createElement("span");
        labelledSpan.className = "ds-select-label";
        labelledSpan.textContent = directText;
        parentLabel.insertBefore(labelledSpan, select);
      }
    }
    const labelText = labelledSpan?.textContent.trim()
      || associatedLabel?.textContent.trim().replace(/\s+/g, " ")
      || select.getAttribute("aria-label")
      || select.name
      || "Selecionar opção";
    const labelledElement = labelledSpan || associatedLabel;
    if (labelledElement && !labelledElement.id) {
      generatedId += 1;
      labelledElement.id = "ds-select-label-" + generatedId;
    }

    const helper = parentLabel?.querySelector(":scope > small, :scope > .field-help");
    if (helper && !helper.id) {
      generatedId += 1;
      helper.id = "ds-select-help-" + generatedId;
    }
    const describedBy = [
      select.getAttribute("aria-describedby"),
      helper?.id
    ].filter(Boolean).join(" ");

    return {
      labelledBy: labelledElement?.id || "",
      describedBy,
      text: labelText
    };
  }

  function availableOptions(select) {
    return Array.from(select.options).map((option, index) => ({
      option,
      index,
      value: option.value,
      label: option.textContent.trim(),
      disabled: option.disabled || option.parentElement?.disabled === true
    }));
  }

  function setActive(widget, index, moveFocus = false) {
    const items = Array.from(widget.listbox.querySelectorAll('[role="option"]'));
    const enabled = items.filter(item => item.getAttribute("aria-disabled") !== "true");
    if (!enabled.length) return;

    let next = items[index];
    if (!next || next.getAttribute("aria-disabled") === "true") {
      next = enabled[0];
    }

    items.forEach(item => {
      const active = item === next;
      item.classList.toggle("is-active", active);
    });

    widget.trigger.setAttribute("aria-activedescendant", next.id);
    if (moveFocus) next.scrollIntoView({ block: "nearest" });
  }

  function close(widget, restoreFocus = false) {
    widget.root.classList.remove("is-open");
    widget.listbox.hidden = true;
    widget.trigger.setAttribute("aria-expanded", "false");
    widget.trigger.removeAttribute("aria-activedescendant");
    if (restoreFocus) widget.trigger.focus({ preventScroll: true });
  }

  function open(widget) {
    if (widget.select.disabled) return;
    document.querySelectorAll(".ds-select-widget.is-open").forEach(root => {
      if (root !== widget.root) {
        const otherTrigger = root.querySelector(".ds-select-trigger");
        const otherListbox = root.querySelector(".ds-select-listbox");
        root.classList.remove("is-open");
        if (otherListbox) otherListbox.hidden = true;
        otherTrigger?.setAttribute("aria-expanded", "false");
        otherTrigger?.removeAttribute("aria-activedescendant");
      }
    });

    widget.root.classList.add("is-open");
    widget.listbox.hidden = false;
    widget.trigger.setAttribute("aria-expanded", "true");

    const selectedIndex = widget.select.selectedIndex >= 0 ? widget.select.selectedIndex : 0;
    const optionNode = widget.listbox.querySelector('[data-option-index="' + selectedIndex + '"]');
    const firstEnabled = widget.listbox.querySelector('[role="option"]:not([aria-disabled="true"])');
    setActive(widget, optionNode ? selectedIndex : Number(firstEnabled?.dataset.optionIndex ?? 0));
  }

  function choose(widget, index) {
    const option = widget.select.options[index];
    if (!option || option.disabled || option.parentElement?.disabled) return;

    const changed = widget.select.value !== option.value;
    widget.select.selectedIndex = index;
    syncSelect(widget.select);
    widget.root.removeAttribute("aria-invalid");
    close(widget);

    if (changed) {
      widget.select.dispatchEvent(new Event("input", { bubbles: true }));
      widget.select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function buildListbox(widget) {
    widget.listbox.replaceChildren();
    const entries = availableOptions(widget.select);

    entries.forEach(({ option, index, value, label, disabled }) => {
      const item = document.createElement("div");
      item.className = "ds-select-option";
      item.id = widget.listbox.id + "-option-" + index;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(widget.select.selectedIndex === index));
      item.setAttribute("aria-disabled", String(disabled));
      item.dataset.optionIndex = String(index);
      item.dataset.optionValue = value;

      const text = document.createElement("span");
      text.textContent = label;
      item.append(text);

      if (widget.select.selectedIndex === index) {
        const check = document.createElement("span");
        check.className = "ds-select-option-check";
        check.setAttribute("aria-hidden", "true");
        check.textContent = "✓";
        item.append(check);
      }

      item.addEventListener("pointerdown", event => {
        event.preventDefault();
      });
      item.addEventListener("click", event => {
        event.preventDefault();
        event.stopPropagation();
        if (!disabled) choose(widget, index);
      });
      widget.listbox.append(item);
    });
  }

  function syncSelect(select) {
    const root = select?.nextElementSibling;
    if (!root?.matches(".ds-select-widget")) return;
    const trigger = root.querySelector(".ds-select-trigger");
    const label = root.querySelector(".ds-select-value");
    const listbox = root.querySelector(".ds-select-listbox");
    if (!trigger || !label || !listbox) return;

    const selected = select.options[select.selectedIndex];
    label.textContent = selected ? selected.textContent.trim() : "Selecione uma opção";
    trigger.disabled = select.disabled;
    trigger.disabled = select.disabled;
    trigger.setAttribute("aria-disabled", String(select.disabled));
    trigger.tabIndex = select.disabled ? -1 : 0;
    trigger.setAttribute("aria-required", String(select.required));
    const describedBy = [
      select.getAttribute("aria-describedby"),
      root.dataset.describedBy
    ].filter(Boolean).join(" ");
    if (describedBy) trigger.setAttribute("aria-describedby", describedBy);
    else trigger.removeAttribute("aria-describedby");

    buildListbox({ select, root, trigger, listbox });
    if (root.classList.contains("is-open")) {
      listbox.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      const selectedItem = listbox.querySelector('[data-option-index="' + select.selectedIndex + '"]');
      setActive({ root, trigger, listbox }, Number(selectedItem?.dataset.optionIndex ?? 0));
    }
  }

  function moveActive(widget, direction) {
    const items = Array.from(widget.listbox.querySelectorAll('[role="option"]'));
    const enabled = items.filter(item => item.getAttribute("aria-disabled") !== "true");
    if (!enabled.length) return;

    const activeId = widget.trigger.getAttribute("aria-activedescendant");
    const activeIndex = enabled.findIndex(item => item.id === activeId);
    const nextIndex = activeIndex < 0
      ? 0
      : (activeIndex + direction + enabled.length) % enabled.length;
    const next = enabled[nextIndex];
    setActive(widget, Number(next.dataset.optionIndex), true);
  }

  function selectByTypeahead(widget, character) {
    typeaheadBuffer += normalize(character);
    window.clearTimeout(typeaheadTimer);
    typeaheadTimer = window.setTimeout(() => {
      typeaheadBuffer = "";
    }, 700);

    const entries = availableOptions(widget.select);
    const match = entries.find(entry =>
      !entry.disabled && normalize(entry.label).startsWith(typeaheadBuffer)
    );
    if (!match) return;

    if (widget.root.classList.contains("is-open")) {
      setActive(widget, match.index, true);
    } else {
      choose(widget, match.index);
    }
  }

  function enhanceSelect(select) {
    if (select.dataset.dsEnhanced === "true" || select.multiple || select.size > 1) return;

    generatedId += 1;
    const uniqueId = select.id || "jobmatch-select-" + generatedId;
    const labels = getLabel(select);

    const root = document.createElement("div");
    root.className = "ds-select-widget";
    root.dataset.uiPreserve = "true";
    root.dataset.uiOwnerId = select.id || "";
    root.dataset.uiOwnerName = select.name || "";
    root.dataset.describedBy = labels.describedBy || "";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "ds-select-trigger";
    trigger.id = uniqueId + "-combobox";
    trigger.setAttribute("role", "combobox");
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-autocomplete", "none");
    trigger.setAttribute("aria-controls", uniqueId + "-listbox");
    trigger.setAttribute("aria-disabled", String(select.disabled));
    trigger.setAttribute("aria-required", String(select.required));
    trigger.tabIndex = select.disabled ? -1 : 0;

    if (labels.labelledBy) {
      trigger.setAttribute("aria-labelledby", labels.labelledBy);
    } else {
      trigger.setAttribute("aria-label", labels.text);
    }

    const value = document.createElement("span");
    value.className = "ds-select-value";
    trigger.append(value);

    const listbox = document.createElement("div");
    listbox.className = "ds-select-listbox";
    listbox.id = uniqueId + "-listbox";
    listbox.setAttribute("role", "listbox");
    listbox.setAttribute("aria-label", labels.text);
    listbox.hidden = true;

    root.append(trigger, listbox);
    select.insertAdjacentElement("afterend", root);

    select.classList.add("ds-select-native");
    select.dataset.dsEnhanced = "true";
    select.setAttribute("aria-hidden", "true");
    select.tabIndex = -1;

    const widget = { select, root, trigger, listbox };
    const parentLabel = select.closest("label");
    parentLabel?.addEventListener("click", event => {
      if (root.contains(event.target) || event.target === select) return;
      event.preventDefault();
      trigger.focus({ preventScroll: true });
    });
    trigger.addEventListener("click", event => {
      event.preventDefault();
      event.stopPropagation();
      if (root.classList.contains("is-open")) close(widget);
      else open(widget);
    });

    trigger.addEventListener("keydown", event => {
      if (select.disabled) return;

      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (!root.classList.contains("is-open")) open(widget);
        else moveActive(widget, 1);
        return;
      }

      if (event.key === "ArrowUp") {
        event.preventDefault();
        if (!root.classList.contains("is-open")) open(widget);
        else moveActive(widget, -1);
        return;
      }

      if (event.key === "Home" && root.classList.contains("is-open")) {
        event.preventDefault();
        const first = listbox.querySelector('[role="option"]:not([aria-disabled="true"])');
        if (first) setActive(widget, Number(first.dataset.optionIndex), true);
        return;
      }

      if (event.key === "End" && root.classList.contains("is-open")) {
        event.preventDefault();
        const enabled = Array.from(listbox.querySelectorAll('[role="option"]:not([aria-disabled="true"])'));
        const last = enabled[enabled.length - 1];
        if (last) setActive(widget, Number(last.dataset.optionIndex), true);
        return;
      }

      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        if (!root.classList.contains("is-open")) {
          open(widget);
        } else {
          const activeId = trigger.getAttribute("aria-activedescendant");
          const active = activeId ? document.getElementById(activeId) : null;
          if (active) choose(widget, Number(active.dataset.optionIndex));
        }
        return;
      }

      if (event.key === "Escape") {
        if (root.classList.contains("is-open")) {
          event.preventDefault();
          close(widget, true);
        }
        return;
      }

      if (event.key === "Tab") {
        close(widget);
        return;
      }

      if (event.key.length === 1 && !event.altKey && !event.ctrlKey && !event.metaKey) {
        selectByTypeahead(widget, event.key);
      }
    });

    select.addEventListener("change", () => syncSelect(select));
    select.addEventListener("jobmatch:sync", () => syncSelect(select));
    select.addEventListener("invalid", event => {
      event.preventDefault();
      root.setAttribute("aria-invalid", "true");
      trigger.focus({ preventScroll: true });
      open(widget);
    });

    syncSelect(select);
  }

  function enhanceSelects(container = document) {
    container.querySelectorAll(SELECTOR).forEach(enhanceSelect);
  }

  document.addEventListener("click", event => {
    if (event.target.closest(".ds-select-widget")) return;
    document.querySelectorAll(".ds-select-widget.is-open").forEach(root => {
      const trigger = root.querySelector(".ds-select-trigger");
      const listbox = root.querySelector(".ds-select-listbox");
      root.classList.remove("is-open");
      if (listbox) listbox.hidden = true;
      trigger?.setAttribute("aria-expanded", "false");
      trigger?.removeAttribute("aria-activedescendant");
    });
  });

  window.JobMatchUI = Object.assign(window.JobMatchUI || {}, {
    enhanceSelects,
    syncSelect
  });

  enhanceSelects();
})();