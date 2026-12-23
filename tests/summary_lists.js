/* Behavioral checks; no browser or dependencies. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('portfolio_app/static/js/summary_lists.js', 'utf8');
let checks = 0;
function eq(actual, expected) { assert.deepEqual(actual, expected); checks++; }

class Region {
    constructor(width = 400, content = 1100) {
        this.clientWidth = width;
        this.scrollWidth = content;
        this.left = 0;
        this.writes = 0;
        this.listeners = [];
        this.firstElementChild = {};
    }
    get scrollLeft() { return this.left; }
    set scrollLeft(value) {
        this.left = Math.max(0, Math.min(value, this.scrollWidth - this.clientWidth));
        this.writes++;
    }
    addEventListener(type, fn, options) { this.listeners.push({type, fn, options}); }
    scroll(left, target = this) {
        this.scrollLeft = left;
        this.listeners.filter(({type}) => type === 'scroll').forEach(({fn}) => fn({target}));
    }
}
function fixture(withObserver = true) {
    const header = new Region();
    const body = new Region();
    const shellListeners = {};
    const root = {
        dataset: {summaryList: 'assets'},
        style: {setProperty(name, value) { this[name] = value; }},
        addEventListener(type, handler) { this[type] = handler; },
        querySelector: selector => selector === '[data-summary-header]' ? header : body,
        closest: () => ({addEventListener: (type, fn) => { shellListeners[type] = fn; }}),
    };
    header.parentElement = {offsetHeight: 64};
    const observers = [];
    const windowListeners = {};
    const window = {
        addEventListener: (type, fn) => { windowListeners[type] = fn; },
    };
    if (withObserver) window.ResizeObserver = class {
        constructor(fn) { this.fn = fn; this.targets = []; observers.push(this); }
        observe(target) { this.targets.push(target); }
    };
    const context = vm.createContext({
        window,
        document: {querySelectorAll: () => [root]},
    });
    vm.runInContext(source, context);
    return {header, body, root, observers, windowListeners, shellListeners, context};
}

{
    const list = fixture();
    eq(list.root.click, undefined); // Row navigation belongs to native links.
    for (const height of [104, 152, 56]) {
        list.header.parentElement.offsetHeight = height;
        list.observers[0].fn();
        eq(list.root.style['--summary-header-height'], `${height}px`);
    }
}

// Exercise the same filter on list load, input and history navigation.
{
    const template = fs.readFileSync('portfolio_app/templates/assets.html', 'utf8');
    const script = setupScript(template, 'setupAssetSearch');
    const location = new URL('https://example.test/transactions/?portfolio=Growth');
    const history = {replaceState(_, title, url) { location.href = url.href; }};
    const cards = ['ABC', 'BRK.B', 'BRK_B'].map((symbol, i) => ({
        dataset: {symbol, position: ['none', 'open', 'closed'][i]}, link: new URL(location.href + '&asset=1:' + symbol),
        querySelector() { return this.link; },
    }));
    const search = {value: '', addEventListener(type, fn) { this[type] = fn; }};
    const empty = {};
    const back = new URL(location.href);
    const portfolio = new URL('https://example.test/transactions/?portfolio=Income');
    const options = ['all', 'open', 'closed'].map(value => ({
        value, addEventListener(type, fn) { this[type] = fn; },
    }));
    const document = {
        getElementById(id) { return id === 'symbolSearch' ? search : empty; },
        querySelectorAll(selector) {
            return {'.symbol-card': cards, '.asset-path a': [back], '.portfolio-options a': [portfolio],
                '.position-filter input': options}[selector];
        },
    };
    const context = {document, location, history, URLSearchParams, URL};
    vm.runInNewContext(script, context);
    eq(empty.hidden, true);
    search.value = 'brk.b';
    search.input();
    eq(cards.map(card => card.hidden), [true, false, true]);
    eq(location.hash, '#search=BRK.B');
    eq(cards[1].link.hash, location.hash);
    options[2].change();
    eq(empty.hidden, false);
    eq(cards.map(card => card.hidden), [true, true, true]);
    options[1].change();
    eq(cards.map(card => card.hidden), [true, false, true]);
    eq(location.hash, '#search=BRK.B&position=open');
    eq(portfolio.hash, location.hash);
    vm.runInNewContext(script, {...context, location: cards[1].link,
        document: {...document, getElementById() { return null; }}});
    eq(back.href, location.href);
    search.value = '';
    vm.runInNewContext(script, context);
    eq(search.value, 'BRK.B');
    eq(options.map(option => option.checked), [false, true, false]);
    search.value = 'unmatched';
    search.input();
    eq(empty.hidden, false);
    search.value = '';
    search.input();
    eq(empty.hidden, true);
    eq(location.hash, '#position=open');
    options[2].change();
    eq(cards.map(card => card.hidden), [true, true, false]);
    options[0].change();
    eq(cards.map(card => card.hidden), [false, false, false]);
    eq(location.hash, '');
    eq(cards[1].link.hash, '');
    eq(location.search, '?portfolio=Growth');
    location.hash = 'position=bad';
    vm.runInNewContext(script, context);
    eq(options.map(option => option.checked), [true, false, false]);
    eq(location.hash, '');
}

// Portfolio cards always own one detail panel, even with legacy multi-open state.
function portfolioDeck(saved) {
    const storage = new Map();
    const href = 'https://example.test/portfolios/';
    if (saved) {
        storage.set('portfoliosOpen', JSON.stringify(saved));
        storage.set('portfoliosOpenRef', href);
    }
    const deck = new Region(300, 600);
    const menu = {open: false, hide() { this.open = false; }};
    deck.querySelector = () => menu.open ? menu : null;
    deck.getBoundingClientRect = () => ({left: 0, right: 300});
    deck.scrollTo = ({left}) => { deck.scrollLeft = left; };
    const previous = new Region(), next = new Region();
    const controls = {querySelectorAll: () => [previous, next]};
    deck.firstElementChild.offsetWidth = 288;
    const panels = {};
    const buttons = ['1', '2'].map((id, i) => {
        panels[id] = {hidden: true};
        return {
            dataset: {disclosure: id},
            closest(selector) { return selector === '[data-disclosure]' ? this : null; },
            getAttribute(name) { return name === 'aria-controls' ? id : this.expanded; },
            setAttribute(name, value) { this.expanded = value; },
            getBoundingClientRect: () => ({left: i * 300 - deck.scrollLeft, right: (i + 1) * 300 - deck.scrollLeft}),
        };
    });
    const listeners = [];
    const root = {
        dataset: {summaryList: 'portfolios'}, style: {setProperty() {}}, closest: () => null,
        querySelector: name => ({'.portfolio-deck': deck, '.portfolio-paging': controls})[name],
        querySelectorAll: () => buttons,
        addEventListener(name, fn) { if (name === 'click') listeners.push(fn); },
    };
    vm.runInNewContext(source, {
        window: {location: {href}, addEventListener() {}, bootstrap: {Dropdown: {getInstance: el => el}}},
        getComputedStyle: () => ({columnGap: '12px'}),
        document: {referrer: href, querySelectorAll: () => [root], getElementById: id => panels[id]},
        sessionStorage: {
            getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value),
            removeItem: key => storage.delete(key),
        },
    });
    return {
        panels, buttons, deck, storage, menuState: menu,
        click: i => listeners.forEach(fn => fn({target: buttons[i]})),
        menu: i => deck.listeners.find(e => e.type === 'show.bs.dropdown').fn({
            target: {closest: () => ({querySelector: () => buttons[i]})},
        }),
        step: button => (button === 'next' ? next : previous).listeners[0].fn(),
    };
}

const portfolios = portfolioDeck();
function selected(id) {
    eq(Object.keys(portfolios.panels).filter(key => !portfolios.panels[key].hidden), [id]);
    eq(portfolios.buttons.filter(b => b.expanded === 'true').map(b => b.dataset.disclosure), [id]);
}
selected('1');
portfolios.click(0);
selected('1');
portfolios.click(1);
selected('2');
eq(portfolios.storage.get('portfoliosOpen'), '["2"]');
eq(portfolios.deck.scrollLeft, 300);
portfolios.click(1);
selected('2');
portfolios.step('previous');
selected('1');
eq(portfolios.deck.scrollLeft, 0);
portfolios.step('next');
selected('2');
portfolios.deck.scroll(0);
selected('1');
portfolios.menu(1);
selected('2');
portfolios.menuState.open = true;
portfolios.deck.scroll(0);
selected('1');
eq(portfolios.menuState.open, false);
for (const i of [0, 1, 0, 1, 1, 0, 0, 1]) {
    portfolios.click(i);
    selected(String(i + 1));
}
const migrated = portfolioDeck(['1', '2', '99']);
eq(migrated.deck.scrollLeft, 300);
eq(migrated.panels[1].hidden, true);
eq(migrated.panels[2].hidden, false);
eq(portfolioDeck(['99']).panels[1].hidden, false);
eq(portfolioDeck([]).panels[1].hidden, false);

const f = fixture();
eq(f.header.tabIndex, 0);
eq(f.body.tabIndex, 0);
eq(f.observers[0].targets.length, 4);
eq(f.root.style['--summary-header-height'], '64px');
eq(f.header.listeners[0].options.passive, true);
eq(f.body.listeners[0].options.passive, true);
eq(Object.keys(f.windowListeners), []); // No vertical/window scrolling handler.

for (const left of [1, 135.5, 699, 700, 500, 0]) {
    f.header.scroll(left);
    eq(f.body.scrollLeft, left);
    const writes = f.header.writes;
    f.body.listeners[0].fn({target: f.body}); // Async counterpart scroll event.
    eq(f.header.writes, writes); // No feedback write.
}
for (const left of [400, 123.25, 650, 0]) {
    f.body.scroll(left);
    eq(f.header.scrollLeft, left);
}

// Nested ledger scrolling must not move the outer headings.
f.header.scroll(300);
f.body.listeners[0].fn({target: new Region()});
eq(f.header.scrollLeft, 300);
eq(f.body.scrollLeft, 300);

// Rapid native edits and queued events converge without timers.
for (let i = 0; i < 100; i++) f.body.scroll(i * 7);
eq(f.header.scrollLeft, 693);
f.header.listeners[0].fn({target: f.header});
eq(f.body.scrollLeft, 693);

// Widening/sidebar collapse clamps at the new end; no extra focus stop when fit.
f.header.clientWidth = f.body.clientWidth = 1000;
f.header.parentElement.offsetHeight = 48;
f.observers[0].fn();
eq(f.root.style['--summary-header-height'], '48px');
eq(f.body.scrollLeft, 100);
eq(f.header.scrollLeft, 100);
f.header.clientWidth = f.body.clientWidth = 1100;
f.observers[0].fn();
eq(f.body.scrollLeft, 0);
eq(f.header.scrollLeft, 0);
eq(f.header.tabIndex, -1);
eq(f.body.tabIndex, -1);
// Narrowing and track changes restore native keyboard access.
f.header.clientWidth = f.body.clientWidth = 320;
f.observers[0].fn();
eq(f.header.tabIndex, 0);
eq(f.body.tabIndex, 0);

vm.runInContext(source, f.context);
eq(f.header.listeners.length, 1);
eq(f.body.listeners.length, 1);
eq(f.observers.length, 1);

const fallback = fixture(false);
fallback.body.scroll(500);
fallback.header.clientWidth = fallback.body.clientWidth = 900;
fallback.header.parentElement.offsetHeight = 104;
fallback.windowListeners.resize();
eq(fallback.root.style['--summary-header-height'], '104px');
eq(fallback.header.scrollLeft, 200);
fallback.header.clientWidth = fallback.body.clientWidth = 1100;
fallback.header.parentElement.offsetHeight = 56;
fallback.shellListeners.transitionend();
eq(fallback.root.style['--summary-header-height'], '56px');
eq(fallback.body.tabIndex, -1);
eq(fallback.header.scrollLeft, 0);

// Empty page and incomplete roots are harmless; neither installs listeners.
vm.runInNewContext(source, {window: {}, document: {querySelectorAll: () => []}});
checks++;
vm.runInNewContext(source, {window: {}, document: {querySelectorAll: () => [{
    dataset: {}, querySelector: () => null,
}]}});
checks++;
// Search applies to every match, including those beyond the old 100-card cap.
const assets = fs.readFileSync('portfolio_app/templates/assets.html', 'utf8');
function setupScript(template, name) {
    const start = template.indexOf('(function ' + name + '()');
    const end = template.indexOf('}());', start);
    assert(start !== -1 && end > start);
    return template.slice(start, end + 5);
}
const searchSource = setupScript(assets, 'setupAssetSearch');
const cards = Array.from({length: 505}, (_, i) => ({
    dataset: {symbol: (i % 3 ? 'ABC' : 'DEF') + i},
    querySelector: () => ({}),
}));
const search = {
    value: '',
    addEventListener(type, handler) { assert.equal(type, 'input'); this.input = handler; },
};
const browser = {URL, URLSearchParams, location: new URL('https://example.test/transactions/'),
    history: {replaceState() {}}};
vm.runInNewContext(searchSource, {
    ...browser,
    document: {querySelectorAll: selector => selector === '.symbol-card' ? cards : [],
        getElementById: id => id === 'symbolSearch' ? search : null},
});
function visible(expected) { eq(cards.filter(card => !card.hidden), expected); }
visible(cards);
search.value = ' bc ';
search.input();
eq(search.value, ' BC ');
visible(cards.filter((_, i) => i % 3 !== 0));
search.value = 'absent';
search.input();
visible([]);
search.value = '';
search.input();
visible(cards);
// Empty lists and absent search controls remain safe.
vm.runInNewContext(searchSource, {
    ...browser, document: {querySelectorAll: () => [], getElementById: () => search},
});
search.input();
checks++;
vm.runInNewContext(searchSource, {...browser, document: {getElementById: () => null}});
checks++;
console.log(`${checks} summary-list assertions passed`);
