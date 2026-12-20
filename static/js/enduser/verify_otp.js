(function () {
  "use strict";

  const form = document.getElementById("verifyOtpForm");
  if (!form) return;

  const email = document.getElementById("verifyEmail");
  const code = document.getElementById("verifyCode");
  const status = document.getElementById("verifyOtpStatus");
  const submit = document.getElementById("verifyOtpButton");

  code.addEventListener("input", () => {
    code.value = code.value.replace(/\D/g, "").slice(0, 6);
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    submit.disabled = true;
    status.textContent = "";
    try {
      await window.CurexaUI.api("/verify-otp/", {
        method: "POST",
        body: new URLSearchParams({ contact: email.value.trim(), otp: code.value })
      });
      await window.CurexaUI.api("/api/auth/patient/resolve/", {
        method: "POST",
        body: { email: email.value.trim() }
      });
      window.location.assign("/");
    } catch (error) {
      status.textContent = error.message;
      status.setAttribute("role", "alert");
    } finally {
      submit.disabled = false;
    }
  });
})();
