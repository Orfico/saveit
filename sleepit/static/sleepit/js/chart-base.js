/* Shared Chart.js setup for SleepIt.

   Exists mostly for one reason: a legend placed to the right of a chart is
   clipped by the canvas on a phone — "Difficoltà di addormentamento" came out
   as "Difficoltà di addormentam". The position has to follow the width, and
   follow it again when the phone is rotated.
*/
window.SleepItCharts = (function () {
  'use strict';

  // Below this, a side legend has no room and gets cut off.
  var SIDE_LEGEND_MIN_WIDTH = 420;
  // A category label may take about a third of the width before the bars
  // become unreadable. At roughly 5.5px per character for the 11px font that
  // is the budget below — so a desktop width truncates nothing at all.
  var LABEL_WIDTH_SHARE = 0.35;
  var APPROX_CHAR_PX = 5.5;
  var MIN_TICK_CHARS = 10;
  var MAX_TICK_CHARS = 40;

  var responsive = [];

  function dark() {
    return document.documentElement.classList.contains('dark');
  }

  function init() {
    Chart.defaults.font.family = 'ui-sans-serif, system-ui, sans-serif';
    Chart.defaults.font.size = 11;
    Chart.defaults.color = dark() ? '#c7cad1' : '#6b7280';
  }

  function grid() {
    return dark() ? '#2f3340' : '#e5e7eb';
  }

  function width(el) {
    return (el.parentNode && el.parentNode.clientWidth) || el.clientWidth || 0;
  }

  function legendPosition(el) {
    return width(el) < SIDE_LEGEND_MIN_WIDTH ? 'bottom' : 'right';
  }

  function tickBudget(el) {
    var available = width(el) * LABEL_WIDTH_SHARE / APPROX_CHAR_PX;
    return Math.max(MIN_TICK_CHARS, Math.min(MAX_TICK_CHARS, Math.round(available)));
  }

  function truncate(text, limit) {
    text = String(text);
    limit = limit || MAX_TICK_CHARS;
    return text.length > limit ? text.slice(0, limit - 1) + '…' : text;
  }

  /* Truncate the tick, keep the whole thing in the tooltip. */
  function categoryTicks() {
    return {
      callback: function (value) {
        return truncate(this.getLabelForValue(value), tickBudget(this.chart.canvas));
      },
    };
  }

  function fullLabelTooltip() {
    return {
      callbacks: {
        title: function (items) {
          return items.length ? items[0].label : '';
        },
      },
    };
  }

  function make(id, config, options) {
    var el = document.getElementById(id);
    if (!el) return null;
    options = options || {};
    try {
      if (options.sideLegend) {
        config.options = config.options || {};
        config.options.plugins = config.options.plugins || {};
        config.options.plugins.legend = config.options.plugins.legend || {};
        config.options.plugins.legend.position = legendPosition(el);
      }
      var chart = new Chart(el.getContext('2d'), config);
      if (options.sideLegend) responsive.push(chart);
      return chart;
    } catch (e) {
      console.error('Chart error (' + id + '):', e);
      return null;
    }
  }

  /* Rotating the phone changes the available width; Chart.js resizes the
     canvas but never reconsiders where the legend should sit. */
  var pending;
  window.addEventListener('resize', function () {
    window.clearTimeout(pending);
    pending = window.setTimeout(function () {
      responsive.forEach(function (chart) {
        var next = legendPosition(chart.canvas);
        if (chart.options.plugins.legend.position !== next) {
          chart.options.plugins.legend.position = next;
          chart.update();
        }
      });
    }, 150);
  });

  return {
    init: init,
    dark: dark,
    grid: grid,
    make: make,
    truncate: truncate,
    categoryTicks: categoryTicks,
    fullLabelTooltip: fullLabelTooltip,
    tickBudget: tickBudget,
    SIDE_LEGEND_MIN_WIDTH: SIDE_LEGEND_MIN_WIDTH,
  };
})();
