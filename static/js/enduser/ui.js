(function () {
  "use strict";

  const state = { modalReturnFocus: null, scrollLocked: false };
  let razorpayLoadPromise = null;
  const root = document.documentElement;
  const orderStatuses = Object.freeze({
    1: Object.freeze({ label: "Processing", badgeClass: "cx-badge-warning", canCancel: true, canReorder: false }),
    2: Object.freeze({ label: "Shipped", badgeClass: "cx-badge-info", canCancel: false, canReorder: false }),
    3: Object.freeze({ label: "Delivered", badgeClass: "cx-badge-success", canCancel: false, canReorder: true }),
    4: Object.freeze({ label: "Cancelled", badgeClass: "cx-badge-neutral", canCancel: false, canReorder: true }),
    5: Object.freeze({ label: "Pending payment", badgeClass: "cx-badge-warning", canCancel: false, canReorder: false }),
    6: Object.freeze({ label: "Stock issue", badgeClass: "cx-badge-danger", canCancel: false, canReorder: false })
  });
  const appointmentStatuses = Object.freeze({
    1: Object.freeze({ label: "Scheduled", badgeClass: "cx-badge-info" }),
    2: Object.freeze({ label: "Confirmed", badgeClass: "cx-badge-success" }),
    3: Object.freeze({ label: "Cancelled", badgeClass: "cx-badge-neutral" }),
    4: Object.freeze({ label: "Completed", badgeClass: "cx-badge-success" }),
    5: Object.freeze({ label: "Pending payment", badgeClass: "cx-badge-warning" })
  });
  const labBookingStatuses = Object.freeze({
    1: Object.freeze({ label: "Awaiting payment", badgeClass: "cx-badge-warning" }),
    2: Object.freeze({ label: "Completed", badgeClass: "cx-badge-success" }),
    3: Object.freeze({ label: "Cancelled", badgeClass: "cx-badge-neutral" }),
    4: Object.freeze({ label: "Booked", badgeClass: "cx-badge-info" })
  });

  function getOrderStatus(value) {
    return orderStatuses[Number(value)] || {
      label: "Unknown status",
      badgeClass: "cx-badge-neutral",
      canCancel: false,
      canReorder: false
    };
  }

  function getAppointmentStatus(value) {
    return appointmentStatuses[Number(value)] || {
      label: "Unknown status",
      badgeClass: "cx-badge-neutral"
    };
  }

  function getLabBookingStatus(value) {
    return labBookingStatuses[Number(value)] || {
      label: "Unknown status",
      badgeClass: "cx-badge-neutral"
    };
  }

  function getCookie(name) {
    const match = document.cookie.match(new RegExp("(?:^|; )" + name.replace(/([.$?*|{}()[\]\\/+^])/g, "\\$1") + "=([^;]*)"));
    return match ? decodeURIComponent(match[1]) : null;
  }

  function toast(type, message) {
    let region = document.querySelector(".cx-toast-region");
    if (!region) {
      region = document.createElement("div");
      region.className = "cx-toast-region";
      region.setAttribute("aria-live", "polite");
      region.setAttribute("aria-label", "Notifications");
      document.body.appendChild(region);
    }
    const item = document.createElement("div");
    item.className = "cx-toast cx-toast-" + type;
    item.setAttribute("role", type === "error" ? "alert" : "status");
    item.textContent = message;
    region.appendChild(item);
    window.setTimeout(() => item.remove(), 5000);
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    if (state.scrollLocked) {
      document.body.style.overflow = "";
      state.scrollLocked = false;
    }
    if (state.modalReturnFocus) state.modalReturnFocus.focus();
  }

  function openModal(options) {
    state.modalReturnFocus = document.activeElement;
    let modal = document.getElementById(options.id || "cx-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = options.id || "cx-modal";
      modal.className = "cx-modal-overlay";
      modal.innerHTML =
        '<div class="cx-modal-dialog ' + (options.size ? "cx-modal-" + options.size : "") + '" role="dialog" aria-modal="true" tabindex="-1">' +
        '<div class="cx-modal-header"><h2 class="h5 mb-0"></h2><button type="button" class="cx-btn-icon cx-modal-close" aria-label="Close"><i class="fas fa-xmark"></i></button></div>' +
        '<div class="cx-modal-body"></div><div class="cx-modal-footer"></div></div>';
      document.body.appendChild(modal);
    }
    const dialog = modal.querySelector(".cx-modal-dialog");
    const heading = modal.querySelector(".cx-modal-header h2");
    heading.id = modal.id + "-title";
    heading.textContent = options.title || "";
    dialog.setAttribute("aria-labelledby", heading.id);
    const body = modal.querySelector(".cx-modal-body");
    if (options.content instanceof Node) {
      body.replaceChildren(options.content);
    } else {
      body.innerHTML = options.message || "";
    }
    const footer = modal.querySelector(".cx-modal-footer");
    footer.innerHTML = "";
    (options.actions || []).forEach(action => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "cx-btn " + (action.className || "cx-btn-primary");
      button.textContent = action.text;
      button.addEventListener("click", () => {
        if (action.close !== false) closeModal(modal);
        if (action.handler) action.handler();
      });
      footer.appendChild(button);
    });
    modal.setAttribute("aria-hidden", "false");
    modal.classList.add("is-open");
    document.body.style.overflow = "hidden";
    state.scrollLocked = true;
    modal.querySelector(".cx-modal-close").addEventListener("click", () => closeModal(modal), { once: true });
    modal.queryOn = modal;
    modal.addEventListener("click", event => { if (event.target === modal) closeModal(modal); });
    dialog.focus();
  }

  function confirm(options) {
    return new Promise(resolve => {
      openModal({
        title: options.title || "Confirm",
        message: options.message || "",
        size: "sm",
        actions: [
          { text: options.cancelText || "Cancel", className: "cx-btn-secondary", handler: () => resolve(false) },
          { text: options.confirmText || "Confirm", className: options.danger ? "cx-btn-danger" : "cx-btn-primary", handler: () => resolve(true) }
        ]
      });
    });
  }

  async function api(url, options) {
    options = options || {};
    const method = (options.method || "GET").toUpperCase();
    const headers = options.headers ? new Headers(options.headers) : new Headers();
    let body = options.formData || options.body;
    const isFormData = body instanceof FormData;
    const isSearchParams = body instanceof URLSearchParams;
    if (isSearchParams && method !== "GET" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8");
    } else if (body && !isFormData && !isSearchParams && method !== "GET") {
      if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }
    if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
      const csrf = getCookie("csrftoken");
      if (csrf) headers.set("X-CSRFToken", csrf);
    }
    const response = await fetch(url, { method, credentials: "include", headers, body: body || undefined });
    if (response.status === 401) {
      try {
        const refreshHeaders = { "Content-Type": "application/json" };
        const csrf = getCookie("csrftoken");
        if (csrf) refreshHeaders["X-CSRFToken"] = csrf;
        const refresh = await fetch("/api/token/refresh/", { method: "POST", credentials: "include", headers: refreshHeaders, body: "{}" });
        if (!refresh.ok) throw new Error("refresh failed");
        return api(url, options);
      } catch (_) {
        window.location.href = "/login/?next=" + encodeURIComponent(window.location.pathname);
        return null;
      }
    }
    let payload = null;
    try { payload = await response.json(); } catch (_) { payload = {}; }
    if (!response.ok) {
      const message = payload.detail || payload.error || payload.message || "The request could not be completed.";
      if (!options.suppressToast) toast("error", message);
      throw new Error(message);
    }
    return payload;
  }

  function loadRazorpay() {
    if (typeof window.Razorpay === "function") return Promise.resolve();
    if (razorpayLoadPromise) return razorpayLoadPromise;
    razorpayLoadPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.async = true;
      script.onload = () => {
        if (typeof window.Razorpay === "function") resolve();
        else reject(new Error("Secure payment checkout is currently unavailable."));
      };
      script.onerror = () => reject(new Error("Secure payment checkout could not be loaded."));
      document.head.appendChild(script);
    }).catch(error => {
      razorpayLoadPromise = null;
      throw error;
    });
    return razorpayLoadPromise;
  }

  function formatINR(value) {
    return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(Number(value || 0));
  }

  async function addCartItem(medicineId, quantity) {
    const cart = await api("/api/cart/items/", {
      method: "POST",
      body: { medicine_id: medicineId, quantity: quantity || 1 }
    });
    updateCartBadge(cart);
    return cart;
  }

  function updateCartBadge(cart) {
    const badge = document.getElementById("cart-count");
    if (badge && cart && Number.isFinite(Number(cart.total_items))) {
      badge.textContent = String(cart.total_items);
    }
  }

  function setImageFallback(image) {
    image.addEventListener("error", () => {
      const fallback = image.dataset.fallback;
      if (fallback && !image.dataset.fallbackUsed) {
        image.dataset.fallbackUsed = "true";
        image.src = fallback;
      }
    }, { once: true });
  }

  window.CurexaUI = {
    modal: { open: openModal, close: closeModal },
    toast: { success: message => toast("success", message), error: message => toast("error", message), info: message => toast("info", message) },
    confirm,
    api,
    loadRazorpay,
    addCartItem,
    updateCartBadge,
    setImageFallback,
    formatINR,
    formatDate: value => value ? new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" }).format(new Date(value)) : "",
    formatTime: value => value ? new Intl.DateTimeFormat("en-IN", { timeStyle: "short" }).format(new Date(value)) : "",
    orderStatus: getOrderStatus,
    orderStatuses,
    appointmentStatus: getAppointmentStatus,
    appointmentStatuses,
    labBookingStatus: getLabBookingStatus,
    labBookingStatuses
  };

  document.addEventListener("keydown", event => {
    const open = document.querySelector(".cx-modal-overlay.is-open");
    if (!open) return;
    if (event.key === "Escape") {
      closeModal(open);
      return;
    }
    if (event.key !== "Tab") return;

    const dialog = open.querySelector(".cx-modal-dialog");
    const focusable = Array.from(
      open.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')
    ).filter(element => element.getClientRects().length > 0);
    if (!focusable.length) {
      event.preventDefault();
      dialog.focus();
      return;
    }

    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (!open.contains(document.activeElement) || document.activeElement === dialog) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
})();
