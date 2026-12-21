# Curexa UI Guidelines

## Shared visual system

- Patient pages extend `templates/enduser/base.html`.
- Use the `--cx-*` tokens from `static/css/admin/design-system.css`; do not create page-level palettes.
- Use Inter as the only page text font.
- Use Bootstrap 5.3.3 and Font Awesome 6.4.0.
- Reusable patient styles belong in `static/css/enduser/enduser.css`.
- Reusable page behavior belongs in `static/js/enduser/ui.js` or a page module in `static/js/enduser/`.

## Components

- Actions use `.cx-btn` variants and sizes.
- Cards use `.cx-card`; statuses use `.cx-badge-*`.
- Forms use `.cx-input` and `.cx-field-label`.
- Alerts use `.cx-alert`.
- Modals use `CurexaUI.modal.open`.
- Notifications use `CurexaUI.toast.success/error/info`.
- Destructive or consequential actions use `CurexaUI.confirm`.
- Server calls use `CurexaUI.api`; do not install a global `fetch` replacement.
- Prices use the Django `inr` filter or `CurexaUI.formatINR`.
- Dates and times use the shared JS formatters.

## Page rules

- Use `{% block page_header %}` for a consistent title and subtitle.
- Avoid inline styles, inline `onclick`, page-level `<style>` blocks, `alert()`, `confirm()`, `prompt()`, and hard-coded demo arrays.
- Every data page must include loading, empty, error, and retry behavior.
- Personal pages must be server-side guarded and every detail endpoint must enforce ownership.
- Prescription files must use private storage and an ownership-checked file endpoint; never expose storage URLs.
- Verify layouts at 375 px, 768 px, and 1280 px.

## Test runner

Bare `python manage.py test` discovers zero tests in this repository. Run the app modules explicitly; the following includes the passing tests while excluding four documented baseline failures in `DoctorListStatusFilterTests`:

```powershell
python manage.py test apps.accounts.tests apps.admin_panel.tests apps.core.tests apps.docbook.tests apps.docbook.test_prescriptions apps.labtests.tests apps.medistore.tests apps.orders.tests apps.orders.tests_finance apps.doctors.tests.DoctorPortalAccessTests apps.doctors.tests.DoctorPortalAPITests apps.doctors.tests.DoctorListStatusFilterTests.test_doctor_list_limit_is_clamped_to_200 apps.doctors.tests.DoctorListStatusFilterTests.test_today_status_counts_use_availability_and_leave_records --keepdb
```

The `apps.labtests.tests` entry includes lab catalog filtering, multi-test bookings, slot capacity/concurrency, payment verification and webhook idempotency, history ownership, cancellation/refund requests, rescheduling, hold expiry, retry payment, and private PDF report access.
The `apps.orders.tests` and `apps.orders.tests_finance` entries include Slice B payment completion, webhook, order list/detail, reorder/cancel, private invoice PDF, and finance attention-filter tests.
The `apps.docbook.tests` entry includes patient doctor catalog filtering/pagination, appointment slot holds and expiry, the `release_expired_holds` management command, concurrency, appointment payment completion, patient appointment list ownership/tab filters/pagination, cancellation cutoffs/refund requests, and atomic rescheduling tests.
The `apps.docbook.test_prescriptions` entry covers patient prescription list/detail/PDF ownership, filters and pagination, exact Medicine-FK ordering without fuzzy guesses, stock states and cart increments, appointment links, order detail links, and checkout validity/ownership for doctor-issued prescriptions. Doctor-issued prescriptions require a recorded validity date to satisfy checkout; uploads remain supported. Prescription items have an explicit Medicine foreign key, so fuzzy name matching is intentionally not used.
The included `apps.doctors.tests.DoctorPortalAPITests` entry verifies the public doctor profile, privacy filtering, qualifications, available slots, and legacy route alias.
`apps.accounts.tests` covers patient profile display/edit validation and persistence; `apps.core.tests` covers the private emergency medical card, chatbot input/output and doctor-directory privacy, and the shared 404 page.

The patient prescription page lists doctor-issued prescriptions and private uploads. PDFs are generated with the existing ReportLab dependency and are only served to the owning patient. Doctor-issued prescriptions can be attached at checkout only by their patient and only through the recorded `valid_until` date; legacy prescriptions without an expiry remain viewable but do not satisfy Rx checkout. Their existing dosage text is presented as dosage/frequency because the model has no separate frequency field.

New appointment requests use the added `PENDING_PAYMENT=5` state; existing appointment status values remain unchanged. Holds last `APPOINTMENT_HOLD_MINUTES` (default 10 minutes) and expire lazily when the patient reads availability or starts another booking. Existing pending appointment payments are backfilled to a 10-minute hold from appointment creation. `APPOINTMENT_CANCELLATION_CUTOFF_HOURS` defaults to 2 hours. Appointment times use Django's `Asia/Kolkata` timezone. Patient rescheduling locks both slots and swaps availability atomically; it does not create another payment. Paid cancellations record a refund request for support and do not call a payment-provider refund API. Video join links are returned only for video appointments that have a stored join URL.

For prompt cleanup of abandoned holds, schedule `python manage.py release_expired_holds` once per minute (for example, with Windows Task Scheduler or cron). The command is safe to repeat; patient availability reads and booking requests also release expired holds lazily.

Lab bookings group one or more test rows under a booking UUID and use one invoice/payment. The available collection slots are 08:00–16:00 Asia/Kolkata, hourly, with capacity 4 by default; `LAB_TEST_SLOT_CAPACITY` and `LAB_TEST_MAX_ADVANCE_DAYS` configure the defaults. Unpaid holds expire after `LAB_BOOKING_HOLD_MINUTES` (default 10) and are released lazily when slots, history, or a new booking are read. Home collection requires a complete patient address and phone, which are snapshotted with the booking. Paid cancellations record a support refund request; they do not call a payment-provider refund API. Staff upload completed PDF reports through `POST /api/lab-tests/bookings/<booking-uuid>/report/` (PDF signature and a 10 MB limit are enforced); files stay under private storage and the patient report route checks ownership. The legacy `/lab-tests/book/` route redirects to the catalog, where booking now opens in the shared modal.

## Razorpay webhook configuration

Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` in the deployment environment; `.env.example` contains placeholders only. Existing `RAZORPAY_TEST_KEY_ID` and `RAZORPAY_TEST_KEY_SECRET` names remain supported as fallbacks.

Configure the Razorpay webhook URL as `https://<your-domain>/webhooks/razorpay/` and subscribe to the `payment.captured` event. The webhook endpoint verifies the signature against the raw request body.
