(function () {
  "use strict";

  const page = document.getElementById("appointmentBooking");
  if (!page) return;

  const ui = window.CurexaUI;
  const state = {
    doctors: [],
    selectedDoctor: null,
    selectedSlot: null,
    currentStep: "doctor",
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
    checkoutScriptPromise: null,
    calendarMonth: null
  };
  const doctorResults = document.getElementById("doctorResults");
  const doctorLoading = document.getElementById("doctorLoading");
  const doctorError = document.getElementById("doctorError");
  const doctorEmpty = document.getElementById("doctorEmpty");
  const doctorSearch = document.getElementById("doctorSearch");
  const doctorResultCount = document.getElementById("doctorResultCount");
  const doctorPagination = document.getElementById("doctorPagination");
  const doctorFilters = document.getElementById("doctorFilters");
  const specializationFilter = document.getElementById("specializationFilter");
  const departmentFilter = document.getElementById("departmentFilter");
  const doctorSection = document.getElementById("doctorSection");
  const doctorStepActions = document.getElementById("doctorStepActions");
  const selectedDoctorPrompt = document.getElementById("selectedDoctorPrompt");
  const continueToSlots = document.getElementById("continueToSlots");
  const slotSection = document.getElementById("slotSection");
  const slotLoading = document.getElementById("slotLoading");
  const slotError = document.getElementById("slotError");
  const slotEmpty = document.getElementById("slotEmpty");
  const slotResults = document.getElementById("slotResults");
  const slotSelection = document.getElementById("slotSelection");
  const reviewSection = document.getElementById("reviewSection");
  const continueToReview = document.getElementById("continueToReview");
  const backToDoctors = document.getElementById("backToDoctors");
  const backToSlots = document.getElementById("backToSlots");
  const changeBookingDoctor = document.getElementById("changeBookingDoctor");
  const dateLabel = document.getElementById("appointmentDateLabel");
  const calendar = document.getElementById("appointmentCalendar");
  const calendarMonthSelect = document.getElementById("appointmentCalendarMonth");
  const calendarYearSelect = document.getElementById("appointmentCalendarYear");
  const calendarDays = document.getElementById("appointmentCalendarDays");
  const previousAppointmentDay = document.getElementById("previousAppointmentDay");
  const nextAppointmentDay = document.getElementById("nextAppointmentDay");
  const slotDateLabel = document.getElementById("slotDateLabel");
  const bookingError = document.getElementById("bookingError");
  const bookingStatus = document.getElementById("bookingStatus");
  const payButton = document.getElementById("payAppointment");
  const dateInput = document.getElementById("appointmentDate");
  const today = page.dataset.today;
  let searchDebounceTimer;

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

  function parseDate(value) {
    const [year, month, day] = value.split("-").map(Number);
    return new Date(year, month - 1, day, 12);
  }

  function toDateValue(date) {
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, "0"),
      String(date.getDate()).padStart(2, "0")
    ].join("-");
  }

  function formatDate(value, options) {
    return new Intl.DateTimeFormat("en-IN", options || {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric"
    }).format(parseDate(value));
  }

  function updateBookingProgress() {
    const activeStep = state.currentStep;
    const canNavigate = !state.paymentOpening &&
      !state.paymentConfirmed &&
      (!state.appointmentId || state.holdReleased);
    document.querySelectorAll("[data-booking-step]").forEach(button => {
      const step = button.dataset.bookingStep;
      button.classList.toggle("is-active", step === activeStep);
      button.classList.toggle(
        "is-complete",
        (step === "doctor" && Boolean(state.selectedDoctor)) ||
          (step === "slot" && Boolean(state.selectedSlot))
      );
      button.disabled = !canNavigate ||
        (step === "slot" && !state.selectedDoctor) ||
        (step === "review" && !state.selectedSlot);
      if (step === activeStep) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
    doctorStepActions.hidden = !state.selectedDoctor;
    continueToSlots.disabled = !canNavigate;
    backToDoctors.disabled = !canNavigate;
    backToSlots.disabled = !canNavigate;
    changeBookingDoctor.disabled = !canNavigate;
    selectedDoctorPrompt.textContent = state.selectedDoctor
      ? "Selected: " + state.selectedDoctor.name
      : "";
    continueToReview.disabled = !canNavigate || !state.selectedSlot;
  }

  function goToStep(step) {
    if (step === "slot" && !state.selectedDoctor) return;
    if (step === "review" && !state.selectedSlot) return;
    if (state.paymentOpening || state.paymentConfirmed ||
        (state.appointmentId && !state.holdReleased)) return;

    state.currentStep = step;
    doctorSection.hidden = step !== "doctor";
    slotSection.hidden = step !== "slot";
    reviewSection.hidden = step !== "review";
    updateBookingProgress();

    const section = step === "doctor"
      ? doctorSection
      : step === "slot"
        ? slotSection
        : reviewSection;
    const heading = step === "doctor"
      ? document.getElementById("doctorHeading")
      : step === "slot"
        ? document.getElementById("slotHeading")
        : document.getElementById("reviewHeading");
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth";
    section.scrollIntoView({ behavior, block: "start" });
    heading.focus({ preventScroll: true });
  }

  function updateReview() {
    if (!state.selectedDoctor || !state.selectedSlot) return;
    document.getElementById("reviewDoctor").textContent = state.selectedDoctor.name;
    document.getElementById("reviewSpecialization").textContent =
      [state.selectedDoctor.specialization, state.selectedDoctor.department].filter(Boolean).join(" · ") || "General care";
    document.getElementById("reviewDateTime").textContent =
      formatDate(dateInput.value) + " · " + state.selectedSlot.start_time + "–" + state.selectedSlot.end_time;
    document.getElementById("reviewFee").textContent = ui.formatINR(state.selectedDoctor.consultation_fee);
  }

  function appendCalendarYears(startYear, endYear) {
    const existingYears = new Set(
      Array.from(calendarYearSelect.options, option => option.value)
    );
    for (let year = startYear; year <= endYear; year += 1) {
      if (!existingYears.has(String(year))) {
        calendarYearSelect.add(new Option(String(year), String(year)));
      }
    }
  }

  function renderCalendar() {
    const month = state.calendarMonth || parseDate(today);
    const year = month.getFullYear();
    const monthIndex = month.getMonth();
    const firstWeekday = new Date(year, monthIndex, 1).getDay();
    const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();
    const lastYearOption = calendarYearSelect.options[calendarYearSelect.options.length - 1];
    if (lastYearOption && year >= Number(lastYearOption.value) - 1) {
      appendCalendarYears(Number(lastYearOption.value) + 1, Number(lastYearOption.value) + 5);
    }
    calendarMonthSelect.value = String(monthIndex);
    calendarYearSelect.value = String(year);
    previousAppointmentDay.disabled = dateInput.value <= today;
    calendarDays.replaceChildren();

    for (let blank = 0; blank < firstWeekday; blank += 1) {
      const spacer = makeElement("span", "cx-appointment-calendar-blank");
      spacer.setAttribute("aria-hidden", "true");
      calendarDays.appendChild(spacer);
    }

    for (let day = 1; day <= daysInMonth; day += 1) {
      const date = new Date(year, monthIndex, day, 12);
      const value = toDateValue(date);
      const button = makeElement("button", "cx-appointment-calendar-day", String(day));
      button.type = "button";
      button.dataset.date = value;
      button.setAttribute("aria-label", formatDate(value));
      button.setAttribute("aria-pressed", String(value === dateInput.value));
      button.disabled = value < today;
      if (value === today) button.classList.add("is-today");
      if (value === dateInput.value) button.classList.add("is-selected");
      button.addEventListener("click", () => selectDate(value));
      calendarDays.appendChild(button);
    }

  }

  function selectDate(value) {
    if (value < today) return;
    const dateChanged = value !== dateInput.value;
    dateInput.value = value;
    dateLabel.textContent = formatDate(value);
    slotDateLabel.textContent = formatDate(value, { day: "numeric", month: "short" });
    state.calendarMonth = parseDate(value);
    renderCalendar();
    if (dateChanged && state.selectedDoctor) loadSlots();
  }

  function shiftSelectedDate(days) {
    const selectedDate = parseDate(dateInput.value || today);
    selectedDate.setDate(selectedDate.getDate() + days);
    selectDate(toDateValue(selectedDate));
  }

  function changeCalendarPage() {
    const year = Number(calendarYearSelect.value);
    const month = Number(calendarMonthSelect.value);
    if (!Number.isInteger(year) || !Number.isInteger(month) || month < 0 || month > 11) return;
    state.calendarMonth = new Date(year, month, 1, 12);
    renderCalendar();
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
      const isSelected = state.selectedDoctor && state.selectedDoctor.id === doctor.id;
      const card = makeElement("article", "cx-card cx-doctor-card" + (isSelected ? " is-selected" : ""));
      const identity = makeElement("div", "cx-doctor-identity");
      const avatar = makeElement("div", "cx-doctor-avatar");
      const image = makeElement("img", "");
      image.alt = doctor.name + " profile";
      image.loading = "lazy";
      image.dataset.fallback = page.dataset.fallbackImage || "";
      const picture = Array.isArray(doctor.profile_picture)
        ? doctor.profile_picture[0]
        : doctor.profile_picture;
      const pictureUrl = typeof picture === "string"
        ? picture
        : picture && (picture.url || picture.secure_url);
      image.src = pictureUrl || image.dataset.fallback;
      ui.setImageFallback(image);
      avatar.appendChild(image);

      const identityCopy = makeElement("div", "cx-doctor-identity-copy");
      const title = makeElement("h3", "cx-doctor-name", doctor.name);
      const specialty = makeElement(
        "p",
        "cx-doctor-specialty",
        [doctor.specialization, doctor.department].filter(Boolean).join(" · ") || "General care"
      );
      identityCopy.append(title, specialty);
      identity.append(avatar, identityCopy);

      const details = makeElement("div", "cx-doctor-details");
      const experience = makeElement("span", "cx-doctor-experience");
      const experienceIcon = makeElement("i", "fa-solid fa-award");
      experienceIcon.setAttribute("aria-hidden", "true");
      experience.append(
        experienceIcon,
        document.createTextNode(
          doctor.experience_years + (doctor.experience_years === 1 ? " year experience" : " years experience")
        )
      );
      const fee = makeElement("div", "cx-doctor-fee");
      fee.append(
        makeElement("strong", "", ui.formatINR(doctor.consultation_fee)),
        makeElement("span", "", "Consultation")
      );
      details.append(experience, fee);

      const qualifications = (doctor.qualifications || [])
        .map(item => [item.degree, item.institution].filter(Boolean).join(" · "))
        .filter(Boolean)
        .join(", ");
      const qualificationText = qualifications
        ? makeElement("p", "cx-doctor-qualifications", qualifications)
        : null;
      const bio = doctor.bio ? makeElement("p", "cx-doctor-bio", doctor.bio) : null;
      const choose = makeElement(
        "button",
        "cx-btn " + (isSelected ? "cx-btn-secondary cx-doctor-selected-button" : "cx-btn-primary cx-doctor-select-button")
      );
      choose.type = "button";
      choose.append(
        makeElement("i", isSelected ? "fa-solid fa-circle-check" : "fa-solid fa-arrow-right"),
        document.createTextNode(isSelected ? " Selected" : " Choose this doctor")
      );
      choose.querySelector("i").setAttribute("aria-hidden", "true");
      choose.addEventListener("click", () => selectDoctor(doctor));

      card.append(identity, details);
      if (qualificationText) card.appendChild(qualificationText);
      if (bio) card.appendChild(bio);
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
    doctorResultCount.textContent = "";
    doctorResults.replaceChildren();
    try {
      const data = await ui.api(doctorRequestUrl());
      if (!data || requestId !== state.doctorRequestId) return;
      state.doctors = data.results || [];
      state.doctorPages = data.pages || 1;
      doctorResultCount.textContent =
        (data.count || 0) + ((data.count || 0) === 1 ? " doctor available" : " doctors available");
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
    const isSameDoctor = state.selectedDoctor && state.selectedDoctor.id === doctor.id;
    if (isSameDoctor && state.selectedSlot) {
      goToStep("slot");
      return;
    }
    state.selectedDoctor = doctor;
    state.selectedSlot = null;
    if (state.holdReleased) state.appointmentId = null;
    state.holdReleased = false;
    state.paymentConfirmed = false;
    setMessage(bookingError, "");
    setMessage(bookingStatus, "");
    renderDoctors(state.doctors);
    if (!dateInput.value || dateInput.value < today) dateInput.value = today;
    dateLabel.textContent = formatDate(dateInput.value);
    slotDateLabel.textContent = formatDate(dateInput.value, { day: "numeric", month: "short" });
    state.calendarMonth = parseDate(dateInput.value);
    renderCalendar();
    document.getElementById("selectedDoctorSummary").textContent =
      doctor.name + " · " + (doctor.specialization || "General care") + " · " +
      ui.formatINR(doctor.consultation_fee);
    goToStep("slot");
    loadSlots();
  }

  function slotsRequestUrl() {
    const query = new URLSearchParams({
      doctor_id: state.selectedDoctor.id,
      date: dateInput.value
    });
    return page.dataset.slotsUrl + "?" + query.toString();
  }

  function slotPeriod(slot) {
    const hour = Number((slot.start_time || "00:00").slice(0, 2));
    if (hour < 12) return "Morning";
    if (hour < 17) return "Afternoon";
    return "Evening";
  }

  function renderSlots(slots) {
    slotResults.replaceChildren();
    const groups = [
      { name: "Morning", icon: "fa-sun", slots: [] },
      { name: "Afternoon", icon: "fa-cloud-sun", slots: [] },
      { name: "Evening", icon: "fa-moon", slots: [] }
    ];
    slots.forEach(slot => {
      const group = groups.find(item => item.name === slotPeriod(slot));
      if (group) group.slots.push(slot);
    });
    let availableCount = 0;
    groups.forEach(group => {
      if (!group.slots.length) return;
      const groupElement = makeElement("section", "cx-booking-time-group");
      const heading = makeElement("h4", "cx-booking-time-group-heading");
      const icon = makeElement("i", "fa-solid " + group.icon);
      icon.setAttribute("aria-hidden", "true");
      heading.append(
        icon,
        document.createTextNode(" " + group.name),
        makeElement(
          "span",
          "cx-booking-time-group-count",
          String(group.slots.filter(slot => slot.is_available).length)
        )
      );
      const buttons = makeElement("div", "cx-booking-time-grid");
      group.slots.forEach(slot => {
        const isSelected = state.selectedSlot && state.selectedSlot.id === slot.id;
        const button = makeElement(
          "button",
          "cx-booking-time-slot" + (isSelected ? " is-selected" : "")
        );
        button.type = "button";
        button.disabled = !slot.is_available;
        button.setAttribute("aria-pressed", String(Boolean(isSelected)));
        button.dataset.slotId = slot.id;
        const label = slot.start_time
          ? slot.start_time + (slot.end_time ? " – " + slot.end_time : "")
          : "Unavailable";
        button.appendChild(makeElement("span", "cx-booking-time-label", label));
        if (!slot.is_available) {
          const reason = slot.is_booked
            ? "Booked"
            : slot.is_leave
              ? "Doctor away"
              : "Unavailable";
          button.appendChild(makeElement("small", "cx-booking-time-state", reason));
          button.classList.add("is-unavailable");
        } else {
          availableCount += 1;
          button.addEventListener("click", () => selectSlot(slot, button));
        }
        buttons.appendChild(button);
      });
      groupElement.append(heading, buttons);
      slotResults.appendChild(groupElement);
    });
    slotEmpty.hidden = availableCount > 0;
  }

  async function loadSlots() {
    if (!state.selectedDoctor || !dateInput.value) return;
    const requestId = ++state.slotRequestId;
    state.selectedSlot = null;
    updateBookingProgress();
    setMessage(bookingError, "");
    setMessage(bookingStatus, "");
    slotResults.replaceChildren();
    continueToReview.disabled = true;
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
    setMessage(bookingError, "");
    setMessage(bookingStatus, "");
    slotResults.querySelectorAll(".cx-booking-time-slot").forEach(item => {
      item.classList.remove("is-selected");
      item.setAttribute("aria-pressed", "false");
    });
    button.classList.add("is-selected");
    button.setAttribute("aria-pressed", "true");
    setMessage(slotSelection, "Selected " + slot.start_time + "–" + slot.end_time + ".");
    updateReview();
    updateBookingProgress();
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
    const content = makeElement("div", "cx-appointment-success");
    const icon = makeElement("span", "cx-appointment-success-icon");
    icon.setAttribute("aria-hidden", "true");
    icon.appendChild(makeElement("i", "fa-solid fa-check"));
    const message = makeElement(
      "p",
      "cx-appointment-success-copy",
      "Your payment is confirmed and your appointment is booked."
    );
    const details = makeElement("dl", "cx-appointment-success-details");
    const addDetail = (label, value, className) => {
      const row = makeElement("div", "cx-appointment-success-detail");
      row.append(
        makeElement("dt", "", label),
        makeElement("dd", className || "", value)
      );
      details.appendChild(row);
    };
    content.append(icon, message, details);
    addDetail("Doctor", state.selectedDoctor.name);
    addDetail(
      "Date & time",
      formatDate(dateInput.value) + " · " + state.selectedSlot.start_time + "–" + state.selectedSlot.end_time
    );
    addDetail("Appointment reference", "#" + appointmentId, "cx-appointment-success-reference");
    ui.modal.open({
      id: "appointmentBookingSuccess",
      title: "Appointment confirmed",
      size: "sm",
      content,
      actions: [{
        text: "View my appointments",
        className: "cx-btn-primary",
        handler: () => { window.location.href = page.dataset.appointmentsUrl; }
      }]
    });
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
        state.currentStep = "slot";
        slotResults.querySelectorAll(".cx-booking-time-slot").forEach(button => {
          button.classList.remove("is-selected");
          button.setAttribute("aria-pressed", "false");
        });
        updateBookingProgress();
        goToStep("slot");
        loadSlots();
        setMessage(bookingStatus, result.message || "Payment received, but the slot hold ended. Refund handling is with support.");
        return;
      }
      state.holdReleased = true;
      state.paymentConfirmed = true;
      payButton.disabled = true;
      setMessage(bookingStatus, "Payment confirmed. Your appointment is booked.");
      showSuccessModal(state.appointmentId);
    } catch (error) {
      setMessage(bookingError, error.message || "Payment verification failed. You can retry verification before the slot hold expires.");
    } finally {
      payButton.disabled = state.paymentConfirmed || !state.selectedSlot;
      updateBookingProgress();
    }
  }

  async function beginPayment() {
    if (!state.selectedDoctor || !state.selectedSlot || state.paymentOpening || state.paymentConfirmed) return;
    state.paymentOpening = true;
    payButton.disabled = true;
    updateBookingProgress();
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
            updateBookingProgress();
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
        updateBookingProgress();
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
      updateBookingProgress();
    }
  }

  doctorFilters.addEventListener("submit", event => {
    event.preventDefault();
    window.clearTimeout(searchDebounceTimer);
    state.doctorPage = 1;
    loadDoctors();
  });
  doctorSearch.addEventListener("input", () => {
    window.clearTimeout(searchDebounceTimer);
    searchDebounceTimer = window.setTimeout(() => {
      state.doctorPage = 1;
      loadDoctors();
    }, 280);
  });
  [specializationFilter, departmentFilter].forEach(select => {
    select.addEventListener("change", () => {
      state.doctorPage = 1;
      loadDoctors();
    });
  });
  document.getElementById("clearDoctorFilters").addEventListener("click", () => {
    window.clearTimeout(searchDebounceTimer);
    doctorFilters.reset();
    state.doctorPage = 1;
    loadDoctors();
  });
  document.getElementById("resetDoctorSearch").addEventListener("click", () => {
    document.getElementById("clearDoctorFilters").click();
  });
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
  previousAppointmentDay.addEventListener("click", () => shiftSelectedDate(-1));
  nextAppointmentDay.addEventListener("click", () => shiftSelectedDate(1));
  calendarMonthSelect.addEventListener("change", changeCalendarPage);
  calendarYearSelect.addEventListener("change", changeCalendarPage);
  document.getElementById("appointmentToday").addEventListener("click", () => selectDate(today));
  document.querySelectorAll("[data-booking-step]").forEach(button => {
    button.addEventListener("click", () => {
      goToStep(button.dataset.bookingStep);
    });
  });
  document.getElementById("continueToSlots").addEventListener("click", () => goToStep("slot"));
  document.getElementById("backToDoctors").addEventListener("click", () => goToStep("doctor"));
  document.getElementById("continueToReview").addEventListener("click", () => {
    updateReview();
    goToStep("review");
  });
  document.getElementById("backToSlots").addEventListener("click", () => goToStep("slot"));
  changeBookingDoctor.addEventListener("click", () => goToStep("doctor"));
  payButton.addEventListener("click", beginPayment);

  dateInput.value = today;
  dateLabel.textContent = formatDate(today);
  slotDateLabel.textContent = formatDate(today, { day: "numeric", month: "short" });
  state.calendarMonth = parseDate(today);
  appendCalendarYears(state.calendarMonth.getFullYear(), state.calendarMonth.getFullYear() + 5);
  renderCalendar();
  updateBookingProgress();
  loadDoctors();
})();
