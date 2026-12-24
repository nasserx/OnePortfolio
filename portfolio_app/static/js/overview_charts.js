/* ==========================================================================
   OnePortfolio — Allocation chart
   ==========================================================================

   One doughnut, two datasets. The segmented control swaps which basis is
   shown; colours are assigned once across BOTH datasets so a portfolio keeps
   the same colour whichever basis is active — that consistency is the whole
   reason the two views can share a chart.
   ========================================================================== */

(function () {
  'use strict';

  var PALETTE_SIZE = 5;

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function prefersReducedMotion() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function palette() {
    var colors = [];
    for (var i = 1; i <= PALETTE_SIZE; i += 1) {
      colors.push(cssVar('--chart-' + i));
    }
    return colors;
  }

  function truncate(text, max) {
    var value = text || '';
    return value.length > max ? value.slice(0, max) + '…' : value;
  }

  function hasData(dataset) {
    return Boolean(
      dataset
      && Array.isArray(dataset.categories)
      && dataset.categories.length
      && Array.isArray(dataset.allocations)
      && dataset.allocations.some(function (value) { return Number(value) > 0; })
    );
  }

  // The aggregate is the final slice of a grouped dataset. A real portfolio
  // can also be called "Others", so names alone cannot identify that slice.
  function portfolioNames(dataset) {
    var categories = dataset.categories || [];
    return dataset.grouped ? categories.slice(0, -1) : categories;
  }

  function isGroup(dataset, index) {
    return dataset.grouped && index === dataset.categories.length - 1;
  }

  // Only the aggregate may be relabelled. Keep the original names for
  // portfolio colours, ledger markers and slice identities.
  function allocationLabels(dataset) {
    var labels = dataset.categories.slice();
    if (!dataset.grouped) return labels;
    var names = new Set(portfolioNames(dataset).map(function (name) {
      return name.trim().replace(/\s+/g, ' ').toLowerCase();
    }));
    // At most three named slices, so one of these four labels is always free.
    var last = labels.length - 1;
    labels[last] = [labels[last], 'Other portfolios', 'Grouped portfolios', 'Remainder']
      .find(function (label) { return !names.has(label.toLowerCase()); });
    return labels;
  }

  /* Preserve shared portfolio colours when the two top threes differ.
     Reuse colours from portfolios absent in the other view. */
  function buildColorMap(chartData) {
    var map = Object.create(null);
    ['book_value_chart', 'net_contributions_chart'].forEach(function (key) {
      var names = portfolioNames(chartData[key] || {});
      var used = names.map(function (name) { return map[name]; });
      var next = 0;
      names.forEach(function (name) {
        if (map[name] !== undefined) return;
        while (used.indexOf(next) !== -1) next += 1;
        map[name] = next;
        next += 1;
      });
    });
    return map;
  }

  /* Count portfolios, not slices (a slice may group several portfolios). */
  var centreText = {
    id: 'centreText',
    afterDraw: function (chart) {
      var options = chart.config.options.plugins.centreText;
      if (!options || !options.value) return;

      var arc = chart.getDatasetMeta(0).data[0];
      if (!arc) return;

      var valueSize = Math.max(Number(cssVar('--chart-value-size')), Math.round(arc.innerRadius * 0.42));
      var labelSize = Math.max(Number(cssVar('--chart-text-size')), Math.round(arc.innerRadius * 0.24));

      var ctx = chart.ctx;
      ctx.save();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';

      ctx.fillStyle = cssVar('--foreground');
      ctx.font = cssVar('--weight-body') + ' ' + labelSize + 'px ' + cssVar('--font-sans');
      ctx.fillText(options.label, arc.x, arc.y + Math.round(valueSize * 0.48));

      ctx.fillStyle = cssVar('--foreground');
      ctx.font = cssVar('--weight-body') + ' ' + valueSize + 'px ' + cssVar('--font-heading');
      ctx.fillText(options.value, arc.x, arc.y - Math.round(valueSize * 0.38));

      ctx.restore();
    }
  };

  /* Keep the server's percentages. When a slice is hidden Chart.js rescales
     the rest, so preserve the original shares in tooltips and accessible labels. */
  var sliceLabels = {
    id: 'sliceLabels',
    afterDatasetsDraw: function (chart) {
      var arcs = chart.getDatasetMeta(0).data;
      if (arcs.some(function (_, i) { return !chart.getDataVisibility(i); })) return;
      var ctx = chart.ctx;
      var dataset = chart.data.datasets[0];
      ctx.save();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = cssVar('--weight-emphasis') + ' ' + Math.max(12, Math.round(chart.width / 17))
        + 'px ' + cssVar('--font-sans');
      arcs.forEach(function (arc, i) {
        var text = dataset.formattedAllocations[i];
        var radius = (arc.innerRadius + arc.outerRadius) / 2;
        var angle = (arc.startAngle + arc.endAngle) / 2;
        // Allow a modest width adjustment before falling back to the tooltip.
        // Never shorten the percentage or paint it across a neighbouring slice.
        var space = Math.min(arc.outerRadius - arc.innerRadius, arc.circumference * radius) - 4;
        if (space < ctx.measureText(text).width * 0.8) return;
        ctx.fillStyle = dataset.labelColors[i];
        var x = arc.x + radius * Math.cos(angle);
        var y = arc.y + radius * Math.sin(angle);
        ctx.fillText(text, x, y, space);
      });
      ctx.restore();
    }
  };

  function AllocationChart(chartData) {
    this.data = chartData || {};
    this.colorMap = buildColorMap(this.data);
    this.colors = palette();
    this.chart = null;
    this.view = 'book_value_chart';

    this.canvas = document.getElementById('allocationChart');
    this.canvasWrap = this.canvas ? this.canvas.closest('.alloc-canvas') : null;
    this.legend = document.getElementById('allocationLegend');
    this.total = document.querySelector('[data-alloc-total]');
    this.empty = document.querySelector('[data-alloc-empty]');
    this.switcher = document.querySelector('[data-alloc-switch]');
    this.panel = document.getElementById('allocation-panel');
    this.status = document.getElementById('allocationChartStatus');
    this.legendWired = false;
  }

  AllocationChart.prototype.colorFor = function (name, grouped) {
    if (grouped) return this.colors[PALETTE_SIZE - 1];
    var index = this.colorMap[name];
    if (!isFinite(index)) index = 0;
    return this.colors[index % this.colors.length];
  };

  AllocationChart.prototype.swatchClass = function (name, grouped) {
    if (grouped) return 'swatch swatch-other';
    var index = this.colorMap[name];
    if (!isFinite(index)) index = 0;
    return 'swatch swatch-' + ((index % PALETTE_SIZE) + 1);
  };

  AllocationChart.prototype.mount = function () {
    if (!this.canvas || !this.legend || !window.Chart) return;

    var self = this;

    this.mountSwitcher();
    this.render();

    // Canvas pixels do not follow CSS custom properties, so the chart has to
    // be rebuilt from the new palette whenever the theme flips.
    function refreshTheme() {
      self.colors = palette();
      window.Chart.defaults.color = cssVar('--muted-foreground');
      self.render();
    }
    window.addEventListener('op:themechange', refreshTheme);
    var systemTheme = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
    if (systemTheme && systemTheme.addEventListener) {
      systemTheme.addEventListener('change', function () {
        if (!document.documentElement.hasAttribute('data-theme')) refreshTheme();
      });
    }
  };

  AllocationChart.prototype.mountSwitcher = function () {
    if (!this.switcher) return;

    var self = this;
    var options = Array.prototype.slice.call(
      this.switcher.querySelectorAll('[data-alloc-view]'));
    var thumb = this.switcher.querySelector('.segmented__thumb');

    function moveThumb(active) {
      if (!thumb) return;
      thumb.style.width = active.offsetWidth + 'px';
      thumb.style.transform = 'translateX(' + (active.offsetLeft - 3) + 'px)';
    }

    // The thumb has to be re-placed on resize, because its offset is
    // measured in pixels. What it must be re-placed *under* is whatever is
    // selected at that moment — reading the selection once at mount and
    // closing over it meant a resize silently slid the thumb back to the
    // option the page opened with, leaving the indicator sitting under one
    // label while the chart showed the other.
    var current = this.switcher.querySelector('[aria-selected="true"]')
      || options[0];
    if (!current) return;

    function select(option, moveFocus) {
      options.forEach(function (other) {
        var selected = other === option;
        other.setAttribute('aria-selected', selected ? 'true' : 'false');
        other.setAttribute('tabindex', selected ? '0' : '-1');
      });
      current = option;
      moveThumb(current);
      self.view = option.getAttribute('data-alloc-view');
      if (self.panel && option.id) self.panel.setAttribute('aria-labelledby', option.id);
      self.render();
      if (moveFocus) option.focus();
    }

    options.forEach(function (option, index) {
      option.addEventListener('click', function () { select(option, false); });
      option.addEventListener('keydown', function (event) {
        var nextIndex;
        if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
          nextIndex = (index + 1) % options.length;
        } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
          nextIndex = (index - 1 + options.length) % options.length;
        } else if (event.key === 'Home') {
          nextIndex = 0;
        } else if (event.key === 'End') {
          nextIndex = options.length - 1;
        } else {
          return;
        }
        event.preventDefault();
        select(options[nextIndex], true);
      });
    });

    // Layout is not settled during DOMContentLoaded inside a flex row, so
    // the initial thumb placement waits one frame for real geometry.
    window.requestAnimationFrame(function () { moveThumb(current); });
    if (document.fonts) document.fonts.ready.then(function () { moveThumb(current); });
    if (window.ResizeObserver) {
      var observer = new ResizeObserver(function () { moveThumb(current); });
      // Responsive padding can change the button without changing its text width.
      options.forEach(function (option) { observer.observe(option, { box: 'border-box' }); });
    } else {
      window.addEventListener('resize', function () { moveThumb(current); });
    }
  };

  AllocationChart.prototype.updateMarkers = function (categories) {
    var self = this;
    document.querySelectorAll('[data-portfolio-name]').forEach(function (cell) {
      var name = cell.dataset.portfolioName;
      var marker = cell.querySelector('.marker');
      if (!marker) return;
      var represented = categories.indexOf(name) !== -1;
      marker.classList.toggle('is-swatch', represented);
      marker.style.backgroundColor = represented ? self.colorFor(name) : '';
    });
  };

  AllocationChart.prototype.render = function () {
    var dataset = this.data[this.view] || {};
    var contributions = this.view === 'net_contributions_chart';
    var title = contributions ? 'Net Contributions' : 'Book Value';
    if (contributions && dataset.excludes_negative) title = 'Positive Net Contributions';
    var accessibleLabel = 'Portfolio split by ' + title.toLowerCase();

    if (this.chart) {
      this.chart.destroy();
      this.chart = null;
    }
    this.legend.replaceChildren();
    this.updateMarkers(portfolioNames(dataset));
    if (this.total) this.total.hidden = true;
    this.canvas.setAttribute('aria-label', accessibleLabel);
    this.canvas.textContent = accessibleLabel + '. Details follow in the interactive legend.';
    this.legend.setAttribute('aria-label', accessibleLabel + ' legend');

    if (!hasData(dataset)) {
      this.canvas.hidden = true;
      if (this.canvasWrap) this.canvasWrap.hidden = true;
      this.legend.hidden = true;
      var emptyMessage = 'No portfolio data available.';
      if (dataset.unavailable) {
        emptyMessage = 'Chart unavailable for this numeric range. See the portfolio details below.';
      } else if (contributions && this.canvas.dataset.portfolioCount > 0) {
        emptyMessage = 'No positive net contributions to display.';
      }
      if (this.empty) {
        this.empty.hidden = false;
        this.empty.textContent = emptyMessage;
      }
      if (this.status) this.status.textContent = accessibleLabel + ': ' + emptyMessage;
      return;
    }

    this.canvas.hidden = false;
    if (this.canvasWrap) this.canvasWrap.hidden = false;
    this.legend.hidden = false;
    if (this.empty) this.empty.hidden = true;

    if (this.total) {
      this.total.textContent = title + ' · ' + dataset.formatted_total;
      this.total.hidden = false;
    }
    this.renderChart(dataset);
    this.renderLegend(dataset);
    if (this.status) {
      this.status.textContent = accessibleLabel + ' showing '
        + dataset.categories.length + (dataset.categories.length === 1 ? ' slice.' : ' slices.');
    }
  };

  AllocationChart.prototype.renderChart = function (dataset) {
    var self = this;

    this.chart = new window.Chart(this.canvas, {
      type: 'doughnut',
      data: {
        labels: allocationLabels(dataset),
        datasets: [{
          data: dataset.allocations,
          formattedAllocations: dataset.formatted_allocations,
          backgroundColor: dataset.categories.map(function (name, index) {
            return self.colorFor(name, isGroup(dataset, index));
          }),
          labelColors: dataset.categories.map(function (name, index) {
            return cssVar(self.colorFor(name, isGroup(dataset, index)) === self.colors[0] ? '--primary-foreground' : '--chart-label-ink');
          }),
          borderColor: cssVar('--card'),
          borderWidth: 2,
          hoverOffset: 6
        }]
      },
      plugins: [centreText, sliceLabels],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '53%',
        /* The ring draws itself once, when a page of numbers first appears.
           At 420ms with the default ease-out it snapped: the wedges were
           already at rest before the eye had found them, so the motion read
           as a flicker rather than as the chart being built.

           `easeInOutQuart` is the shape that makes a slow sweep feel
           deliberate instead of sluggish — it leaves and arrives gently and
           spends its speed in the middle, so most of the duration is not
           actually perceived as waiting. Ease-out alone at this length
           would look like it was dragging to a halt. */
        animation: prefersReducedMotion()
          ? false
          : { duration: 1150, easing: 'easeInOutQuart' },
        transitions: {
          legendToggle: { animation: { duration: 300, easing: 'easeOutQuart' } }
        },
        layout: { padding: 6 },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: cssVar('--popover'),
            borderColor: cssVar('--border'),
            borderWidth: 1,
            titleColor: cssVar('--popover-foreground'),
            titleFont: function () { return { weight: cssVar('--weight-emphasis'), size: Number(cssVar('--chart-text-size')) }; },
            bodyFont: function () { return { weight: cssVar('--weight-emphasis'), size: Number(cssVar('--chart-text-size')) }; },
            bodyColor: cssVar('--muted-foreground'),
            padding: 10,
            displayColors: false,
            callbacks: {
              label: function (ctx) {
                return ' ' + dataset.formatted_allocations[ctx.dataIndex];
              }
            }
          },
          centreText: {
            label: this.canvas.dataset.portfolioCount === '1' ? 'Portfolio' : 'Portfolios',
            value: this.canvas.dataset.portfolioCount
          }
        }
      }
    });
  };

  AllocationChart.prototype.renderLegend = function (dataset) {
    var self = this;
    var fragment = document.createDocumentFragment();

    this.chart.data.labels.forEach(function (name, index) {
      var row = document.createElement('li');
      row.title = name;
      row.dataset.idx = String(index);

      var toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'allocation-legend__row allocation-legend__toggle';
      toggle.setAttribute('aria-pressed', 'false');

      var swatch = document.createElement('span');
      swatch.className = self.swatchClass(name, isGroup(dataset, index));

      var label = document.createElement('span');
      label.className = 'name';
      label.textContent = truncate(name, 20);

      var value = document.createElement('span');
      value.className = 'value';
      value.textContent = dataset.formatted_values[index];

      row.dataset.description = name + ', ' + value.textContent + ', ' + dataset.formatted_allocations[index];
      toggle.setAttribute('aria-label', 'Hide ' + row.dataset.description);
      toggle.append(swatch, label, value);
      row.appendChild(toggle);
      fragment.appendChild(row);
    });

    this.legend.appendChild(fragment);
    this.wireLegend();
  };

  AllocationChart.prototype.wireLegend = function () {
    if (this.legendWired) return;
    this.legendWired = true;

    var self = this;

    function toggle(row) {
      var index = parseInt(row.dataset.idx, 10);
      if (isNaN(index) || !self.chart) return;

      var nowHidden = !row.classList.contains('is-hidden');
      row.classList.toggle('is-hidden', nowHidden);
      var button = row.querySelector('.allocation-legend__toggle');
      if (button) {
        button.setAttribute('aria-pressed', nowHidden ? 'true' : 'false');
        button.setAttribute(
          'aria-label',
          (nowHidden ? 'Show ' : 'Hide ') + row.dataset.description
        );
      }
      self.chart.toggleDataVisibility(index);
      /* Hiding a slice answers the click, so it runs on its own short
         transition rather than replaying the chart's entrance. A 1150ms
         sweep is right once, when the ring first draws itself; repeating it
         every time a legend row is toggled would put the reader's own input
         behind an animation they have already watched. */
      self.chart.update(prefersReducedMotion() ? 'none' : 'legendToggle');
    }

    this.legend.addEventListener('click', function (event) {
      var row = event.target.closest('[data-idx]');
      if (row) toggle(row);
    });

    this.legend.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      var row = event.target.closest('[data-idx]');
      if (!row) return;
      event.preventDefault();
      toggle(row);
    });
  };

  window.initPortfolioAllocationChart = function (chartData) {
    if (!window.Chart || !chartData) return;
    window.Chart.defaults.color = cssVar('--muted-foreground');
    window.Chart.defaults.font.family = cssVar('--font-sans');
    window.Chart.defaults.font.weight = cssVar('--weight-body');
    new AllocationChart(chartData).mount();
  };
}());
