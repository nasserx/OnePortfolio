// Code-only chart fallback checks; no browser/canvas rendering is performed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('portfolio_app/static/js/overview_charts.js', 'utf8');
const element = () => ({hidden: false, textContent: '', setAttribute() {}, replaceChildren() {}});
const canvas = element();
const wrap = element();
canvas.closest = () => wrap;
const legend = element();
const empty = element();
const status = element();
const elements = {allocationChart: canvas, allocationLegend: legend, allocationChartStatus: status};
const paletteReads = [];
const typeTokens = {'--weight-body': '550', '--weight-emphasis': '550', '--font-sans': 'Geist', '--font-heading': 'DM Serif Display',
    '--chart-text-size': '11', '--chart-value-size': '14'};
const context = vm.createContext({
    window: {},
    document: {documentElement: {}, querySelectorAll: () => [], getElementById: id => elements[id],
        querySelector: selector => selector === '[data-alloc-empty]' ? empty : null},
    getComputedStyle: () => ({getPropertyValue: name => {
        paletteReads.push(name);
        return typeTokens[name] || name;
    }}),
});
vm.runInContext(source.replace('window.initPortfolioAllocationChart =',
    'window.TestSlices = sliceLabels; window.TestCentreText = centreText; window.TestAllocationChart = AllocationChart; window.initPortfolioAllocationChart ='), context);
const chart = new context.window.TestAllocationChart({
    book_value_chart: {categories: [], allocations: [], values: [], total: null, unavailable: true},
    net_contributions_chart: {categories: ['Normal'], allocations: [100], values: [25], total: 25},
});
assert.deepEqual(paletteReads, ['--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5']);
assert.deepEqual(Array.from(chart.colors), paletteReads);
assert.equal(chart.colorFor('Normal'), '--chart-1');
assert.equal(chart.colorFor('Others', true), '--chart-5');
// A real portfolio named Others must remain independent of the grouped tail.
const split = new context.window.TestAllocationChart({
    book_value_chart: {categories: ['Others', 'B', 'C', 'Others'], grouped: true},
    net_contributions_chart: {categories: ['D', 'E', 'B', 'Others'], grouped: true},
});
assert.equal(split.colorFor('Others'), '--chart-1');
assert.equal(split.swatchClass('Others', true), 'swatch swatch-other');
assert.equal(split.swatchClass('Others'), 'swatch swatch-1');
assert.equal(split.colorFor('B'), '--chart-2');
assert.equal(new Set(['D', 'E', 'B', 'Others'].map((name, i) => split.colorFor(name, i === 3))).size, 4);
let renders = 0;
chart.renderChart = () => { renders++; };
chart.renderLegend = () => {};
chart.render();
assert.equal(canvas.hidden, true);
assert.equal(wrap.hidden, true);
assert.equal(legend.hidden, true);
assert.equal(empty.hidden, false);
assert.match(empty.textContent, /Chart unavailable for this numeric range/);
assert.match(status.textContent, /Chart unavailable for this numeric range/);
assert.equal(renders, 0);
chart.view = 'net_contributions_chart';
chart.total = element();
chart.data.net_contributions_chart.formatted_total = '25.00';
chart.render();
assert.equal(canvas.hidden, false);
assert.equal(empty.hidden, true);
assert.equal(renders, 1);
assert.equal(chart.total.textContent, 'Net Contributions · 25.00');
chart.data.net_contributions_chart.excludes_negative = true;
chart.render();
assert.equal(chart.total.textContent, 'Positive Net Contributions · 25.00');
assert.match(status.textContent, /positive net contributions/i);
chart.data.net_contributions_chart = {categories: [], allocations: [], values: [], total: 0};
canvas.dataset = {portfolioCount: '0'};
chart.render();
assert.equal(empty.textContent, 'No portfolio data available.');
assert.match(status.textContent, /No portfolio data available/);
canvas.dataset = {portfolioCount: '2'};
chart.render();
assert.equal(empty.textContent, 'No positive net contributions to display.');
assert.equal(chart.total.hidden, true);

// The precise value just below 1,005,000 and the exact midpoint can have
// identical canvas numbers. Only the server knows which label to show.
const node = () => ({
    dataset: {}, children: [], setAttribute(key, value) { this[key] = value; },
    append(...children) { this.children.push(...children); },
    appendChild(child) { this.children.push(child); },
});
context.document.createElement = context.document.createDocumentFragment = node;
context.window.Chart = function (_, config) { return config; };
canvas.dataset = {portfolioCount: '2'};
function checkGroupLabel(categories, grouped, expected) {
    const share = categories.length === 4 ? 25 : 50;
    const data = {
        categories, grouped, total: categories.length, allocations: categories.map(() => share),
        formatted_values: categories.map(() => '1.00'),
        formatted_allocations: categories.map(() => share + '.0%'),
    };
    const example = new context.window.TestAllocationChart({
        book_value_chart: data, net_contributions_chart: {categories: []},
    });
    example.legend = {...element(), ...node(), addEventListener() {}};
    const original = categories.slice();
    example.render();
    const rows = example.legend.children[0].children;
    assert.deepEqual(Array.from(example.chart.data.labels), expected);
    assert.deepEqual(rows.map(row => row.title), expected);
    assert.deepEqual(rows.map(row => row.children[0].children[1].textContent), expected);
    assert.deepEqual(rows.map(row => row.children[0]['aria-label']),
        expected.map(name => 'Hide ' + name + ', 1.00, ' + share + '.0%'));
    assert.deepEqual(data.categories, original);
}
checkGroupLabel(['Others', 'B', 'C', 'Others'], true, ['Others', 'B', 'C', 'Other portfolios']);
checkGroupLabel(['OTHERS', 'Other Portfolios', 'C', 'Others'], true,
    ['OTHERS', 'Other Portfolios', 'C', 'Grouped portfolios']);
checkGroupLabel(['Others', 'Other portfolios', 'Grouped portfolios', 'Others'], true,
    ['Others', 'Other portfolios', 'Grouped portfolios', 'Remainder']);
checkGroupLabel(['A', 'B', 'C', 'Others'], true, ['A', 'B', 'C', 'Others']);
checkGroupLabel(['A', 'Others'], false, ['A', 'Others']);
const precise = new context.window.TestAllocationChart({
    book_value_chart: {
        categories: ['A', 'B'], allocations: [50, 50], values: [1005000, 1005000], total: 2010000,
        formatted_values: ['1.01M', '1.00M'], formatted_allocations: ['50.0%', '50.0%'], formatted_total: '2.01M',
    },
    net_contributions_chart: {categories: []},
});
precise.legend = {...element(), ...node(), addEventListener() {}};
precise.total = element();
precise.render();
assert.equal(precise.total.textContent, 'Book Value · 2.01M');
const buttons = precise.legend.children[0].children.map(row => row.children[0]);
assert.deepEqual(buttons.map(button => button.children[2].textContent), ['1.01M', '1.00M']);
assert.equal(buttons[1]['aria-label'], 'Hide B, 1.00M, 50.0%');
precise.renderChart({
    categories: ['A', 'B'], allocations: [89.55, 10.45], formatted_allocations: ['89.6%', '10.5%'],
});
assert.equal(precise.chart.options.plugins.tooltip.callbacks.label({dataIndex: 1, parsed: 10.45}), ' 10.5%');

// Drawing calls verify weight and unchanged authoritative display strings,
// without rendering pixels or starting a browser.
const painted = [];
const drawing = {
    config: {options: {plugins: {centreText: {label: 'Portfolios', value: '7'}}}},
    getDatasetMeta: () => ({data: [{innerRadius: 60, x: 80, y: 80}]}),
    ctx: {save() {}, restore() {}, fillText(text) { painted.push({text, font: this.font, color: this.fillStyle}); }},
};
context.window.TestCentreText.afterDraw(drawing);
assert.equal(painted[0].font, '550 14px Geist');
assert.equal(painted[1].font, '550 25px DM Serif Display');
assert.equal(painted[0].text, 'Portfolios');
assert.equal(painted[1].text, '7');
assert.equal(painted[0].color, '--foreground');
assert.equal(painted[1].color, '--foreground');
drawing.getDatasetMeta = () => ({data: [{innerRadius: 32, x: 45, y: 45}]});
typeTokens['--chart-text-size'] = '12'; typeTokens['--chart-value-size'] = '15';
context.window.TestCentreText.afterDraw(drawing);
assert.equal(painted[2].font, '550 12px Geist');
assert.equal(painted[3].font, '550 15px DM Serif Display');
// Narrow or hidden slices must not receive labels suggesting a new percentage.
const arc = {innerRadius: 70, outerRadius: 140, x: 150, y: 150, startAngle: 0, endAngle: 6};
drawing.getDatasetMeta = () => ({data: [{...arc, circumference: 6}, {...arc, circumference: 0.01}]});
drawing.getDataVisibility = () => true;
drawing.width = 300;
drawing.ctx.measureText = () => ({width: 45});
drawing.data = {datasets: [{...precise.chart.data.datasets[0], labelColors: ['light', 'dark']}]};
context.window.TestSlices.afterDatasetsDraw(drawing);
assert.equal(painted.length, 5);
assert.equal(painted[4].text, '89.6%');
assert.equal(painted[4].color, 'light');
drawing.getDataVisibility = i => i === 0;
context.window.TestSlices.afterDatasetsDraw(drawing);
assert.equal(painted.length, 5);

// A small but legible wedge can fit the full percentage at a narrower width.
drawing.getDataVisibility = () => true;
drawing.getDatasetMeta = () => ({data: [{...arc, circumference: 0.39}]});
drawing.data.datasets[0].data = [6.2];
drawing.data.datasets[0].formattedAllocations = ['6.2%'];
context.window.TestSlices.afterDatasetsDraw(drawing);
assert.equal(painted.length, 6);
assert.equal(painted[5].text, '6.2%');

let tooltipChecks = 0;
for (const name of ['overview_charts.js', 'landing.js']) {
    const code = fs.readFileSync('portfolio_app/static/js/' + name, 'utf8');
    for (const role of ['titleFont', 'bodyFont']) {
        const fn = code.match(new RegExp(role + ': (function \\(\\) \\{ return \\{[^}]+\\}; \\})'))[1];
        const font = vm.runInNewContext('(' + fn + ')', {cssVar: name => typeTokens[name]});
        assert.equal(font().weight, '550');
        assert.equal(font().size, 12);
        typeTokens['--chart-text-size'] = '11';
        assert.equal(font().size, 11);
        typeTokens['--chart-text-size'] = '12';
        tooltipChecks += 3;
    }
}
console.log(`${69 + tooltipChecks} Overview chart range/formatting/palette/typography assertions passed`);
