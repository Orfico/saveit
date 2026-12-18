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

  var dark = document.documentElement.classList.contains('dark');
  Chart.defaults.font.family = 'ui-sans-serif, system-ui, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = dark ? '#c7cad1' : '#6b7280';
  var grid = dark ? '#2f3340' : '#e5e7eb';

  var VIOLET = '#7c3aed';
  var SLATE = '#64748b';

  function make(id, config) {
    var el = document.getElementById(id);
    if (!el) return;
    try { new Chart(el.getContext('2d'), config); }
    catch (e) { console.error('Chart error (' + id + '):', e); }
  }

  /* Nights of use per period */
  if (d.period && d.period.length) {
    make('chartPeriod', {
      type: 'bar',
      data: {
        labels: d.period.map(function (p) { return p.label + ' ' + p.sub; }),
        datasets: [{
          label: 'Notti di uso',
          data: d.period.map(function (p) { return p.count; }),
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
                var avg = d.period[ctx.dataIndex].avg_drops;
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

  /* Drops per night + moving average */
  if (d.trend && d.trend.points && d.trend.points.length) {
    make('chartTrend', {
      type: 'line',
      data: {
        datasets: [
          {
            label: 'Gocce',
            data: d.trend.points.map(function (p) { return { x: p.date, y: p.drops }; }),
            showLine: false,
            pointRadius: 4,
            pointBackgroundColor: VIOLET,
            borderColor: VIOLET
          },
          {
            label: 'Media mobile (5)',
            data: d.trend.moving_average.map(function (p) { return { x: p.date, y: p.value }; }),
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
            labels: d.trend.points.map(function (p) { return p.date; }),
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
        plugins: { legend: { display: false } },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: grid } },
          y: { grid: { display: false } }
        }
      }
    });
  }
})();
