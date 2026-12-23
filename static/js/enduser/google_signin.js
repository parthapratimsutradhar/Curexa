(function () {
  "use strict";

  const root = document.querySelector("[data-google-client-id]");
  if (!root) return;

  const clientId = root.dataset.googleClientId;
  if (!clientId) return;

  const buttonContainer = document.getElementById("googleBtnContainer");
  const status = document.getElementById("googleLoginStatus") || document.getElementById("loginStatus");
  let initAttempts = 0;

  function showError(message) {
    if (!status) return;
    status.textContent = message;
    status.hidden = false;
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

  async function handleCredential(response) {
    if (!response || typeof response.credential !== "string" || !response.credential.trim()) {
      showError("Google did not return a sign-in credential. Please try again.");
      return;
    }

    try {
      await window.CurexaUI.api("/api/auth/google/", {
        method: "POST",
        body: { credential: response.credential }
      });
      redirectAfterLogin();
    } catch (error) {
      showError(error.message);
    }
  }

  function initialize() {
    if (!window.google || !window.google.accounts || !window.google.accounts.id) {
      initAttempts += 1;
      if (initAttempts > 40) {
        showError("Google sign-in is unavailable. Use email sign-in instead.");
        return;
      }
      window.setTimeout(initialize, 250);
      return;
    }

    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: handleCredential
    });

    if (buttonContainer) {
      window.google.accounts.id.renderButton(buttonContainer, {
        theme: "outline",
        size: "large",
        text: "continue_with"
      });
    }

    if (root.dataset.googleOneTap === "true") {
      window.google.accounts.id.prompt();
    }
  }

  window.CurexaGoogleSignIn = {
    dismissPrompt() {
      if (
        window.google &&
        window.google.accounts &&
        window.google.accounts.id &&
        typeof window.google.accounts.id.cancel === "function"
      ) {
        window.google.accounts.id.cancel();
      }
    }
  };

  initialize();
})();
