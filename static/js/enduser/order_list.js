(function () {
  "use strict";

  const page = document.getElementById("ordersPage");
  if (!page) return;

  if (!window.CurexaUI) {
    const loadingState = document.getElementById("ordersLoading");
    const errorState = document.getElementById("ordersError");
    document.getElementById("ordersErrorMessage").textContent =
      "The order page could not be initialized. Reload the page to try again.";
    loadingState.hidden = true;
    loadingState.classList.add("d-none");
    errorState.hidden = false;
    errorState.classList.remove("d-none");
    return;
  }

  const ui = window.CurexaUI;
  const filterForm = document.getElementById("orderFilters");
  const statusFilter = document.getElementById("orderStatus");
  const orderCount = document.getElementById("orderCount");
  const loading = document.getElementById("ordersLoading");
  const error = document.getElementById("ordersError");
  const errorMessage = document.getElementById("ordersErrorMessage");
  const empty = document.getElementById("ordersEmpty");
  const list = document.getElementById("ordersList");
  const pagination = document.getElementById("ordersPagination");
  const paginationSummary = document.getElementById("paginationSummary");
  const previousButton = document.getElementById("previousOrdersPage");
  const nextButton = document.getElementById("nextOrdersPage");
  let lastUrl = page.dataset.ordersUrl;
  let previousUrl = null;
  let nextUrl = null;

  function setVisible(element, visible) {
    element.hidden = !visible;
    element.classList.toggle("d-none", !visible);
  }

  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function populateStatuses() {
    Object.keys(ui.orderStatuses).forEach(value => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = ui.orderStatus(value).label;
      statusFilter.appendChild(option);
    });
  }

  function buildFilterUrl() {
    const url = new URL(page.dataset.ordersUrl, window.location.origin);
    const formData = new FormData(filterForm);
    formData.forEach((value, key) => {
      const normalized = String(value).trim();
      if (normalized) url.searchParams.set(key, normalized);
    });
    url.searchParams.set("page_size", "10");
    return url.toString();
  }

  function renderOrder(order) {
    const card = makeElement("article", "cx-card cx-order-card");
    const header = makeElement("div", "cx-order-card-header");
    const identity = makeElement("div", "cx-order-card-identity");
    identity.appendChild(makeElement("h3", "cx-order-card-title text-break", "Order " + order.id));
    const placed = makeElement("p", "cx-order-card-date");
    const dateIcon = makeElement("i", "fa-regular fa-calendar");
    dateIcon.setAttribute("aria-hidden", "true");
    placed.append(dateIcon, document.createTextNode(" Placed " + ui.formatDate(order.order_date)));
    identity.appendChild(placed);

    const status = ui.orderStatus(order.status);
    const badge = makeElement("span", "cx-badge " + status.badgeClass, status.label);
    header.append(identity, badge);
    card.appendChild(header);

    const items = Array.isArray(order.items) ? order.items : [];
    const itemNames = items.map(item => item.name + " × " + item.quantity).join(", ");
    const itemSummary = makeElement("div", "cx-order-card-items");
    itemSummary.appendChild(makeElement("span", "cx-order-item-label", "Items"));
    itemSummary.appendChild(makeElement(
      "p",
      "cx-order-item-summary",
      itemNames || "No item details are available for this order."
    ));
    card.appendChild(itemSummary);

    const footer = makeElement("div", "cx-order-card-footer");
    const summary = makeElement("div", "cx-order-payment-summary");
    summary.appendChild(makeElement("span", "cx-order-total-label", "Order total"));
    summary.appendChild(makeElement("strong", "cx-order-total", ui.formatINR(order.total_amount)));
    summary.appendChild(makeElement(
      "span",
      "cx-order-payment-status",
      order.payment_status === "paid" ? "Payment received" : "Payment pending"
    ));
    footer.appendChild(summary);

    const actions = makeElement("div", "cx-order-actions");
    const detailsLink = makeElement("a", "cx-btn cx-btn-outline-primary cx-btn-sm", "View details");
    detailsLink.href = order.detail_url;
    actions.appendChild(detailsLink);

    if (status.canCancel && order.cancel_url) {
      const cancelButton = makeElement("button", "cx-btn cx-btn-danger cx-btn-sm", "Cancel order");
      cancelButton.type = "button";
      cancelButton.dataset.orderAction = "cancel";
      cancelButton.dataset.cancelUrl = order.cancel_url;
      actions.appendChild(cancelButton);
    }

    footer.appendChild(actions);
    card.appendChild(footer);
    return card;
  }

  function showError(message) {
    setVisible(loading, false);
    setVisible(empty, false);
    setVisible(list, false);
    setVisible(pagination, false);
    orderCount.textContent = "Orders unavailable";
    errorMessage.textContent = message || "We couldn't load your orders. Please try again.";
    setVisible(error, true);
  }

  async function loadOrders(url) {
    lastUrl = url;
    setVisible(loading, true);
    setVisible(error, false);
    setVisible(empty, false);
    setVisible(list, false);
    setVisible(pagination, false);
    list.replaceChildren();

    try {
      const response = await ui.api(url);
      if (!response) return;
      if (!Array.isArray(response.results)) {
        throw new Error("The orders response was not in the expected format.");
      }

      setVisible(loading, false);
      orderCount.textContent = response.count + (response.count === 1 ? " order" : " orders");
      response.results.forEach(order => list.appendChild(renderOrder(order)));

      if (response.results.length === 0) {
        setVisible(empty, true);
      } else {
        setVisible(list, true);
      }

      previousUrl = response.previous;
      nextUrl = response.next;
      setVisible(pagination, Boolean(previousUrl || nextUrl));
      previousButton.disabled = !previousUrl;
      nextButton.disabled = !nextUrl;

      const currentUrl = new URL(url, window.location.origin);
      const currentPage = Number(currentUrl.searchParams.get("page") || 1);
      const pageSize = Number(currentUrl.searchParams.get("page_size") || 10);
      const firstOrder = response.count === 0 ? 0 : (currentPage - 1) * pageSize + 1;
      const lastOrder = Math.min(currentPage * pageSize, response.count);
      paginationSummary.textContent = "Showing " + firstOrder + "–" + lastOrder + " of " + response.count;
    } catch (requestError) {
      showError(requestError.message);
    }
  }

  filterForm.addEventListener("submit", event => {
    event.preventDefault();
    loadOrders(buildFilterUrl());
  });

  document.getElementById("clearOrderFilters").addEventListener("click", () => {
    filterForm.reset();
    page.querySelectorAll("[data-cx-datepicker]").forEach(picker => {
      if (typeof picker._cxSyncDateDisplay === "function") {
        picker._cxSyncDateDisplay("");
      }
    });
    loadOrders(page.dataset.ordersUrl);
  });

  document.getElementById("retryOrders").addEventListener("click", () => loadOrders(lastUrl));
  previousButton.addEventListener("click", () => {
    if (previousUrl) loadOrders(previousUrl);
  });
  nextButton.addEventListener("click", () => {
    if (nextUrl) loadOrders(nextUrl);
  });

  list.addEventListener("click", async event => {
    const button = event.target.closest("[data-order-action='cancel']");
    if (!button) return;

    const confirmed = await ui.confirm({
      title: "Cancel this order?",
      message: "This will cancel the order. If payment was received, a refund must be handled by support.",
      confirmText: "Cancel order",
      danger: true
    });
    if (!confirmed) return;

    button.disabled = true;
    try {
      const result = await ui.api(button.dataset.cancelUrl, { method: "POST", body: {} });
      if (!result) return;
      ui.toast.success(result.message || "The order was cancelled.");
      await loadOrders(lastUrl);
    } catch (requestError) {
      errorMessage.textContent = requestError.message || "The order could not be cancelled.";
      setVisible(error, true);
    } finally {
      button.disabled = false;
    }
  });

  populateStatuses();
  loadOrders(page.dataset.ordersUrl);
})();
