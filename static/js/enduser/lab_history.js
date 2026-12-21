(function () {
  "use strict";

  const page = document.getElementById("labHistory");
  if (!page) return;

  const state = { page: 1, next: null, previous: null, paymentVerified: false };
  const results = document.getElementById("labHistoryResults");
  const loading = document.getElementById("labHistoryLoading");
  const error = document.getElementById("labHistoryError");
  const empty = document.getElementById("labHistoryEmpty");
  const statusFilter = document.getElementById("labHistoryStatus");
  const bookingPlaceholder = "00000000-0000-0000-0000-000000000000";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function endpoint(template, bookingId) {
    return template.replace(bookingPlaceholder, encodeURIComponent(bookingId));
  }

  function statusBadge(booking) {
    const mapping = window.CurexaUI.labBookingStatus(booking.status);
    return element("span", "cx-badge " + mapping.badgeClass, mapping.label);
  }

  function bookingCard(booking) {
    const card = element("article", "cx-card cx-lab-history-card");
    const heading = element("div", "cx-lab-history-heading");
    const title = element("div");
    title.appendChild(element("h2", "h5 mb-2", "Lab collection"));
    title.appendChild(statusBadge(booking));
    heading.append(title, element("strong", "", window.CurexaUI.formatINR(booking.total_amount)));
    card.appendChild(heading);

    const tests = element("ul", "cx-lab-history-tests");
    (booking.tests || []).forEach(test => {
      tests.appendChild(element("li", "", test.name + " · " + window.CurexaUI.formatINR(test.price)));
    });
    card.appendChild(tests);

    const meta = element("dl", "cx-lab-history-meta");
    [
      ["Collection date", window.CurexaUI.formatDate(booking.date + "T12:00:00")],
      ["Time", booking.time_label || booking.time || "Not available"],
      ["Collection type", booking.collection_type === "HOME" ? "Home collection" : "Collection center"],
      ["Payment", booking.payment_status === "paid" ? "Paid" : "Payment pending"],
      ["Invoice", booking.invoice_number || "Issued after payment"]
    ].forEach(([label, value]) => {
      const wrapper = element("div");
      wrapper.appendChild(element("dt", "", label));
      wrapper.appendChild(element("dd", "", value));
      meta.appendChild(wrapper);
    });
    card.appendChild(meta);
    if (booking.collection_type === "HOME" && booking.collection_address) {
      card.appendChild(element("p", "small text-secondary", booking.collection_address));
    }

    const actions = element("div", "cx-lab-history-actions");
    if (booking.report_url) {
      const report = element("a", "cx-btn cx-btn-secondary cx-btn-sm", "Download report");
      report.href = booking.report_url;
      report.setAttribute("download", "");
      actions.appendChild(report);
    }
    if (booking.retry_payment_url) {
      const retry = element("button", "cx-btn cx-btn-primary cx-btn-sm", "Retry payment");
      retry.type = "button";
      retry.addEventListener("click", () => retryPayment(booking));
      actions.appendChild(retry);
    }
    if (booking.can_reschedule) {
      const reschedule = element("button", "cx-btn cx-btn-secondary cx-btn-sm", "Reschedule");
      reschedule.type = "button";
      reschedule.addEventListener("click", () => openReschedule(booking));
      actions.appendChild(reschedule);
    }
    if (booking.can_cancel) {
      const cancel = element("button", "cx-btn cx-btn-danger cx-btn-sm", "Cancel booking");
      cancel.type = "button";
      cancel.addEventListener("click", () => cancelBooking(booking));
      actions.appendChild(cancel);
    }
    if (!actions.childElementCount && booking.status === 2) {
      actions.appendChild(element("p", "small text-secondary mb-0", "A report will appear here when the lab uploads it."));
    }
    card.appendChild(actions);
    return card;
  }

  async function loadHistory(pageNumber) {
    state.page = pageNumber || state.page;
    loading.hidden = false;
    loading.setAttribute("aria-busy", "true");
    error.hidden = true;
    empty.hidden = true;
    document.getElementById("labHistoryPagination").hidden = true;
    try {
      const params = new URLSearchParams({
        page: String(state.page),
        status: statusFilter.value
      });
      const response = await window.CurexaUI.api(page.dataset.historyUrl + "?" + params.toString());
      const bookings = Array.isArray(response.results) ? response.results : [];
      state.next = response.next;
      state.previous = response.previous;
      results.replaceChildren(...bookings.map(bookingCard));
      empty.hidden = bookings.length > 0;
      const pagination = document.getElementById("labHistoryPagination");
      pagination.hidden = !response.next && !response.previous;
      document.getElementById("labHistoryPrevious").disabled = !response.previous;
      document.getElementById("labHistoryNext").disabled = !response.next;
      document.getElementById("labHistoryPageSummary").textContent =
        response.count + (response.count === 1 ? " booking" : " bookings");
    } catch (requestError) {
      document.getElementById("labHistoryErrorMessage").textContent =
        requestError.message || "Bookings could not be loaded.";
      error.hidden = false;
      results.replaceChildren();
    } finally {
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
    }
  }

  async function cancelBooking(booking) {
    const confirmed = await window.CurexaUI.confirm({
      title: "Cancel lab booking",
      message: booking.payment_status === "paid"
        ? "Cancel this collection? Any refund is handled by support."
        : "Cancel this collection booking?"
    });
    if (!confirmed) return;
    try {
      const response = await window.CurexaUI.api(endpoint(page.dataset.cancelUrl, booking.id), {
        method: "POST",
        body: {}
      });
      window.CurexaUI.toast.success(response.message || "Lab booking cancelled.");
      await loadHistory(state.page);
    } catch (requestError) {
      window.CurexaUI.toast.error(requestError.message || "Booking could not be cancelled.");
    }
  }

  function todayString() {
    const today = new Date();
    return [
      today.getFullYear(),
      String(today.getMonth() + 1).padStart(2, "0"),
      String(today.getDate()).padStart(2, "0")
    ].join("-");
  }

  async function populateSlots(form) {
    const dateInput = form.querySelector("#labRescheduleDate");
    const timeSelect = form.querySelector("#labRescheduleTime");
    const message = form.querySelector("#labRescheduleError");
    timeSelect.replaceChildren(element("option", "", "Loading available times…"));
    timeSelect.options[0].value = "";
    timeSelect.disabled = true;
    message.hidden = true;
    try {
      const response = await window.CurexaUI.api(
        page.dataset.slotsUrl + "?date=" + encodeURIComponent(dateInput.value)
      );
      const available = (response.slots || []).filter(slot => slot.is_available);
      timeSelect.replaceChildren();
      if (!available.length) {
        timeSelect.appendChild(element("option", "", "No available times"));
        timeSelect.options[0].value = "";
        return;
      }
      timeSelect.appendChild(element("option", "", "Choose a time"));
      timeSelect.options[0].value = "";
      available.forEach(slot => {
        const option = element("option", "", slot.label + " · " + slot.available + " remaining");
        option.value = slot.time;
        timeSelect.appendChild(option);
      });
      timeSelect.disabled = false;
    } catch (requestError) {
      timeSelect.replaceChildren(element("option", "", "Could not load times"));
      timeSelect.options[0].value = "";
      message.textContent = requestError.message || "Could not load collection times.";
      message.hidden = false;
    }
  }

  function openReschedule(booking) {
    const form = document.createElement("form");
    form.className = "cx-lab-booking-form";
    form.innerHTML =
      '<div><label class="cx-field-label" for="labRescheduleDate">New collection date</label>' +
      '<input id="labRescheduleDate" class="cx-input" type="date" required></div>' +
      '<div><label class="cx-field-label" for="labRescheduleTime">Available time</label>' +
      '<select id="labRescheduleTime" class="cx-input" required><option value="">Choose a date first</option></select></div>' +
      '<p id="labRescheduleError" class="cx-auth-status" role="alert" hidden></p>';
    const dateInput = form.querySelector("#labRescheduleDate");
    dateInput.min = todayString();
    dateInput.value = todayString();
    window.CurexaUI.modal.open({
      id: "labRescheduleModal",
      title: "Reschedule collection",
      content: form,
      actions: [
        { text: "Close", className: "cx-btn-secondary" },
        {
          text: "Save new time",
          handler: async () => {
            if (!form.reportValidity()) return;
            const timeValue = form.querySelector("#labRescheduleTime").value;
            try {
              await window.CurexaUI.api(endpoint(page.dataset.rescheduleUrl, booking.id), {
                method: "POST",
                body: { date: dateInput.value, time: timeValue }
              });
              window.CurexaUI.modal.close(document.getElementById("labRescheduleModal"));
              window.CurexaUI.toast.success("Lab collection rescheduled.");
              await loadHistory(state.page);
            } catch (requestError) {
              const errorNode = document.getElementById("labRescheduleError");
              if (errorNode) {
                errorNode.textContent = requestError.message || "Collection could not be rescheduled.";
                errorNode.hidden = false;
              }
            }
          }
        }
      ]
    });
    document.getElementById("labRescheduleDate").addEventListener("change", () => populateSlots(form));
    populateSlots(form);
  }

  async function retryPayment(booking) {
    try {
      const response = await window.CurexaUI.api(endpoint(page.dataset.retryUrl, booking.id), {
        method: "POST",
        body: {}
      });
      await launchPayment(response.payment, booking.id, response.customer_name, response.customer_email);
    } catch (requestError) {
      window.CurexaUI.toast.error(requestError.message || "Payment could not be retried.");
    }
  }

  async function launchPayment(payment, bookingId, customerName, customerEmail) {
    if (!payment || !payment.razorpay_order_id || !payment.key_id) {
      window.CurexaUI.toast.error("Secure payment checkout is currently unavailable.");
      return;
    }
    try {
      await window.CurexaUI.loadRazorpay();
    } catch (loadError) {
      window.CurexaUI.toast.error(loadError.message || "Secure checkout could not be loaded.");
      return;
    }
    state.paymentVerified = false;
    const checkout = new window.Razorpay({
      key: payment.key_id,
      amount: payment.amount,
      currency: payment.currency,
      name: "Curexa",
      description: "Lab test booking",
      order_id: payment.razorpay_order_id,
      prefill: { name: customerName || "", email: customerEmail || "" },
      handler: async result => {
        try {
          const verified = await window.CurexaUI.api(page.dataset.verifyUrl, {
            method: "POST",
            body: result
          });
          state.paymentVerified = true;
          const message = verified.payment_issue
            ? "Payment was received after the slot hold ended. Refund handling is with support."
            : "Your lab collection is confirmed.";
          window.CurexaUI.modal.open({
            title: verified.payment_issue ? "Payment needs support" : "Booking confirmed",
            message,
            actions: [{
              text: "View lab bookings",
              handler: () => { window.location.href = page.dataset.historyPageUrl; }
            }]
          });
          await loadHistory(state.page);
        } catch (requestError) {
          window.CurexaUI.toast.error(requestError.message || "Payment confirmation could not be checked.");
        }
      },
      modal: {
        ondismiss: () => {
          if (!state.paymentVerified) {
            window.CurexaUI.toast.info("Payment is not confirmed. Your slot hold remains active for up to 10 minutes.");
          }
        }
      }
    });
    checkout.on("payment.failed", failure => {
      const description = failure && failure.error && failure.error.description;
      window.CurexaUI.toast.error(description || "Payment failed. Retry while the booking hold is active.");
    });
    checkout.open();
  }

  document.getElementById("labHistoryRetry").addEventListener("click", () => loadHistory(state.page));
  document.getElementById("labHistoryPrevious").addEventListener("click", () => {
    if (state.previous) loadHistory(Math.max(1, state.page - 1));
  });
  document.getElementById("labHistoryNext").addEventListener("click", () => {
    if (state.next) loadHistory(state.page + 1);
  });
  statusFilter.addEventListener("change", () => loadHistory(1));
  loadHistory(1);
})();
