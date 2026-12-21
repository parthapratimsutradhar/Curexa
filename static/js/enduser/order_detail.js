(function () {
  "use strict";

  const page = document.getElementById("orderDetailPage");
  if (!page) return;

  const loading = document.getElementById("orderDetailLoading");
  const error = document.getElementById("orderDetailError");
  const errorMessage = document.getElementById("orderDetailErrorMessage");
  const empty = document.getElementById("orderDetailEmpty");
  const content = document.getElementById("orderContent");

  function setVisible(element, visible) {
    element.hidden = !visible;
    element.classList.toggle("d-none", !visible);
  }

  if (!window.CurexaUI) {
    errorMessage.textContent = "The order page could not be initialized. Reload the page to try again.";
    setVisible(loading, false);
    setVisible(error, true);
    return;
  }

  const ui = window.CurexaUI;

  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function renderItems(items) {
    const itemList = document.getElementById("orderItems");
    itemList.replaceChildren();
    document.getElementById("itemsCount").textContent =
      items.length + (items.length === 1 ? " item" : " items");

    items.forEach(item => {
      const card = makeElement("article", "cx-card p-3");
      const row = makeElement("div", "d-flex flex-column flex-sm-row justify-content-between gap-3");
      const details = makeElement("div");
      details.appendChild(makeElement("h3", "h6 mb-1", item.name));
      details.appendChild(makeElement("p", "text-secondary small mb-0", "Quantity: " + item.quantity));
      if (item.prescription_required) {
        details.appendChild(makeElement("span", "cx-badge cx-badge-warning mt-2", "Prescription required"));
      }

      const prices = makeElement("div", "text-sm-end");
      prices.appendChild(makeElement("strong", "d-block", ui.formatINR(item.line_total)));
      prices.appendChild(makeElement("span", "text-secondary small", ui.formatINR(item.unit_price) + " each"));
      row.append(details, prices);
      card.appendChild(row);
      itemList.appendChild(card);
    });

    setVisible(document.getElementById("itemsEmpty"), items.length === 0);
  }

  function renderTimeline(timeline) {
    const historyList = document.getElementById("orderTimeline");
    historyList.replaceChildren();
    timeline.forEach(entry => {
      const item = makeElement("li", "list-group-item px-0");
      const row = makeElement("div", "d-flex flex-column flex-sm-row justify-content-between gap-2");
      const status = ui.orderStatus(entry.status);
      row.appendChild(makeElement("span", "cx-badge " + status.badgeClass, entry.status_name));
      row.appendChild(makeElement("time", "text-secondary small", ui.formatDate(entry.created_at)));
      item.appendChild(row);
      historyList.appendChild(item);
    });
    setVisible(document.getElementById("timelineEmpty"), timeline.length === 0);
  }

  function renderOrder(data) {
    if (!data || !Array.isArray(data.items) || !Array.isArray(data.timeline)) {
      throw new Error("The order details response was not in the expected format.");
    }

    document.getElementById("orderSummaryHeading").textContent = "Order " + data.id;
    document.getElementById("orderPlacedAt").textContent = "Placed " + ui.formatDate(data.order_date);

    const status = ui.orderStatus(data.status);
    const badge = document.getElementById("orderStatusBadge");
    badge.className = "cx-badge " + status.badgeClass;
    badge.textContent = status.label;

    const paymentStatus = data.payment && data.payment.status_label
      ? data.payment.status_label
      : "Unknown";
    document.getElementById("paymentStatus").textContent = "Payment: " + paymentStatus;
    document.getElementById("paymentMethod").textContent =
      data.payment && data.payment.method ? "Method: " + data.payment.method : "";

    const invoiceLink = document.getElementById("invoiceLink");
    if (data.invoice && data.invoice.url) {
      invoiceLink.href = data.invoice.url;
      invoiceLink.setAttribute("download", "");
      setVisible(invoiceLink, true);
    } else {
      setVisible(invoiceLink, false);
    }
    const invoiceNumber = document.getElementById("invoiceNumber");
    invoiceNumber.textContent = data.invoice ? "Invoice " + data.invoice.number : "";
    setVisible(invoiceNumber, Boolean(data.invoice));

    const prescriptionLink = document.getElementById("prescriptionLink");
    if (data.prescription && data.prescription.file_url) {
      prescriptionLink.href = data.prescription.file_url;
      setVisible(prescriptionLink, true);
    } else if (data.doctor_prescription && data.doctor_prescription.detail_url) {
      prescriptionLink.href = data.doctor_prescription.detail_url;
      setVisible(prescriptionLink, true);
    } else {
      setVisible(prescriptionLink, false);
    }
    const prescriptionSummary = document.getElementById("prescriptionSummary");
    if (data.prescription) {
      prescriptionSummary.textContent = "Prescription status: " +
        data.prescription.status.toLowerCase().replace(/_/g, " ") +
        " · uploaded " + ui.formatDate(data.prescription.uploaded_at);
    } else if (data.doctor_prescription) {
      prescriptionSummary.textContent = "Doctor-issued by " +
        data.doctor_prescription.doctor + " · valid until " +
        (data.doctor_prescription.valid_until
          ? ui.formatDate(data.doctor_prescription.valid_until)
          : "not specified");
    } else {
      prescriptionSummary.textContent = "";
    }
    setVisible(prescriptionSummary, Boolean(data.prescription || data.doctor_prescription));

    const reorderButton = document.getElementById("reorderButton");
    reorderButton.dataset.reorderUrl = data.reorder_url || "";
    setVisible(reorderButton, Boolean(data.can_reorder && data.reorder_url));

    const cancelButton = document.getElementById("cancelOrderButton");
    cancelButton.dataset.cancelUrl = data.cancel_url || "";
    setVisible(cancelButton, Boolean(data.can_cancel && data.cancel_url));

    document.getElementById("deliveryAddress").textContent =
      data.delivery_address || "No delivery address was saved with this order.";
    document.getElementById("orderSubtotal").textContent = ui.formatINR(data.subtotal);
    document.getElementById("orderTax").textContent = ui.formatINR(data.tax_amount);
    document.getElementById("orderDiscount").textContent = ui.formatINR(data.discount_amount);
    document.getElementById("orderTotal").textContent = ui.formatINR(data.total_amount);

    renderItems(data.items);
    renderTimeline(data.timeline);
    setVisible(loading, false);
    setVisible(error, false);
    setVisible(empty, data.items.length === 0);
    setVisible(content, data.items.length > 0);
  }

  function showError(message) {
    setVisible(loading, false);
    setVisible(empty, false);
    setVisible(content, false);
    errorMessage.textContent = message || "We couldn't load this order. Please try again.";
    setVisible(error, true);
  }

  async function loadOrder() {
    setVisible(loading, true);
    setVisible(error, false);
    setVisible(empty, false);
    setVisible(content, false);
    try {
      const data = await ui.api(page.dataset.detailUrl);
      if (!data) return;
      renderOrder(data);
    } catch (requestError) {
      showError(requestError.message);
    }
  }

  function appendResultList(parent, title, values) {
    if (!values.length) return;
    parent.appendChild(makeElement("h3", "h6 mt-3", title));
    const list = makeElement("ul", "mb-0");
    values.forEach(item => list.appendChild(makeElement("li", "", item.name)));
    parent.appendChild(list);
  }

  document.getElementById("retryOrderDetail").addEventListener("click", loadOrder);

  document.getElementById("reorderButton").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const result = await ui.api(button.dataset.reorderUrl, { method: "POST", body: {} });
      if (!result) return;
      if (result.cart) ui.updateCartBadge(result.cart);

      const modalContent = makeElement("div");
      appendResultList(modalContent, "Added to your cart", result.added || []);
      appendResultList(modalContent, "Unavailable items", result.unavailable || []);
      appendResultList(modalContent, "Out-of-stock items", result.out_of_stock || []);
      if (!(result.added || []).length && !(result.unavailable || []).length && !(result.out_of_stock || []).length) {
        modalContent.appendChild(makeElement("p", "mb-0", "No items were added."));
      }
      ui.modal.open({
        title: "Reorder results",
        content: modalContent,
        actions: [
          { text: "View cart", className: "cx-btn-primary", handler: () => { window.location.href = "/cart/"; } },
          { text: "Close", className: "cx-btn-secondary" }
        ]
      });
    } catch (requestError) {
      errorMessage.textContent = requestError.message || "The items could not be reordered.";
      setVisible(error, true);
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("cancelOrderButton").addEventListener("click", async event => {
    const button = event.currentTarget;
    const confirmed = await ui["confirm"]({
      title: "Cancel this order?",
      message: "If payment was received, a refund will be handled by support.",
      confirmText: "Cancel order",
      danger: true
    });
    if (!confirmed) return;

    button.disabled = true;
    try {
      const result = await ui.api(button.dataset.cancelUrl, { method: "POST", body: {} });
      if (!result) return;
      ui.toast.success(result.message || "The order was cancelled.");
      await loadOrder();
    } catch (requestError) {
      errorMessage.textContent = requestError.message || "The order could not be cancelled.";
      setVisible(error, true);
    } finally {
      button.disabled = false;
    }
  });

  loadOrder();
})();
