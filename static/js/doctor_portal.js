(function () {
  "use strict";

  function getCookie(name) {
    const match = document.cookie
      .split("; ")
      .find((entry) => entry.startsWith(`${name}=`));
    return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : "";
  }

  function errorMessage(data, fallback) {
    if (!data) return fallback;
    if (typeof data.detail === "string") return data.detail;
    if (typeof data.message === "string") return data.message;
    if (typeof data === "string") return data;

    const firstValue = Object.values(data).flat(Infinity)[0];
    return typeof firstValue === "string" ? firstValue : fallback;
  }

  async function request(url, options, retry = true) {
    const settings = options || {};
    const headers = new Headers(settings.headers || {});
    if (settings.body && !(settings.body instanceof FormData)) {
      headers.set("Content-Type", "application/json");
    }
    const csrfToken = getCookie("csrftoken");
    if (csrfToken) headers.set("X-CSRFToken", csrfToken);

    const response = await fetch(url, {
      credentials: "same-origin",
      ...settings,
      headers,
    });
    if (response.status === 401 && retry) {
      const refreshHeaders = { "Content-Type": "application/json" };
      if (csrfToken) refreshHeaders["X-CSRFToken"] = csrfToken;
      const refresh = await fetch("/api/doctor/token/refresh/", {
        method: "POST",
        credentials: "same-origin",
        headers: refreshHeaders,
        body: "{}",
      });
      if (refresh.ok) return request(url, settings, false);
      window.location.assign(
        "/doctor/login/?next=" + encodeURIComponent(window.location.pathname),
      );
    }
    let data = null;
    try {
      data = await response.json();
    } catch (_error) {
      data = null;
    }

    if (!response.ok) {
      const error = new Error(errorMessage(data, "The request could not be completed."));
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function formatDate(value) {
    if (!value) return "N/A";
    const date = new Date(`${value}T00:00:00`);
    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleDateString(undefined, {
          year: "numeric",
          month: "short",
          day: "numeric",
        });
  }

  function formatTime(value) {
    if (!value) return "N/A";
    const parts = String(value).split(":");
    if (parts.length < 2) return value;
    const date = new Date(2000, 0, 1, Number(parts[0]), Number(parts[1]));
    return date.toLocaleTimeString(undefined, {
      hour: "numeric",
      minute: "2-digit",
    });
  }

  function formatCurrency(value) {
    const amount = Number(value);
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 2,
    }).format(Number.isFinite(amount) ? amount : 0);
  }

  window.DoctorPortal = {
    request,
    escapeHtml,
    formatDate,
    formatTime,
    formatCurrency,
  };
})();
