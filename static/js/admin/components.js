/* ==========================================================================
   Curexa Admin Shared Component Library (Pagination, DatePicker, TimePicker,
   CustomerSelector, ConfirmationDialog, Toast, ChartTheme)
   ========================================================================== */
(function (window) {
  "use strict";

  const CurexaAdmin = {};

  /* ------------------------------------------------------------------------
     Utilities
     ------------------------------------------------------------------------ */
  CurexaAdmin.escapeHtml = function (value) {
    return String(value ?? "").replace(/[&<>"']/g, function (char) {
      return {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
      }[char];
    });
  };

  CurexaAdmin.getCsrfToken = function () {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  };

  /* ------------------------------------------------------------------------
     Toast & Confirmation Dialog
     ------------------------------------------------------------------------ */
  CurexaAdmin.toast = function (message, type) {
    const icon = type === "error" ? "error" : type === "warning" ? "warning" : type === "info" ? "info" : "success";
    if (window.Swal) {
      window.Swal.fire({
        toast: true,
        position: "top-end",
        icon: icon,
        title: message,
        timer: 3200,
        timerProgressBar: true,
        showConfirmButton: false
      });
    } else {
      console.log("[Curexa Toast]", icon, message);
    }
  };

  CurexaAdmin.confirm = function (options) {
    const opts = Object.assign({
      title: "Confirm action",
      text: "Are you sure you want to proceed?",
      confirmText: "Confirm",
      cancelText: "Cancel",
      tone: "danger"
    }, options || {});

    if (window.Swal) {
      const confirmColor = opts.tone === "danger" ? "#be123c" : "#0f6275";
      return window.Swal.fire({
        title: opts.title,
        text: opts.text,
        icon: opts.tone === "danger" ? "warning" : "question",
        showCancelButton: true,
        confirmButtonText: opts.confirmText,
        cancelButtonText: opts.cancelText,
        confirmButtonColor: confirmColor,
        cancelButtonColor: "#64748b",
        reverseButtons: true
      }).then(function (result) {
        return Boolean(result.isConfirmed);
      });
    }
    return Promise.resolve(window.confirm(opts.text || opts.title));
  };

  /* ------------------------------------------------------------------------
     Chart.js Theme Helper
     ------------------------------------------------------------------------ */
  CurexaAdmin.getChartTheme = function () {
    const dark = document.body.classList.contains("dark-theme");
    return {
      text: dark ? "#cbd5e1" : "#475569",
      muted: dark ? "#94a3b8" : "#64748b",
      grid: dark ? "rgba(148, 163, 184, 0.14)" : "rgba(15, 23, 42, 0.08)",
      primary: dark ? "#229ab0" : "#0f6275",
      primarySoft: dark ? "rgba(34, 154, 176, 0.2)" : "rgba(15, 98, 117, 0.14)",
      success: dark ? "#4ade80" : "#15803d",
      successSoft: dark ? "rgba(74, 222, 128, 0.2)" : "rgba(21, 128, 61, 0.16)",
      warning: dark ? "#fbbf24" : "#d97706",
      info: dark ? "#60a5fa" : "#2563eb",
      purple: dark ? "#a78bfa" : "#6d28d9",
      palette: [
        dark ? "#229ab0" : "#0f6275",
        dark ? "#4ade80" : "#15803d",
        dark ? "#fbbf24" : "#d97706",
        dark ? "#60a5fa" : "#2563eb",
        dark ? "#a78bfa" : "#7c3aed"
      ]
    };
  };

  /* ------------------------------------------------------------------------
     Unified Pagination Renderer
     ------------------------------------------------------------------------ */
  CurexaAdmin.renderPagination = function (opts) {
    const listEl = opts.listEl;
    const summaryEl = opts.summaryEl;
    const page = Math.max(1, Number(opts.page || 1));
    const total = Math.max(0, Number(opts.total || 0));
    const limit = Math.max(1, Number(opts.limit || 10));
    const totalPages = Math.max(1, Number(opts.totalPages || Math.ceil(total / limit) || 1));
    const noun = opts.noun || "items";
    const onPageChange = opts.onPageChange;

    if (summaryEl) {
      if (total === 0) {
        summaryEl.textContent = "0 " + noun;
      } else {
        const start = (page - 1) * limit + 1;
        const end = Math.min(page * limit, total);
        summaryEl.textContent = "Showing " + start + "-" + end + " of " + total;
      }
    }

    if (!listEl) return;
    listEl.replaceChildren();
    if (totalPages <= 1 && opts.hideSinglePage) return;

    function createBtn(label, targetPage, disabled, active, ariaLabel) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cx-page-btn" + (active ? " is-active" : "") + (disabled ? " is-disabled" : "");
      btn.textContent = label;
      btn.disabled = Boolean(disabled);
      if (ariaLabel) btn.setAttribute("aria-label", ariaLabel);
      if (active) btn.setAttribute("aria-current", "page");
      if (!disabled && typeof onPageChange === "function") {
        btn.addEventListener("click", function () {
          onPageChange(targetPage);
        });
      }
      li.appendChild(btn);
      return li;
    }

    listEl.appendChild(createBtn("Prev", Math.max(1, page - 1), page <= 1, false, "Previous page"));

    const pages = totalPages <= 7
      ? Array.from({ length: totalPages }, function (_, i) { return i + 1; })
      : Array.from(new Set([1, page - 1, page, page + 1, totalPages].filter(function (n) {
          return n >= 1 && n <= totalPages;
        }))).sort(function (a, b) { return a - b; });

    let prev = 0;
    pages.forEach(function (num) {
      if (prev && num - prev > 1) {
        const ellipsisLi = document.createElement("li");
        ellipsisLi.className = "cx-page-ellipsis";
        ellipsisLi.setAttribute("aria-hidden", "true");
        ellipsisLi.textContent = "...";
        listEl.appendChild(ellipsisLi);
      }
      listEl.appendChild(createBtn(String(num), num, false, num === page, "Page " + num));
      prev = num;
    });

    listEl.appendChild(createBtn("Next", Math.min(totalPages, page + 1), page >= totalPages, false, "Next page"));
  };

  /* ------------------------------------------------------------------------
     Unified DatePicker ([data-cx-datepicker])
     ------------------------------------------------------------------------ */
  const MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];
  const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

  function toIsoDate(date) {
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, "0"),
      String(date.getDate()).padStart(2, "0")
    ].join("-");
  }

  function parseIsoDate(value) {
    if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
    const parts = value.split("-").map(Number);
    const d = new Date(parts[0], parts[1] - 1, parts[2]);
    return (d.getFullYear() === parts[0] && d.getMonth() === parts[1] - 1 && d.getDate() === parts[2]) ? d : null;
  }

  function formatDisplayDate(isoValue, format) {
    const d = parseIsoDate(isoValue);
    if (!d) return "";
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const yyyy = d.getFullYear();
    if (format === "dd/mm/yyyy") return dd + "/" + mm + "/" + yyyy;
    if (format === "locale") {
      return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
    }
    return dd + "-" + mm + "-" + yyyy;
  }

  function resolveBoundDate(spec) {
    if (!spec) return null;
    if (spec === "today") {
      const t = new Date();
      t.setHours(0, 0, 0, 0);
      return t;
    }
    return parseIsoDate(spec);
  }

  CurexaAdmin.initDatePickers = function (root) {
    const scope = root || document;
    scope.querySelectorAll("[data-cx-datepicker]").forEach(function (picker) {
      if (picker.dataset.cxInitialized === "true") return;
      picker.dataset.cxInitialized = "true";

      const hiddenInput = picker.querySelector("[data-cx-date-value]");
      const trigger = picker.querySelector("[data-cx-date-trigger]");
      const displayEl = picker.querySelector("[data-cx-date-display]");
      const placeholder = picker.dataset.placeholder || "Choose a date";
      const displayFormat = picker.dataset.displayFormat || "dd-mm-yyyy";
      const allowClear = picker.dataset.allowClear !== "false";
      const showToday = picker.dataset.showToday !== "false";
      const minDate = resolveBoundDate(picker.dataset.minDate) || new Date(1900, 0, 1);
      const maxDate = resolveBoundDate(picker.dataset.maxDate) || new Date(new Date().getFullYear() + 20, 11, 31);
      const minYear = minDate.getFullYear();
      const maxYear = maxDate.getFullYear();

      let popover = picker.querySelector(".cx-calendar-popover");
      if (!popover) {
        popover = document.createElement("div");
        popover.className = "cx-calendar-popover";
        popover.setAttribute("role", "dialog");
        popover.setAttribute("aria-label", "Choose date");
        popover.hidden = true;
        picker.appendChild(popover);
      }

      const initialDate = parseIsoDate(hiddenInput.value);
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      let cursor = initialDate
        ? new Date(initialDate.getFullYear(), initialDate.getMonth(), 1)
        : new Date(
            Math.min(Math.max(today.getFullYear(), minYear), maxYear),
            today.getMonth(),
            1
          );

      popover.innerHTML =
        '<div class="cx-calendar-header">' +
          '<button type="button" class="cx-calendar-nav" data-cx-cal-prev aria-label="Previous month"><i class="fas fa-chevron-left"></i></button>' +
          '<div class="cx-calendar-selects">' +
            '<div class="cx-calendar-choice">' +
              '<button type="button" class="cx-calendar-choice-trigger" data-cx-cal-month-trigger aria-haspopup="listbox" aria-expanded="false"><span data-cx-cal-month-label></span><i class="fas fa-chevron-down"></i></button>' +
              '<div class="cx-calendar-choice-menu" data-cx-cal-month-menu hidden role="listbox" aria-label="Month">' +
                MONTHS.map(function (m, idx) { return '<button type="button" role="option" data-cx-cal-month-option="' + idx + '">' + m + "</button>"; }).join("") +
              "</div>" +
            "</div>" +
            '<div class="cx-calendar-choice">' +
              '<button type="button" class="cx-calendar-choice-trigger" data-cx-cal-year-trigger aria-haspopup="listbox" aria-expanded="false"><span data-cx-cal-year-label></span><i class="fas fa-chevron-down"></i></button>' +
              '<div class="cx-calendar-choice-menu is-year" data-cx-cal-year-menu hidden role="listbox" aria-label="Year">' +
                Array.from({ length: maxYear - minYear + 1 }, function (_, i) {
                  const y = minYear + i;
                  return '<button type="button" role="option" data-cx-cal-year-option="' + y + '">' + y + "</button>";
                }).join("") +
              "</div>" +
            "</div>" +
          "</div>" +
          '<button type="button" class="cx-calendar-nav" data-cx-cal-next aria-label="Next month"><i class="fas fa-chevron-right"></i></button>' +
        "</div>" +
        '<div class="cx-calendar-weekdays">' +
          WEEKDAYS.map(function (d) { return "<span>" + d + "</span>"; }).join("") +
        "</div>" +
        '<div class="cx-calendar-days" data-cx-cal-days></div>' +
        ((allowClear || showToday)
          ? '<div class="cx-calendar-footer">' +
              (allowClear ? '<button type="button" data-cx-cal-clear>Clear</button>' : "<span></span>") +
              (showToday ? '<button type="button" data-cx-cal-today>Today</button>' : "<span></span>") +
            "</div>"
          : "");

      const monthTrigger = popover.querySelector("[data-cx-cal-month-trigger]");
      const monthLabel = popover.querySelector("[data-cx-cal-month-label]");
      const monthMenu = popover.querySelector("[data-cx-cal-month-menu]");
      const yearTrigger = popover.querySelector("[data-cx-cal-year-trigger]");
      const yearLabel = popover.querySelector("[data-cx-cal-year-label]");
      const yearMenu = popover.querySelector("[data-cx-cal-year-menu]");
      const daysWrap = popover.querySelector("[data-cx-cal-days]");
      const prevBtn = popover.querySelector("[data-cx-cal-prev]");
      const nextBtn = popover.querySelector("[data-cx-cal-next]");

      function syncDisplay() {
        const text = hiddenInput.value ? formatDisplayDate(hiddenInput.value, displayFormat) : "";
        if (displayEl) {
          if (displayEl.tagName === "INPUT") {
            displayEl.value = text;
          } else {
            displayEl.textContent = text || placeholder;
            displayEl.classList.toggle("cx-picker-placeholder", !text);
          }
        }
      }

      function close(restoreFocus) {
        if (popover.hidden) return;
        popover.hidden = true;
        if (trigger) trigger.setAttribute("aria-expanded", "false");
        if (restoreFocus && trigger) trigger.focus();
      }

      function render() {
        monthLabel.textContent = MONTHS[cursor.getMonth()];
        yearLabel.textContent = String(cursor.getFullYear());
        monthMenu.querySelectorAll("[data-cx-cal-month-option]").forEach(function (btn) {
          const selected = Number(btn.dataset.cxCalMonthOption) === cursor.getMonth();
          btn.classList.toggle("is-selected", selected);
          btn.setAttribute("aria-selected", String(selected));
        });
        yearMenu.querySelectorAll("[data-cx-cal-year-option]").forEach(function (btn) {
          const selected = Number(btn.dataset.cxCalYearOption) === cursor.getFullYear();
          btn.classList.toggle("is-selected", selected);
          btn.setAttribute("aria-selected", String(selected));
          btn.disabled = Number(btn.dataset.cxCalYearOption) < minYear || Number(btn.dataset.cxCalYearOption) > maxYear;
        });
        daysWrap.replaceChildren();

        const firstDay = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
        const gridStart = new Date(cursor.getFullYear(), cursor.getMonth(), 1 - firstDay.getDay());
        const todayIso = toIsoDate(today);

        for (let i = 0; i < 42; i++) {
          const d = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
          d.setHours(0, 0, 0, 0);
          const iso = toIsoDate(d);
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "cx-calendar-day";
          btn.textContent = String(d.getDate());
          btn.setAttribute("aria-label", d.toLocaleDateString(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" }));
          if (d.getMonth() !== cursor.getMonth()) btn.classList.add("is-outside");
          if (iso === todayIso) btn.classList.add("is-today");
          if (iso === hiddenInput.value) {
            btn.classList.add("is-selected");
            btn.setAttribute("aria-pressed", "true");
          }
          if (d < minDate || d > maxDate) btn.disabled = true;

          btn.addEventListener("click", function () {
            hiddenInput.value = iso;
            cursor = new Date(d.getFullYear(), d.getMonth(), 1);
            syncDisplay();
            hiddenInput.dispatchEvent(new Event("change", { bubbles: true }));
            close(true);
          });
          daysWrap.appendChild(btn);
        }

        prevBtn.disabled = cursor.getFullYear() === minYear && cursor.getMonth() <= minDate.getMonth();
        nextBtn.disabled = cursor.getFullYear() === maxYear && cursor.getMonth() >= maxDate.getMonth();
      }

      function open() {
        document.querySelectorAll(".cx-calendar-popover, .cx-time-popover").forEach(function (el) {
          if (el !== popover) el.hidden = true;
        });
        const sel = parseIsoDate(hiddenInput.value);
        if (sel) cursor = new Date(sel.getFullYear(), sel.getMonth(), 1);
        render();
        popover.hidden = false;
        if (trigger) trigger.setAttribute("aria-expanded", "true");
      }

      if (trigger) {
        trigger.addEventListener("click", function () {
          if (popover.hidden) open();
          else close(false);
        });
      }
      if (displayEl && displayEl !== trigger && displayEl.tagName === "INPUT") {
        displayEl.addEventListener("click", open);
      }

      prevBtn.addEventListener("click", function () {
        cursor = new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1);
        render();
      });
      nextBtn.addEventListener("click", function () {
        cursor = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1);
        render();
      });
      function closeChoiceMenus(exceptMenu) {
        [monthMenu, yearMenu].forEach(function (menu) {
          if (menu !== exceptMenu) {
            menu.hidden = true;
            const trigger = menu === monthMenu ? monthTrigger : yearTrigger;
            trigger.setAttribute("aria-expanded", "false");
          }
        });
      }

      function scrollYearMenuToCursor() {
        const selectedYear = yearMenu.querySelector(
          '[data-cx-cal-year-option="' + cursor.getFullYear() + '"]'
        );
        if (!selectedYear) return;
        yearMenu.scrollTop = Math.max(
          0,
          selectedYear.offsetTop -
            (yearMenu.clientHeight - selectedYear.offsetHeight) / 2
        );
      }

      function scrollMonthMenuToCursor() {
        const selectedMonth = monthMenu.querySelector(
          '[data-cx-cal-month-option="' + cursor.getMonth() + '"]'
        );
        if (!selectedMonth) return;
        monthMenu.scrollTop = Math.max(
          0,
          selectedMonth.offsetTop -
            (monthMenu.clientHeight - selectedMonth.offsetHeight) / 2
        );
      }

      monthTrigger.addEventListener("click", function () {
        const opening = monthMenu.hidden;
        closeChoiceMenus(monthMenu);
        monthMenu.hidden = !opening;
        monthTrigger.setAttribute("aria-expanded", String(opening));
        if (opening) {
          window.requestAnimationFrame(scrollMonthMenuToCursor);
        }
      });
      yearTrigger.addEventListener("click", function () {
        const opening = yearMenu.hidden;
        closeChoiceMenus(yearMenu);
        yearMenu.hidden = !opening;
        yearTrigger.setAttribute("aria-expanded", String(opening));
        if (opening) {
          window.requestAnimationFrame(scrollYearMenuToCursor);
        }
      });
      monthMenu.addEventListener("click", function (event) {
        const option = event.target.closest("[data-cx-cal-month-option]");
        if (!option) return;
        cursor = new Date(cursor.getFullYear(), Number(option.dataset.cxCalMonthOption), 1);
        monthMenu.hidden = true;
        monthTrigger.setAttribute("aria-expanded", "false");
        render();
      });
      yearMenu.addEventListener("click", function (event) {
        const option = event.target.closest("[data-cx-cal-year-option]");
        if (!option || option.disabled) return;
        cursor = new Date(Number(option.dataset.cxCalYearOption), cursor.getMonth(), 1);
        yearMenu.hidden = true;
        yearTrigger.setAttribute("aria-expanded", "false");
        render();
      });

      const clearBtn = popover.querySelector("[data-cx-cal-clear]");
      if (clearBtn) {
        clearBtn.addEventListener("click", function () {
          hiddenInput.value = "";
          syncDisplay();
          hiddenInput.dispatchEvent(new Event("change", { bubbles: true }));
          close(true);
        });
      }
      const todayBtn = popover.querySelector("[data-cx-cal-today]");
      if (todayBtn) {
        if (today < minDate || today > maxDate) {
          todayBtn.disabled = true;
        } else {
          todayBtn.addEventListener("click", function () {
            hiddenInput.value = toIsoDate(today);
            cursor = new Date(today.getFullYear(), today.getMonth(), 1);
            syncDisplay();
            hiddenInput.dispatchEvent(new Event("change", { bubbles: true }));
            close(true);
          });
        }
      }

      picker._cxSyncDateDisplay = function (newIso) {
        if (typeof newIso === "string") hiddenInput.value = newIso;
        const parsed = parseIsoDate(hiddenInput.value);
        if (parsed) cursor = new Date(parsed.getFullYear(), parsed.getMonth(), 1);
        syncDisplay();
      };

      document.addEventListener("click", function (event) {
        if (!picker.contains(event.target)) close(false);
      });
      picker.addEventListener("keydown", function (event) {
        if (event.key === "Escape") close(true);
      });

      syncDisplay();
    });
  };

  /* ------------------------------------------------------------------------
     Unified TimePicker ([data-cx-timepicker])
     ------------------------------------------------------------------------ */
  CurexaAdmin.initTimePickers = function (root) {
    const scope = root || document;
    scope.querySelectorAll("[data-cx-timepicker]").forEach(function (picker) {
      if (picker.dataset.cxInitialized === "true") return;
      picker.dataset.cxInitialized = "true";

      const hiddenInput = picker.querySelector("[data-cx-time-value]");
      const trigger = picker.querySelector("[data-cx-time-trigger]");
      const displayEl = picker.querySelector("[data-cx-time-display]");
      const placeholder = picker.dataset.placeholder || "Choose a time";

      let popover = picker.querySelector(".cx-time-popover");
      if (!popover) {
        popover = document.createElement("div");
        popover.className = "cx-time-popover";
        popover.setAttribute("role", "dialog");
        popover.setAttribute("aria-label", "Choose time");
        popover.hidden = true;
        picker.appendChild(popover);
      }

      const selection = { hour: 9, minute: "00", period: "AM" };

      popover.innerHTML =
        '<div class="cx-time-grid">' +
          '<div>' +
            '<span class="cx-time-col-label">Hour</span>' +
            '<div class="cx-time-options is-hours">' +
              [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(function (h) {
                return '<button type="button" class="cx-time-option" data-unit="hour" data-val="' + h + '">' + h + "</button>";
              }).join("") +
            "</div>" +
          "</div>" +
          '<div>' +
            '<span class="cx-time-col-label">Min</span>' +
            '<div class="cx-time-options">' +
              '<button type="button" class="cx-time-option" data-unit="minute" data-val="00">00</button>' +
              '<button type="button" class="cx-time-option" data-unit="minute" data-val="30">30</button>' +
            "</div>" +
          "</div>" +
          '<div>' +
            '<span class="cx-time-col-label">AM/PM</span>' +
            '<div class="cx-time-options">' +
              '<button type="button" class="cx-time-option" data-unit="period" data-val="AM">AM</button>' +
              '<button type="button" class="cx-time-option" data-unit="period" data-val="PM">PM</button>' +
            "</div>" +
          "</div>" +
        "</div>" +
        '<button type="button" class="cx-time-done" data-cx-time-done>Set time</button>';

      function syncFromInput() {
        if (!hiddenInput.value || !/^\d{2}:\d{2}/.test(hiddenInput.value)) {
          if (displayEl) {
            displayEl.textContent = placeholder;
            displayEl.classList.add("cx-picker-placeholder");
          }
          return;
        }
        const parts = hiddenInput.value.slice(0, 5).split(":").map(Number);
        const h24 = parts[0];
        const min = String(parts[1]).padStart(2, "0");
        selection.period = h24 >= 12 ? "PM" : "AM";
        selection.hour = h24 % 12 || 12;
        selection.minute = min === "30" ? "30" : "00";
        if (displayEl) {
          displayEl.textContent = selection.hour + ":" + selection.minute + " " + selection.period;
          displayEl.classList.remove("cx-picker-placeholder");
        }
      }

      function renderButtons() {
        popover.querySelectorAll("[data-unit]").forEach(function (btn) {
          const active = String(selection[btn.dataset.unit]) === btn.dataset.val;
          btn.classList.toggle("is-selected", active);
          btn.setAttribute("aria-pressed", String(active));
        });
      }

      function close(restoreFocus) {
        if (popover.hidden) return;
        popover.hidden = true;
        if (trigger) trigger.setAttribute("aria-expanded", "false");
        if (restoreFocus && trigger) trigger.focus();
      }

      if (trigger) {
        trigger.addEventListener("click", function () {
          const opening = popover.hidden;
          document.querySelectorAll(".cx-calendar-popover, .cx-time-popover").forEach(function (el) {
            if (el !== popover) el.hidden = true;
          });
          if (opening) {
            syncFromInput();
            renderButtons();
            popover.hidden = false;
            trigger.setAttribute("aria-expanded", "true");
          } else {
            close(false);
          }
        });
      }

      popover.addEventListener("click", function (event) {
        const btn = event.target.closest("[data-unit]");
        if (btn) {
          selection[btn.dataset.unit] = btn.dataset.unit === "hour" ? Number(btn.dataset.val) : btn.dataset.val;
          renderButtons();
          return;
        }
        if (event.target.closest("[data-cx-time-done]")) {
          const h24 = (selection.hour % 12) + (selection.period === "PM" ? 12 : 0);
          const time24 = String(h24).padStart(2, "0") + ":" + selection.minute;
          hiddenInput.value = time24;
          syncFromInput();
          hiddenInput.dispatchEvent(new Event("change", { bubbles: true }));
          close(true);
        }
      });

      picker._cxSetTime = function (time24) {
        hiddenInput.value = time24 || "";
        syncFromInput();
      };

      document.addEventListener("click", function (event) {
        if (!picker.contains(event.target)) close(false);
      });
      picker.addEventListener("keydown", function (event) {
        if (event.key === "Escape") close(true);
      });

      syncFromInput();
    });
  };

  /* ------------------------------------------------------------------------
     Unified Searchable Customer / Patient Selector ([data-cx-customer-selector])
     ------------------------------------------------------------------------ */
  CurexaAdmin.initCustomerSelectors = function (root) {
    const scope = root || document;
    scope.querySelectorAll("select[data-cx-customer-selector]").forEach(function (select) {
      if (select.dataset.cxInitialized === "true") return;
      select.dataset.cxInitialized = "true";
      select.dataset.nativeSelect = "true";

      const placeholder = select.dataset.placeholder || "Search and select...";
      const searchPlaceholder = select.dataset.searchPlaceholder || "Search by name, ID, or contact...";
      const allowClear = select.dataset.allowClear !== "false";

      const wrapper = document.createElement("div");
      wrapper.className = "cx-customer-selector";

      const trigger = document.createElement("button");
      trigger.type = "button";
      trigger.className = "cx-customer-trigger";
      trigger.setAttribute("aria-haspopup", "listbox");
      trigger.setAttribute("aria-expanded", "false");

      const triggerText = document.createElement("span");
      triggerText.className = "cx-customer-trigger-text is-placeholder";
      triggerText.textContent = placeholder;

      const triggerActions = document.createElement("span");
      triggerActions.className = "cx-customer-trigger-actions";

      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "cx-customer-clear";
      clearBtn.setAttribute("aria-label", "Clear selection");
      clearBtn.innerHTML = '<i class="fas fa-times"></i>';
      clearBtn.hidden = true;

      const caret = document.createElement("i");
      caret.className = "fas fa-chevron-down";
      caret.setAttribute("aria-hidden", "true");

      if (allowClear) triggerActions.appendChild(clearBtn);
      triggerActions.appendChild(caret);
      trigger.append(triggerText, triggerActions);

      const menu = document.createElement("div");
      menu.className = "cx-customer-menu";
      menu.hidden = true;

      const searchWrap = document.createElement("div");
      searchWrap.className = "cx-customer-search";
      searchWrap.innerHTML = '<i class="fas fa-search" aria-hidden="true"></i>';
      const searchInput = document.createElement("input");
      searchInput.type = "search";
      searchInput.placeholder = searchPlaceholder;
      searchInput.setAttribute("aria-label", searchPlaceholder);
      searchInput.autocomplete = "off";
      searchWrap.appendChild(searchInput);

      const optionsBox = document.createElement("div");
      optionsBox.className = "cx-customer-options";
      optionsBox.setAttribute("role", "listbox");

      const emptyMsg = document.createElement("div");
      emptyMsg.className = "cx-customer-empty";
      emptyMsg.textContent = "No matching records found.";
      emptyMsg.hidden = true;

      menu.append(searchWrap, optionsBox, emptyMsg);
      select.parentNode.insertBefore(wrapper, select);
      wrapper.append(select, trigger, menu);
      select.classList.add("cx-customer-native");
      select.setAttribute("aria-hidden", "true");
      select.tabIndex = -1;

      function buildOptions() {
        optionsBox.replaceChildren();
        Array.from(select.options).forEach(function (opt) {
          if (opt.value === "" && opt.disabled) return;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "cx-customer-option";
          btn.setAttribute("role", "option");
          btn.dataset.value = opt.value;
          btn.dataset.search = (opt.textContent + " " + (opt.dataset.meta || "")).toLowerCase();

          const left = document.createElement("span");
          const title = document.createElement("span");
          title.textContent = opt.textContent.trim();
          left.appendChild(title);
          if (opt.dataset.meta) {
            const meta = document.createElement("span");
            meta.className = "cx-customer-option-meta";
            meta.textContent = opt.dataset.meta;
            left.appendChild(meta);
          }

          const check = document.createElement("i");
          check.className = "fas fa-check";
          check.style.opacity = opt.selected ? "1" : "0";
          btn.append(left, check);
          btn.classList.toggle("is-selected", opt.selected);
          btn.setAttribute("aria-selected", String(opt.selected));

          btn.addEventListener("click", function () {
            select.value = opt.value;
            select.dispatchEvent(new Event("change", { bubbles: true }));
            updateSelectedDisplay();
            closeMenu(true);
          });
          optionsBox.appendChild(btn);
        });
      }

      function updateSelectedDisplay() {
        const selectedOpt = select.options[select.selectedIndex];
        const hasValue = Boolean(selectedOpt && selectedOpt.value !== "");
        triggerText.textContent = hasValue ? selectedOpt.textContent.trim() : placeholder;
        triggerText.classList.toggle("is-placeholder", !hasValue);
        clearBtn.hidden = !hasValue || !allowClear || select.required;

        optionsBox.querySelectorAll(".cx-customer-option").forEach(function (btn) {
          const isSel = btn.dataset.value === select.value;
          btn.classList.toggle("is-selected", isSel);
          btn.setAttribute("aria-selected", String(isSel));
          const icon = btn.querySelector("i.fa-check");
          if (icon) icon.style.opacity = isSel ? "1" : "0";
        });
      }

      function filterOptions() {
        const q = searchInput.value.trim().toLowerCase();
        let visible = 0;
        optionsBox.querySelectorAll(".cx-customer-option").forEach(function (btn) {
          const match = !q || btn.dataset.search.includes(q);
          btn.hidden = !match;
          if (match) visible++;
        });
        emptyMsg.hidden = visible > 0;
      }

      function openMenu() {
        menu.hidden = false;
        trigger.setAttribute("aria-expanded", "true");
        searchInput.value = "";
        filterOptions();
        searchInput.focus();
      }

      function closeMenu(restoreFocus) {
        if (menu.hidden) return;
        menu.hidden = true;
        trigger.setAttribute("aria-expanded", "false");
        if (restoreFocus) trigger.focus();
      }

      trigger.addEventListener("click", function (event) {
        if (event.target.closest(".cx-customer-clear")) return;
        if (menu.hidden) openMenu();
        else closeMenu(false);
      });

      clearBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        select.value = "";
        select.dispatchEvent(new Event("change", { bubbles: true }));
        updateSelectedDisplay();
      });

      searchInput.addEventListener("input", filterOptions);
      searchInput.addEventListener("keydown", function (event) {
        const visibleOpts = Array.from(optionsBox.querySelectorAll(".cx-customer-option:not([hidden])"));
        if (event.key === "ArrowDown" && visibleOpts.length) {
          event.preventDefault();
          visibleOpts[0].focus();
        } else if (event.key === "Escape") {
          closeMenu(true);
        }
      });

      optionsBox.addEventListener("keydown", function (event) {
        const visibleOpts = Array.from(optionsBox.querySelectorAll(".cx-customer-option:not([hidden])"));
        const idx = visibleOpts.indexOf(document.activeElement);
        if (event.key === "ArrowDown" && visibleOpts.length) {
          event.preventDefault();
          visibleOpts[(idx + 1) % visibleOpts.length].focus();
        } else if (event.key === "ArrowUp" && visibleOpts.length) {
          event.preventDefault();
          visibleOpts[(idx - 1 + visibleOpts.length) % visibleOpts.length].focus();
        } else if (event.key === "Escape") {
          closeMenu(true);
        }
      });

      select.addEventListener("change", updateSelectedDisplay);
      document.addEventListener("click", function (event) {
        if (!wrapper.contains(event.target)) closeMenu(false);
      });

      buildOptions();
      updateSelectedDisplay();
    });
  };

  /* ------------------------------------------------------------------------
     Unified DateTimePicker ([data-cx-datetimepicker])
     ------------------------------------------------------------------------ */
  CurexaAdmin.initDateTimePickers = function (root) {
    const scope = root || document;
    scope.querySelectorAll("[data-cx-datetimepicker]").forEach(function (picker) {
      if (picker.dataset.cxInitialized === "true") return;
      picker.dataset.cxInitialized = "true";
      const dateWrap = picker.querySelector("[data-cx-datetime-date]");
      const timeWrap = picker.querySelector("[data-cx-datetime-time]");
      const output = picker.querySelector("[data-cx-datetime-value]");
      const display = picker.querySelector("[data-cx-datetime-display]");
      const dateInput = dateWrap ? dateWrap.querySelector("[data-cx-date-value]") : null;
      const timeInput = timeWrap ? timeWrap.querySelector("[data-cx-time-value]") : null;

      function sync() {
        if (!output) return;
        output.value = dateInput && timeInput && dateInput.value && timeInput.value
          ? dateInput.value + "T" + timeInput.value
          : "";
        if (display) {
          display.textContent = output.value
            ? output.value.replace("T", " ")
            : (picker.dataset.placeholder || "Choose date and time");
        }
      }

      if (dateInput) dateInput.addEventListener("change", sync);
      if (timeInput) timeInput.addEventListener("change", sync);
      sync();
    });
  };

  /* ------------------------------------------------------------------------
     Shared Skeleton, Loading, Error, and Retry States
     ------------------------------------------------------------------------ */
  function escapeHtml(value) {
    return CurexaAdmin.escapeHtml(value);
  }

  function skeletonCard() {
    return '<div class="cx-skeleton-card" aria-hidden="true">' +
      '<div class="cx-skeleton cx-skeleton-circle"></div>' +
      '<div class="cx-skeleton-card-content">' +
        '<span class="cx-skeleton cx-skeleton-line cx-skeleton-line-sm"></span>' +
        '<span class="cx-skeleton cx-skeleton-line cx-skeleton-line-lg"></span>' +
      '</div>' +
    '</div>';
  }

  CurexaAdmin.showSkeleton = function (target, variant, options) {
    if (!target) return null;
    const opts = Object.assign({ rows: 5, columns: 5, cards: 4, fields: 6 }, options || {});
    if (!target.dataset.cxOriginalContent) {
      target.dataset.cxOriginalContent = target.innerHTML;
    }
    target.setAttribute("aria-busy", "true");

    if (variant === "card") {
      target.innerHTML = skeletonCard();
    } else if (variant === "table") {
      let head = "";
      let rows = "";
      for (let c = 0; c < opts.columns; c++) head += '<span class="cx-skeleton cx-skeleton-line"></span>';
      for (let r = 0; r < opts.rows; r++) {
        let cells = "";
        for (let c = 0; c < opts.columns; c++) cells += '<span class="cx-skeleton cx-skeleton-line"></span>';
        rows += '<div class="cx-skeleton-table-row">' + cells + '</div>';
      }
      target.innerHTML =
        '<div class="cx-skeleton-table" role="status" aria-label="Loading table data">' +
          '<div class="cx-skeleton-table-head" style="--cx-skeleton-columns:' + opts.columns + '">' + head + '</div>' +
          rows +
        '</div>';
    } else if (variant === "form") {
      let fields = "";
      for (let f = 0; f < opts.fields; f++) {
        fields += '<div class="cx-skeleton-form-field">' +
          '<span class="cx-skeleton cx-skeleton-line cx-skeleton-line-sm"></span>' +
          '<span class="cx-skeleton cx-skeleton-control"></span>' +
        '</div>';
      }
      target.innerHTML = '<div class="cx-skeleton-form" role="status" aria-label="Loading form">' + fields + '</div>';
    } else if (variant === "cards") {
      let cards = "";
      for (let c = 0; c < opts.cards; c++) cards += skeletonCard();
      target.innerHTML = '<div class="cx-skeleton-stat-grid" role="status" aria-label="Loading statistics">' + cards + '</div>';
    } else {
      target.innerHTML =
        '<div class="cx-skeleton-page" role="status" aria-label="Loading page content">' +
          '<div class="cx-skeleton cx-skeleton-page-title"></div>' +
          '<div class="cx-skeleton cx-skeleton-page-subtitle"></div>' +
          '<div class="cx-skeleton-stat-grid">' +
            Array.from({ length: opts.cards }, skeletonCard).join("") +
          '</div>' +
          '<div class="cx-skeleton cx-skeleton-widget"></div>' +
        '</div>';
    }
    return target;
  };

  CurexaAdmin.hideSkeleton = function (target, restoreOriginal) {
    if (!target) return;
    target.removeAttribute("aria-busy");
    if (restoreOriginal !== false && target.dataset.cxOriginalContent) {
      target.innerHTML = target.dataset.cxOriginalContent;
      delete target.dataset.cxOriginalContent;
    } else if (target.dataset.cxOriginalContent) {
      delete target.dataset.cxOriginalContent;
    }
  };

  CurexaAdmin.renderTableSkeletonRows = function (tbody, options) {
    if (!tbody) return;
    const opts = Object.assign({ rows: 5, columns: 5 }, options || {});
    tbody.setAttribute("aria-busy", "true");
    let html = "";
    for (let r = 0; r < opts.rows; r++) {
      html += '<tr>';
      for (let c = 0; c < opts.columns; c++) {
        html += '<td><span class="cx-skeleton cx-skeleton-line"></span></td>';
      }
      html += '</tr>';
    }
    tbody.innerHTML = html;
  };

  CurexaAdmin.hideTableSkeletonRows = function (tbody) {
    if (!tbody) return;
    tbody.removeAttribute("aria-busy");
  };

  CurexaAdmin.showLoadingError = function (target, message, onRetry) {
    if (!target) return;
    target.removeAttribute("aria-busy");
    const safeMessage = escapeHtml(message || "Unable to load data.");
    target.innerHTML =
      '<div class="cx-alert is-danger cx-skeleton-inline" role="alert">' +
        '<i class="fas fa-exclamation-circle" aria-hidden="true"></i>' +
        '<div><div class="fw-semibold">Loading failed</div><div class="small">' + safeMessage + '</div></div>' +
      '</div>';
    if (typeof onRetry === "function") {
      const retryButton = document.createElement("button");
      retryButton.type = "button";
      retryButton.className = "btn btn-outline-secondary btn-sm";
      retryButton.textContent = "Retry";
      retryButton.addEventListener("click", onRetry);
      target.querySelector(".cx-alert")?.appendChild(retryButton);
    }
  };

  CurexaAdmin.fetchJson = async function (url, options) {
    const opts = options || {};
    const target = opts.target ? (typeof opts.target === "string" ? document.querySelector(opts.target) : opts.target) : null;
    if (target) CurexaAdmin.showSkeleton(target, opts.variant || "table", opts);
    try {
      const response = await fetch(url, Object.assign({ credentials: "same-origin" }, opts.fetchOptions || {}));
      if (!response.ok) throw new Error("Request failed (" + response.status + ")");
      const data = await response.json();
      if (target) CurexaAdmin.hideSkeleton(target, false);
      return data;
    } catch (error) {
      if (target) {
        CurexaAdmin.showLoadingError(target, error.message, function () {
          CurexaAdmin.fetchJson(url, opts);
        });
      }
      throw error;
    }
  };

  document.addEventListener("DOMContentLoaded", function () {
    const pageMain = document.querySelector(".cx-admin-main");
    if (pageMain) pageMain.dataset.cxPageLoadingReady = "true";

    window.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return;
      const form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      const submitButton = form.querySelector("[type='submit']");
      if (submitButton) {
        submitButton.setAttribute("aria-busy", "true");
        submitButton.disabled = true;
      }
    });
  });

  /* ------------------------------------------------------------------------
     Auto-initialize on DOMContentLoaded
     ------------------------------------------------------------------------ */
  CurexaAdmin.initAll = function (root) {
    CurexaAdmin.initDateTimePickers(root);
    CurexaAdmin.initDatePickers(root);
    CurexaAdmin.initTimePickers(root);
    CurexaAdmin.initCustomerSelectors(root);
  };

  document.addEventListener("DOMContentLoaded", function () {
    CurexaAdmin.initAll(document);
  });

  window.CurexaAdmin = CurexaAdmin;
})(window);
