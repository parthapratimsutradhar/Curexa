# Curexa End-User UI/UX Audit

## Baseline verification

- Django baseline: `manage.py check` completed with no issues.
- Migration baseline: no pending model changes were detected before the audit work.
- The static findings about duplicate Bootstrap/Font Awesome versions, inline page styles, alert stubs, hard-coded arrays, and the shared page shell were confirmed in the end-user templates.
- The public footer route-documentation link, rocket script, placeholder Font Awesome kit, cart route, doctor profile route typo, and missing lab API registration were confirmed.
- Personal views were not consistently guarded. This implementation now applies JWT cookie guarding to the profile, edit-profile, appointments, prescriptions, orders, and lab history pages.
- Order detail now loads only an order owned by the authenticated patient.
- The order invoice route now returns a patient-owned printable HTML invoice.

## Phase 0 implementation notes

- Replaced the end-user base shell with a single Bootstrap 5.3.3/Font Awesome 6.4.0 shell.
- Added the patient-facing `enduser.css` and `CurexaUI` JavaScript module.
- Added server-side INR formatting through `currency_tags.inr`.
- Added patient-scoped order, appointment, prescription, cart, and lab API routes.
- Added patient profile emergency fields for medications and emergency contacts.
- The following migrations are proposed and will be generated for profile emergency fields:
  - `medications` text field on `PatientProfile`
  - `emergency_contacts` text field on `PatientProfile`

## Remaining implementation work

- Most 18 end-user templates still retain their own style blocks and must be migrated page-by-page to the shared component system.
- Prescription upload and lab booking remain the largest incomplete backend additions.
- Razorpay success/failure flows and visual appointment/lab booking flows require browser-level verification.
- Before release, seed and browser-test the full patient flows at 375, 768, and 1280 pixels.

## Known baseline failures

The following four cases failed identically on parent commit `1289d2b` and on the end-user foundation commit. They are pre-existing doctor-list test failures and are not changed here:

- `apps.doctors.tests.DoctorListStatusFilterTests.test_doctor_list_api_returns_the_saved_public_id` — `StopIteration` while selecting the active doctor from `response.json()["results"]`.
- `apps.doctors.tests.DoctorListStatusFilterTests.test_active_filter_only_returns_doctors_with_available_slots` — `AssertionError: Items in the second set but not the first` (expected active doctor UUID missing).
- `apps.doctors.tests.DoctorListStatusFilterTests.test_not_scheduled_filter_excludes_active_and_leave_doctors` — `AssertionError: Items in the second set but not the first` (expected unscheduled doctor UUID missing).
- `apps.doctors.tests.DoctorListStatusFilterTests.test_on_leave_filter_only_returns_explicit_leave_records` — `AssertionError: Items in the second set but not the first` (expected leave doctor UUID missing).
