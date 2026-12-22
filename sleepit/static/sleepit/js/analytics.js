/* SleepIt detailed analytics. */
(function () {
  'use strict';

  var raw = document.getElementById('sleepitAnalytics');
  if (!raw || typeof Chart === 'undefined') return;

  var d;
  try { d = JSON.parse(raw.textContent); }
  catch (e) { console.error('SleepIt analytics parse error:', e); return; }

  var base = window.SleepItCharts;
  if (!base) return;
  base.init();
  var dark = base.dark();
  var grid = base.grid();
  var make = base.make;

  var PALETTE = ['#7c3aed', '#0891b2', '#ca8a04', '#be123c', '#15803d', '#475569'];

  function bar(id, labels, values, horizontal, colours) {
    make(id, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [{ data: values, backgroundColor: colours || PALETTE[0], borderRadius: 4 }]
      },
      options: {
        indexAxis: horizontal ? 'y' : 'x',
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: horizontal ? base.fullLabelTooltip() : {},
        },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: horizontal ? grid : 'transparent' } },
          y: horizontal
            ? { ticks: base.categoryTicks(), grid: { display: false } }
            : { beginAtZero: true, ticks: { precision: 0 }, grid: { color: grid } }
        }
      }
    });
  }

  if (d.onset && d.onset.length) {
    make('chartOnset', {
      type: 'doughnut',
      data: {
        labels: d.onset.map(function (o) { return o.label; }),
        datasets: [{
          data: d.onset.map(function (o) { return o.count; }),
          backgroundColor: PALETTE
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { boxWidth: 12 } } }
      }
    }, { sideLegend: true });
  }

  if (d.weekday) bar('chartWeekday', d.weekday.labels, d.weekday.counts);

  if (d.histogram && d.histogram.length) {
    bar('chartHistogram',
        d.histogram.map(function (h) { return h.drops + ' gtt'; }),
        d.histogram.map(function (h) { return h.count; }));
  }

  if (d.period && d.period.length) {
    bar('chartMonths',
        d.period.map(function (p) { return p.label + ' ' + p.sub; }),
        d.period.map(function (p) { return p.count; }));
  }

  if (d.domains && Object.keys(d.domains).length) {
    // Was a polar area. Every slice there has the same angle and only the
    // radius carries the value, so 24 against 21 reads as a third bigger —
    // and its radial tick labels are centred on the axis, where the slices
    // cover half of each number. Bars put the labels beside the data and the
    // values on an axis you can read.
    var names = { environmental: 'Ambientale', behavioural: 'Comportamentale',
                  psychological: 'Psicologico', physiological: 'Fisiologico' };
    var order = Object.keys(d.domains).sort(function (a, b) {
      return d.domains[b] - d.domains[a];
    });
    bar('chartDomains',
        order.map(function (k) { return names[k] || k; }),
        order.map(function (k) { return d.domains[k]; }),
        true,
        order.map(function (_k, i) { return PALETTE[i % PALETTE.length]; }));
  }

  if (d.latency && d.latency.length) {
    make('chartLatency', {
      type: 'line',
      data: {
        labels: d.latency.map(function (p) { return p.date.slice(8, 10) + '/' + p.date.slice(5, 7); }),
        datasets: [{
          label: 'minuti',
          data: d.latency.map(function (p) { return p.minutes; }),
          borderColor: PALETTE[0],
          backgroundColor: PALETTE[0],
          pointRadius: 4,
          tension: 0.25
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          y: { beginAtZero: true, grid: { color: grid }, title: { display: true, text: 'min' } },
          x: { grid: { display: false } }
        }
      }
    });
  }

  /* Calendar heatmap: one column per ISO week, one row per weekday.

     Built as DOM rather than as an HTML string. The year now comes from the
     <select>, which is text from the page; concatenated into innerHTML that
     would be DOM text reinterpreted as HTML — the pattern CodeQL flagged in
     loading.js. Nothing here is parsed as markup. */
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var host = document.getElementById('heatmap');
  var yearSelect = document.getElementById('yearSelect');
  var yearLabel = document.getElementById('heatmapYear');
  var currentYear = String(d.year);

  function svgEl(name, attrs) {
    var node = document.createElementNS(SVG_NS, name);
    Object.keys(attrs).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    return node;
  }

  function renderHeatmap() {
    if (!host || !d.heatmap) return;
    var data = d.heatmap[currentYear] || {};
    var year = parseInt(currentYear, 10);
    var isDark = base.dark();
    var start = new Date(Date.UTC(year, 0, 1));
    var end = new Date(Date.UTC(year, 11, 31));
    var offset = (start.getUTCDay() + 6) % 7;   // Monday-first
    var cell = 11, gap = 2, rows = 7;
    var days = Math.round((end - start) / 86400000) + 1;
    var weeks = Math.ceil((days + offset) / 7);
    var values = Object.keys(data).map(function (k) { return data[k]; });
    var max = values.length ? Math.max.apply(null, values) : 1;

    var svg = svgEl('svg', {
      width: weeks * (cell + gap) + 30,
      height: rows * (cell + gap) + 18,
      role: 'img'
    });
    svg.setAttribute('aria-label', 'Calendario ' + year);

    ['L', 'M', 'M', 'G', 'V', 'S', 'D'].forEach(function (label, i) {
      var text = svgEl('text', {
        x: 0, y: i * (cell + gap) + cell, 'font-size': 8, fill: Chart.defaults.color
      });
      text.textContent = label;
      svg.appendChild(text);
    });

    for (var i = 0; i < days; i++) {
      var iso = new Date(start.getTime() + i * 86400000).toISOString().slice(0, 10);
      var index = i + offset;
      var drops = data[iso];
      var fill = isDark ? '#262a35' : '#eef0f4';
      if (drops) {
        fill = 'rgba(124, 58, 237, ' + (0.3 + 0.7 * (drops / max)).toFixed(2) + ')';
      }
      var rect = svgEl('rect', {
        x: Math.floor(index / 7) * (cell + gap) + 16,
        y: (index % 7) * (cell + gap),
        width: cell, height: cell, rx: 2, fill: fill
      });
      var title = svgEl('title', {});
      title.textContent = iso + (drops ? ' · ' + drops + ' gocce' : '');
      rect.appendChild(title);
      svg.appendChild(rect);
    }

    while (host.firstChild) host.removeChild(host.firstChild);
    host.appendChild(svg);
    if (yearLabel) yearLabel.textContent = String(year);
  }

  if (yearSelect) {
    yearSelect.addEventListener('change', function () {
      var chosen = yearSelect.value;
      // Only a year the server actually sent; anything else is ignored.
      if (!Object.prototype.hasOwnProperty.call(d.heatmap || {}, chosen)) return;
      currentYear = chosen;
      renderHeatmap();
      if (window.history && window.history.replaceState) {
        var params = new URLSearchParams(window.location.search);
        params.set('year', chosen);
        window.history.replaceState(null, '',
          window.location.pathname + '?' + params.toString() + window.location.hash);
      }
    });
  }

  renderHeatmap();
  // The calendar is SVG, not a Chart: retheme() would not reach it.
  base.onRetheme(renderHeatmap);
})();
