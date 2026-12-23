(function () {
  "use strict";

  const page = document.getElementById("prescriptionsPage");
  if (!page) return;

  const ui = window.CurexaUI;
  const doctorTab = document.getElementById("doctorTab");
  const uploadTab = document.getElementById("uploadTab");
  const doctorPanel = document.getElementById("doctorPanel");
  const filters = document.getElementById("prescriptionFilters");
  const search = document.getElementById("prescriptionSearch");
  const dateFrom = document.getElementById("prescriptionDateFrom");
  const dateTo = document.getElementById("prescriptionDateTo");
  const uploadControls = document.getElementById("uploadControls");
  const uploadForm = document.getElementById("prescriptionUploadForm");
  const uploadFile = document.getElementById("prescriptionFile");
  const uploadStatus = document.getElementById("uploadStatus");
  const loading = document.getElementById("prescriptionLoading");
  const error = document.getElementById("prescriptionError");
  const errorText = document.getElementById("prescriptionErrorText");
  const empty = document.getElementById("prescriptionEmpty");
  const results = document.getElementById("prescriptionResults");
  const pagination = document.getElementById("prescriptionPagination");
  const state = {
    tab: "doctors",
    page: 1,
    pages: 1,
    uploads: [],
    requestedPrescriptionId: new URLSearchParams(window.location.search).get("prescription"),
    openedRequestedPrescription: false
  };
  const dateSentinel = "00000000-0000-0000-0000-000000000000";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function updateTabs() {
    const doctorsSelected = state.tab === "doctors";
    doctorTab.className = "cx-btn " + (doctorsSelected ? "cx-btn-primary" : "cx-btn-secondary");
    uploadTab.className = "cx-btn " + (!doctorsSelected ? "cx-btn-primary" : "cx-btn-secondary");
    doctorTab.setAttribute("aria-selected", String(doctorsSelected));
    uploadTab.setAttribute("aria-selected", String(!doctorsSelected));
    doctorTab.tabIndex = doctorsSelected ? 0 : -1;
    uploadTab.tabIndex = doctorsSelected ? -1 : 0;
    doctorPanel.hidden = !doctorsSelected;
    uploadControls.hidden = doctorsSelected;
    pagination.hidden = doctorsSelected ? state.pages <= 1 : true;
  }

  function activateTab(tab) {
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
      : "Prescriptions issued during your appointments will appear here.";
    const action = document.getElementById("prescriptionEmptyAction");
    action.hidden = isUpload;
  }

  function setLoading(isLoading) {
    loading.hidden = !isLoading;
    loading.setAttribute("aria-busy", String(isLoading));
    if (isLoading) {
      error.hidden = true;
      empty.hidden = true;
      pagination.hidden = true;
      results.replaceChildren();
    }
  }

  function showError(message) {
    errorText.textContent = message || "Prescriptions could not be loaded.";
    error.hidden = false;
  }

  function renderDoctorPrescription(prescription) {
    const card = element("article", "cx-card p-4");
    const header = element("div", "d-flex flex-wrap justify-content-between align-items-start gap-2");
    const title = element("h2", "h5 mb-1", prescription.doctor);
    const summary = element("div");
    summary.append(title, element("p", "text-secondary mb-0", "Appointment " + ui.formatDate(prescription.date)));
    header.append(summary, element("span", "cx-badge cx-badge-neutral", "Issued " + ui.formatDate(prescription.issue_date)));
    card.appendChild(header);
    if (prescription.valid_until) {
      card.appendChild(element("p", "mt-3 mb-0", "Valid until " + ui.formatDate(prescription.valid_until)));
    } else {
      card.appendChild(element("p", "cx-alert is-warning mt-3 mb-0", "No validity date is recorded; this prescription cannot be used for checkout."));
    }
    if (prescription.notes) card.appendChild(element("p", "text-secondary mt-2 mb-0", prescription.notes));
    const actions = element("div", "cx-toolbar mt-3 mb-0");
    const detail = element("button", "cx-btn cx-btn-secondary", "View details");
    detail.type = "button";
    detail.addEventListener("click", () => openPrescription(prescription));
    actions.appendChild(detail);
    if (prescription.appointment_url) {
      const appointmentLink = element("a", "cx-btn cx-btn-link", "View appointment");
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
    setLoading(true);
    try {
      if (state.tab === "uploads") {
        const uploads = await ui.api(page.dataset.uploadApiUrl);
        state.uploads = Array.isArray(uploads) ? uploads : [];
        results.replaceChildren(...state.uploads.map(renderUpload));
        empty.hidden = state.uploads.length > 0;
        if (!state.uploads.length) renderEmpty();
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
      const prescriptions = data.results || [];
      results.replaceChildren(...prescriptions.map(renderDoctorPrescription));
      if (state.requestedPrescriptionId && !state.openedRequestedPrescription) {
        state.openedRequestedPrescription = true;
        openPrescription({ id: state.requestedPrescriptionId });
      }
      empty.hidden = prescriptions.length > 0;
      if (!prescriptions.length) renderEmpty();
      updatePageControls(data);
    } catch (requestError) {
      showError(requestError.message);
    } finally {
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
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
    const body = element("div");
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
      actions: [{ text: "Close", className: "cx-btn-secondary" }]
    });
  }

  async function orderMedicines(prescription, button) {
    button.disabled = true;
    try {
      const response = await ui.api(
        page.dataset.doctorApiUrl + encodeURIComponent(prescription.id) + "/order-medicines/",
        { method: "POST", body: {} }
      );
      ui.modal.close(document.getElementById("prescriptionDetailModal"));
      showOrderResults(response);
    } catch (requestError) {
      button.disabled = false;
    }
  }

  async function openPrescription(summary) {
    try {
      const detail = await ui.api(page.dataset.doctorApiUrl + encodeURIComponent(summary.id) + "/");
      const body = element("div");
      body.append(
        element("p", "text-secondary", "Dr. " + detail.doctor + " · " + ui.formatDate(detail.issue_date)),
        element("p", "", detail.notes || "No doctor notes recorded.")
      );
      const tableWrap = element("div", "cx-table-wrap");
      const table = element("table", "cx-table");
      const head = element("thead");
      const headerRow = element("tr");
      ["Medicine", "Dosage / frequency", "Duration", "Instructions"].forEach(label =>
        headerRow.appendChild(element("th", "", label))
      );
      head.appendChild(headerRow);
      const tableBody = element("tbody");
      (detail.items || []).forEach(item => {
        const row = element("tr");
        [
          item.name,
          [item.dosage, item.frequency].filter(Boolean).join(" · ") || "Not specified",
          item.duration || "Not specified",
          item.instructions || "None"
        ].forEach(value => row.appendChild(element("td", "", value)));
        tableBody.appendChild(row);
      });
      if (!detail.items || !detail.items.length) {
        const row = element("tr");
        row.appendChild(element("td", "", "No medicines listed."));
        tableBody.appendChild(row);
      }
      table.append(head, tableBody);
      tableWrap.appendChild(table);
      body.appendChild(tableWrap);

      const actions = element("div", "cx-toolbar mt-3 mb-0");
      const pdfUrl = page.dataset.pdfUrlTemplate.replace(dateSentinel, encodeURIComponent(detail.id));
      const download = element("a", "cx-btn cx-btn-secondary", "Download PDF");
      download.href = pdfUrl;
      const order = element("button", "cx-btn cx-btn-primary", "Order medicines");
      order.type = "button";
      order.addEventListener("click", () => orderMedicines(detail, order));
      actions.append(download, order);
      if (detail.appointment_url) {
        const appointment = element("a", "cx-btn cx-btn-link", "View appointment");
        appointment.href = detail.appointment_url;
        actions.appendChild(appointment);
      }
      body.appendChild(actions);
      ui.modal.open({
        id: "prescriptionDetailModal",
        title: "Prescription details",
        content: body,
        actions: [{ text: "Close", className: "cx-btn-secondary" }]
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

  uploadForm.addEventListener("submit", async event => {
    event.preventDefault();
    const file = uploadFile.files[0];
    if (!file) return;
    const allowed = ["application/pdf", "image/jpeg", "image/png"];
    if (!allowed.includes(file.type) || file.size > 5 * 1024 * 1024) {
      uploadStatus.textContent = "Choose a PDF, JPG or PNG file no larger than 5 MB.";
      return;
    }
    uploadStatus.textContent = "Uploading prescription…";
    const formData = new FormData();
    formData.append("file", file);
    try {
      await ui.api(page.dataset.uploadApiUrl, { method: "POST", formData });
      uploadForm.reset();
      uploadStatus.textContent = "Prescription uploaded.";
      await loadPrescriptions();
    } catch (requestError) {
      uploadStatus.textContent = requestError.message || "Prescription upload failed.";
    }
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
    state.page = 1;
    loadPrescriptions();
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

  updateTabs();
  loadPrescriptions();
})();
