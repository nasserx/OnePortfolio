# OnePortfolio design system

## Design references

Use the numbered [screen references](../design/) for page composition and
the [Nova preset](https://ui.shadcn.com/create?preset=b1YmpWHpo) for component
structure, focus, interaction and states. Apply the OnePortfolio palette,
type and spacing to those patterns. See [AGENTS.md](../AGENTS.md#canonical-design-reference)
for the review process. The [README screenshots](../README.md#using-oneportfolio)
show the implemented screens with synthetic records.

The application uses Flask, Jinja, Bootstrap and vanilla JavaScript. Preserve
the existing server-rendered routes, form fields and links. The
[financial glossary](DOMAIN_AND_CALCULATIONS.md) governs the meaning of every
figure. Always use the application formatters, including when a mockup shows
different precision or a currency symbol.

## Visual foundations

| Element | Implementation |
| --- | --- |
| Surfaces | Pine and ivory establish contrast. Use lime for emphasis and sage for complementary areas. Apply semantic tokens for cards, popovers, text, borders, focus and disabled states. |
| Type | DM Serif Display for headings and headline figures. Geist for controls, supporting text and tabular values. Keep numbers aligned by column. |
| Artwork | Landscapes and illustrations live in [static/art](../portfolio_app/static/art/). Keep decorative art separate from labels, figures and interactive targets. |
| Icons | Use Tabler symbols through [macros/icons.html](../portfolio_app/templates/macros/icons.html). Supply an accessible name for icon-only controls. |
| Wordmark | Use the shared [OnePortfolio home link](../portfolio_app/templates/components/logo_mark.html) in DM Serif Display, without an adjacent symbol. `One` is green on light surfaces and lime on dark surfaces. `Portfolio` uses the foreground color. This treatment supersedes the numeral in the screen references. |
| Browser and device icons | [favicon.svg](../portfolio_app/static/icons/favicon.svg) defines the O with a separate upper-right allocation segment. The browser preference selects one SVG, ink and green on white or ivory and lime on charcoal. Each has a rounded backing to keep the O legible when the tab and browser preference differ. Reserve the ICO for browsers without color-scheme detection. The [icon generator](../scripts/generate_app_icons.py) adds ivory backing and padding for installed apps. |
| Themes | Support explicit light and dark modes and the system preference. Keep financial gains, losses, income and neutral values distinct from ordinary interface feedback. |

### Styles and layout

Start with [tokens.css](../portfolio_app/static/css/tokens.css), including the
Bootstrap vendor layer. Use `base.css` for defaults, `components.css` for
shared controls, `app.css` for screen layouts and `landing.css` for the public
page. Load `flatpickr-nova.css` after Flatpickr's stylesheet. Update
`ASSET_VERSION` in [the application factory](../portfolio_app/__init__.py)
when shipping CSS or JavaScript.

Desktop navigation uses centered links and remembers the compact icon view.
At 62rem and below, use the drawer with its own close button. Keep that cutoff
consistent in CSS and `shell.js`. The search button and Ctrl+K open the command
palette. Keep theme and account controls reachable at every width.

The desktop navigation and mobile header stay at the top during document
scrolling. Use `--shell-nav-height` for their shared offset. On Portfolios
and Assets, the page title, filters and actions scroll away with the content.
Pin the Overview portfolio columns and Holdings columns directly below
the navigation while their rows are in view. Funding History and Entry
History pin their selection toolbar first, then their columns immediately
below it. Keep these surfaces opaque and release them at the end of the list.
Apply scroll margins to page content so focused controls remain visible.

Keep the existing card layouts at narrow widths. Overview stacks at 68rem
and below, Holdings below 64rem. In stacked histories, keep Select All
in the toolbar and the column headers visually hidden.

Use a translucent, blurred surface only on the top bar. Keep the drawer
opaque. Fall back to a solid bar when blur is unavailable, transparency is
reduced, or increased contrast or forced colors are requested.

### Responsive sizing

Use the shared sizes in `tokens.css` at normal browser zoom. The numbered
screens guide composition. The [current screenshots](images/) show
the more compact spacing used by the application.

| Element | Sizing rule |
| --- | --- |
| Navigation | Use `--nav-height` for the desktop bar, public header and anchor offsets. Keep the smaller screen drawer independent. |
| Text and figures | Use `--text-display`, `--text-subheading` and `--text-section` for headings. Use `--text-data` for rows and `--num-hero` or `--num-banner` for primary figures. Allow long labels and values to wrap. |
| Controls | Standard and small controls use `--control-h` and `--control-h-sm` (40 and 36 px at the default root size). Both become 44 px at 62rem and below or when a coarse pointer is available. Use `--control-h-lg` for sign-in and public calls to action. |
| Financial forms | Use `.financial-dialog` with Bootstrap's `.modal-dialog-scrollable`. The default width is 36.25rem, with 33rem for funding and dividend entry. Leave a 1rem inset on either side of narrow screens. Keep validation messages in the scrollable body. |
| Histories | Both tables share `--cell-pad-y`, `--cell-pad-x` and the same selection toolbar. Funding records stack at 42rem and below. Asset entries stack below 64rem. |

Keep browser zoom and text enlargement available. Check that the six code
cells stay aligned with the single editable input, and that short screens
allow keyboard access to the final field and submit action.

### Financial display

Use [macros/ui.html](../portfolio_app/templates/macros/ui.html) for server-rendered
values. Portfolio Split uses server-formatted amounts and one-decimal shares.
Reserve [display_formatters.js](../portfolio_app/static/js/display_formatters.js)
for the landing demo. Preserve separators, signs, compact M/B/T
notation, percentages and precision. Monetary values have no currency symbol.

| Value | Display rule |
| --- | --- |
| Money and percentages | Two decimal places by default. Preserve context-specific formats such as ring percentages. |
| Quantity and fees | Remove trailing fractional zeros. |
| Price and Avg. Cost | Follow recorded price precision up to ten decimal places, with at least two for Avg. Cost. Below that scale, show up to three significant digits in fixed-point notation. Keep the full value in the title. |
| Gains and losses | Retain signs and financial roles. Include an accessible indication of direction. |
| Undefined return | Display an em dash. A defined zero return displays `0.00%`. |

Display rounding never changes stored values or calculation precision.
See [display precision](FINANCIAL_READ_MODEL.md#display-precision).

## Screens

### Landing · 01–04

The public page introduces manual tracking. Its landscapes and feature drawings
are decorative CSS backgrounds. The interactive chart and the static step
examples use the same public sample. Preserve the existing display filters
and all preview metrics when adapting these sections for narrow viewports.

### Authentication and rate limits · 05, 06, 17, 20

These screens share a split layout. On phones the landscape follows the form. The verification code
remains a single input with six decorative cells. Keep the generic message
and never echo an email address on the verification page.

### Overview · 07

The portfolio selector filters the signed-in user's existing snapshot by
portfolio ID. The unfiltered return uses gross external deposits. A selected
portfolio uses its own paid-in capital, including incoming transfers.
In Overview and Assets, show a portfolio named All Portfolios as
**Only “All Portfolios”** in both the selector and the menu. Apply the
same rule to Choose Portfolio in Assets, where it denotes an unavailable
selection. Keep the actual name in links, forms and records.

Align the Portfolio Split tabs with the title at the top right of the card.
When the row no longer fits, move the whole control below the title.
At 36rem and below it spans the available width.
The tabs use the small control height, including the track.
Keep the full 44 px touch target on small screens and coarse pointers.
Let each label determine its share of the available width on narrow phones.

The ring counts portfolios in scope. Each basis ranks its positive values
independently. The top three appear individually and the rest form one
Others slice. If an individual slice has the same label, use a distinct
group label in the legend, chart tooltip and accessible controls. Shares
appear on the ring, in tooltips and in accessible button names. The visible
legend shows portfolio names and amounts.
When the selected scope includes negative net contributions, label the
positive subtotal **Positive Net Contributions**. If portfolios exist but
none have positive net contributions, explain why there are no slices.
The ledger retains dividends, returns and asset links alongside cash and
net contributions.

### Portfolios · 08–10

Use one example in the Portfolio Name field that fits the 20-character limit.

Each card shows Book Value. Exactly one
card stays selected when portfolios exist. Its white marker, actions, totals
and funding history (newest first) move together. Re-selecting it keeps its
details visible. The first card is the default if no saved selection applies.
Funding Entry keeps one dialog and one set of fields open. Switching modes
preserves the draft and changes the endpoint, date field name and active
mutation token together. Only Withdraw offers Max. Discard stale Max responses
when the mode, portfolio, date or amount changes.
Transfers show the source's current cash when creating a transfer. The server
still checks the full history for the transaction date and both portfolios.

### Assets and Entry History · 11–14

Holdings are grouped by portfolio and symbol. The banner
uses current cost basis, realized trading gains and dividends for the selected
portfolio scope. The row links to Entry History for that symbol and portfolio.
The action trigger's accessible name includes the symbol and portfolio.
The menu starts directly with Buy / Sell, followed by Add Dividends. Only
tracked symbols offer Remove, with the ticker, portfolio name and affected
entry counts in the dialog.
For holdings derived from transactions or dividends alone, individual entries
remain manageable in Entry History. Sell Max follows the selected trade date.
Changing the date invalidates earlier results and preserves typed quantities.
The position badge uses the exact remaining quantity. Open means a positive
balance, Closed means zero after a purchase, and No Position covers tracked
or dividend-only symbols with no purchases. A negative legacy balance shows
Unknown. Only All includes No Position and Unknown. Use green for Open and
slate for Closed independently of the return. In light mode, pair the dark
Open label with a green dot on mint. Use emerald for positive amounts and
returns on light surfaces, keeping dividend income teal and engraved gains lime.
The All, Open and Closed counts reflect the selected portfolio scope. The
status filter and symbol search narrow the list together without changing
the banner. The Assets breadcrumb restores the portfolio, status and search.
An unavailable portfolio filter offers View All Assets. Keep this distinct
from a valid portfolio with no assets and preserve the scope until the user
chooses another view.
Entry History shows signed cash flows, total amounts and
sale results. Purchase cost includes earlier buys
even after a sale. The entry dialogs identify both the symbol and portfolio.
The [numeric editor](NUMERIC_INPUTS.md#exact-advisory-previews) previews Purchase
Cost and Net Proceeds locally. The server supplies retained fees for edits and
validates the final operation.

### Shared history controls

Funding History and Entry History use the same heading, native checkboxes,
selected-row treatment and confirmation dialog. The header checkbox shows
partial selection and moves beside the title when the table stacks. Select a
row or press Space on its checkbox. Edit and Remove stay in place above the
rows, including when the history is empty. Use the shared small buttons with
14 px icons and preserve 44 px touch targets. Both buttons start disabled with
neutral styling. One selection enables both, while multiple selections enable
only Remove. The count appears only while rows are selected. Uncheck rows
or press Escape to clear the selection. Confirm the total number of entries
and their portfolio or asset once. Keep the irreversible action warning
and explain the effect on both portfolios when a transfer is selected.
Switching portfolios clears the previous selection.

In Funding History, place the transfer's destination or source below its
badge in `--text-2xs`. Keep the full name available when the label truncates.
In stacked transfer rows, place the date below the amount so the two lines
fit the same space as a deposit or withdrawal.

Keep the original table header and Select All control in the same horizontal
scroll area as the rows. When a table fits, CSS pins the header to the page.
For wider tables, `summary_lists.js` converts the toolbar position to the horizontal
scroll area's coordinates. Measure the toolbar and columns again on resize.

Use the history macros in `macros/ui.html` and `history_selection.js`.
Keep the entity menus separate from actions on financial records.

### Settings · 15–19

Settings uses a shared landscape and section navigation.
The profile repeats the account initials and retains verification status and
the full membership date. The three tabs become horizontal on small screens.
Update Email uses the same layout with Security selected and real navigation
links back to each tab. Expired recent authentication still uses the shared
sign-in layout. Keep permanent deletion separate from the send-code step.

## Interaction ownership

| Behavior | Owner and contract |
| --- | --- |
| Modal dialogs | Bootstrap owns focus containment, backdrop and dismissal. `OnePortfolioDialogs.show` restores the opener after programmatic dialogs. Return to the three-dot trigger for menu actions and skip unavailable openers. |
| Dropdowns | Bootstrap and Popper position menus and handle arrows, Escape and Tab. `ActionMenuManager` supplies menu relationships, typeahead, Home, End and keyboard activation. |
| Search and drawer | `shell.js` handles commands and navigation. `OnePortfolioOverlays` in `overlays.js` manages focus, inertness, Escape and scroll locking. Avoid a second trap during a Bootstrap modal. |
| Tables and cards | `summary_lists.js` synchronizes scrollable headings and rows, portfolio selection and paging. Preserve keyboard access and visible touch actions. |
| Charts | `overview_charts.js` renders the server datasets and accessible legend. Keep values, chart labels and totals tied to the selected basis when toggling a slice or switching themes. |
| Dates | `initDateField` in `main.js` attaches Flatpickr inside the owning modal, outside its scrolling form. Close the picker before dismissing the dialog. |
| Feedback | `form_feedback.js` manages errors. `ModalAjaxHandler` owns financial POSTs. Account forms use their server POST routes. `TooltipManager` initializes Bootstrap tooltips once. |

Shared menus use the same type, 44px minimum row height, inset separators and
keyboard focus across account actions, portfolios, assets and filters. Entity
menus identify their target. Portfolio action clicks reach Bootstrap so opening
a dialog closes the menu. The current portfolio has a check and aria-current.
Enter or Space opens the list on that selection, Home and End move to the ends,
and typing finds an item. Menus scroll within the viewport on short screens.

The command palette and supported native select pickers use the same row scale.
Browsers without customizable select support retain the platform picker.
Flatpickr owns date changes. Its month selector handles its own keyboard input
so confirming a month cannot be mistaken for entering a year. Escape dismisses
formula help. Destructive dialogs keep their warnings, and notifications stay
available while their close button has keyboard focus.

### Forms and validation

- Before final submit, opening, prefilling, focusing, blurring, and changing a
  field must not reveal validation errors. After a failed final submit, supported
  client validation updates while correcting input.
- Server-only business validation stays authoritative. Changing a field may
  clear its stale server error; it does not establish server acceptance.
- Fresh dialog sessions reset validation state; failed server-rendered POSTs
  retain submitted values and errors. General errors appear at the top of the
  dialog body, below its header; field errors stay beside their fields.
- Use form-level native-validation suppression where needed. Retain meaningful
  `required`, labels, help associations, and required-field accessibility
  semantics; do not strip them globally. Associate errors with stable IDs and
  `aria-describedby`, and maintain `aria-invalid` with the actual error state.
- Verification-code auto-submit after six digits is the approved exception.
  CSRF, mutation tokens, authentication protections, and server validation remain
  unchanged. Auxiliary actions such as Max use action-level feedback without
  marking untouched fields invalid.
- Coordinate error focus with the existing overlay owner; no second focus trap.

`static/js/form_feedback.js` owns one controller per form, accessible field and
general feedback, submit gating, and session reset. It loads before `main.js`
and also loads in the authentication shell. `FormValidatorsInitializer` supplies
the existing financial input rules; `ModalAjaxHandler` alone sends financial
form POSTs and owns loading. Account forms retain normal server POSTs. The
feedback module does not send requests. Jinja's `macros/forms.html` renders the
same stable error IDs, alert roles, and associations used by the controller.

Programmatic record openers call `OnePortfolioForms.prepare(modalId)` before
prefilling, including when an already-open dialog changes records. The controller
resets on fresh show, hidden, and native form reset. Initial failed-POST feedback
is preserved through prefill and focused only after Bootstrap's `shown` event.
Existing help IDs survive error clearing. Visible proxy controls can declare
`data-feedback-for` for a hidden logical field; inaccessible or unknown server
errors go to the general summary. Validation alerts are not auto-dismissed.

Correction feedback runs after existing input normalization. Pending AJAX
submissions cannot be duplicated; failures from an earlier dialog session do
not paint errors or move focus. Successful mutations still reload authoritative
data even if their dialog has closed. Max errors use general feedback without
starting field validation. These changes preserve server rules, request tokens,
financial calculations, formatting, and overlay containment ownership.

### Error handling

Classify at the source of the failure, never by matching message text:

- Input validators attach required, format, range, and length failures to the
  responsible field. Only that field receives `aria-invalid` and its error ID.
- Service/account/history failures use `errors.__all__`. Cash shortages,
  overselling, fees exceeding proceeds, historical cash violations, unavailable
  records, duplicate names, stale submissions, conflicts, and unexpected save
  failures are form-level, even if changing an amount might resolve them.
- Authentication format failures are field-level. Opaque invalid/expired OTP
  results and email/account-state failures are general; do not split security
  messages to infer whether a code, account, or challenge exists.

`form_error_response` is the shared service-failure adapter. Preserve meaningful messages and existing safe generic
messages for unexpected exceptions. Do not change server acceptance, ownership,
CSRF, replay protection, or financial rules to simplify presentation.

General server errors persist while correcting fields, when local validation
blocks a retry, and while a request is pending. Only an authoritative response
or a session reset replaces them. Auxiliary-action and network feedback have
separate source entries in the same region, so Max cannot erase a financial
failure. Summaries deduplicate messages, and inaccessible field feedback is
moved to the summary rather than displayed twice. Repeated focus must not
duplicate its content. Field correction still follows the final-submit gate;
six-digit OTP auto-submit remains the sole approved exception.

## Verification

- Run the [development checks](DEVELOPMENT.md#validation-commands) and the
  [numeric input checklist](NUMERIC_INPUTS.md#manual-browser-acceptance-checklist)
  when those controls change.
- Check desktop, narrow portrait and landscape layouts in both themes. Include
  the 62rem boundary, long names, large numbers, empty data and error states.
- Verify keyboard and touch access, focus return, reduced motion, text selection,
  visible labels and contrast. Exercise menu dismissal and rapid card switching.
- Confirm that portfolio scope, symbol identity, number formatting, form
  validation and server totals survive navigation, edits and reloads.
- Record the browsers and devices actually tested. User approval determines
  visual acceptance.
