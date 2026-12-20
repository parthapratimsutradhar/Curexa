(function () {
  "use strict";

  const root = document.getElementById("loginRoot");
  if (!root) return;

  const emailForm = document.getElementById("emailForm");
  const otpForm = document.getElementById("otpForm");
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
      document.getElementById("googleSignInSection").hidden = true;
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
      const requestedPath = new URLSearchParams(window.location.search).get("next") || "/";
      window.location.assign(requestedPath.startsWith("/") && !requestedPath.startsWith("//") ? requestedPath : "/");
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
    document.getElementById("googleSignInSection").hidden = false;
    status.textContent = "";
    emailInput.focus();
  });

  let googleInitAttempts = 0;
  function initializeGoogleSignIn() {
    const clientId = root.dataset.googleClientId;
    if (!clientId) {
      document.getElementById("googleSignInSection").hidden = true;
      return;
    }
    if (!window.google || !window.google.accounts || !window.google.accounts.id) {
      googleInitAttempts += 1;
      if (googleInitAttempts > 40) {
        showError("Google sign-in is unavailable. Use email sign-in instead.");
        return;
      }
      window.setTimeout(initializeGoogleSignIn, 250);
      return;
    }
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: async response => {
        try {
          await window.CurexaUI.api("/api/auth/google/", {
            method: "POST",
            body: { credential: response.credential }
          });
          window.location.assign("/");
        } catch (error) {
          showError(error.message);
        }
      }
    });
    window.google.accounts.id.renderButton(document.getElementById("googleBtnContainer"), {
      theme: "outline",
      size: "large",
      text: "continue_with"
    });
  }

  initializeGoogleSignIn();
})();
