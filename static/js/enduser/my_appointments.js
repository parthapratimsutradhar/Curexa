(function () {
  "use strict";

  const page = document.getElementById("myAppointments");
  if (!page) return;

  const ui = window.CurexaUI;
  const requestedStatus = new URLSearchParams(window.location.search).get("status");
  const initialTab = ["upcoming", "completed", "cancelled"].includes(requestedStatus)
    ? requestedStatus
    : "upcoming";
  const state = { tab: initialTab, page: 1, pages: 1, requestId: 0 };
  const loading = document.getElementById("appointmentLoading");
  const error = document.getElementById("appointmentError");
  const empty = document.getElementById("appointmentEmpty");
  const results = document.getElementById("appointmentResults");
  const pagination = document.getElementById("appointmentPagination");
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
    error.textContent = message || "Appointments could not be loaded.";
    error.hidden = false;
  }

  function renderAppointment(appointment) {
    const card = element("article", "cx-card p-4");
    card.id = "appointment-" + appointment.id;
    card.tabIndex = -1;
    const header = element("div", "d-flex flex-wrap justify-content-between align-items-start gap-2");
    const doctorDetails = element("div");
    const doctorName = element("h2", "h5 mb-1", appointment.doctor.name);
    const specialty = [appointment.doctor.specialization, appointment.doctor.department]
      .filter(Boolean)
      .join(" · ");
    doctorDetails.append(doctorName, element("p", "text-secondary mb-0", specialty || "General care"));
    const status = ui.appointmentStatus(appointment.status);
    header.append(doctorDetails, element("span", "cx-badge " + status.badgeClass, status.label));
    card.appendChild(header);

    const details = element("dl", "cx-cart-totals mt-3");
    const rows = [
      ["Date", formatDate(appointment.date)],
      ["Time", formatTime(appointment.start_time) + (appointment.end_time ? " – " + formatTime(appointment.end_time) : "")],
      ["Consultation fee", ui.formatINR(appointment.base_fee)]
    ];
    rows.forEach(([label, value]) => {
      const row = element("div");
      row.append(element("dt", "", label), element("dd", "", value));
      details.appendChild(row);
    });
    card.appendChild(details);

    if (appointment.notes) {
      card.appendChild(element("p", "mt-3 mb-0", appointment.notes));
    }

    const actions = element("div", "cx-toolbar mt-3 mb-0");
    if (appointment.join_url && Number(appointment.appointment_type) === 6) {
      const join = element("a", "cx-btn cx-btn-primary", "Join call");
      join.href = appointment.join_url;
      join.target = "_blank";
      join.rel = "noopener noreferrer";
      actions.appendChild(join);
    }
    if (appointment.can_reschedule) {
      const reschedule = element("button", "cx-btn cx-btn-secondary", "Reschedule");
      reschedule.type = "button";
      reschedule.addEventListener("click", () => openReschedule(appointment));
      actions.appendChild(reschedule);
    }
    if (appointment.can_cancel) {
      const cancel = element("button", "cx-btn cx-btn-danger", "Cancel appointment");
      cancel.type = "button";
      cancel.addEventListener("click", () => cancelAppointment(appointment, cancel));
      actions.appendChild(cancel);
    }
    if (
      Number(appointment.status) === 3 ||
      Number(appointment.status) === 4
    ) {
      const rebook = element("a", "cx-btn cx-btn-outline-primary", "Book this doctor again");
      rebook.href = page.dataset.bookingUrl + "?doctor=" + encodeURIComponent(appointment.doctor.id);
      actions.appendChild(rebook);
    }
    if (appointment.prescription_id) {
      const prescription = element("a", "cx-btn cx-btn-secondary", "View prescription");
      prescription.href = page.dataset.prescriptionUrl + "?prescription=" +
        encodeURIComponent(appointment.prescription_id);
      actions.appendChild(prescription);
    }
    if (actions.childElementCount) card.appendChild(actions);
    return card;
  }

  function renderAppointments(appointments) {
    results.replaceChildren();
    appointments.forEach(appointment => results.appendChild(renderAppointment(appointment)));
    empty.hidden = appointments.length > 0;
  }

  async function loadAppointments(pageNumber) {
    state.page = pageNumber || 1;
    const requestId = ++state.requestId;
    loading.hidden = false;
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
      renderAppointments(data.results || []);
      if (window.location.hash) {
        window.requestAnimationFrame(() => {
          const target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
          if (target) target.scrollIntoView({ block: "start" });
        });
      }
      state.pages = data.count ? Math.max(1, Math.ceil(data.count / 10)) : 1;
      pagination.hidden = state.pages <= 1;
      document.getElementById("appointmentPageLabel").textContent =
        "Page " + state.page + " of " + state.pages;
      document.getElementById("previousAppointments").disabled = !data.previous;
      document.getElementById("nextAppointments").disabled = !data.next;
    } catch (requestError) {
      if (requestId === state.requestId) showError(requestError.message);
    } finally {
      if (requestId === state.requestId) loading.hidden = true;
    }
  }

  async function cancelAppointment(appointment, button) {
    const confirmed = await ui["confirm"]({
      title: "Cancel appointment?",
      message: appointment.is_paid
        ? "Your cancellation will be recorded. Any refund will be handled by support."
        : "This will cancel the appointment and release its time slot.",
      confirmText: "Cancel appointment",
      danger: true
    });
    if (!confirmed) return;
    button.disabled = true;
    try {
      const data = await ui.api(
        page.dataset.actionBase + encodeURIComponent(appointment.id) + "/cancel/",
        { method: "POST", body: {} }
      );
      ui.toast.success(data.detail);
      await loadAppointments(state.page);
    } catch (requestError) {
      button.disabled = false;
    }
  }

  function openReschedule(appointment) {
    const body = element("div");
    const dateLabel = element("label", "cx-field-label", "Choose a new date");
    dateLabel.htmlFor = "rescheduleDate";
    const dateInput = element("input", "cx-form-control");
    dateInput.id = "rescheduleDate";
    dateInput.type = "date";
    dateInput.min = page.dataset.today;
    dateInput.value = page.dataset.today;
    const slotLoading = element("p", "mt-3", "Loading available times…");
    slotLoading.setAttribute("role", "status");
    const slotError = element("p", "cx-alert is-danger mt-3");
    slotError.setAttribute("role", "alert");
    slotError.hidden = true;
    const slots = element("div", "cx-toolbar mt-3 mb-0");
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
          const button = element("button", "cx-btn cx-btn-secondary", formatTime(slot.start_time));
          button.type = "button";
          button.setAttribute("aria-pressed", "false");
          button.addEventListener("click", () => {
            selectedSlotId = slot.id;
            Array.from(slots.querySelectorAll("button")).forEach(item => {
              item.classList.remove("cx-btn-primary");
              item.classList.add("cx-btn-secondary");
              item.setAttribute("aria-pressed", "false");
            });
            button.classList.remove("cx-btn-secondary");
            button.classList.add("cx-btn-primary");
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
    button.classList.toggle("cx-btn-primary", active);
    button.classList.toggle("cx-btn-secondary", !active);
    button.setAttribute("aria-pressed", String(active));
    button.addEventListener("click", () => {
      state.tab = button.dataset.tab;
      tabs.forEach(tab => {
        const active = tab === button;
        tab.classList.toggle("cx-btn-primary", active);
        tab.classList.toggle("cx-btn-secondary", !active);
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
