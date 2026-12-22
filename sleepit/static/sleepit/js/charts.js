/* SleepIt dashboard charts.
   Data arrives through <script type="application/json"> because Django's
   autoescaping mangles JSON injected straight into a <script> block. */
(function () {
  'use strict';

  var raw = document.getElementById('sleepitData');
  if (!raw || typeof Chart === 'undefined') return;

  var d;
  try { d = JSON.parse(raw.textContent); }
  catch (e) { console.error('SleepIt data parse error:', e); return; }

  var base = window.SleepItCharts;
  if (!base) return;
  base.init();
  var grid = base.grid();
  var make = base.make;

  var VIOLET = '#7c3aed';
  var SLATE = '#64748b';

  /* Filters switch in the page. They used to be links that reloaded it,
     which threw the reader back to the top every time. The server sends every
     variant up front; the query string still sets the initial state and is
     kept in sync, so a refresh or a bookmark lands on the same view. */
  var state = {
    period: (d.selected && d.selected.period) || 'month',
    range: (d.selected && d.selected.range) || null
  };

  function clear(id) {
    var el = document.getElementById(id);
    var existing = el && Chart.getChart ? Chart.getChart(el) : null;
    if (existing) existing.destroy();
  }

  function toggleEmpty(id, empty) {
    var note = document.getElementById(id);
    if (note) note.hidden = !empty;
  }

  /* Nights of use per period */
  function renderPeriod() {
    var rows = (d.period && d.period[state.period]) || [];
    toggleEmpty('chartPeriodEmpty', !rows.length);
    if (!rows.length) { clear('chartPeriod'); return; }
    make('chartPeriod', {
      type: 'bar',
      data: {
        labels: rows.map(function (p) { return p.label + ' ' + p.sub; }),
        datasets: [{
          label: 'Notti di uso',
          data: rows.map(function (p) { return p.count; }),
          backgroundColor: VIOLET,
          borderRadius: 4
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              afterLabel: function (ctx) {
                var avg = rows[ctx.dataIndex].avg_drops;
                return avg ? 'Media gocce: ' + avg : '';
              }
            }
          }
        },
        scales: {
          y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: grid } },
          x: { grid: { display: false } }
        }
      }
    });
  }

  /* The same cut stats.trend() makes on the server: date >= today - days,
     on the server's date. The moving average was computed over every intake
     before filtering, so trimming it here gives the same line. */
  function cutoff(days) {
    if (!days || !d.today) return null;
    var t = new Date(d.today + 'T00:00:00Z');
    return new Date(t.getTime() - days * 86400000).toISOString().slice(0, 10);
  }

  /* Drops per night + moving average */
  function renderTrend() {
    var all = (d.trend && d.trend.points) || [];
    var averages = (d.trend && d.trend.moving_average) || [];
    var from = cutoff(state.range);
    var points = from ? all.filter(function (p) { return p.date >= from; }) : all;
    var line = from ? averages.filter(function (p) { return p.date >= from; }) : averages;

    toggleEmpty('chartTrendEmpty', !points.length);
    if (!points.length) { clear('chartTrend'); return; }

    make('chartTrend', {
      type: 'line',
      data: {
        datasets: [
          {
            label: 'Gocce',
            data: points.map(function (p) { return { x: p.date, y: p.drops }; }),
            showLine: false,
            pointRadius: 4,
            pointBackgroundColor: VIOLET,
            borderColor: VIOLET
          },
          {
            label: 'Media mobile (5)',
            data: line.map(function (p) { return { x: p.date, y: p.value }; }),
            borderColor: SLATE,
            borderDash: [5, 4],
            borderWidth: 1.5,
            pointRadius: 0,
            fill: false,
            tension: 0.2
          }
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        parsing: false,
        plugins: { legend: { labels: { boxWidth: 12 } } },
        scales: {
          y: { beginAtZero: true, grid: { color: grid }, title: { display: true, text: 'gocce' } },
          x: {
            type: 'category',
            labels: points.map(function (p) { return p.date; }),
            ticks: {
              maxTicksLimit: 8,
              callback: function (value) {
                var label = this.getLabelForValue(value);
                return label ? label.slice(8, 10) + '/' + label.slice(5, 7) : '';
              }
            },
            grid: { display: false }
          }
        }
      }
    });
  }

  var ON = ['bg-gray-900', 'text-white'];
  var OFF = ['bg-gray-100', 'text-gray-700'];

  function markActive(selector, isActive) {
    document.querySelectorAll(selector).forEach(function (el) {
      var active = isActive(el);
      ON.forEach(function (c) { el.classList.toggle(c, active); });
      OFF.forEach(function (c) { el.classList.toggle(c, !active); });
      el.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  function syncUrl() {
    if (!window.history || !window.history.replaceState) return;
    var params = new URLSearchParams(window.location.search);
    params.set('period', state.period);
    if (state.range) params.set('range', String(state.range));
    else params.delete('range');
    var query = params.toString();
    window.history.replaceState(null, '',
      window.location.pathname + (query ? '?' + query : '') + window.location.hash);
  }

  document.querySelectorAll('[data-period]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      event.preventDefault();
      state.period = link.getAttribute('data-period');
      markActive('[data-period]', function (el) {
        return el.getAttribute('data-period') === state.period;
      });
      renderPeriod();
      syncUrl();
    });
  });

  document.querySelectorAll('[data-range]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      event.preventDefault();
      var value = link.getAttribute('data-range');
      state.range = value ? parseInt(value, 10) : null;
      markActive('[data-range]', function (el) {
        return el.getAttribute('data-range') === (state.range ? String(state.range) : '');
      });
      renderTrend();
      syncUrl();
    });
  });

  renderPeriod();
  renderTrend();

  /* Top causes */
  if (d.causes && d.causes.length) {
    make('chartCauses', {
      type: 'bar',
      data: {
        labels: d.causes.map(function (c) { return c.label; }),
        datasets: [{
          label: 'Notti',
          data: d.causes.map(function (c) { return c.count; }),
          backgroundColor: VIOLET,
          borderRadius: 4
        }]
      },
      options: {
        indexAxis: 'y',
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          // "Risveglio per minzione" would squeeze the bars off the canvas.
          tooltip: base.fullLabelTooltip()
        },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: grid } },
          y: { ticks: base.categoryTicks(), grid: { display: false } }
        }
      }
    });
  }
})();
