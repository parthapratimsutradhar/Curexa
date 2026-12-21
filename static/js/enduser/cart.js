(function () {
  "use strict";

  const page = document.getElementById("cartPage");
  if (!page) return;

  const loading = document.getElementById("cartLoading");
  const error = document.getElementById("cartError");
  const empty = document.getElementById("cartEmpty");
  const content = document.getElementById("cartContent");
  const itemsContainer = document.getElementById("cartItems");
  const itemCount = document.getElementById("cartItemCount");
  const prescriptionSection = document.getElementById("prescriptionSection");
  const prescriptionSelection = document.getElementById("prescriptionSelection");
  const checkoutButton = document.getElementById("checkoutButton");
  const checkoutStatus = document.getElementById("checkoutStatus");
  const modalTemplate = document.getElementById("prescriptionManagerTemplate");
  const addressTemplate = document.getElementById("deliveryAddressTemplate");
  const state = {
    cart: null,
    prescriptions: [],
    doctorPrescriptions: [],
    needsPrescription: false,
    stockIssue: false,
    checkoutPending: false,
    deliveryDetails: null,
    resumeCheckoutAfterAddress: false
  };

  function imageSource(images) {
    if (!Array.isArray(images) || !images.length) return page.dataset.fallbackImage;
    const first = images[0];
    if (typeof first === "string") return first;
    return first.url || first.secure_url || page.dataset.fallbackImage;
  }

  function element(tagName, className, text) {
    const node = document.createElement(tagName);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function cartItemCard(item) {
    const card = element("article", "cx-card cx-cart-item");
    const image = element("img", "cx-cart-item-image");
    image.src = imageSource(item.images);
    image.alt = item.name;
    image.dataset.fallback = page.dataset.fallbackImage;
    window.CurexaUI.setImageFallback(image);

    const details = element("div", "cx-cart-item-details");
    const name = element("h3", "h6 mb-1", item.name);
    const manufacturer = element("p", "text-secondary mb-2", item.manufacturer || "Manufacturer not provided");
    const badges = element("div", "cx-product-meta mb-2");
    badges.appendChild(element("span", "cx-badge " + (item.is_prescription_required ? "cx-badge-warning" : "cx-badge-neutral"),
      item.is_prescription_required ? "Prescription required" : "No prescription required"));
    if (Number(item.available_quantity) < 1) {
      badges.appendChild(element("span", "cx-badge cx-badge-danger", "Out of stock"));
    } else if (Number(item.quantity) > Number(item.available_quantity)) {
      badges.appendChild(element("span", "cx-badge cx-badge-warning", "Only " + item.available_quantity + " available"));
    }
    details.append(name, manufacturer, badges);

    const price = element("p", "fw-bold mb-2", window.CurexaUI.formatINR(item.total_price));
    const quantityControls = element("div", "cx-cart-quantity");
    const decrease = element("button", "cx-btn cx-btn-secondary cx-btn-sm", "−");
    decrease.type = "button";
    decrease.dataset.cartAction = "decrease";
    decrease.dataset.itemId = item.cart_item_id;
    decrease.setAttribute("aria-label", "Decrease " + item.name + " quantity");
    decrease.disabled = Number(item.quantity) <= 1 || Number(item.available_quantity) < 1;
    const quantity = element("input", "cx-input cx-cart-quantity-input");
    const availableQuantity = Number(item.available_quantity);
    quantity.type = "number";
    quantity.id = "cartQuantity-" + item.cart_item_id;
    quantity.name = "quantity";
    quantity.min = "1";
    quantity.max = String(Math.max(1, availableQuantity));
    quantity.value = String(item.quantity);
    quantity.inputMode = "numeric";
    quantity.dataset.cartQuantity = item.cart_item_id;
    quantity.setAttribute("aria-label", item.name + " quantity");
    quantity.disabled = availableQuantity < 1;
    const increase = element("button", "cx-btn cx-btn-secondary cx-btn-sm", "+");
    increase.type = "button";
    increase.dataset.cartAction = "increase";
    increase.dataset.itemId = item.cart_item_id;
    increase.setAttribute("aria-label", "Increase " + item.name + " quantity");
    increase.disabled = Number(item.quantity) >= Number(item.available_quantity);
    quantityControls.append(decrease, quantity, increase);

    const remove = element("button", "cx-btn cx-btn-link cx-cart-remove", "Remove");
    remove.type = "button";
    remove.dataset.cartAction = "remove";
    remove.dataset.itemId = item.cart_item_id;
    remove.setAttribute("aria-label", "Remove " + item.name + " from cart");

    const actionColumn = element("div", "cx-cart-item-actions");
    actionColumn.append(price, quantityControls, remove);
    card.append(image, details, actionColumn);
    return card;
  }

  function updateCheckoutAvailability() {
    const hasItems = Boolean(state.cart && state.cart.items.length);
    const hasPrescription = Boolean(prescriptionSelection.value);
    checkoutButton.disabled = !hasItems || state.stockIssue ||
      (state.needsPrescription && !hasPrescription) || state.checkoutPending;
    if (state.checkoutPending) {
      checkoutStatus.textContent = "Preparing secure checkout...";
    } else if (state.stockIssue) {
      checkoutStatus.textContent = "Remove out-of-stock items or reduce quantities to available stock before checkout.";
    } else if (checkoutStatus.textContent === "Preparing secure checkout...") {
      checkoutStatus.textContent = "";
    }
  }

  function readAddressForm(form) {
    const formData = new FormData(form);
    return {
      house_number: String(formData.get("house_number") || "").trim(),
      street: String(formData.get("street") || "").trim(),
      city: String(formData.get("city") || "").trim(),
      state: String(formData.get("state") || "").trim(),
      pin_code: String(formData.get("pin_code") || "").trim(),
      country: String(formData.get("country") || "").trim(),
      phone: String(formData.get("phone") || "").trim()
    };
  }

  function addressIsComplete(details) {
    return Boolean(
      details &&
      details.street &&
      details.city &&
      details.state &&
      details.pin_code &&
      details.country &&
      details.phone
    );
  }

  function updateAddressSummary() {
    const summary = document.getElementById("deliveryAddressSummary");
    const editButton = document.getElementById("editDeliveryAddress");
    const errorMessage = document.getElementById("deliveryAddressError");
    if (!addressIsComplete(state.deliveryDetails)) {
      summary.textContent = "Add the address and phone for this delivery.";
      editButton.textContent = "Add delivery details";
      errorMessage.hidden = false;
      errorMessage.textContent = "Delivery details are required before payment.";
      return;
    }

    const details = state.deliveryDetails;
    summary.textContent = [
      details.house_number,
      details.street,
      [details.city, details.state].filter(Boolean).join(", "),
      details.pin_code,
      details.country,
      "Phone: " + details.phone
    ].filter(Boolean).join(" · ");
    editButton.textContent = "Edit delivery details";
    errorMessage.hidden = true;
    errorMessage.textContent = "";
  }

  function openDeliveryAddressModal() {
    const content = addressTemplate.content.cloneNode(true);
    window.CurexaUI.modal.open({
      id: "deliveryAddressModal",
      title: "Delivery details",
      content,
      actions: [{ text: "Close", className: "cx-btn-secondary" }]
    });
    const form = document.getElementById("deliveryAddressForm");
    const initialAddress = state.deliveryDetails;
    if (initialAddress) {
      Object.keys(initialAddress).forEach(name => {
        const input = form.elements.namedItem(name);
        if (input) input.value = initialAddress[name];
      });
    }
  }

  function renderPrescriptionOptions(selectedId) {
    const selected = selectedId || prescriptionSelection.value;
    const choices = [
      ...state.prescriptions.map(prescription => ({
        value: "upload:" + prescription.id,
        label: "Uploaded · " + window.CurexaUI.formatDate(prescription.uploaded_at) +
          " · " + String(prescription.status || "available").toLowerCase()
      })),
      ...state.doctorPrescriptions.map(prescription => ({
        value: "doctor:" + prescription.id,
        label: "Dr. " + prescription.doctor + " · valid until " +
          window.CurexaUI.formatDate(prescription.valid_until)
      }))
    ];
    prescriptionSelection.replaceChildren();
    prescriptionSelection.appendChild(element("option", "", choices.length ? "Select a prescription" : "No valid prescriptions available"));
    prescriptionSelection.options[0].value = "";
    choices.forEach(choice => {
      const option = element("option", "", choice.label);
      option.value = choice.value;
      prescriptionSelection.appendChild(option);
    });
    if (selected && choices.some(choice => choice.value === selected)) {
      prescriptionSelection.value = selected;
    }
    updateCheckoutAvailability();
  }

  function showPrescriptionLoadError() {
    prescriptionSelection.replaceChildren(element("option", "", "Could not load prescriptions"));
    prescriptionSelection.options[0].value = "";
    updateCheckoutAvailability();
  }

  function renderCart(cart) {
    state.cart = cart;
    window.CurexaUI.updateCartBadge(cart);
    loading.hidden = true;
    loading.setAttribute("aria-busy", "false");
    error.hidden = true;

    const items = Array.isArray(cart.items) ? cart.items : [];
    state.stockIssue = items.some(item => Number(item.available_quantity) < Number(item.quantity));
    itemCount.textContent = cart.total_items + (cart.total_items === 1 ? " item" : " items");
    document.getElementById("cartSubtotal").textContent = window.CurexaUI.formatINR(cart.subtotal);
    document.getElementById("cartTax").textContent = window.CurexaUI.formatINR(cart.gst_amount);
    document.getElementById("cartTaxSplit").textContent =
      window.CurexaUI.formatINR(cart.cgst) + " / " + window.CurexaUI.formatINR(cart.sgst);
    document.getElementById("cartTotal").textContent = window.CurexaUI.formatINR(cart.total_price);

    state.needsPrescription = items.some(item => item.is_prescription_required);
    prescriptionSection.hidden = !state.needsPrescription;
    empty.hidden = items.length > 0;
    content.hidden = items.length === 0;
    itemsContainer.replaceChildren(...items.map(cartItemCard));
    updateCheckoutAvailability();

    if (state.needsPrescription && !state.prescriptionsLoaded) {
      loadPrescriptions().catch(showPrescriptionLoadError);
    }
  }

  async function loadCart() {
    loading.hidden = false;
    loading.setAttribute("aria-busy", "true");
    error.hidden = true;
    try {
      const cart = await window.CurexaUI.api(page.dataset.cartApiUrl);
      if (cart) renderCart(cart);
    } catch (requestError) {
      loading.hidden = true;
      loading.setAttribute("aria-busy", "false");
      error.hidden = false;
    }
  }

  function renderPrescriptionList(container, listError) {
    if (!container) return;
    if (listError) listError.hidden = true;
    container.replaceChildren();
    if (!state.prescriptions.length) {
      container.appendChild(element("p", "cx-empty-state", "No prescriptions uploaded yet."));
      return;
    }
    state.prescriptions.forEach(prescription => {
      const row = element("div", "cx-prescription-row");
      const label = element(
        "span",
        "",
        "Uploaded " + window.CurexaUI.formatDate(prescription.uploaded_at) + " · " + prescription.status.toLowerCase()
      );
      const actions = element("div", "cx-prescription-actions");
      const viewLink = element("a", "cx-btn cx-btn-secondary cx-btn-sm", "View");
      viewLink.href = page.dataset.prescriptionsUrl + encodeURIComponent(prescription.id) + "/file/";
      viewLink.target = "_blank";
      viewLink.rel = "noopener";
      const deleteButton = element("button", "cx-btn cx-btn-danger cx-btn-sm", "Delete");
      deleteButton.type = "button";
      deleteButton.dataset.prescriptionAction = "delete";
      deleteButton.dataset.prescriptionId = prescription.id;
      actions.append(viewLink, deleteButton);
      row.append(label, actions);
      container.appendChild(row);
    });
  }

  async function loadPrescriptions() {
    const responses = await Promise.all([
      window.CurexaUI.api(page.dataset.prescriptionsUrl),
      window.CurexaUI.api(page.dataset.doctorPrescriptionsUrl + "?page_size=50")
    ]);
    if (!responses[0] || !responses[1]) return;
    state.prescriptions = responses[0];
    const today = page.dataset.today;
    state.doctorPrescriptions = (responses[1].results || []).filter(prescription =>
      prescription.valid_until && prescription.valid_until >= today
    );
    state.prescriptionsLoaded = true;
    renderPrescriptionOptions();
    renderPrescriptionList(
      document.getElementById("prescriptionList"),
      document.getElementById("prescriptionListError")
    );
    return responses[0];
  }

  function openPrescriptionManager() {
    const content = modalTemplate.content.cloneNode(true);
    window.CurexaUI.modal.open({
      id: "prescriptionManagerModal",
      title: "Manage prescriptions",
      content,
      actions: [{ text: "Close", className: "cx-btn-secondary" }]
    });
    const list = document.getElementById("prescriptionList");
    const listError = document.getElementById("prescriptionListError");
    list.textContent = "Loading prescriptions...";
    loadPrescriptions().catch(requestError => {
      list.textContent = "";
      listError.textContent = "Prescriptions could not be loaded. Please retry.";
      listError.hidden = false;
    });
  }

  function showResultModal(title, message, orderUrl) {
    const body = element("div", "cx-checkout-result");
    body.appendChild(element("p", "", message));
    if (orderUrl) {
      const link = element("a", "cx-btn cx-btn-primary", "View order");
      link.href = orderUrl;
      body.appendChild(link);
    }
    window.CurexaUI.modal.open({
      id: "checkoutResultModal",
      title,
      content: body,
      actions: [{ text: "Close", className: "cx-btn-secondary" }]
    });
  }

  function setCheckoutPending(pending) {
    state.checkoutPending = pending;
    updateCheckoutAvailability();
  }

  async function verifyPayment(response) {
    try {
      const result = await window.CurexaUI.api(page.dataset.verifyUrl, {
        method: "POST",
        body: response
      });
      if (!result || result.status !== "success" || !result.order_url) {
        throw new Error("Payment could not be verified. Your cart has been retained.");
      }
      setCheckoutPending(false);
      showResultModal(
        result.stock_issue ? "Payment received — order needs attention" : "Payment verified",
        result.message || "Your order is confirmed by the payment provider.",
        result.order_url
      );
      await loadCart();
    } catch (requestError) {
      setCheckoutPending(false);
      showResultModal("Payment verification failed", requestError.message || "We could not verify this payment. Your cart has been retained.");
    }
  }

  async function beginCheckout() {
    if (!state.cart || !state.cart.items.length) return;
    if (!addressIsComplete(state.deliveryDetails)) {
      state.resumeCheckoutAfterAddress = true;
      openDeliveryAddressModal();
      return;
    }
    if (state.needsPrescription && !prescriptionSelection.value) {
      checkoutStatus.textContent = "Select or upload a prescription to continue.";
      prescriptionSelection.focus();
      return;
    }

    setCheckoutPending(true);
    try {
      const response = await window.CurexaUI.api(page.dataset.checkoutUrl, {
        method: "POST",
        body: {
          prescription_id: prescriptionSelection.value.startsWith("upload:")
            ? prescriptionSelection.value.slice("upload:".length)
            : null,
          doctor_prescription_id: prescriptionSelection.value.startsWith("doctor:")
            ? prescriptionSelection.value.slice("doctor:".length)
            : null,
          address_id: page.dataset.addressId,
          delivery_address: {
            house_number: state.deliveryDetails.house_number,
            street: state.deliveryDetails.street,
            city: state.deliveryDetails.city,
            state: state.deliveryDetails.state,
            pin_code: state.deliveryDetails.pin_code,
            country: state.deliveryDetails.country
          },
          delivery_phone: state.deliveryDetails.phone
        }
      });
      if (!response) {
        setCheckoutPending(false);
        return;
      }
      const payment = response.data && response.data.payment;
      if (!payment || !payment.razorpay_order_id || !payment.order_id) {
        throw new Error("Checkout could not be started.");
      }
      if (typeof window.Razorpay !== "function") {
        throw new Error("Secure payment checkout is currently unavailable.");
      }

      const options = {
        key: payment.key_id,
        amount: payment.amount,
        currency: payment.currency,
        name: "Curexa",
        description: "Medicine order",
        order_id: payment.razorpay_order_id,
        prefill: {
          name: response.data.customer_name || "",
          email: response.data.customer_email || ""
        },
        handler: verifyPayment,
        modal: {
          ondismiss: () => {
            if (state.checkoutPending) {
              setCheckoutPending(false);
              showResultModal("Payment not completed", "Your cart is saved. You can try checkout again when ready.");
            }
          }
        }
      };
      const razorpay = new window.Razorpay(options);
      razorpay.on("payment.failed", paymentFailure => {
        setCheckoutPending(false);
        const message = paymentFailure && paymentFailure.error && paymentFailure.error.description;
        showResultModal("Payment failed", message || "The payment was not completed. Your cart is saved.");
      });
      razorpay.open();
    } catch (requestError) {
      setCheckoutPending(false);
      showResultModal("Checkout failed", requestError.message || "Checkout could not be started. Your cart is saved.");
    }
  }

  itemsContainer.addEventListener("click", async event => {
    const button = event.target.closest("[data-cart-action]");
    if (!button) return;
    const itemId = button.dataset.itemId;
    const item = state.cart.items.find(cartItem => cartItem.cart_item_id === itemId);
    if (!item) return;

    if (button.dataset.cartAction === "remove") {
      const confirmed = await window.CurexaUI["confirm"]({
        title: "Remove medicine?",
        message: "Remove " + item.name + " from your cart?",
        confirmText: "Remove",
        danger: true
      });
      if (!confirmed) return;
      try {
        const cart = await window.CurexaUI.api(page.dataset.cartItemsUrl + encodeURIComponent(itemId) + "/", { method: "DELETE" });
        if (cart) renderCart(cart);
      } catch (requestError) {
        await loadCart();
      }
      return;
    }

    const nextQuantity = Number(item.quantity) + (button.dataset.cartAction === "increase" ? 1 : -1);
    if (nextQuantity < 1 || nextQuantity > Number(item.available_quantity)) return;
    await updateItemQuantity(itemId, nextQuantity);
  });

  async function updateItemQuantity(itemId, quantity) {
    try {
      const cart = await window.CurexaUI.api(page.dataset.cartItemsUrl + encodeURIComponent(itemId) + "/", {
        method: "PATCH",
        body: { quantity }
      });
      if (cart) renderCart(cart);
    } catch (requestError) {
      await loadCart();
    }
  }

  itemsContainer.addEventListener("change", event => {
    const input = event.target.closest("[data-cart-quantity]");
    if (!input || !state.cart) return;
    const item = state.cart.items.find(cartItem => cartItem.cart_item_id === input.dataset.cartQuantity);
    if (!item) return;
    const quantity = Number.parseInt(input.value, 10);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > Number(item.available_quantity)) {
      input.value = String(item.quantity);
      return;
    }
    updateItemQuantity(item.cart_item_id, quantity);
  });

  document.addEventListener("submit", async event => {
    if (event.target.id === "deliveryAddressForm") {
      event.preventDefault();
      const form = event.target;
      if (!form.reportValidity()) return;
      state.deliveryDetails = readAddressForm(form);
      if (!addressIsComplete(state.deliveryDetails)) {
        const errorMessage = document.getElementById("deliveryAddressFormError");
        errorMessage.textContent = "Complete every required delivery field.";
        errorMessage.hidden = false;
        return;
      }
      updateAddressSummary();
      window.CurexaUI.modal.close(document.getElementById("deliveryAddressModal"));
      if (state.resumeCheckoutAfterAddress) {
        state.resumeCheckoutAfterAddress = false;
        beginCheckout();
      }
      return;
    }
    if (event.target.id !== "prescriptionUploadForm") return;
    event.preventDefault();
    const form = event.target;
    const input = form.querySelector("[name='file']");
    const file = input.files[0];
    const uploadError = document.getElementById("prescriptionUploadError");
    const uploadButton = document.getElementById("uploadPrescriptionButton");
    const validExtension = file && /\.(pdf|jpe?g|png)$/i.test(file.name);
    if (!file || !validExtension) {
      uploadError.textContent = "Choose a PDF, JPG, JPEG, or PNG file.";
      uploadError.hidden = false;
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      uploadError.textContent = "File size must not exceed 5 MB.";
      uploadError.hidden = false;
      return;
    }

    uploadButton.disabled = true;
    uploadError.hidden = true;
    try {
      const uploaded = await window.CurexaUI.api(page.dataset.prescriptionsUrl, {
        method: "POST",
        formData: new FormData(form)
      });
      if (!uploaded) return;
      state.prescriptions.unshift(uploaded);
      state.prescriptionsLoaded = true;
      form.reset();
      renderPrescriptionOptions(uploaded.id);
      renderPrescriptionList(
        document.getElementById("prescriptionList"),
        document.getElementById("prescriptionListError")
      );
      window.CurexaUI.toast.success("Prescription uploaded.");
    } catch (requestError) {
      uploadError.textContent = requestError.message || "Prescription upload failed.";
      uploadError.hidden = false;
    } finally {
      uploadButton.disabled = false;
    }
  });

  document.addEventListener("click", async event => {
    if (event.target.closest("#managePrescriptions")) {
      openPrescriptionManager();
      return;
    }
    const deleteButton = event.target.closest("[data-prescription-action='delete']");
    if (!deleteButton) return;
    const prescriptionId = deleteButton.dataset.prescriptionId;
    const confirmed = await window.CurexaUI["confirm"]({
      title: "Delete prescription?",
      message: "This permanently deletes the uploaded file.",
      confirmText: "Delete",
      danger: true
    });
    if (!confirmed) return;
    try {
      await window.CurexaUI.api(page.dataset.prescriptionsUrl + encodeURIComponent(prescriptionId) + "/", {
        method: "DELETE"
      });
      state.prescriptions = state.prescriptions.filter(prescription => prescription.id !== prescriptionId);
      renderPrescriptionOptions();
      renderPrescriptionList(
        document.getElementById("prescriptionList"),
        document.getElementById("prescriptionListError")
      );
      window.CurexaUI.toast.success("Prescription deleted.");
    } catch (requestError) {
      const listError = document.getElementById("prescriptionListError");
      if (listError) {
        listError.textContent = requestError.message || "Prescription could not be deleted.";
        listError.hidden = false;
      }
    }
  });

  prescriptionSelection.addEventListener("change", updateCheckoutAvailability);
  document.getElementById("editDeliveryAddress").addEventListener("click", openDeliveryAddressModal);
  document.getElementById("retryCart").addEventListener("click", loadCart);
  checkoutButton.addEventListener("click", beginCheckout);
  state.deliveryDetails = readAddressForm(addressTemplate.content.querySelector("form"));
  updateAddressSummary();
  loadCart();
})();
