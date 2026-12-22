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
  var registry = [];
  var rethemeHooks = [];
  var ARC_TYPES = ['doughnut', 'pie', 'polarArea'];

  function dark() {
    return document.documentElement.classList.contains('dark');
  }

  function grid() {
    return dark() ? '#2f3340' : '#e5e7eb';
  }

  /* The colour the charts sit on, so arc separators read as gaps. */
  function surface() {
    return dark() ? '#1a1d26' : '#ffffff';
  }

  function init() {
    Chart.defaults.font.family = 'ui-sans-serif, system-ui, sans-serif';
    Chart.defaults.font.size = 11;
    Chart.defaults.color = dark() ? '#c7cad1' : '#6b7280';
    // Catches any scale we do not colour by hand.
    Chart.defaults.borderColor = grid();
    // Chart.js separates arcs with white. On a dark card that is a bright
    // outline around every slice rather than a gap between them.
    if (Chart.defaults.elements && Chart.defaults.elements.arc) {
      Chart.defaults.elements.arc.borderColor = surface();
    }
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

  function forget(chart) {
    [registry, responsive].forEach(function (list) {
      var index = list.indexOf(chart);
      if (index !== -1) list.splice(index, 1);
    });
  }

  function make(id, config, options) {
    var el = document.getElementById(id);
    if (!el) return null;
    options = options || {};
    // Switching a filter redraws on the same canvas. Chart.js refuses a second
    // chart on a canvas in use, and a destroyed chart left in the registry
    // would make retheme() call update() on something that no longer exists.
    var previous = Chart.getChart ? Chart.getChart(el) : null;
    if (previous) {
      forget(previous);
      previous.destroy();
    }
    try {
      if (options.sideLegend) {
        config.options = config.options || {};
        config.options.plugins = config.options.plugins || {};
        config.options.plugins.legend = config.options.plugins.legend || {};
        config.options.plugins.legend.position = legendPosition(el);
      }
      var chart = new Chart(el.getContext('2d'), config);
      registry.push(chart);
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

  /* The theme toggle flips a class and the CSS follows, but a canvas keeps
     whatever it was painted with. Without this, switching to light mode left
     dark separators between the slices until the page was reloaded. */
  function retheme() {
    init();
    registry.forEach(function (chart) {
      var scales = chart.options.scales || {};
      Object.keys(scales).forEach(function (key) {
        var scale = scales[key];
        if (scale.grid && scale.grid.color) scale.grid.color = grid();
        if (scale.angleLines && scale.angleLines.color) scale.angleLines.color = grid();
        if (scale.ticks && scale.ticks.color) scale.ticks.color = Chart.defaults.color;
      });
      if (ARC_TYPES.indexOf(chart.config.type) !== -1) {
        (chart.data.datasets || []).forEach(function (dataset) {
          dataset.borderColor = surface();
        });
      }
      chart.update('none');
    });
    // Things drawn outside Chart.js (the calendar) repaint themselves.
    rethemeHooks.forEach(function (fn) {
      try { fn(); } catch (e) { console.error('retheme hook:', e); }
    });
  }

  function onRetheme(fn) {
    if (typeof fn === 'function') rethemeHooks.push(fn);
  }

  return {
    init: init,
    retheme: retheme,
    onRetheme: onRetheme,
    dark: dark,
    grid: grid,
    surface: surface,
    make: make,
    truncate: truncate,
    categoryTicks: categoryTicks,
    fullLabelTooltip: fullLabelTooltip,
    tickBudget: tickBudget,
    SIDE_LEGEND_MIN_WIDTH: SIDE_LEGEND_MIN_WIDTH,
  };
})();
