(function () {
  "use strict";

  const page = document.getElementById("labCatalog");
  if (!page) return;

  const state = {
    selected: new Map(),
    page: 1,
    count: 0,
    next: null,
    previous: null,
    paymentDialogHandled: false
  };
  const search = document.getElementById("labSearch");
  const category = document.getElementById("labCategory");
  const sort = document.getElementById("labSort");
  const loading = document.getElementById("labLoading");
  const error = document.getElementById("labError");
  const errorMessage = document.getElementById("labErrorMessage");
  const empty = document.getElementById("labEmpty");
  const results = document.getElementById("labResults");
  const pagination = document.getElementById("labPagination");
  const selectedList = document.getElementById("labSelectedTests");
  const bookingButton = document.getElementById("openLabBooking");
  const resultCount = document.getElementById("labResultCount");
  const selectionCount = document.getElementById("labSelectionCount");
  search.value = new URLSearchParams(window.location.search).get("search") || "";
  let searchTimer = null;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function todayString() {
    const today = new Date();
    return [
      today.getFullYear(),
      String(today.getMonth() + 1).padStart(2, "0"),
      String(today.getDate()).padStart(2, "0")
    ].join("-");
  }

  function renderSelected() {
    selectedList.replaceChildren();
    document.getElementById("labSelectionEmpty").hidden = state.selected.size > 0;
    selectionCount.textContent = state.selected.size + " selected";
    let total = 0;
    state.selected.forEach(test => {
      total += Number(test.price);
      const row = element("li", "cx-lab-selected-row");
      row.appendChild(element("span", "cx-lab-selected-name", test.name));
      row.appendChild(element("strong", "", window.CurexaUI.formatINR(test.price)));
      const removeButton = element("button", "cx-lab-remove-selected");
      removeButton.type = "button";
      removeButton.setAttribute("aria-label", "Remove " + test.name + " from booking");
      removeButton.title = "Remove test";
      removeButton.appendChild(element("i", "fa-solid fa-xmark"));
      removeButton.addEventListener("click", () => {
        state.selected.delete(test.id);
        renderSelected();
      });
      row.appendChild(removeButton);
      selectedList.appendChild(row);
    });
    document.getElementById("labSelectionTotal").textContent = window.CurexaUI.formatINR(total);
    bookingButton.disabled = state.selected.size === 0;
    bookingButton.replaceChildren(
      document.createTextNode(
        state.selected.size
          ? "Book " + state.selected.size + (state.selected.size === 1 ? " test" : " tests")
          : "Choose collection slot"
      ),
      element("i", "fa-solid fa-arrow-right")
    );
    results.querySelectorAll("[data-test-id]").forEach(card => {
      const button = card.querySelector("[data-select-test]");
      const selected = state.selected.has(card.dataset.testId);
      const testName = card.querySelector("h2").textContent;
      button.replaceChildren(
        element("i", selected ? "fa-solid fa-check" : "fa-solid fa-plus"),
        document.createTextNode(selected ? " Added to booking" : " Add to booking")
      );
      button.className = selected ? "cx-btn cx-btn-secondary cx-btn-sm" : "cx-btn cx-btn-primary cx-btn-sm";
      button.setAttribute("aria-pressed", String(selected));
      button.setAttribute(
        "aria-label",
        (selected ? "Remove " : "Add ") + testName + " " + (selected ? "from" : "to") + " booking"
      );
    });
  }

  function renderCategories(categories) {
    const current = category.value || "all";
    category.replaceChildren(element("option", "", "All categories"));
    category.options[0].value = "all";
    (categories || []).forEach(item => {
      const option = element("option", "", item.name);
      option.value = item.slug;
      category.appendChild(option);
    });
    category.value = Array.from(category.options).some(option => option.value === current)
      ? current
      : "all";
  }

  function renderTest(test) {
    const card = element("article", "cx-card cx-lab-test-card");
    card.dataset.testId = test.id;
    const cardHeader = element("div", "cx-lab-test-card-head");
    const icon = element("span", "cx-lab-test-icon");
    icon.setAttribute("aria-hidden", "true");
    icon.appendChild(element("i", "fa-solid fa-flask-vial"));
    cardHeader.append(icon, element("p", "cx-lab-test-category", test.category));
    card.appendChild(cardHeader);
    card.appendChild(element("h2", "", test.name));
    const price = element("p", "cx-lab-test-price");
    price.append(document.createTextNode(window.CurexaUI.formatINR(test.price) + " "));
    price.appendChild(element("small", "", "per test"));
    card.appendChild(price);
    const button = element("button", "cx-btn cx-btn-primary cx-btn-sm");
    button.type = "button";
    button.dataset.selectTest = "";
    button.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-label", "Add " + test.name + " to booking");
    button.append(element("i", "fa-solid fa-plus"), document.createTextNode(" Add to booking"));
    button.addEventListener("click", () => {
      if (state.selected.has(test.id)) {
        state.selected.delete(test.id);
      } else {
        state.selected.set(test.id, test);
      }
      renderSelected();
    });
    card.appendChild(button);
    return card;
  }

  async function loadCatalog(pageNumber) {
    state.page = pageNumber || state.page;
    loading.hidden = false;
    loading.setAttribute("aria-busy", "true");
    error.hidden = true;
    empty.hidden = true;
    pagination.hidden = true;
    try {
      resultCount.textContent = "Loading tests…";
      const params = new URLSearchParams({
        page: String(state.page),
        search: search.value.trim(),
        category: category.value,
        sort: sort.value
      });
      const response = await window.CurexaUI.api(page.dataset.catalogUrl + "?" + params.toString());
      const tests = Array.isArray(response.results) ? response.results : [];
      state.count = Number(response.count || 0);
      resultCount.textContent = state.count + (state.count === 1 ? " test available" : " tests available");
      state.next = response.next;
      state.previous = response.previous;
      renderCategories(response.categories);
      results.replaceChildren(...tests.map(renderTest));
      empty.hidden = tests.length > 0;
      pagination.hidden = state.count <= tests.length && !state.next && !state.previous;
      document.getElementById("labPrevious").disabled = !state.previous;
      document.getElementById("labNext").disabled = !state.next;
      document.getElementById("labPageSummary").textContent =
        state.count + (state.count === 1 ? " test" : " tests");
      renderSelected();
    } catch (requestError) {
      errorMessage.textContent = requestError.message || "Lab tests could not be loaded.";
      resultCount.textContent = "Could not load tests";
      error.hidden = false;
      results.replaceChildren();
    } finally {
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
    }
  }

  function showModalMessage(title, message, actions) {
    const content = element("div", "cx-checkout-result");
    content.appendChild(element("p", "mb-0", message));
    window.CurexaUI.modal.open({ title, content, actions: actions || [] });
  }

  async function launchPayment(payment, bookingId, customerName, customerEmail) {
    if (!payment || !payment.razorpay_order_id || !payment.key_id) {
      showModalMessage(
        "Payment unavailable",
        "Secure checkout could not be opened. Your unpaid booking hold remains available for a short time.",
        [{
          text: "My lab bookings",
          handler: () => { window.location.href = page.dataset.historyUrl; }
        }]
      );
      return;
    }
    try {
      await window.CurexaUI.loadRazorpay();
    } catch (loadError) {
      showModalMessage(
        "Payment unavailable",
        loadError.message + " You can retry from My lab bookings while the slot hold is active.",
        [{
          text: "My lab bookings",
          handler: () => { window.location.href = page.dataset.historyUrl; }
        }]
      );
      return;
    }
    state.paymentDialogHandled = false;
    const options = {
      key: payment.key_id,
      amount: payment.amount,
      currency: payment.currency,
      name: "Curexa",
      description: "Lab test booking",
      order_id: payment.razorpay_order_id,
      prefill: {
        name: customerName || "",
        email: customerEmail || ""
      },
      handler: async function (result) {
        try {
          const verified = await window.CurexaUI.api(page.dataset.verifyUrl, {
            method: "POST",
            body: result
          });
          state.paymentDialogHandled = true;
          const latePayment = Boolean(verified.payment_issue);
          const content = element("div", "cx-checkout-result");
          content.appendChild(element(
            "p",
            "mb-0",
            latePayment
              ? "Payment was received after the booking hold ended. Refund handling is with support."
              : "Your payment is confirmed and the lab collection is booked."
          ));
          window.CurexaUI.modal.open({
            title: latePayment ? "Payment needs support" : "Booking confirmed",
            content,
            actions: [{
              text: "My lab bookings",
              handler: () => { window.location.href = page.dataset.historyUrl; }
            }]
          });
        } catch (verificationError) {
          state.paymentDialogHandled = true;
          showModalMessage(
            "Payment confirmation pending",
            verificationError.message || "We could not confirm the payment. Check My lab bookings before trying again.",
            [{
              text: "My lab bookings",
              handler: () => { window.location.href = page.dataset.historyUrl; }
            }]
          );
        }
      },
      modal: {
        ondismiss: function () {
          if (!state.paymentDialogHandled) {
            state.paymentDialogHandled = true;
            showModalMessage(
              "Payment not completed",
              "Your slot is held for up to 10 minutes. You can retry payment from My lab bookings.",
              [{
                text: "My lab bookings",
                handler: () => { window.location.href = page.dataset.historyUrl; }
              }]
            );
          }
        }
      }
    };
    const checkout = new window.Razorpay(options);
    checkout.on("payment.failed", failure => {
      state.paymentDialogHandled = true;
      const description = failure && failure.error && failure.error.description;
      showModalMessage(
        "Payment failed",
        (description || "Payment was not completed.") + " You can retry from My lab bookings while the slot hold is active.",
        [{
          text: "My lab bookings",
          handler: () => { window.location.href = page.dataset.historyUrl; }
        }]
      );
    });
    checkout.open();
  }

  async function loadSlots(form) {
    const dateInput = form.querySelector("#labBookingDate");
    const timeSelect = form.querySelector("#labBookingTime");
    const errorNode = form.querySelector("#labSlotError");
    timeSelect.replaceChildren(element("option", "", "Loading available times…"));
    timeSelect.options[0].value = "";
    timeSelect.disabled = true;
    errorNode.hidden = true;
    try {
      const response = await window.CurexaUI.api(
        page.dataset.slotsUrl + "?date=" + encodeURIComponent(dateInput.value)
      );
      timeSelect.replaceChildren();
      const availableSlots = (response.slots || []).filter(slot => slot.is_available);
      if (!availableSlots.length) {
        const option = element("option", "", "No available times for this date");
        option.value = "";
        timeSelect.appendChild(option);
        timeSelect.disabled = true;
        return;
      }
      timeSelect.appendChild(element("option", "", "Choose a time"));
      timeSelect.options[0].value = "";
      availableSlots.forEach(slot => {
        const option = element("option", "", slot.label + " · " + slot.available + " remaining");
        option.value = slot.time;
        timeSelect.appendChild(option);
      });
      timeSelect.disabled = false;
    } catch (requestError) {
      timeSelect.replaceChildren(element("option", "", "Could not load times"));
      timeSelect.options[0].value = "";
      errorNode.textContent = requestError.message || "Available times could not be loaded.";
      errorNode.hidden = false;
    }
  }

  function openBookingModal() {
    const fragment = document.getElementById("labBookingFormTemplate").content.cloneNode(true);
    const form = fragment.querySelector("#labBookingForm");
    const dateInput = form.querySelector("#labBookingDate");
    dateInput.min = todayString();
    dateInput.value = todayString();
    form.querySelector("#labBookingSummary").textContent =
      Array.from(state.selected.values()).map(test => test.name).join(", ") +
      " · " +
      window.CurexaUI.formatINR(
        Array.from(state.selected.values()).reduce((sum, test) => sum + Number(test.price), 0)
      );
    window.CurexaUI.modal.open({
      id: "labBookingModal",
      title: "Choose your collection",
      content: fragment,
      actions: [
        { text: "Close", className: "cx-btn-secondary" },
        {
          text: "Continue to payment",
          close: false,
          handler: async () => {
            const activeForm = document.getElementById("labBookingForm");
            if (!activeForm.reportValidity()) return;
            const submitButton = document.querySelector("#labBookingModal .cx-modal-footer .cx-btn-primary");
            if (submitButton) submitButton.disabled = true;
            try {
              const booking = await window.CurexaUI.api(page.dataset.bookingUrl, {
                method: "POST",
                body: {
                  test_ids: Array.from(state.selected.keys()),
                  date: activeForm.elements.date.value,
                  time: activeForm.elements.time.value,
                  collection_type: activeForm.elements.collection_type.value
                }
              });
              window.CurexaUI.modal.close(document.getElementById("labBookingModal"));
              await launchPayment(
                booking.payment,
                booking.booking_id,
                booking.customer_name,
                booking.customer_email
              );
            } catch (requestError) {
              const slotError = document.getElementById("labSlotError");
              if (slotError) {
                slotError.textContent = requestError.message || "Booking could not be started.";
                slotError.hidden = false;
              }
              if (submitButton) submitButton.disabled = false;
            }
          }
        }
      ]
    });
    const activeForm = document.getElementById("labBookingForm");
    activeForm.querySelector("#labBookingDate").addEventListener("change", () => loadSlots(activeForm));
    loadSlots(activeForm);
  }

  async function init() {
    await loadCatalog(1);
    search.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => loadCatalog(1), 250);
    });
    category.addEventListener("change", () => loadCatalog(1));
    sort.addEventListener("change", () => loadCatalog(1));
    document.getElementById("labReset").addEventListener("click", () => {
      search.value = "";
      category.value = "all";
      sort.value = "name";
      state.selected.clear();
      renderSelected();
      loadCatalog(1);
    });
    document.getElementById("labRetry").addEventListener("click", () => loadCatalog(state.page));
    document.getElementById("labPrevious").addEventListener("click", () => {
      if (state.previous) loadCatalog(state.page - 1);
    });
    document.getElementById("labNext").addEventListener("click", () => {
      if (state.next) loadCatalog(state.page + 1);
    });
    bookingButton.addEventListener("click", openBookingModal);
  }

  init();
})();
