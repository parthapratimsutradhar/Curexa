(function () {
    "use strict";

    let selectorId = 0;
    const enhancedSelects = new WeakMap();

    function getLabel(select) {
        if (select.labels && select.labels.length) {
            return Array.from(select.labels)
                .map(function (label) {
                    return label.textContent.trim();
                })
                .filter(Boolean)
                .join(" ");
        }

        return select.getAttribute("aria-label") || select.name || "Select an option";
    }

    function enhanceSelect(select) {
        if (
            enhancedSelects.has(select) ||
            select.closest("[data-department-head-picker], [data-cx-datepicker], [data-cx-timepicker], [data-cx-customer-selector]") ||
            select.hasAttribute("data-cx-customer-selector") ||
            select.dataset.nativeSelect === "true"
        ) {
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "curexa-select";
        if (select.classList.contains("w-auto")) {
            wrapper.classList.add("curexa-select-auto");
        }
        if (select.style.cssText) {
            wrapper.style.cssText = select.style.cssText;
        }

        const trigger = document.createElement("button");
        trigger.type = "button";
        trigger.className = select.className + " curexa-select-trigger";
        trigger.id = "curexa-select-trigger-" + (++selectorId);
        trigger.setAttribute("role", "combobox");
        trigger.setAttribute("aria-haspopup", "listbox");
        trigger.setAttribute("aria-expanded", "false");
        trigger.setAttribute("aria-label", getLabel(select));
        trigger.setAttribute("aria-required", String(select.required));
        trigger.setAttribute("aria-controls", "curexa-select-list-" + selectorId);
        if (select.getAttribute("aria-describedby")) {
            trigger.setAttribute("aria-describedby", select.getAttribute("aria-describedby"));
        }

        const value = document.createElement("span");
        value.className = "curexa-select-value";
        const arrow = document.createElement("span");
        arrow.className = "curexa-select-arrow";
        arrow.setAttribute("aria-hidden", "true");

        trigger.append(value, arrow);

        const error = document.createElement("span");
        error.className = "curexa-select-error";
        error.id = "curexa-select-error-" + selectorId;
        error.setAttribute("role", "alert");
        error.hidden = true;
        trigger.setAttribute(
            "aria-describedby",
            [trigger.getAttribute("aria-describedby"), error.id].filter(Boolean).join(" ")
        );

        const menu = document.createElement("div");
        menu.className = "curexa-select-menu";
        menu.id = "curexa-select-list-" + selectorId;
        menu.setAttribute("role", "listbox");
        menu.setAttribute("aria-multiselectable", String(select.multiple));
        if (select.dataset.calendarMonthSelect === "true") {
            menu.classList.add("is-calendar-month");
        }
        menu.hidden = true;
        if (select.closest(".patient-dob-selectors")) {
            menu.classList.add("is-dob-selector");
            if (select.id === "dobMonthSelect") {
                menu.classList.add("is-dob-month");
            }
        }
        if (select.id === "dobYearSelect" || select.matches("[data-year-select]")) {
            menu.classList.add("is-calendar-year");
        }
        const menuContainer = select.closest(".modal") || document.body;
        menuContainer.appendChild(menu);

        select.parentNode.insertBefore(wrapper, select);
        wrapper.append(select, trigger, error);
        select.classList.add("curexa-select-native");
        select.setAttribute("aria-hidden", "true");
        select.tabIndex = -1;

        const state = {
            select: select,
            wrapper: wrapper,
            trigger: trigger,
            value: value,
            error: error,
            menu: menu,
            options: [],
            isOpen: false,
            typeahead: "",
            typeaheadTimer: null
        };
        enhancedSelects.set(select, state);

        function selectedOptions() {
            return Array.from(select.options).filter(function (option) {
                return option.selected;
            });
        }

        function placeholderText() {
            return select.dataset.placeholder ||
                (select.options[0] && select.options[0].value === ""
                    ? select.options[0].textContent.trim()
                    : "Select an option");
        }

        function updateDisplay() {
            const selected = selectedOptions();
            if (select.multiple) {
                value.textContent = selected.length
                    ? selected.map(function (option) {
                        return option.textContent.trim();
                    }).join(", ")
                    : placeholderText();
            } else {
                value.textContent = selected.length
                    ? selected[0].textContent.trim()
                    : placeholderText();
            }

            trigger.disabled = select.disabled;
            trigger.setAttribute("aria-required", String(select.required));
            trigger.setAttribute("aria-invalid", String(select.getAttribute("aria-invalid") === "true"));
            if (select.validity.valid) {
                select.removeAttribute("aria-invalid");
                trigger.setAttribute("aria-invalid", "false");
                error.hidden = true;
                error.textContent = "";
            }

            state.options.forEach(function (item) {
                const isSelected = item.source.selected;
                item.element.setAttribute("aria-selected", String(isSelected));
                item.element.classList.toggle("is-selected", isSelected);
            });

            if (state.isOpen) {
                positionMenu();
            }
        }

        function renderOptions() {
            menu.replaceChildren();
            state.options = [];
            let lastGroup = null;

            Array.from(select.options).forEach(function (option, index) {
                const group = option.parentElement &&
                    option.parentElement.tagName === "OPTGROUP"
                    ? option.parentElement.label
                    : null;

                if (group && group !== lastGroup) {
                    const groupLabel = document.createElement("div");
                    groupLabel.className = "curexa-select-group";
                    groupLabel.setAttribute("role", "presentation");
                    groupLabel.textContent = group;
                    menu.appendChild(groupLabel);
                }
                lastGroup = group;

                const item = document.createElement("div");
                item.className = "curexa-select-option";
                item.setAttribute("role", "option");
                item.setAttribute("aria-selected", String(option.selected));
                item.tabIndex = -1;
                item.textContent = option.textContent.trim();

                const groupDisabled = option.parentElement &&
                    option.parentElement.tagName === "OPTGROUP" &&
                    option.parentElement.disabled;
                if (option.disabled || groupDisabled) {
                    item.setAttribute("aria-disabled", "true");
                    item.classList.add("is-disabled");
                }

                menu.appendChild(item);
                state.options.push({ element: item, source: option, index: index });

                item.addEventListener("click", function () {
                    if (item.getAttribute("aria-disabled") === "true") {
                        return;
                    }

                    const previousValue = Array.from(select.options)
                        .map(function (entry) { return entry.selected; })
                        .join(",");
                    if (select.multiple) {
                        option.selected = !option.selected;
                    } else {
                        select.selectedIndex = index;
                    }

                    const selectionChanged = previousValue !== Array.from(select.options)
                        .map(function (entry) { return entry.selected; })
                        .join(",");
                    if (selectionChanged) {
                        select.dispatchEvent(new Event("input", { bubbles: true }));
                        select.dispatchEvent(new Event("change", { bubbles: true }));
                    }

                    updateDisplay();
                    if (!select.multiple) {
                        closeMenu(true);
                    } else {
                        focusOption(state.options.find(function (optionItem) {
                            return optionItem.element === item;
                        }));
                    }
                });
            });

            updateDisplay();
        }

        function availableOptions() {
            return state.options.filter(function (item) {
                return item.element.getAttribute("aria-disabled") !== "true";
            });
        }

        function focusOption(item) {
            if (item) {
                item.element.focus();
            }
        }

        function positionMenu() {
            const bounds = trigger.getBoundingClientRect();
            const margin = 8;
            const isDobSelector = menu.classList.contains("is-dob-selector");
            const isCalendarYear = menu.classList.contains("is-calendar-year");
            if (isDobSelector || isCalendarYear) {
                const isMonth = menu.classList.contains("is-dob-month");
                const calendar = select.closest(".patient-dob-calendar, .doctor-date-calendar");
                const calendarBounds = calendar && calendar.getBoundingClientRect();
                const leftLimit = Math.max(
                    margin,
                    calendarBounds ? calendarBounds.left + margin : margin
                );
                const rightLimit = Math.min(
                    window.innerWidth - margin,
                    calendarBounds ? calendarBounds.right - margin : window.innerWidth - margin
                );
                const availableWidth = Math.max(0, rightLimit - leftLimit);
                const width = Math.min(
                    Math.max(bounds.width, isMonth ? 142 : 120),
                    availableWidth
                );
                const preferredLeft = isMonth ? bounds.left : bounds.right - width;
                menu.style.width = width + "px";
                menu.style.left = Math.max(
                    leftLimit,
                    Math.min(preferredLeft, rightLimit - width)
                ) + "px";
                menu.style.maxHeight = "180px";
                menu.style.top = Math.max(
                    margin,
                    Math.min(
                        window.innerHeight - margin - Math.min(menu.scrollHeight, 180),
                        bounds.bottom + 6
                    )
                ) + "px";
                menu.classList.remove("is-open-above");
                return;
            }
            const requestedMenuWidth = Number(select.dataset.menuWidth);
            const requestedWidth = requestedMenuWidth > 0
                ? Math.max(bounds.width, requestedMenuWidth)
                : select.dataset.calendarMonthSelect === "true"
                    ? Math.max(bounds.width, 160)
                    : select.dataset.calendarYearSelect === "true"
                        ? Math.max(bounds.width, 120)
                        : select.closest(".time-picker-fields")
                            ? Math.max(bounds.width, 128)
                            : bounds.width;
            const width = Math.min(requestedWidth, window.innerWidth - margin * 2);
            let desiredMaxHeight = 320;
            const visibleOptions = Number(select.dataset.visibleOptions);
            if (visibleOptions > 0 && state.options.length > 0) {
                const menuStyles = window.getComputedStyle(menu);
                const paddingY = parseFloat(menuStyles.paddingTop || "0") +
                    parseFloat(menuStyles.paddingBottom || "0");
                const borderY = parseFloat(menuStyles.borderTopWidth || "0") +
                    parseFloat(menuStyles.borderBottomWidth || "0");
                const sampleOption = state.options.find(function (item) {
                    return item.element.getAttribute("aria-disabled") !== "true";
                }) || state.options[0];
                const optionHeight = sampleOption.element.getBoundingClientRect().height || 41;
                desiredMaxHeight = Math.ceil(paddingY + borderY + optionHeight * visibleOptions);
            }
            const spaceBelow = window.innerHeight - bounds.bottom - margin;
            const spaceAbove = bounds.top - margin;
            const openAbove = spaceBelow < Math.min(220, desiredMaxHeight) && spaceAbove > spaceBelow;
            const availableHeight = Math.max(0, openAbove ? spaceAbove : spaceBelow);
            const clampedMaxHeight = Math.min(desiredMaxHeight, availableHeight);

            menu.classList.toggle("is-open-above", openAbove);
            menu.style.width = width + "px";
            menu.style.left = Math.max(
                margin,
                Math.min(bounds.left, window.innerWidth - width - margin)
            ) + "px";
            menu.style.maxHeight = clampedMaxHeight + "px";
            const renderedHeight = menu.getBoundingClientRect().height ||
                Math.min(menu.scrollHeight, clampedMaxHeight);
            menu.style.top = openAbove
                ? Math.max(margin, bounds.top - renderedHeight) + "px"
                : Math.min(window.innerHeight - margin, bounds.bottom) + "px";
        }

        function openMenu() {
            if (select.disabled || state.isOpen) {
                return;
            }

            updateDisplay();
            menu.hidden = false;
            state.isOpen = true;
            trigger.setAttribute("aria-expanded", "true");
            positionMenu();

            const selected = state.options.find(function (item) {
                return item.source.selected && item.element.getAttribute("aria-disabled") !== "true";
            });
            focusOption(selected || availableOptions()[0]);
        }

        function closeMenu(returnFocus) {
            if (!state.isOpen) {
                return;
            }

            state.isOpen = false;
            menu.hidden = true;
            menu.classList.remove("is-open-above");
            menu.style.cssText = "";
            trigger.setAttribute("aria-expanded", "false");
            if (returnFocus) {
                trigger.focus();
            }
        }

        function chooseOption(item) {
            if (!item || item.element.getAttribute("aria-disabled") === "true") {
                return;
            }
            item.element.click();
        }

        trigger.addEventListener("click", function () {
            if (state.isOpen) {
                closeMenu(false);
            } else {
                openMenu();
            }
        });

        trigger.addEventListener("keydown", function (event) {
            if (event.key === "ArrowDown" || event.key === "ArrowUp" ||
                event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                openMenu();
            }
        });

        menu.addEventListener("keydown", function (event) {
            const options = availableOptions();
            const current = state.options.findIndex(function (item) {
                return item.element === document.activeElement;
            });
            const availableIndex = options.findIndex(function (item) {
                return item.element === document.activeElement;
            });

            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                const direction = event.key === "ArrowDown" ? 1 : -1;
                const nextIndex = (availableIndex + direction + options.length) % options.length;
                focusOption(options[nextIndex]);
            } else if (event.key === "Home" || event.key === "End") {
                event.preventDefault();
                focusOption(event.key === "Home" ? options[0] : options[options.length - 1]);
            } else if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                chooseOption(state.options[current]);
            } else if (event.key === "Escape") {
                event.preventDefault();
                closeMenu(true);
            } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey) {
                state.typeahead += event.key.toLowerCase();
                window.clearTimeout(state.typeaheadTimer);
                state.typeaheadTimer = window.setTimeout(function () {
                    state.typeahead = "";
                }, 700);
                const match = options.find(function (item) {
                    return item.source.textContent.trim().toLowerCase()
                        .startsWith(state.typeahead);
                });
                focusOption(match);
            }
        });

        document.addEventListener("pointerdown", function (event) {
            if (!wrapper.contains(event.target) && !menu.contains(event.target)) {
                closeMenu(false);
            }
        });

        document.addEventListener("focusin", function (event) {
            if (
                state.isOpen &&
                !wrapper.contains(event.target) &&
                !menu.contains(event.target)
            ) {
                closeMenu(false);
            }
        });

        window.addEventListener("resize", function () {
            if (state.isOpen) positionMenu();
        });
        window.addEventListener("scroll", function (event) {
            if (state.isOpen && event.target !== menu) positionMenu();
        }, true);

        select.addEventListener("change", function () {
            if (select.validity.valid) {
                select.removeAttribute("aria-invalid");
            }
            updateDisplay();
        });

        select.addEventListener("invalid", function (event) {
            event.preventDefault();
            select.setAttribute("aria-invalid", "true");
            trigger.setAttribute("aria-invalid", "true");
            error.textContent = select.validationMessage;
            error.hidden = false;
            trigger.focus();
            openMenu();
        });

        if (select.form) {
            select.form.addEventListener("reset", function () {
                window.setTimeout(updateDisplay, 0);
            });
        }

        Array.from(select.labels || []).forEach(function (label) {
            if (label.control === select && label.htmlFor) {
                label.addEventListener("click", function (event) {
                    event.preventDefault();
                    trigger.focus();
                });
            }
        });

        const valueDescriptor = Object.getOwnPropertyDescriptor(
            HTMLSelectElement.prototype,
            "value"
        );
        if (valueDescriptor && valueDescriptor.configurable && valueDescriptor.get && valueDescriptor.set) {
            Object.defineProperty(select, "value", {
                configurable: true,
                enumerable: valueDescriptor.enumerable,
                get: function () {
                    return valueDescriptor.get.call(select);
                },
                set: function (newValue) {
                    valueDescriptor.set.call(select, newValue);
                    updateDisplay();
                }
            });
        }

        const selectedIndexDescriptor = Object.getOwnPropertyDescriptor(
            HTMLSelectElement.prototype,
            "selectedIndex"
        );
        if (
            selectedIndexDescriptor &&
            selectedIndexDescriptor.configurable &&
            selectedIndexDescriptor.get &&
            selectedIndexDescriptor.set
        ) {
            Object.defineProperty(select, "selectedIndex", {
                configurable: true,
                enumerable: selectedIndexDescriptor.enumerable,
                get: function () {
                    return selectedIndexDescriptor.get.call(select);
                },
                set: function (newIndex) {
                    selectedIndexDescriptor.set.call(select, newIndex);
                    updateDisplay();
                }
            });
        }

        const observer = new MutationObserver(function () {
            renderOptions();
            updateDisplay();
        });
        observer.observe(select, {
            attributes: true,
            childList: true,
            subtree: true,
            attributeFilter: ["disabled", "label", "multiple", "selected", "value"]
        });

        renderOptions();
        updateDisplay();
    }

    function initialize(root) {
        if (root instanceof HTMLSelectElement) {
            enhanceSelect(root);
        } else if (root.querySelectorAll) {
            root.querySelectorAll("select").forEach(enhanceSelect);
        }
    }

    function start() {
        initialize(document);

        const observer = new MutationObserver(function (mutations) {
            mutations.forEach(function (mutation) {
                mutation.addedNodes.forEach(function (node) {
                    if (node.nodeType === Node.ELEMENT_NODE) {
                        initialize(node);
                    }
                });
            });
        });
        observer.observe(document.body, { childList: true, subtree: true });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
        start();
    }
})();
