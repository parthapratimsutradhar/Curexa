(function () {
  "use strict";

  const page = document.getElementById("myAppointments");
  if (!page) return;

  const ui = window.CurexaUI;
  const requestedStatus = new URLSearchParams(window.location.search).get("status");
  const initialTab = ["upcoming", "completed", "cancelled"].includes(requestedStatus)
    ? requestedStatus
    : "upcoming";
  const state = {
    tab: initialTab,
    page: 1,
    pages: 1,
    requestId: 0,
    filteredAppointment: Boolean(new URLSearchParams(window.location.search).get("appointment_id")),
    counts: { upcoming: null, completed: null, cancelled: null }
  };
  const loading = document.getElementById("appointmentLoading");
  const error = document.getElementById("appointmentError");
  const empty = document.getElementById("appointmentEmpty");
  const results = document.getElementById("appointmentResults");
  const pagination = document.getElementById("appointmentPagination");
  const summary = document.getElementById("appointmentSummary");
  const emptyHeading = document.getElementById("appointmentEmptyHeading");
  const emptyCopy = document.getElementById("appointmentEmptyCopy");
  const tabs = Array.from(page.querySelectorAll("[data-tab]"));

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function formatDate(value) {
    const parts = String(value || "").split("-").map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) return value || "";
    return new Intl.DateTimeFormat("en-IN", {
      dateStyle: "long",
      timeZone: "UTC"
    }).format(new Date(Date.UTC(parts[0], parts[1] - 1, parts[2])));
  }

  function formatTime(value) {
    const parts = String(value || "").split(":");
    if (parts.length < 2) return value || "";
    const hour = Number(parts[0]);
    const minute = parts[1];
    if (!Number.isFinite(hour)) return value;
    return (hour % 12 || 12) + ":" + minute + (hour < 12 ? " AM" : " PM");
  }

  function showError(message) {
    error.replaceChildren(element("span", "", message || "Appointments could not be loaded."));
    const retry = element("button", "cx-btn cx-btn-secondary", "Try again");
    retry.type = "button";
    retry.addEventListener("click", () => loadAppointments(state.page));
    error.appendChild(retry);
    error.hidden = false;
  }

  function renderAppointment(appointment) {
    const card = element("article", "cx-card cx-appointment-card");
    card.id = "appointment-" + appointment.id;
    card.tabIndex = -1;
    const header = element("div", "cx-appointment-card-header");
    const identity = element("div", "cx-appointment-doctor");
    const avatar = element("span", "cx-appointment-doctor-avatar");
    avatar.setAttribute("aria-hidden", "true");
    avatar.appendChild(element("i", "fa-solid fa-user-doctor"));
    const doctorDetails = element("div", "cx-appointment-doctor-copy");
    const doctorName = element("h2", "cx-appointment-doctor-name", appointment.doctor.name);
    const specialty = [appointment.doctor.specialization, appointment.doctor.department]
      .filter(Boolean)
      .join(" · ");
    doctorDetails.append(doctorName, element("p", "cx-appointment-specialty", specialty || "General care"));
    const status = ui.appointmentStatus(appointment.status);
    identity.append(avatar, doctorDetails);
    header.append(identity, element("span", "cx-badge " + status.badgeClass, status.label));
    card.appendChild(header);

    const details = element("dl", "cx-appointment-details");
    const rows = [
      ["Date", "fa-calendar-day", formatDate(appointment.date)],
      ["Time", "fa-clock", formatTime(appointment.start_time) + (appointment.end_time ? " – " + formatTime(appointment.end_time) : "")],
      ["Consultation fee", "fa-indian-rupee-sign", ui.formatINR(appointment.base_fee)]
    ];
    rows.forEach(([label, iconName, value]) => {
      const row = element("div", "cx-appointment-detail");
      const icon = element("span", "cx-appointment-detail-icon");
      icon.setAttribute("aria-hidden", "true");
      icon.appendChild(element("i", "fa-solid " + iconName));
      const copy = element("div", "cx-appointment-detail-copy");
      copy.append(element("dt", "", label), element("dd", "", value));
      row.append(icon, copy);
      details.appendChild(row);
    });
    card.appendChild(details);

    if (appointment.notes) {
      const notes = element("details", "cx-appointment-notes");
      notes.append(
        element("summary", "", "Notes shared with the doctor"),
        element("p", "", appointment.notes)
      );
      card.appendChild(notes);
    }

    const feedback = element("p", "cx-appointment-feedback");
    feedback.setAttribute("role", "alert");
    feedback.hidden = true;
    card.appendChild(feedback);

    const actions = element("div", "cx-appointment-actions");
    if (appointment.join_url && Number(appointment.appointment_type) === 6) {
      const join = element("a", "cx-btn cx-btn-primary", "Join video visit");
      join.href = appointment.join_url;
      join.target = "_blank";
      join.rel = "noopener noreferrer";
      join.prepend(element("i", "fa-solid fa-video"));
      join.querySelector("i").setAttribute("aria-hidden", "true");
      actions.appendChild(join);
    }
    if (appointment.can_reschedule) {
      const reschedule = element("button", "cx-btn cx-btn-secondary", "Reschedule");
      reschedule.type = "button";
      reschedule.prepend(element("i", "fa-regular fa-calendar"));
      reschedule.querySelector("i").setAttribute("aria-hidden", "true");
      reschedule.addEventListener("click", () => openReschedule(appointment));
      actions.appendChild(reschedule);
    }
    if (appointment.can_cancel) {
      const cancel = element("button", "cx-btn cx-btn-danger", "Cancel appointment");
      cancel.type = "button";
      cancel.prepend(element("i", "fa-solid fa-xmark"));
      cancel.querySelector("i").setAttribute("aria-hidden", "true");
      cancel.addEventListener("click", () => cancelAppointment(appointment, cancel, feedback));
      actions.appendChild(cancel);
    }
    if (
      Number(appointment.status) === 3 ||
      Number(appointment.status) === 4
    ) {
      const rebook = element("a", "cx-btn cx-btn-outline-primary", "Book this doctor again");
      rebook.href = page.dataset.bookingUrl + "?doctor=" + encodeURIComponent(appointment.doctor.id);
      rebook.prepend(element("i", "fa-solid fa-rotate-right"));
      rebook.querySelector("i").setAttribute("aria-hidden", "true");
      actions.appendChild(rebook);
    }
    if (Number(appointment.status) === 4 && appointment.prescription_id) {
      const prescription = element("a", "cx-btn cx-btn-primary", "View prescription");
      prescription.href = page.dataset.prescriptionUrl + "?prescription=" +
        encodeURIComponent(appointment.prescription_id);
      prescription.setAttribute("aria-label", "View prescription for " + appointment.doctor.name);
      prescription.prepend(element("i", "fa-solid fa-file-medical"));
      prescription.querySelector("i").setAttribute("aria-hidden", "true");
      actions.appendChild(prescription);
    }
    if (actions.childElementCount) card.appendChild(actions);
    return card;
  }

  function renderAppointments(appointments) {
    results.replaceChildren();
    appointments.forEach(appointment => results.appendChild(renderAppointment(appointment)));
    empty.hidden = appointments.length > 0;
    const emptyMessages = {
      upcoming: ["No upcoming appointments", "You’re all caught up. Book a visit whenever you need care."],
      completed: ["No completed appointments yet", "Completed visits will appear here."],
      cancelled: ["No cancelled appointments", "Any cancelled visits will appear here."]
    };
    emptyHeading.textContent = emptyMessages[state.tab][0];
    emptyCopy.textContent = emptyMessages[state.tab][1];
  }

  function renderTabCounts() {
    tabs.forEach(tab => {
      const badge = tab.querySelector("[data-tab-count]");
      const tabCount = state.counts[tab.dataset.tab];
      badge.hidden = state.filteredAppointment || tabCount === null;
      badge.textContent = badge.hidden ? "" : String(tabCount);
    });
  }

  function updateAppointmentSummary(count) {
    const label = state.tab;
    summary.textContent = state.filteredAppointment
      ? "Viewing " + count + (count === 1 ? " appointment" : " appointments")
      : count + " " + label + (count === 1 ? " appointment" : " appointments");
    if (!state.filteredAppointment) state.counts[state.tab] = count;
    renderTabCounts();
  }

  function updateStatusUrl(tab) {
    const url = new URL(window.location.href);
    url.searchParams.delete("appointment_id");
    url.hash = "";
    if (tab === "upcoming") url.searchParams.delete("status");
    else url.searchParams.set("status", tab);
    window.history.replaceState({}, "", url.pathname + url.search + url.hash);
  }

  async function loadAppointments(pageNumber) {
    state.page = pageNumber || 1;
    const requestId = ++state.requestId;
    loading.hidden = false;
    summary.textContent = "Loading your " + state.tab + " appointments…";
    error.hidden = true;
    empty.hidden = true;
    pagination.hidden = true;
    results.replaceChildren();
    const query = new URLSearchParams({ status: state.tab, page: String(state.page) });
    const appointmentId = new URLSearchParams(window.location.search).get("appointment_id");
    if (appointmentId) query.set("appointment_id", appointmentId);
    try {
      const data = await ui.api(page.dataset.listUrl + "?" + query.toString());
      if (!data || requestId !== state.requestId) return;
      const resultCount = Number(data.count) || 0;
      const pageCount = Math.max(1, Math.ceil(resultCount / 10));
      if (state.page > pageCount) {
        await loadAppointments(pageCount);
        return;
      }
      updateAppointmentSummary(resultCount);
      renderAppointments(data.results || []);
      if (window.location.hash) {
        window.requestAnimationFrame(() => {
          const target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
          if (target) target.scrollIntoView({ block: "start" });
        });
      }
      state.pages = pageCount;
      pagination.hidden = state.pages <= 1;
      document.getElementById("appointmentPageLabel").textContent =
        "Page " + state.page + " of " + state.pages;
      document.getElementById("previousAppointments").disabled = !data.previous;
      document.getElementById("nextAppointments").disabled = !data.next;
    } catch (requestError) {
      if (requestId === state.requestId) {
        summary.textContent = "Your " + state.tab + " appointments could not be loaded.";
        showError(requestError.message);
      }
    } finally {
      if (requestId === state.requestId) loading.hidden = true;
    }
  }

  async function cancelAppointment(appointment, button, feedback) {
    const confirmed = await ui["confirm"]({
      title: "Cancel appointment?",
      message: appointment.is_paid
        ? "Your cancellation will be recorded. Any refund will be handled by support."
        : "This will cancel the appointment and release its time slot.",
      confirmText: "Cancel appointment",
      danger: true
    });
    if (!confirmed) return;
    feedback.textContent = "";
    feedback.hidden = true;
    button.disabled = true;
    try {
      const data = await ui.api(
        page.dataset.actionBase + encodeURIComponent(appointment.id) + "/cancel/",
        { method: "POST", body: {} }
      );
      ui.toast.success(data.detail);
      state.counts = { upcoming: null, completed: null, cancelled: null };
      renderTabCounts();
      await loadAppointments(state.page);
    } catch (requestError) {
      button.disabled = false;
      feedback.textContent = requestError.message || "The appointment could not be cancelled. Please try again.";
      feedback.hidden = false;
    }
  }

  function openReschedule(appointment) {
    const body = element("div", "cx-appointment-reschedule");
    const dateLabel = element("label", "cx-field-label", "Choose a new date");
    dateLabel.htmlFor = "rescheduleDate";
    const dateInput = element("input", "cx-input");
    dateInput.id = "rescheduleDate";
    dateInput.type = "date";
    dateInput.min = page.dataset.today;
    dateInput.value = page.dataset.today;
    const slotLoading = element("p", "mt-3", "Loading available times…");
    slotLoading.setAttribute("role", "status");
    const slotError = element("p", "cx-alert is-danger mt-3");
    slotError.setAttribute("role", "alert");
    slotError.hidden = true;
    const slots = element("div", "cx-appointment-reschedule-slots");
    slots.setAttribute("role", "group");
    slots.setAttribute("aria-label", "Available appointment times");
    const noSlots = element("p", "cx-empty-state mt-3", "No available times for this date.");
    noSlots.hidden = true;
    const actionMessage = element("p", "cx-alert is-info mt-3");
    actionMessage.setAttribute("role", "status");
    actionMessage.hidden = true;
    body.append(dateLabel, dateInput, slotLoading, slotError, slots, noSlots, actionMessage);

    let selectedSlotId = null;
    let slotRequestId = 0;
    const modalId = "appointmentRescheduleModal";
    ui.modal.open({
      id: modalId,
      title: "Reschedule with " + appointment.doctor.name,
      content: body,
      actions: [
        { text: "Close", className: "cx-btn-secondary" },
        {
          text: "Reschedule appointment",
          className: "cx-btn-primary",
          close: false,
          handler: async () => {
            if (!selectedSlotId) return;
            const saveButton = document.querySelector("#" + modalId + " .cx-modal-footer .cx-btn-primary");
            if (saveButton) saveButton.disabled = true;
            actionMessage.hidden = true;
            try {
              const data = await ui.api(
                page.dataset.actionBase + encodeURIComponent(appointment.id) + "/reschedule/",
                { method: "POST", body: { availability_id: selectedSlotId } }
              );
              ui.modal.close(document.getElementById(modalId));
              ui.toast.success(data.detail);
              state.counts = { upcoming: null, completed: null, cancelled: null };
              renderTabCounts();
              await loadAppointments(state.page);
            } catch (requestError) {
              actionMessage.textContent = requestError.message;
              actionMessage.hidden = false;
              if (saveButton) saveButton.disabled = false;
              if (requestError.message) await loadSlots();
            }
          }
        }
      ]
    });
    const saveButton = document.querySelector("#" + modalId + " .cx-modal-footer .cx-btn-primary");
    if (saveButton) saveButton.disabled = true;

    async function loadSlots() {
      const requestId = ++slotRequestId;
      selectedSlotId = null;
      slots.replaceChildren();
      slotLoading.hidden = false;
      slotError.hidden = true;
      noSlots.hidden = true;
      if (saveButton) saveButton.disabled = true;
      const query = new URLSearchParams({
        doctor_id: appointment.doctor.id,
        date: dateInput.value
      });
      try {
        const data = await ui.api(page.dataset.slotsUrl + "?" + query.toString());
        if (requestId !== slotRequestId) return;
        const available = (data.results || []).filter(slot => slot.is_available);
        noSlots.hidden = available.length > 0;
        available.forEach(slot => {
          const timeLabel = formatTime(slot.start_time) +
            (slot.end_time ? " – " + formatTime(slot.end_time) : "");
          const button = element("button", "cx-btn cx-btn-secondary", timeLabel);
          button.type = "button";
          button.setAttribute("aria-pressed", "false");
          button.addEventListener("click", () => {
            selectedSlotId = slot.id;
            Array.from(slots.querySelectorAll("button")).forEach(item => {
              item.classList.remove("cx-btn-primary");
              item.classList.add("cx-btn-secondary");
              item.classList.remove("is-selected");
              item.setAttribute("aria-pressed", "false");
            });
            button.classList.remove("cx-btn-secondary");
            button.classList.add("cx-btn-primary");
            button.classList.add("is-selected");
            button.setAttribute("aria-pressed", "true");
            if (saveButton) saveButton.disabled = false;
          });
          slots.appendChild(button);
        });
      } catch (requestError) {
        if (requestId !== slotRequestId) return;
        slotError.textContent = requestError.message || "Available times could not be loaded.";
        slotError.hidden = false;
      } finally {
        if (requestId === slotRequestId) slotLoading.hidden = true;
      }
    }

    dateInput.addEventListener("change", loadSlots);
    loadSlots();
  }

  tabs.forEach(button => {
    const active = button.dataset.tab === state.tab;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
    button.addEventListener("click", () => {
      if (state.tab === button.dataset.tab) return;
      state.tab = button.dataset.tab;
      updateStatusUrl(state.tab);
      state.filteredAppointment = false;
      state.counts = { upcoming: null, completed: null, cancelled: null };
      renderTabCounts();
      tabs.forEach(tab => {
        const active = tab === button;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-pressed", String(active));
      });
      loadAppointments(1);
    });
  });
  document.getElementById("previousAppointments").addEventListener("click", () => {
    if (state.page > 1) loadAppointments(state.page - 1);
  });
  document.getElementById("nextAppointments").addEventListener("click", () => {
    if (state.page < state.pages) loadAppointments(state.page + 1);
  });

  loadAppointments(1);
})();
