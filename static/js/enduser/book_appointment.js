(function () {
  "use strict";

  const page = document.getElementById("appointmentBooking");
  if (!page) return;

  const ui = window.CurexaUI;
  const state = {
    doctors: [],
    selectedDoctor: null,
    selectedSlot: null,
    doctorPage: 1,
    doctorPages: 1,
    prefilledDoctorId: new URLSearchParams(window.location.search).get("doctor"),
    doctorRequestId: 0,
    slotRequestId: 0,
    appointmentId: null,
    paymentOpening: false,
    holdReleased: false,
    paymentConfirmed: false,
    releasePromise: null,
    checkoutScriptPromise: null
  };
  const doctorResults = document.getElementById("doctorResults");
  const doctorLoading = document.getElementById("doctorLoading");
  const doctorError = document.getElementById("doctorError");
  const doctorEmpty = document.getElementById("doctorEmpty");
  const doctorPagination = document.getElementById("doctorPagination");
  const doctorFilters = document.getElementById("doctorFilters");
  const specializationFilter = document.getElementById("specializationFilter");
  const departmentFilter = document.getElementById("departmentFilter");
  const slotSection = document.getElementById("slotSection");
  const slotLoading = document.getElementById("slotLoading");
  const slotError = document.getElementById("slotError");
  const slotEmpty = document.getElementById("slotEmpty");
  const slotResults = document.getElementById("slotResults");
  const slotSelection = document.getElementById("slotSelection");
  const reviewSection = document.getElementById("reviewSection");
  const bookingError = document.getElementById("bookingError");
  const bookingStatus = document.getElementById("bookingStatus");
  const payButton = document.getElementById("payAppointment");
  const dateInput = document.getElementById("appointmentDate");
  const today = page.dataset.today;

  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function setMessage(element, message) {
    element.textContent = message || "";
    element.hidden = !message;
  }

  function loadRazorpayScript() {
    if (window.Razorpay) return Promise.resolve();
    if (state.checkoutScriptPromise) return state.checkoutScriptPromise;
    state.checkoutScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.async = true;
      script.onload = () => window.Razorpay
        ? resolve()
        : reject(new Error("Secure payment could not be initialized."));
      script.onerror = () => reject(new Error("Secure payment could not be loaded."));
      document.head.appendChild(script);
    }).catch(error => {
      state.checkoutScriptPromise = null;
      throw error;
    });
    return state.checkoutScriptPromise;
  }

  function updateOptions(select, values, placeholder) {
    const current = select.value;
    select.replaceChildren(new Option(placeholder, ""));
    values.forEach(value => select.add(new Option(value, value)));
    if (values.includes(current)) select.value = current;
  }

  function doctorRequestUrl() {
    const query = new URLSearchParams(new FormData(doctorFilters));
    query.set("page", String(state.doctorPage));
    query.set("page_size", "8");
    if (state.prefilledDoctorId) query.set("doctor_id", state.prefilledDoctorId);
    return page.dataset.doctorsUrl + "?" + query.toString();
  }

  function renderDoctors(doctors) {
    doctorResults.replaceChildren();
    doctors.forEach(doctor => {
      const card = makeElement("article", "cx-card cx-product-card");
      const image = makeElement("img", "cx-product-image");
      image.alt = "";
      image.loading = "lazy";
      image.dataset.fallback = page.dataset.fallbackImage || "";
      image.src = doctor.profile_picture || image.dataset.fallback;
      ui.setImageFallback(image);

      const title = makeElement("h3", "cx-product-title mt-3", doctor.name);
      const specialty = makeElement(
        "p",
        "cx-product-description",
        [doctor.specialization, doctor.department].filter(Boolean).join(" · ") || "General care"
      );
      const experience = makeElement(
        "p",
        "cx-product-description",
        doctor.experience_years + (doctor.experience_years === 1 ? " year of experience" : " years of experience")
      );
      const fee = makeElement("p", "cx-detail-price");
      fee.appendChild(makeElement("strong", "", ui.formatINR(doctor.consultation_fee)));
      fee.appendChild(makeElement("span", "text-secondary", "Consultation fee"));
      const qualifications = (doctor.qualifications || [])
        .map(item => [item.degree, item.institution].filter(Boolean).join(" · "))
        .filter(Boolean)
        .join(", ");
      const qualificationText = qualifications
        ? makeElement("p", "cx-product-description", "Qualifications: " + qualifications)
        : null;
      const choose = makeElement("button", "cx-btn cx-btn-primary", "Choose doctor");
      choose.type = "button";
      choose.addEventListener("click", () => selectDoctor(doctor));

      card.append(image, title, specialty, experience, fee);
      if (qualificationText) card.appendChild(qualificationText);
      card.appendChild(choose);
      doctorResults.appendChild(card);
    });
  }

  async function loadDoctors() {
    const requestId = ++state.doctorRequestId;
    doctorLoading.hidden = false;
    doctorError.hidden = true;
    doctorEmpty.hidden = true;
    doctorPagination.hidden = true;
    try {
      const data = await ui.api(doctorRequestUrl());
      if (!data || requestId !== state.doctorRequestId) return;
      state.doctors = data.results || [];
      state.doctorPages = data.pages || 1;
      updateOptions(specializationFilter, data.specializations || [], "All specializations");
      updateOptions(departmentFilter, data.departments || [], "All departments");
      renderDoctors(state.doctors);
      doctorEmpty.hidden = state.doctors.length > 0;
      doctorPagination.hidden = state.doctorPages <= 1;
      document.getElementById("doctorPageLabel").textContent =
        "Page " + (data.page || 1) + " of " + state.doctorPages;
      document.getElementById("previousDoctors").disabled = !data.previous;
      document.getElementById("nextDoctors").disabled = !data.next;
      if (state.prefilledDoctorId) {
        const selected = state.doctors.find(doctor => doctor.id === state.prefilledDoctorId);
        state.prefilledDoctorId = null;
        if (selected) selectDoctor(selected);
      }
    } catch (error) {
      if (requestId !== state.doctorRequestId) return;
      doctorResults.replaceChildren();
      setMessage(doctorError, error.message || "Doctors could not be loaded.");
      const retry = makeElement("button", "cx-btn cx-btn-secondary mt-3", "Retry");
      retry.type = "button";
      retry.addEventListener("click", loadDoctors);
      doctorError.appendChild(retry);
    } finally {
      if (requestId === state.doctorRequestId) doctorLoading.hidden = true;
    }
  }

  function selectDoctor(doctor) {
    state.selectedDoctor = doctor;
    state.selectedSlot = null;
    slotSection.hidden = false;
    reviewSection.hidden = true;
    dateInput.min = today;
    if (!dateInput.value || dateInput.value < today) dateInput.value = today;
    document.getElementById("selectedDoctorSummary").textContent =
      doctor.name + " · " + (doctor.specialization || "General care") + " · " +
      ui.formatINR(doctor.consultation_fee);
    loadSlots();
    slotSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function slotsRequestUrl() {
    const query = new URLSearchParams({
      doctor_id: state.selectedDoctor.id,
      date: dateInput.value
    });
    return page.dataset.slotsUrl + "?" + query.toString();
  }

  function renderSlots(slots) {
    slotResults.replaceChildren();
    let availableCount = 0;
    slots.forEach(slot => {
      const button = makeElement("button", "cx-btn cx-btn-secondary");
      button.type = "button";
      button.disabled = !slot.is_available;
      button.textContent = slot.start_time
        ? slot.start_time + (slot.end_time ? " – " + slot.end_time : "")
        : "Unavailable";
      if (!slot.is_available) {
        button.classList.add("is-disabled");
        button.textContent += slot.is_booked ? " · Booked" : slot.is_leave ? " · Doctor on leave" : " · Unavailable";
      } else {
        availableCount += 1;
        button.addEventListener("click", () => selectSlot(slot, button));
      }
      slotResults.appendChild(button);
    });
    slotEmpty.hidden = slots.length > 0 && availableCount > 0;
    if (slots.length > 0 && availableCount === 0) {
      slotEmpty.hidden = false;
      slotEmpty.querySelector("p").textContent = "There are no bookable times on this date.";
    }
  }

  async function loadSlots() {
    if (!state.selectedDoctor || !dateInput.value) return;
    const requestId = ++state.slotRequestId;
    state.selectedSlot = null;
    reviewSection.hidden = true;
    slotLoading.hidden = false;
    slotError.hidden = true;
    slotEmpty.hidden = true;
    slotSelection.hidden = true;
    try {
      const data = await ui.api(slotsRequestUrl());
      if (!data || requestId !== state.slotRequestId) return;
      renderSlots(data.results || []);
    } catch (error) {
      if (requestId !== state.slotRequestId) return;
      slotResults.replaceChildren();
      setMessage(slotError, error.message || "Availability could not be loaded.");
      const retry = makeElement("button", "cx-btn cx-btn-secondary mt-3", "Retry");
      retry.type = "button";
      retry.addEventListener("click", loadSlots);
      slotError.appendChild(retry);
    } finally {
      if (requestId === state.slotRequestId) slotLoading.hidden = true;
    }
  }

  function selectSlot(slot, button) {
    state.selectedSlot = slot;
    state.appointmentId = null;
    state.holdReleased = false;
    state.paymentConfirmed = false;
    payButton.disabled = false;
    slotResults.querySelectorAll("button").forEach(item => item.classList.remove("cx-btn-primary"));
    button.classList.remove("cx-btn-secondary");
    button.classList.add("cx-btn-primary");
    setMessage(slotSelection, "Selected " + slot.start_time + "–" + slot.end_time + ".");
    document.getElementById("reviewDoctor").textContent = state.selectedDoctor.name;
    document.getElementById("reviewSpecialization").textContent =
      [state.selectedDoctor.specialization, state.selectedDoctor.department].filter(Boolean).join(" · ") || "General care";
    const date = new Date(dateInput.value + "T12:00:00");
    const formattedDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "long" }).format(date);
    document.getElementById("reviewDateTime").textContent =
      formattedDate + " · " + slot.start_time + "–" + slot.end_time + " (Asia/Kolkata)";
    document.getElementById("reviewFee").textContent = ui.formatINR(state.selectedDoctor.consultation_fee);
    reviewSection.hidden = false;
    reviewSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function releasePaymentHold() {
    if (!state.appointmentId || state.holdReleased) return state.holdReleased;
    if (state.releasePromise) return state.releasePromise;
    const url = page.dataset.paymentCancelUrl.replace(
      "00000000-0000-0000-0000-000000000000",
      encodeURIComponent(state.appointmentId)
    );
    state.releasePromise = ui.api(url, { method: "POST", body: {} }).then(() => {
      state.holdReleased = true;
      return true;
    }).catch(error => {
      setMessage(bookingError, error.message || "The payment hold could not be released. It will expire automatically.");
      return false;
    }).finally(() => {
      state.releasePromise = null;
    });
    return state.releasePromise;
  }

  function showSuccessModal(appointmentId) {
    const content = document.createElement("div");
    content.appendChild(makeElement("p", "", "Your payment is confirmed and your appointment is booked."));
    const link = makeElement("a", "cx-btn cx-btn-secondary", "Open My Appointments");
    link.href = page.dataset.appointmentsUrl;
    content.appendChild(link);
    ui.modal.open({
      id: "appointmentBookingSuccess",
      title: "Appointment confirmed",
      content,
      actions: [{
        text: "Done",
        className: "cx-btn-primary",
        handler: () => { window.location.href = page.dataset.appointmentsUrl; }
      }]
    });
    ui.toast.success("Appointment #" + appointmentId + " confirmed.");
  }

  async function verifyPayment(paymentResult) {
    payButton.disabled = true;
    setMessage(bookingStatus, "Verifying your payment…");
    setMessage(bookingError, "");
    try {
      const result = await ui.api(page.dataset.verifyUrl, {
        method: "POST",
        body: {
          razorpay_order_id: paymentResult.razorpay_order_id,
          razorpay_payment_id: paymentResult.razorpay_payment_id,
          razorpay_signature: paymentResult.razorpay_signature
        }
      });
      if (!result) return;
      if (result.payment_issue) {
        state.holdReleased = true;
        state.selectedSlot = null;
        payButton.disabled = true;
        setMessage(bookingStatus, result.message || "Payment received, but the slot hold ended. Refund handling is with support.");
        return;
      }
      state.holdReleased = true;
      state.paymentConfirmed = true;
      payButton.disabled = true;
      setMessage(bookingStatus, "");
      showSuccessModal(state.appointmentId);
    } catch (error) {
      setMessage(bookingError, error.message || "Payment verification failed. You can retry verification before the slot hold expires.");
    } finally {
      payButton.disabled = false;
    }
  }

  async function beginPayment() {
    if (!state.selectedDoctor || !state.selectedSlot || state.paymentOpening || state.paymentConfirmed) return;
    state.paymentOpening = true;
    payButton.disabled = true;
    setMessage(bookingError, "");
    setMessage(bookingStatus, "Reserving the selected slot…");
    try {
      const booking = await ui.api(page.dataset.bookingUrl, {
        method: "POST",
        body: {
          appointment_type: 4,
          availability: state.selectedSlot.id,
          notes: document.getElementById("appointmentNotes").value.trim()
        }
      });
      if (!booking) return;
      state.appointmentId = booking.appointment_id;
      state.holdReleased = false;
      const payment = booking.payment || {};
      if (!payment.razorpay_order_id || !payment.amount || !(payment.key_id || page.dataset.razorpayKey)) {
        await releasePaymentHold();
        throw new Error("Secure payment is not available right now. Please try again later.");
      }
      await loadRazorpayScript();
      if (!window.Razorpay) {
        await releasePaymentHold();
        throw new Error("Secure payment could not be initialized.");
      }
      setMessage(
        bookingStatus,
        "Your slot is held for " + page.dataset.holdMinutes + " minutes while payment is completed."
      );
      const checkout = new window.Razorpay({
        key: payment.key_id || page.dataset.razorpayKey,
        amount: payment.amount,
        currency: payment.currency || "INR",
        name: "Curexa",
        description: "Doctor consultation",
        order_id: payment.razorpay_order_id,
        handler: verifyPayment,
        modal: {
          ondismiss: async () => {
            const released = await releasePaymentHold();
            setMessage(
              bookingStatus,
              released
                ? "Payment was cancelled. The appointment hold has been released."
                : "Payment was cancelled. The hold release could not be confirmed; it will expire automatically."
            );
            payButton.disabled = false;
          }
        }
      });
      checkout.on("payment.failed", async () => {
        const released = await releasePaymentHold();
        checkout.close();
        setMessage(
          bookingStatus,
          released
            ? "Payment failed. The appointment hold has been released; choose a slot to try again."
            : "Payment failed. The hold release could not be confirmed; it will expire automatically."
        );
        payButton.disabled = false;
      });
      checkout.open();
    } catch (error) {
      if (state.appointmentId && !state.holdReleased) await releasePaymentHold();
      setMessage(bookingError, error.message || "The appointment could not be started.");
      payButton.disabled = false;
    } finally {
      state.paymentOpening = false;
    }
  }

  doctorFilters.addEventListener("submit", event => {
    event.preventDefault();
    state.doctorPage = 1;
    loadDoctors();
  });
  specializationFilter.addEventListener("change", () => doctorFilters.requestSubmit());
  departmentFilter.addEventListener("change", () => doctorFilters.requestSubmit());
  document.getElementById("previousDoctors").addEventListener("click", () => {
    if (state.doctorPage > 1) {
      state.doctorPage -= 1;
      loadDoctors();
    }
  });
  document.getElementById("nextDoctors").addEventListener("click", () => {
    if (state.doctorPage < state.doctorPages) {
      state.doctorPage += 1;
      loadDoctors();
    }
  });
  dateInput.addEventListener("change", loadSlots);
  payButton.addEventListener("click", beginPayment);

  dateInput.min = today;
  dateInput.value = today;
  loadDoctors();
})();
