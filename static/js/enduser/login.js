(function () {
  "use strict";

  const root = document.getElementById("loginRoot");
  if (!root) return;

  const emailForm = document.getElementById("emailForm");
  const otpForm = document.getElementById("otpForm");
  const googleSection = document.getElementById("googleSignInSection");
  const emailInput = document.getElementById("email");
  const userEmail = document.getElementById("userEmail");
  const otpInput = document.getElementById("otpCode");
  const status = document.getElementById("loginStatus");
  const resendButton = document.getElementById("resendOtpButton");
  const countdown = document.getElementById("resendCountdown");
  let countdownTimer;

  function showError(message) {
    status.textContent = message;
    status.setAttribute("role", "alert");
  }

  function redirectAfterLogin() {
    const requestedPath = new URLSearchParams(window.location.search).get("next") || "/";
    try {
      const destination = new URL(requestedPath, window.location.origin);
      if (destination.origin === window.location.origin) {
        window.location.assign(destination.pathname + destination.search + destination.hash);
        return;
      }
    } catch (_) {
      // Invalid redirect targets fall back to the patient home page.
    }
    window.location.assign("/");
  }

  function startCountdown() {
    window.clearInterval(countdownTimer);
    let seconds = 30;
    resendButton.disabled = true;
    countdown.textContent = seconds;
    countdownTimer = window.setInterval(() => {
      seconds -= 1;
      countdown.textContent = seconds;
      if (seconds <= 0) {
        window.clearInterval(countdownTimer);
        resendButton.disabled = false;
      }
    }, 1000);
  }

  async function sendOtp(email) {
    await window.CurexaUI.api("/send-otp/", {
      method: "POST",
      body: new URLSearchParams({ contact: email })
    });
  }

  emailForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!emailForm.reportValidity()) return;
    const email = emailInput.value.trim();
    const button = document.getElementById("sendOtpButton");
    button.disabled = true;
    status.textContent = "";
    try {
      await sendOtp(email);
      userEmail.textContent = email;
      emailForm.hidden = true;
      if (window.CurexaGoogleSignIn) window.CurexaGoogleSignIn.dismissPrompt();
      if (googleSection) googleSection.hidden = true;
      otpForm.hidden = false;
      startCountdown();
      otpInput.focus();
    } catch (error) {
      showError(error.message);
    } finally {
      button.disabled = false;
    }
  });

  otpInput.addEventListener("input", () => {
    otpInput.value = otpInput.value.replace(/\D/g, "").slice(0, 6);
  });

  otpForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!otpForm.reportValidity()) return;
    const button = document.getElementById("verifyOtpButton");
    button.disabled = true;
    status.textContent = "";
    try {
      await window.CurexaUI.api("/verify-otp/", {
        method: "POST",
        body: new URLSearchParams({ contact: userEmail.textContent, otp: otpInput.value })
      });
      await window.CurexaUI.api("/api/auth/patient/resolve/", {
        method: "POST",
        body: { email: userEmail.textContent }
      });
      redirectAfterLogin();
    } catch (error) {
      showError(error.message);
    } finally {
      button.disabled = false;
    }
  });

  resendButton.addEventListener("click", async () => {
    resendButton.disabled = true;
    try {
      await sendOtp(userEmail.textContent);
      status.textContent = "A new code was sent.";
      status.setAttribute("role", "status");
      startCountdown();
    } catch (error) {
      showError(error.message);
      resendButton.disabled = false;
    }
  });

  document.getElementById("changeEmailButton").addEventListener("click", () => {
    window.clearInterval(countdownTimer);
    otpForm.hidden = true;
    emailForm.hidden = false;
    if (googleSection) googleSection.hidden = false;
    status.textContent = "";
    emailInput.focus();
  });

})();
