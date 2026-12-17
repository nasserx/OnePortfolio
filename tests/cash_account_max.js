// Execute the production inline Max handler without starting the application.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../portfolio_app/templates/portfolios.html'), 'utf8');
const code = html.slice(html.indexOf('(function setupWithdrawMax()'), html.indexOf('function deletePortfolio('));
let checks = 0;

async function run() {
    const handlers = {};
    const button = {addEventListener: (name, fn) => handlers[name] = fn};
    const feedback = {session: 0, clearGeneral() { this.error = ''; }, showGeneral(message) { this.error = message; }};
    const input = {value: '', form: {dataset: {portfolioId: '7'}}, revision: 0,
        dispatchEvent() {}, addEventListener() {}};
    const date = {name: 'withdraw_date', value: '2024-01-02'};
    let respond;
    let requested;
    const context = vm.createContext({
        document: {getElementById: id => ({withdraw_max_btn: button, funding_amount: input, funding_date: date})[id]},
        window: {OnePortfolioForms: {register() { return feedback; }},
            OnePortfolioNumeric: {state: field => field, setValue(field, value, options) {
                assert.equal(options.notify, true); field.value = value; return true;
            }}},
        URLSearchParams, Intl, Event: class {},
        fetch: (url) => { requested = url; return new Promise(resolve => { respond = resolve; }); },
    });
    vm.runInContext(code, context); // Also checks syntax of the changed production script.
    let pending = handlers.click();
    assert.match(requested, /withdrawal-max\/7\?date=2024-01-02/); checks++;
    assert.equal(button.disabled, true); checks++;
    respond({ok: true, json: async () => ({success: true, amount: '1234567890.12'})});
    await pending;
    assert.equal(input.value, '1234567890.12'); checks++;
    assert.equal(button.disabled, false); checks++;

    for (const mutate of [() => { date.value = '2024-01-03'; }, () => { input.form.dataset.portfolioId = '8'; },
        () => { input.revision++; }, () => { feedback.session++; }]) {
        pending = handlers.click();
        mutate();
        respond({ok: true, json: async () => ({success: true, amount: '999'})});
        await pending;
        assert.equal(input.value, '1234567890.12'); checks++;
    }
    // A rapid Withdraw -> Deposit -> Withdraw can start a second Max request.
    pending = handlers.click();
    const stale = respond;
    feedback.session++;
    const current = handlers.click();
    stale({ok: false, json: async () => ({errors: {withdraw_date: 'Stale error'}})});
    await pending;
    assert.equal(button.disabled, true); checks++;
    assert.equal(feedback.error, ''); checks++;
    respond({ok: true, json: async () => ({success: true, amount: '0.00'})});
    await current;
    assert.equal(input.value, '0.00'); checks++;
    pending = handlers.click();
    respond({ok: false, json: async () => ({success: false, errors: {withdraw_date: 'Invalid date'}})});
    await pending;
    assert.equal(feedback.error, 'Invalid date'); checks++;
    assert.equal(input.value, '0.00'); checks++;
    console.log(`${checks} cash-account Max assertions passed`);
}
run().catch(error => { console.error(error); process.exitCode = 1; });
