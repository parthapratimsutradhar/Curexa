(function () {
  "use strict";

  const page = document.getElementById("prescriptionsPage");
  if (!page) return;

  const ui = window.CurexaUI;
  const doctorTab = document.getElementById("doctorTab");
  const uploadTab = document.getElementById("uploadTab");
  const panel = document.getElementById("prescriptionPanel");
  const filters = document.getElementById("prescriptionFilters");
  const search = document.getElementById("prescriptionSearch");
  const dateFrom = document.getElementById("prescriptionDateFrom");
  const dateTo = document.getElementById("prescriptionDateTo");
  const clearFilters = document.getElementById("clearPrescriptionFilters");
  const uploadControls = document.getElementById("uploadControls");
  const uploadForm = document.getElementById("prescriptionUploadForm");
  const uploadFile = document.getElementById("prescriptionFile");
  const uploadButton = uploadForm.querySelector('button[type="submit"]');
  const uploadStatus = document.getElementById("uploadStatus");
  const extractionReview = document.getElementById("prescriptionExtractionReview");
  const extractionText = document.getElementById("prescriptionExtractionText");
  const extractionSave = document.getElementById("prescriptionExtractionSave");
  const selectedFile = document.getElementById("prescriptionSelectedFile");
  const loading = document.getElementById("prescriptionLoading");
  const error = document.getElementById("prescriptionError");
  const errorText = document.getElementById("prescriptionErrorText");
  const empty = document.getElementById("prescriptionEmpty");
  const resultSummary = document.getElementById("prescriptionResultSummary");
  const results = document.getElementById("prescriptionResults");
  const pagination = document.getElementById("prescriptionPagination");
  const state = {
    tab: "doctors",
    page: 1,
    pages: 1,
    uploads: [],
    requestedPrescriptionId: new URLSearchParams(window.location.search).get("prescription"),
    openedRequestedPrescription: false,
    requestId: 0
  };
  const dateSentinel = "00000000-0000-0000-0000-000000000000";
  let searchTimer;
  let pickerWidgets = [];
  let extractionUploadId = null;
  let extractionItemId = null;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function localDateISO(date) {
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, "0"),
      String(date.getDate()).padStart(2, "0")
    ].join("-");
  }

  function parseISODate(value) {
    const parts = value.split("-").map(Number);
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  }

  function formatPickerDate(value, options) {
    return new Intl.DateTimeFormat("en-IN", Object.assign({
      day: "2-digit",
      month: "short",
      year: "numeric",
      timeZone: "UTC"
    }, options || {})).format(parseISODate(value));
  }

  function syncPickerLabels() {
    pickerWidgets.forEach(widget => {
      const input = widget.querySelector(".cx-prescription-date-value");
      const label = widget.querySelector("[data-date-label]");
      const trigger = widget.querySelector(".cx-prescription-date-trigger");
      label.textContent = input.value ? formatPickerDate(input.value) : "Select date";
      trigger.classList.toggle("has-value", Boolean(input.value));
    });
  }

  function closeDatePicker(widget, returnFocus) {
    const popover = widget.querySelector(".cx-calendar-popover");
    popover.hidden = true;
    widget.querySelector(".cx-prescription-date-trigger").setAttribute("aria-expanded", "false");
    if (returnFocus) widget.querySelector(".cx-prescription-date-trigger").focus();
  }

  function closeOpenDatePickers(except) {
    pickerWidgets.forEach(widget => {
      if (widget !== except && !widget.querySelector(".cx-calendar-popover").hidden) {
        closeDatePicker(widget, false);
      }
    });
  }

  function syncDateRange(changedInput) {
    if (dateFrom.value && dateTo.value && dateFrom.value > dateTo.value) {
      if (changedInput === dateFrom) dateTo.value = dateFrom.value;
      else dateFrom.value = dateTo.value;
    }
    syncPickerLabels();
  }

  function initDatePicker(widget) {
    const input = widget.querySelector(".cx-prescription-date-value");
    const trigger = widget.querySelector(".cx-prescription-date-trigger");
    const popover = widget.querySelector(".cx-calendar-popover");
    const heading = widget.querySelector("[data-calendar-heading]");
    const grid = widget.querySelector("[data-calendar-grid]");
    const todayISO = localDateISO(new Date());
    let visibleMonth = parseISODate(input.value || todayISO);

    function isDateDisabled(value) {
      if (input === dateFrom && dateTo.value && value > dateTo.value) return true;
      if (input === dateTo && dateFrom.value && value < dateFrom.value) return true;
      return false;
    }

    function focusDate(value) {
      const dayButton = Array.from(grid.querySelectorAll("[data-calendar-date]"))
        .find(button => button.dataset.calendarDate === value && !button.disabled);
      if (dayButton) dayButton.focus();
    }

    function renderCalendar(focusValue) {
      const year = visibleMonth.getUTCFullYear();
      const month = visibleMonth.getUTCMonth();
      const monthStart = new Date(Date.UTC(year, month, 1));
      const daysInMonth = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
      const leadingDays = (monthStart.getUTCDay() + 6) % 7;
      heading.textContent = new Intl.DateTimeFormat("en-IN", {
        month: "long",
        year: "numeric",
        timeZone: "UTC"
      }).format(monthStart);
      grid.replaceChildren();

      for (let blank = 0; blank < leadingDays; blank += 1) {
        const spacer = element("span", "cx-calendar-spacer");
        spacer.setAttribute("aria-hidden", "true");
        grid.appendChild(spacer);
      }
      for (let day = 1; day <= daysInMonth; day += 1) {
        const value = [
          year,
          String(month + 1).padStart(2, "0"),
          String(day).padStart(2, "0")
        ].join("-");
        const button = element("button", "cx-calendar-day", String(day));
        button.type = "button";
        button.dataset.calendarDate = value;
        button.setAttribute("aria-label", formatPickerDate(value, { weekday: "long" }));
        button.setAttribute("aria-pressed", String(value === input.value));
        button.tabIndex = -1;
        button.disabled = isDateDisabled(value);
        if (value === input.value) button.classList.add("is-selected");
        if (value === todayISO) {
          button.classList.add("is-today");
          button.setAttribute("aria-current", "date");
        }
        button.addEventListener("click", () => {
          input.value = value;
          syncDateRange(input);
          closeDatePicker(widget, true);
        });
        button.addEventListener("keydown", event => {
          const movements = {
            ArrowLeft: -1,
            ArrowRight: 1,
            ArrowUp: -7,
            ArrowDown: 7
          };
          if (Object.prototype.hasOwnProperty.call(movements, event.key)) {
            event.preventDefault();
            const target = parseISODate(value);
            target.setUTCDate(target.getUTCDate() + movements[event.key]);
            const nextValue = [
              target.getUTCFullYear(),
              String(target.getUTCMonth() + 1).padStart(2, "0"),
              String(target.getUTCDate()).padStart(2, "0")
            ].join("-");
            if (isDateDisabled(nextValue)) return;
            visibleMonth = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), 1));
            renderCalendar(nextValue);
          } else if (event.key === "PageUp" || event.key === "PageDown") {
            event.preventDefault();
            const targetMonth = new Date(Date.UTC(year, month + (event.key === "PageUp" ? -1 : 1), 1));
            const targetDay = Math.min(
              parseISODate(value).getUTCDate(),
              new Date(Date.UTC(targetMonth.getUTCFullYear(), targetMonth.getUTCMonth() + 1, 0)).getUTCDate()
            );
            visibleMonth = targetMonth;
            renderCalendar([
              targetMonth.getUTCFullYear(),
              String(targetMonth.getUTCMonth() + 1).padStart(2, "0"),
              String(targetDay).padStart(2, "0")
            ].join("-"));
          }
        });
        grid.appendChild(button);
      }
      const dayButtons = Array.from(grid.querySelectorAll("[data-calendar-date]"));
      const preferredButton = dayButtons.find(button =>
        button.dataset.calendarDate === (focusValue || input.value || todayISO) && !button.disabled
      );
      const activeButton = preferredButton || dayButtons.find(button => !button.disabled);
      if (activeButton) activeButton.tabIndex = 0;
      if (focusValue && activeButton) activeButton.focus();
      widget.querySelector("[data-calendar-today]").disabled = isDateDisabled(todayISO);
    }

    function openCalendar() {
      closeOpenDatePickers(widget);
      visibleMonth = parseISODate(input.value || todayISO);
      popover.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      renderCalendar();
      focusDate(input.value || todayISO);
      if (!grid.contains(document.activeElement)) {
        const firstAvailable = grid.querySelector("[data-calendar-date]:not(:disabled)");
        if (firstAvailable) firstAvailable.focus();
      }
    }

    trigger.addEventListener("click", () => {
      if (popover.hidden) openCalendar();
      else closeDatePicker(widget);
    });
    widget.querySelector("[data-calendar-prev]").addEventListener("click", () => {
      visibleMonth = new Date(Date.UTC(visibleMonth.getUTCFullYear(), visibleMonth.getUTCMonth() - 1, 1));
      renderCalendar();
    });
    widget.querySelector("[data-calendar-next]").addEventListener("click", () => {
      visibleMonth = new Date(Date.UTC(visibleMonth.getUTCFullYear(), visibleMonth.getUTCMonth() + 1, 1));
      renderCalendar();
    });
    widget.querySelector("[data-calendar-today]").addEventListener("click", () => {
      if (isDateDisabled(todayISO)) return;
      input.value = todayISO;
      syncDateRange(input);
      closeDatePicker(widget, true);
    });
    widget.querySelector("[data-calendar-clear]").addEventListener("click", () => {
      input.value = "";
      syncPickerLabels();
      closeDatePicker(widget, true);
    });
  }

  function updateTabs() {
    const doctorsSelected = state.tab === "doctors";
    doctorTab.className = "cx-btn " + (doctorsSelected ? "cx-btn-primary" : "cx-btn-secondary");
    uploadTab.className = "cx-btn " + (!doctorsSelected ? "cx-btn-primary" : "cx-btn-secondary");
    doctorTab.setAttribute("aria-selected", String(doctorsSelected));
    uploadTab.setAttribute("aria-selected", String(!doctorsSelected));
    doctorTab.tabIndex = doctorsSelected ? 0 : -1;
    uploadTab.tabIndex = doctorsSelected ? -1 : 0;
    filters.hidden = !doctorsSelected;
    uploadControls.hidden = doctorsSelected;
    panel.setAttribute("aria-labelledby", doctorsSelected ? "doctorTab" : "uploadTab");
    pagination.hidden = doctorsSelected ? state.pages <= 1 : true;
  }

  function activateTab(tab) {
    window.clearTimeout(searchTimer);
    state.tab = tab;
    state.page = 1;
    updateTabs();
    loadPrescriptions();
  }

  function renderEmpty() {
    empty.hidden = false;
    const isUpload = state.tab === "uploads";
    document.getElementById("prescriptionEmptyTitle").textContent =
      isUpload ? "No uploads yet" : "No prescriptions from your doctors";
    document.getElementById("prescriptionEmptyText").textContent = isUpload
      ? "Upload a PDF or image of a prescription to keep it with your health records."
      : (search.value.trim() || dateFrom.value || dateTo.value)
        ? "Try changing or clearing your filters to see more prescriptions."
        : "Prescriptions issued during your appointments will appear here.";
    const action = document.getElementById("prescriptionEmptyAction");
    action.hidden = isUpload;
  }

  function prescriptionMeta(iconClass, label, value) {
    const item = element("div", "cx-prescription-meta-item");
    const icon = element("span", "cx-prescription-meta-icon");
    const iconElement = element("i", iconClass);
    iconElement.setAttribute("aria-hidden", "true");
    icon.appendChild(iconElement);
    const content = element("div", "cx-prescription-meta-copy");
    content.append(
      element("span", "cx-prescription-meta-label", label),
      element("strong", "cx-prescription-meta-value", value)
    );
    item.append(icon, content);
    return item;
  }

  function setLoading(isLoading) {
    loading.hidden = !isLoading;
    loading.setAttribute("aria-busy", String(isLoading));
    if (isLoading) {
      error.hidden = true;
      empty.hidden = true;
      resultSummary.hidden = true;
      pagination.hidden = true;
      results.replaceChildren();
    }
  }

  function showError(message) {
    errorText.textContent = message || "Prescriptions could not be loaded.";
    error.hidden = false;
  }

  function renderDoctorPrescription(prescription) {
    const card = element("article", "cx-card cx-prescription-card");
    const header = element("div", "cx-prescription-card-header");
    const provider = element("div", "cx-prescription-provider");
    const providerIcon = element("span", "cx-prescription-provider-icon");
    const doctorIcon = element("i", "fa-solid fa-user-doctor");
    doctorIcon.setAttribute("aria-hidden", "true");
    providerIcon.appendChild(doctorIcon);
    const identity = element("div", "cx-prescription-provider-copy");
    identity.append(
      element("h2", "cx-prescription-doctor-name", prescription.doctor || "Doctor"),
      element("p", "cx-prescription-appointment-date", "Appointment · " + ui.formatDate(prescription.date))
    );
    provider.append(providerIcon, identity);
    const issued = element("span", "cx-prescription-issued", "Issued " + ui.formatDate(prescription.issue_date));
    header.append(provider, issued);
    card.appendChild(header);

    const metadata = element("div", "cx-prescription-metadata");
    metadata.appendChild(prescriptionMeta(
      "fa-regular fa-calendar",
      "Appointment date",
      ui.formatDate(prescription.date)
    ));
    if (prescription.valid_until) {
      metadata.appendChild(prescriptionMeta(
        "fa-regular fa-hourglass-half",
        "Valid until",
        ui.formatDate(prescription.valid_until)
      ));
    } else {
      metadata.appendChild(prescriptionMeta(
        "fa-solid fa-triangle-exclamation",
        "Validity",
        "Not recorded"
      ));
    }
    const medicineCount = Number(prescription.item_count) || 0;
    metadata.appendChild(prescriptionMeta(
      "fa-solid fa-pills",
      "Medicines",
      medicineCount === 1 ? "1 medicine" : medicineCount + " medicines"
    ));
    card.appendChild(metadata);

    if (prescription.notes) {
      const notes = element("div", "cx-prescription-notes");
      const notesHeading = element("span", "cx-prescription-notes-label", "Doctor's notes");
      const notesText = element("p", "cx-prescription-notes-copy", prescription.notes);
      notes.append(notesHeading, notesText);
      card.appendChild(notes);
    }
    if (!prescription.valid_until) {
      card.appendChild(element(
        "p",
        "cx-alert is-warning cx-prescription-validity-warning",
        "No validity date is recorded; this prescription cannot be used for checkout."
      ));
    }

    const actions = element("div", "cx-prescription-card-actions");
    const detail = element("button", "cx-btn cx-btn-primary cx-prescription-view-button", "View details");
    detail.type = "button";
    const detailIcon = element("i", "fa-solid fa-eye");
    detailIcon.setAttribute("aria-hidden", "true");
    detail.prepend(detailIcon);
    detail.addEventListener("click", () => openPrescription(prescription));
    actions.appendChild(detail);
    if (prescription.appointment_url) {
      const appointmentLink = element("a", "cx-btn cx-btn-secondary cx-prescription-appointment-link", "View appointment");
      const appointmentIcon = element("i", "fa-regular fa-calendar-check");
      appointmentIcon.setAttribute("aria-hidden", "true");
      appointmentLink.prepend(appointmentIcon);
      appointmentLink.href = prescription.appointment_url;
      actions.appendChild(appointmentLink);
    }
    card.appendChild(actions);
    return card;
  }

  function renderUpload(upload) {
    const card = element("article", "cx-card p-4 d-flex flex-wrap justify-content-between align-items-center gap-3");
    const info = element("div");
    info.append(
      element("h2", "h6 mb-1", "Uploaded prescription"),
      element("p", "text-secondary mb-0", ui.formatDate(upload.uploaded_at) + " · " + String(upload.status || "available").toLowerCase())
    );
    const actions = element("div", "cx-toolbar mb-0");
    const view = element("a", "cx-btn cx-btn-secondary", "View file");
    view.href = page.dataset.uploadApiUrl + encodeURIComponent(upload.id) + "/file/";
    view.target = "_blank";
    view.rel = "noopener";
    const remove = element("button", "cx-btn cx-btn-danger", "Delete");
    remove.type = "button";
    remove.addEventListener("click", () => deleteUpload(upload));
    actions.append(view, remove);
    card.append(info, actions);
    return card;
  }

  function updatePageControls(data) {
    state.pages = data.count ? Math.max(1, Math.ceil(data.count / 10)) : 1;
    pagination.hidden = state.tab !== "doctors" || state.pages <= 1;
    document.getElementById("prescriptionPageLabel").textContent =
      "Page " + state.page + " of " + state.pages;
    document.getElementById("previousPrescriptions").disabled = !data.previous;
    document.getElementById("nextPrescriptions").disabled = !data.next;
  }

  async function loadPrescriptions() {
    const requestId = ++state.requestId;
    setLoading(true);
    try {
      if (state.tab === "uploads") {
        const uploads = await ui.api(page.dataset.uploadApiUrl);
        if (requestId !== state.requestId) return;
        state.uploads = Array.isArray(uploads) ? uploads : [];
        results.replaceChildren(...state.uploads.map(renderUpload));
        empty.hidden = state.uploads.length > 0;
        if (!state.uploads.length) renderEmpty();
        resultSummary.textContent = state.uploads.length === 1
          ? "1 uploaded prescription"
          : state.uploads.length + " uploaded prescriptions";
        resultSummary.hidden = false;
        return;
      }

      const params = new URLSearchParams({
        page: String(state.page),
        page_size: "10",
        search: search.value.trim()
      });
      if (dateFrom.value) params.set("date_from", dateFrom.value);
      if (dateTo.value) params.set("date_to", dateTo.value);
      const data = await ui.api(page.dataset.doctorApiUrl + "?" + params.toString());
      if (requestId !== state.requestId) return;
      const prescriptions = data.results || [];
      results.replaceChildren(...prescriptions.map(renderDoctorPrescription));
      if (state.requestedPrescriptionId && !state.openedRequestedPrescription) {
        state.openedRequestedPrescription = true;
        openPrescription({ id: state.requestedPrescriptionId });
      }
      empty.hidden = prescriptions.length > 0;
      if (!prescriptions.length) renderEmpty();
      updatePageControls(data);
      resultSummary.textContent = data.count === 1
        ? "1 prescription"
        : (data.count || 0) + " prescriptions";
      resultSummary.hidden = false;
    } catch (requestError) {
      if (requestId === state.requestId) showError(requestError.message);
    } finally {
      if (requestId === state.requestId) {
        loading.hidden = true;
        loading.setAttribute("aria-busy", "false");
      }
    }
  }

  function formatList(items, emptyText) {
    const list = element("ul", "mb-0");
    if (!items.length) {
      list.appendChild(element("li", "", emptyText));
      return list;
    }
    items.forEach(item => {
      const label = typeof item === "string" ? item : item.name || item.medicine_name || "Medicine";
      list.appendChild(element("li", "", label));
    });
    return list;
  }

  function showOrderResults(data) {
    const body = element("div", "cx-prescription-order-results");
    [
      ["Added to your cart", data.added || [], "No medicines were added."],
      ["Out of stock", data.out_of_stock || [], "None."],
      ["Unavailable", data.unavailable || [], "None."],
      ["Needs confirmation", data.needs_confirmation || [], "None."],
      ["Not found", data.unmatched || [], "None."]
    ].forEach(([heading, items, emptyText]) => {
      body.append(element("h3", "h6 mt-3", heading), formatList(items, emptyText));
    });
    if (data.cart) ui.updateCartBadge(data.cart);
    const cartLink = element("a", "cx-btn cx-btn-primary mt-3", "View cart");
    cartLink.href = page.dataset.cartUrl;
    body.appendChild(cartLink);
    ui.modal.open({
      id: "prescriptionOrderResults",
      title: "Medicine order results",
      content: body,
      actions: []
    });
  }

  async function orderMedicines(prescription, button, statusNode) {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    statusNode.className = "cx-prescription-order-status";
    statusNode.textContent = "Adding prescription medicines to your cart…";
    statusNode.hidden = false;
    try {
      const response = await ui.api(
        page.dataset.doctorApiUrl + encodeURIComponent(prescription.id) + "/order-medicines/",
        { method: "POST", body: {}, suppressToast: true }
      );
      ui.modal.close(document.getElementById("prescriptionDetailModal"));
      showOrderResults(response);
    } catch (requestError) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      statusNode.className = "cx-prescription-order-status is-error";
      statusNode.textContent = requestError.message || "The medicines could not be added. Please try again.";
    }
  }

  async function openPrescription(summary) {
    try {
      const detail = await ui.api(page.dataset.doctorApiUrl + encodeURIComponent(summary.id) + "/");
      const body = element("div", "cx-prescription-detail");
      const medicines = Array.isArray(detail.items) ? detail.items : [];
      const today = localDateISO(new Date());
      const isExpired = Boolean(detail.valid_until && detail.valid_until < today);
      const overview = element("div", "cx-prescription-detail-overview");
      const doctorIcon = element("span", "cx-prescription-detail-doctor-icon");
      const icon = element("i", "fa-solid fa-user-doctor");
      icon.setAttribute("aria-hidden", "true");
      doctorIcon.appendChild(icon);
      const doctorInfo = element("div", "cx-prescription-detail-doctor-copy");
      doctorInfo.append(
        element("h3", "cx-prescription-detail-doctor", "Dr. " + (detail.doctor || "Your doctor")),
        element("p", "cx-prescription-detail-issued", "Issued " + ui.formatDate(detail.issue_date))
      );
      const validity = element(
        "span",
        "cx-prescription-detail-validity" + (isExpired ? " is-expired" : ""),
        detail.valid_until
          ? (isExpired ? "Expired" : "Valid until " + ui.formatDate(detail.valid_until))
          : "Validity not recorded"
      );
      overview.append(doctorIcon, doctorInfo, validity);
      body.appendChild(overview);

      const appointmentDate = element("div", "cx-prescription-detail-appointment");
      const appointmentIcon = element("i", "fa-regular fa-calendar-check");
      appointmentIcon.setAttribute("aria-hidden", "true");
      appointmentDate.append(
        appointmentIcon,
        element("span", "", "Appointment · " + ui.formatDate(detail.date))
      );
      body.appendChild(appointmentDate);

      const notes = element("section", "cx-prescription-detail-notes");
      notes.append(
        element("h3", "", "Doctor's notes"),
        element("p", "", detail.notes || "No doctor notes recorded.")
      );
      body.appendChild(notes);

      const medicineSection = element("section", "cx-prescription-detail-medicines");
      const medicineHeading = element("div", "cx-prescription-detail-section-heading");
      medicineHeading.append(
        element("h3", "", "Prescribed medicines"),
        element("span", "cx-prescription-detail-count", String(medicines.length))
      );
      medicineSection.appendChild(medicineHeading);
      if (medicines.length) {
        const medicineList = element("div", "cx-prescription-detail-list");
        medicines.forEach(item => {
          const medicineCard = element("article", "cx-prescription-detail-medicine");
          const medicineHeader = element("div", "cx-prescription-detail-medicine-header");
          medicineHeader.append(
            element("h4", "", item.name || "Medicine"),
            element("span", "cx-prescription-detail-quantity", "Quantity · " + (item.quantity || 0))
          );
          const fields = element("dl", "cx-prescription-detail-fields");
          [
            ["Dosage / frequency", [item.dosage, item.frequency].filter(Boolean).join(" · ") || "Not specified"],
            ["Duration", item.duration || "Not specified"],
            ["Instructions", item.instructions || "None"]
          ].forEach(([label, value]) => {
            const field = element("div", "cx-prescription-detail-field");
            field.append(element("dt", "", label), element("dd", "", value));
            fields.appendChild(field);
          });
          medicineCard.append(medicineHeader, fields);
          medicineList.appendChild(medicineCard);
        });
        medicineSection.appendChild(medicineList);
      } else {
        const emptyMedicines = element("p", "cx-prescription-detail-empty", "No medicines are listed on this prescription.");
        medicineSection.appendChild(emptyMedicines);
      }
      body.appendChild(medicineSection);

      const orderStatus = element("p", "cx-prescription-order-status");
      orderStatus.setAttribute("role", "status");
      orderStatus.setAttribute("aria-live", "polite");
      orderStatus.hidden = true;
      body.appendChild(orderStatus);

      const actions = element("div", "cx-prescription-detail-actions");
      const pdfUrl = page.dataset.pdfUrlTemplate.replace(dateSentinel, encodeURIComponent(detail.id));
      const download = element("a", "cx-btn cx-btn-secondary", "Download PDF");
      const downloadIcon = element("i", "fa-solid fa-file-arrow-down");
      downloadIcon.setAttribute("aria-hidden", "true");
      download.prepend(downloadIcon);
      download.href = pdfUrl;
      const order = element("button", "cx-btn cx-btn-primary", "Order medicines");
      order.classList.add("cx-prescription-order-button");
      const orderIcon = element("i", "fa-solid fa-cart-plus");
      orderIcon.setAttribute("aria-hidden", "true");
      order.prepend(orderIcon);
      order.type = "button";
      order.disabled = medicines.length === 0;
      order.title = medicines.length ? "" : "There are no medicines to order.";
      order.addEventListener("click", () => orderMedicines(detail, order, orderStatus));
      actions.append(order, download);
      if (detail.appointment_url) {
        const appointment = element("a", "cx-btn cx-btn-secondary", "View appointment");
        const appointmentLinkIcon = element("i", "fa-regular fa-calendar");
        appointmentLinkIcon.setAttribute("aria-hidden", "true");
        appointment.prepend(appointmentLinkIcon);
        appointment.href = detail.appointment_url;
        actions.appendChild(appointment);
      }
      body.appendChild(actions);
      ui.modal.open({
        id: "prescriptionDetailModal",
        title: "Prescription details",
        size: "lg",
        content: body,
        actions: []
      });
    } catch (requestError) {
      showError(requestError.message);
    }
  }

  async function deleteUpload(upload) {
    const confirmed = await ui["confirm"]({
      title: "Delete uploaded prescription?",
      message: "The private file will be permanently deleted.",
      confirmText: "Delete",
      danger: true
    });
    if (!confirmed) return;
    try {
      await ui.api(page.dataset.uploadApiUrl + encodeURIComponent(upload.id) + "/", { method: "DELETE" });
      ui.toast.success("Prescription upload deleted.");
      await loadPrescriptions();
    } catch (requestError) {
      showError(requestError.message);
    }
  }

  extractionSave.addEventListener("click", async () => {
    if (!extractionUploadId || !extractionItemId) {
      uploadStatus.textContent = "No extracted medicine item is available to correct.";
      return;
    }
    let corrected;
    try {
      corrected = JSON.parse(extractionText.value);
    } catch (error) {
      uploadStatus.textContent = "Enter valid JSON for the corrected extracted fields.";
      return;
    }
    try {
      await ui.api(
        `${page.dataset.recognitionApiUrl}${extractionUploadId}/items/${extractionItemId}/`,
        { method: "PATCH", body: JSON.stringify({ corrected }) },
      );
      uploadStatus.textContent = "Correction saved. The clinician must verify the prescription.";
    } catch (requestError) {
      uploadStatus.textContent = requestError.message || "Correction could not be saved.";
    }
  });

  uploadForm.addEventListener("submit", async event => {
    event.preventDefault();
    const file = uploadFile.files[0];
    if (!file) return;
    const allowed = ["application/pdf", "image/jpeg", "image/png"];
    const extension = file.name.split(".").pop().toLowerCase();
    const allowedExtension = ["pdf", "jpg", "jpeg", "png"].includes(extension);
    if (!allowedExtension || (file.type && !allowed.includes(file.type)) || file.size > 15 * 1024 * 1024) {
      uploadStatus.textContent = "Choose a PDF, JPG or PNG file no larger than 15 MB.";
      return;
    }
    uploadButton.disabled = true;
    uploadStatus.textContent = "Uploading prescription…";
    const formData = new FormData();
    formData.append("file", file);
    try {
      const upload = await ui.api(page.dataset.uploadApiUrl, { method: "POST", formData });
      uploadForm.reset();
      selectedFile.textContent = "No file selected";
      uploadStatus.textContent = "Prescription uploaded. Processing local recognition…";
      try {
        await ui.api(`${page.dataset.recognitionApiUrl}${upload.id}/process/`, { method: "POST" });
        uploadStatus.textContent = "Processing recognition. The original remains available for manual review.";
        extractionUploadId = upload.id;
        let job = null;
        for (let attempt = 0; attempt < 20; attempt += 1) {
          job = await ui.api(`${page.dataset.recognitionApiUrl}${upload.id}/status/`);
          if (job.status === "SUCCEEDED" || job.status === "FAILED" || job.status === "CANCELLED") break;
          await new Promise(resolve => setTimeout(resolve, 1000));
        }
        if (job && job.status === "SUCCEEDED") {
          const extraction = await ui.api(`${page.dataset.recognitionApiUrl}${upload.id}/extraction/`);
          const firstItem = extraction.items[0];
          extractionItemId = firstItem ? firstItem.id : null;
          extractionText.value = JSON.stringify(firstItem ? (firstItem.corrected || firstItem.extracted) : {}, null, 2);
          extractionReview.hidden = false;
          uploadStatus.textContent = "Recognition complete. Review and correct uncertain fields before clinician verification.";
        } else if (job) {
          uploadStatus.textContent = `Recognition did not complete successfully: ${job.error_code || job.status}.`;
        }
      } catch (recognitionError) {
        uploadStatus.textContent = "Uploaded successfully, but recognition could not be queued.";
      }
      await loadPrescriptions();
    } catch (requestError) {
      uploadStatus.textContent = requestError.message || "Prescription upload failed.";
    } finally {
      uploadButton.disabled = false;
    }
  });
  uploadFile.addEventListener("change", () => {
    selectedFile.textContent = uploadFile.files[0] ? uploadFile.files[0].name : "No file selected";
    uploadStatus.textContent = "";
  });

  doctorTab.addEventListener("click", () => activateTab("doctors"));
  uploadTab.addEventListener("click", () => activateTab("uploads"));
  [doctorTab, uploadTab].forEach((tab, index, tabs) => {
    tab.addEventListener("keydown", event => {
      let nextIndex;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % tabs.length;
      if (event.key === "ArrowLeft") nextIndex = (index + tabs.length - 1) % tabs.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = tabs.length - 1;
      if (nextIndex === undefined) return;
      event.preventDefault();
      tabs[nextIndex].focus();
      tabs[nextIndex].click();
    });
  });
  filters.addEventListener("submit", event => {
    event.preventDefault();
    if (dateFrom.value && dateTo.value && dateFrom.value > dateTo.value) {
      showError("The start date must be on or before the end date.");
      return;
    }
    state.page = 1;
    loadPrescriptions();
  });
  clearFilters.addEventListener("click", () => {
    window.clearTimeout(searchTimer);
    filters.reset();
    syncPickerLabels();
    state.page = 1;
    loadPrescriptions();
    search.focus();
  });
  search.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      state.page = 1;
      loadPrescriptions();
    }, 350);
  });
  document.getElementById("retryPrescriptions").addEventListener("click", loadPrescriptions);
  document.getElementById("previousPrescriptions").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadPrescriptions();
    }
  });
  document.getElementById("nextPrescriptions").addEventListener("click", () => {
    if (state.page < state.pages) {
      state.page += 1;
      loadPrescriptions();
    }
  });

  pickerWidgets = Array.from(filters.querySelectorAll("[data-date-picker]"));
  pickerWidgets.forEach(initDatePicker);
  syncPickerLabels();
  document.addEventListener("pointerdown", event => {
    pickerWidgets.forEach(widget => {
      if (!widget.contains(event.target)) closeDatePicker(widget, false);
    });
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    const openWidget = pickerWidgets.find(widget =>
      !widget.querySelector(".cx-calendar-popover").hidden
    );
    if (!openWidget) return;
    event.preventDefault();
    closeDatePicker(openWidget, true);
  });

  updateTabs();
  loadPrescriptions();
})();
