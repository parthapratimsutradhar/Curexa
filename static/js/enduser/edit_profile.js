(function () {
  "use strict";

  const form = document.getElementById("patientProfileForm");
  if (!form) return;

  const submitButton = document.getElementById("saveProfile");
  const status = document.getElementById("profileSaveStatus");

  form.addEventListener("submit", event => {
    if (!form.reportValidity()) {
      event.preventDefault();
      return;
    }

    submitButton.disabled = true;
    submitButton.textContent = "Saving…";
    status.hidden = false;
    form.setAttribute("aria-busy", "true");
  });
})();
