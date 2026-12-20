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
- Verify layouts at 375 px, 768 px, and 1280 px.
