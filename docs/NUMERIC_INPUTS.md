# Numeric input system

## Registered fields

Load `numeric_inputs.js` before `form_feedback.js`. The editor serves 12
financial fields. Text fields and verification codes have separate handling.
See the [design system](DESIGN_SYSTEM.md#forms-and-validation) for shared
form behavior.

| Page | Registered inputs |
|---|---|
| Assets | `price`, `quantity`, `fees`, `edit_price`, `edit_quantity`, `edit_fees`, `add_div_amount`, `edit_amount` |
| Portfolios | `add_funds_amount`, `withdraw_funds_amount`, `edit_cash_event_amount`, `transfer_amount` |

Interactive entry uses plain decimals. The server and API accept a broader
syntax. Server validation remains authoritative for financial amounts.

## Editing contract

- ASCII digits and at most one decimal point; no sign, grouping, exponent,
  whitespace, localized-digit conversion or automatic cleanup.
- Empty text, `.` and trailing decimal points are valid editing states. A
  complete number needs a digit. Zero is syntactically valid; requiredness,
  positivity, optional fees and account rules belong to final validation.
- Amounts remain strings. There is no rounding, scale cap or numeric conversion.
  Integer checks in candidate construction apply only to selection offsets.
- Cancellable `beforeinput` and paste events reject an invalid complete
  candidate. Accepted edits are left to the browser, including native deletion,
  history, focus, scrolling and keyboard shortcuts.
- Replacement/drop ranges, autofill and events with missing data use an `input`
  fallback; `change` also checks a value when no input event was observed. An
  invalid edit restores its whole preceding value and selection, not a cleaned
  substring. Same-field drag moves retain a pre-drag snapshot for rollback.
- IME provisional text is left alone. The final value is accepted or the
  pre-composition snapshot restored after composition ends. Consumers ignore
  provisional events; final commits are delivered once through an input update.
- Verbatim initial/restored values are never normalized on focus or blur.
  Recovery permits explicit deletions or replacement with valid decimal text.
  Native history may revisit original legacy text and its deletion-only recovery
  states, without a custom undo stack.

## API and integration

`window.OnePortfolioNumeric` exposes:

| Method | Contract |
|---|---|
| `inspect(text)` | Returns `editable`, `complete` and `zero`; never coerces a number into text |
| `classify(text)` | Submission-only string classification: `empty`, `complete`, `zero`, `negative`; accepts existing server grammar including legacy signs/grouping/exponents without rewriting or expanding text |
| `candidate(text, start, end, inserted)` | Exact selection replacement, or `null` when the range/data is unknown |
| `register(field)` | Idempotently registers only a text input explicitly marked `data-numeric="decimal"` |
| `setValue(field, text, {notify: false})` | Accepts an editable string; returns false for rejected syntax without changing the field; nonstrings throw |
| `restoreValue(field, text)` | Preserves supplied text exactly and starts a new field session; emits no input/validation notification |
| `reset(field)` | Rebases the current value/selection and invalidates deferred composition state without altering field contents |
| `isComposing(field)` | Includes the ending interval and discarded old-record composition until its end is processed |
| `shouldIgnoreEvent(event)` | Identifies provisional, rejected and duplicate/no-op input events |
| `state(field)` | Immutable session/revision snapshot, or null for an unregistered field |

An explicit `notify: true` assignment emits one input event if the value changes.
Unchanged assignments preserve selection and emit nothing. Native form resets
rebase state after the default action, unless cancelled or superseded by a new
record. Shared feedback also waits for that default action, so it cannot cancel
the editor's reset while the previous amount is still in the field. Explicit
dialog preparation/close continues to reset feedback synchronously.
Late input from an active composition discarded during population is
ignored through its compositionend turn, preserving the new record's value.
Registration neither queries the page nor attaches to OTP fields.

Prefills, record changes and failed-POST restoration use `restoreValue`; Max
uses `setValue` with notification to update post-submit correction and previews.
Feedback checks both `isComposing(field)` and `shouldIgnoreEvent(event)` after
target listeners run. Previews read settled values even after rejected/no-op
edits, and show a placeholder during composition. Submission during active
composition waits for a subsequent final submit without publishing field errors.
The module owns no error messages,
invalid attributes, form submission, HTTP requests or focus management.

Silent external `.value = ...` writes do not emit DOM input events. Application
writers must use the API. If an external value is first observed at the next
beforeinput event, it is preserved as the current baseline rather than replaced
with older data. Final validation must always inspect the actual submitted text.

## Exact advisory previews

`transaction_previews.js` owns both existing Buy/Sell preview regions. A label
and neutral `—` placeholder exist in the HTML and remain present during resets,
incomplete entry and composition. Complete values update in a microtask after
the numeric editor settles the input, without timers or per-edit HTTP requests.
Rejected/no-op edits retain the settled value's result instead of blanking it.

The local calculation uses signed BigInt coefficients and decimal exponents.
Multiplication and fee addition/subtraction are exact; only display rounds to
two decimals using Python's existing `ROUND_HALF_UP` convention. Thousands
separators, negative totals and negative rounded zero match `fmt_money`. Neither
`Number` nor `parseFloat` converts financial operands. This deliberately mirrors
only the small arithmetic presentation operation, with executable Python/JS
parity tests; no financial acceptance, history or cash rules are duplicated.

Blank creation fees mean zero. For editing, one authenticated, CSRF-protected
`POST /transactions/preview` with mode `retained` reads current fees from the
owned transaction when the dialog opens or changes record. The response never
overwrites inputs and refreshes using the latest values. Blank edit fees use
that stored amount; explicit zero replaces it. Blank price/quantity remain
incomplete in the UI. Final partial-edit semantics and requiredness are unchanged.

The lookup is aborted on close/reset or record replacement; revision, record
action and abort-state guards reject late responses. A lookup failure affects
only previews that need unknown stored fees: they display `Stored fees
unavailable`, never an assumed zero. Explicit-fee calculations remain usable
offline. Reopening retries the lookup. Once loaded, retained fees are a snapshot
for that dialog session; final server submission still checks current records
and mutation revisions. No preview result approves a financial operation.

The endpoint's existing create/edit calculation modes are retained for
compatibility and use `transaction_cash_effect` plus `fmt_money`. Preview-only
positivity checks and the negative-result rejection were removed. Syntax and
resource budgets remain enforced; final transaction validation is unchanged.

Only this read-only POST is excluded from the financial mutation wrapper. It
does not take a writer reservation, consume an intent, advance a revision or
create a receipt. Tests compare all database tables before and after previews.

Preview-only resource budgets: 4096 characters per operand and 8192 decimal
positions for expansion/product/fee alignment, on both sides. The HTTP endpoint
retains its 16 KiB body limit and 120 requests/minute per authenticated identity;
typing no longer consumes that allowance. Values outside preview work budgets
remain editable with existing submission/storage contracts and show `—`.

## Verification boundaries

Run `node tests/numeric_inputs.js`; CI also discovers it through `tests/*.js`.
`tests/transaction_previews.js` covers immediate updates, persistent placeholders,
signed results, aborts, stale fee responses, verbatim values, composition, record
switches and failures. Shared feedback and
precision scripts execute the numeric module alongside production consumers.
`tests/test_transaction_previews.py` covers exact arithmetic, stored-fee
semantics, database non-mutation, ownership, CSRF and request budgets, plus
330 production BigInt results compared directly with Python exact arithmetic
and formatting. This parity test requires Node (also configured in Python CI).
The tests model input events, selection, native edits and deferred composition/
reset ordering; they execute the production module. They do not run a browser
or demonstrate native undo-stack, autofill, IME or mobile-keyboard behavior.

The implementation deliberately avoids rewriting valid native edits. Fallback
rollback necessarily writes the value and may interact with native undo history;
that behavior, cross-field drag moves, actual composition ordering, and platform
selection handling need user acceptance on desktop Chrome/Edge, Firefox, Safari,
iOS Safari and Android Chrome before production integration is accepted.

Source guidance: [Input Events](https://w3c.github.io/input-events/) and
[beforeinput behavior](https://developer.mozilla.org/en-US/docs/Web/API/Element/beforeinput_event).

### Reset and submission

Rebase feedback after the native reset applies default values. Respect
cancellation and ignore deferred resets from a previously opened record.
Otherwise a rejected edit can restore a previous amount. Final submission
reads the actual input, including silent programmatic changes, and the
server checks each value independently of the preview.

### Manual browser acceptance checklist

Use disposable test data to check native browser behavior and visual feedback.

- Exercise the eight Assets and four Portfolios fields listed above, including
  new/edit dialogs and switching records. Verify prefills keep all digits.
- Type `.`, `0.`, fractions and long decimals; paste valid/invalid text over a
  selection; cut, backspace/delete, drag/drop, undo and redo. Verify valid edits
  keep natural caret/selection/history behavior and invalid edits are atomic.
- Check desktop Chrome/Edge, Firefox and Safari, plus iOS Safari/Android Chrome
  where supported: decimal keyboards, IME commit/cancel and native autofill.
  Pay particular attention to undo after fallback rollback and cross-field drag.
- Check visible initial placeholders, immediate Buy/Sell changes, Sell
  `1 × 1 − 3 = −2.00`, zero, rounding ties and long fractional values. For editing,
  clear fees to retain them; enter explicit zero to replace them. Close/reopen
  and switch records while a stored-fee request is pending.
- Simulate offline/failed retained-fee lookup: unknown blank fees must not become
  zero; explicit fees must still calculate locally. Reopening retries the lookup.
- Verify no blur-time errors, correction after failed submit, persistent financial
  errors, reset/close behavior, focus containment and meaningful screen-reader
  announcements. Check both themes without expecting a styling change.
- Verify login/email OTP autofill and auto-submit, manual account-deletion code
  submission, and normal editing of names, symbols and notes.
