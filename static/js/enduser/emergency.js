(function () {
  "use strict";

  const reminders = {
    cpr: "Call 112 now. Put the phone on speaker if possible and follow the emergency operator's instructions.",
    bleeding: "Call 112 now for severe bleeding. Follow the emergency operator's instructions and do not delay care.",
    burns: "Call 112 now for serious burns or breathing difficulty. Follow the emergency operator's instructions.",
    choking: "Call 112 now if the person cannot breathe, speak, or respond. Follow the emergency operator's instructions.",
    fracture: "Call 112 now for a serious injury or if it is unsafe to move the person. Follow the emergency operator's instructions.",
    stroke: "Call 112 now if stroke is suspected. Note when symptoms began and follow the emergency operator's instructions."
  };

  document.querySelectorAll("[data-first-aid]").forEach(button => {
    button.addEventListener("click", () => {
      const message = reminders[button.dataset.firstAid];
      if (!message) return;
      window.CurexaUI.modal.open({
        title: button.textContent.trim(),
        message: "<p>" + message + "</p>",
        size: "md",
        actions: [{ text: "Close", className: "cx-btn-secondary" }]
      });
    });
  });
})();
