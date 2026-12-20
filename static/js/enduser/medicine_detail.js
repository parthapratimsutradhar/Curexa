(function () {
  "use strict";

  const detail = document.getElementById("medicineDetail");
  if (!detail) return;

  const quantityInput = document.getElementById("medicineQuantity");
  const stockQuantity = Number.parseInt(detail.dataset.stockQuantity, 10) || 0;
  const errorMessage = document.getElementById("medicineActionError");
  const statusMessage = document.getElementById("medicineActionStatus");
  const actionButtons = [
    document.getElementById("addMedicineToCart"),
    document.getElementById("buyMedicineNow")
  ];

  function getQuantity() {
    const parsed = Number.parseInt(quantityInput.value, 10);
    if (!Number.isInteger(parsed)) return 1;
    return Math.max(1, Math.min(stockQuantity, parsed));
  }

  function updateQuantity() {
    if (stockQuantity < 1) return;
    quantityInput.value = String(getQuantity());
  }

  async function addToCart(redirectToCart) {
    if (stockQuantity < 1) return;
    updateQuantity();
    errorMessage.hidden = true;
    statusMessage.textContent = "Adding medicine to your cart...";
    actionButtons.forEach(button => { button.disabled = true; });
    try {
      const cart = await window.CurexaUI.addCartItem(detail.dataset.medicineId, getQuantity());
      if (!cart) return;
      window.CurexaUI.toast.success("Medicine added to your cart.");
      statusMessage.textContent = "Medicine added to your cart.";
      if (redirectToCart) window.location.assign(detail.dataset.cartUrl);
    } catch (requestError) {
      errorMessage.textContent = requestError.message;
      errorMessage.hidden = false;
      statusMessage.textContent = "";
    } finally {
      actionButtons.forEach(button => { button.disabled = stockQuantity < 1; });
    }
  }

  detail.addEventListener("click", event => {
    const stepButton = event.target.closest("[data-quantity-step]");
    if (stepButton && stockQuantity > 0) {
      quantityInput.value = String(getQuantity() + Number(stepButton.dataset.quantityStep));
      updateQuantity();
      return;
    }

    const thumbnail = event.target.closest("[data-image]");
    if (thumbnail) {
      const mainImage = document.getElementById("medicineMainImage");
      mainImage.dataset.fallbackUsed = "";
      window.CurexaUI.setImageFallback(mainImage);
      mainImage.src = thumbnail.dataset.image;
      detail.querySelectorAll(".cx-thumbnail-button").forEach(button => {
        const selected = button === thumbnail;
        button.classList.toggle("is-selected", selected);
        button.setAttribute("aria-pressed", String(selected));
      });
      return;
    }

    const cartAction = event.target.closest("[data-cart-action]");
    if (cartAction) addToCart(cartAction.dataset.cartAction === "buy");
  });

  quantityInput.addEventListener("change", updateQuantity);
  quantityInput.addEventListener("blur", updateQuantity);
  const mainImage = document.getElementById("medicineMainImage");
  if (mainImage) window.CurexaUI.setImageFallback(mainImage);
  detail.querySelectorAll(".cx-thumbnail-button img").forEach(image => window.CurexaUI.setImageFallback(image));
})();
