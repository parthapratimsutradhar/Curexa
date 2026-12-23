(function () {
  "use strict";

  const page = document.getElementById("chatAssistant");
  if (!page) return;

  const form = document.getElementById("chatForm");
  const input = document.getElementById("chatInput");
  const send = document.getElementById("chatSend");
  const messages = document.getElementById("chatMessages");
  const loading = document.getElementById("chatLoading");
  const error = document.getElementById("chatError");
  const errorMessage = document.getElementById("chatErrorMessage");
  const retry = document.getElementById("chatRetry");
  const prompts = Array.from(document.querySelectorAll("[data-chat-prompt]"));
  const userHistory = [];
  let busy = false;
  let lastFailedMessage = "";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function appendTextMessage(className, heading, text) {
    const message = element("article", "cx-chat-message " + className);
    message.appendChild(element("h2", "h6", heading));
    message.appendChild(element("p", "mb-0", text));
    messages.appendChild(message);
    message.scrollIntoView({ block: "nearest" });
    return message;
  }

  function appendReply(reply) {
    if (!reply || typeof reply !== "object" || Array.isArray(reply)) {
      throw new Error("The assistant returned an invalid response.");
    }

    const response = element("article", "cx-chat-message cx-chat-message-assistant");
    response.appendChild(element("h2", "h6", "General guidance"));

    const severity = String(reply.severity || "unknown").toLowerCase();
    const severityLabels = {
      emergency: "Emergency",
      urgent: "Urgent",
      routine: "Routine",
      self_care: "Self care"
    };
    const severityClass = severity === "emergency"
      ? "cx-badge-danger"
      : severity === "urgent"
        ? "cx-badge-warning"
        : "cx-badge-info";
    const badge = element("span", "cx-badge " + severityClass, severityLabels[severity] || "Unclear");
    const severityRow = element("p", "cx-chat-severity");
    severityRow.append(element("strong", "", "Severity: "), badge);
    response.appendChild(severityRow);
    response.appendChild(element("p", "", "Possible concern: " + String(reply.condition || "Not identified")));
    response.appendChild(element("p", "", String(reply.advice || "Please contact a qualified clinician for advice.")));

    if (reply.doctor) {
      response.appendChild(element("p", "", "Suggested care: " + String(reply.doctor)));
    }

    if (Array.isArray(reply.followup_questions) && reply.followup_questions.length) {
      response.appendChild(element("h3", "h6", "Questions to consider"));
      const questions = element("ul", "cx-chat-followups");
      reply.followup_questions.slice(0, 3).forEach(question => {
        questions.appendChild(element("li", "", String(question)));
      });
      response.appendChild(questions);
    }

    if (Array.isArray(reply.doctor_directory) && reply.doctor_directory.length) {
      response.appendChild(element("h3", "h6", "Doctors you can book"));
      const doctors = element("div", "cx-chat-doctors");
      reply.doctor_directory.slice(0, 3).forEach(doctor => {
        if (!doctor || !doctor.id) return;
        const card = element("section", "cx-chat-doctor-card");
        card.appendChild(element("h4", "h6 mb-1", String(doctor.name || "Doctor")));
        const specialty = [doctor.specialization, doctor.department].filter(Boolean).join(" · ");
        if (specialty) card.appendChild(element("p", "mb-2", String(specialty)));
        const availability = element(
          "p",
          "small mb-2",
          doctor.is_available_today ? "Available today" : "Availability varies"
        );
        card.appendChild(availability);
        if (doctor.consultation_fee !== undefined && doctor.consultation_fee !== null) {
          card.appendChild(element(
            "p",
            "small mb-2",
            window.CurexaUI.formatINR(doctor.consultation_fee)
          ));
        }
        const book = element("a", "cx-btn cx-btn-secondary cx-btn-sm", "Book this doctor");
        book.href = page.dataset.bookingUrl + "?doctor=" + encodeURIComponent(String(doctor.id));
        card.appendChild(book);
        doctors.appendChild(card);
      });
      if (doctors.childElementCount) response.appendChild(doctors);
    }

    if (severity === "emergency") {
      const emergency = element("p", "cx-alert is-danger");
      emergency.appendChild(document.createTextNode("If this may be life-threatening, call "));
      const callLink = element("a", "", "112");
      callLink.href = "tel:112";
      emergency.appendChild(callLink);
      emergency.appendChild(document.createTextNode(" now."));
      response.appendChild(emergency);
    }

    response.appendChild(element(
      "p",
      "small text-secondary mb-0",
      "This is general information, not a medical diagnosis. Seek care from a qualified clinician."
    ));
    messages.appendChild(response);
    response.scrollIntoView({ block: "nearest" });
  }

  async function sendMessage(text, isRetry) {
    if (busy) return;
    const question = String(text || "").trim();
    if (!question) return;
    if (!isRetry) {
      appendTextMessage("cx-chat-message-user", "You", question);
      userHistory.push(question);
      if (userHistory.length > 6) userHistory.shift();
    }

    busy = true;
    lastFailedMessage = question;
    error.hidden = true;
    loading.hidden = false;
    input.disabled = true;
    send.disabled = true;
    prompts.forEach(button => { button.disabled = true; });
    retry.disabled = true;

    try {
      const result = await window.CurexaUI.api(page.dataset.apiUrl, {
        method: "POST",
        body: { message: question, history: userHistory.slice(0, -1) }
      });
      appendReply(result && result.reply);
      lastFailedMessage = "";
    } catch (requestError) {
      errorMessage.textContent = requestError.message || "The assistant is unavailable. Please try again.";
      error.hidden = false;
      retry.disabled = false;
    } finally {
      busy = false;
      loading.hidden = true;
      input.disabled = false;
      send.disabled = false;
      prompts.forEach(button => { button.disabled = false; });
      if (!error.hidden) retry.disabled = false;
      input.focus();
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) {
      input.reportValidity();
      return;
    }
    input.value = "";
    sendMessage(question, false);
  });

  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  prompts.forEach(button => {
    button.addEventListener("click", () => sendMessage(button.dataset.chatPrompt, false));
  });

  retry.addEventListener("click", () => {
    if (lastFailedMessage) sendMessage(lastFailedMessage, true);
  });
})();
