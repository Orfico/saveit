/* Busy states for anything that takes time: form submits, file uploads and
   file downloads. Shared by every app in the project — it belongs to the
   project, not to one of them, so neither app has to reach into the other's
   static files for it.

   Three things make this less trivial than it looks:

   * a disabled control is not serialised, so disabling has to wait a tick or
     a button carrying name/value would drop out of its own request;
   * coming back through the bfcache restores the DOM as it was, spinner and
     disabled button included, so the page would look permanently stuck;
   * a download triggers no navigation and no load event, so the only way to
     know it started is a marker the response leaves behind;
   * a form guarded by onsubmit="return confirm(...)" still fires its submit
     event when the user cancels, so a naive handler leaves the button
     spinning over a request that never left.

   Nothing here assembles HTML from strings: labels come from translated
   attributes and are set as text, and the spinner is built as DOM.
*/
(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var DOWNLOAD_COOKIE = 'download_started';
  var DOWNLOAD_TIMEOUT = 30000;

  var reduced = window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var fallback = document.body.getAttribute('data-loading-label') || 'Please wait…';
  var saved = new WeakMap();

  function svg(name, attrs) {
    var node = document.createElementNS(SVG_NS, name);
    Object.keys(attrs).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    return node;
  }

  function spinner() {
    var root = svg('svg', {
      'class': 'animate-spin h-4 w-4 inline-block align-[-2px] mr-2',
      viewBox: '0 0 24 24', 'aria-hidden': 'true', focusable: 'false',
    });
    root.appendChild(svg('circle', {
      'class': 'opacity-25', cx: '12', cy: '12', r: '10',
      stroke: 'currentColor', 'stroke-width': '4', fill: 'none',
    }));
    root.appendChild(svg('path', {
      'class': 'opacity-75', fill: 'currentColor',
      d: 'M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 '
         + '014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z',
    }));
    return root;
  }

  function busy(el) {
    if (saved.has(el)) return false;
    var label = el.getAttribute('data-loading') || fallback;
    // An icon-only control gets the spinner alone: dropping a sentence into a
    // 36px square button would wreck the row it sits in.
    var iconOnly = el.textContent.trim() === '';

    saved.set(el, Array.prototype.slice.call(el.childNodes));
    // Freeze the width so swapping the label does not make the layout jump.
    el.style.minWidth = el.offsetWidth + 'px';
    while (el.firstChild) el.removeChild(el.firstChild);

    if (!reduced || iconOnly) el.appendChild(spinner());
    if (iconOnly) {
      if (!el.getAttribute('aria-label')) {
        el.setAttribute('aria-label', label);
        el.dataset.labelAdded = '1';
      }
    } else {
      var text = document.createElement('span');
      text.textContent = label;
      el.appendChild(text);
    }
    el.setAttribute('aria-busy', 'true');
    return true;
  }

  function idle(el) {
    var nodes = saved.get(el);
    if (!nodes) return;
    while (el.firstChild) el.removeChild(el.firstChild);
    nodes.forEach(function (node) { el.appendChild(node); });
    saved.delete(el);
    if (el.dataset.labelAdded) {
      el.removeAttribute('aria-label');
      delete el.dataset.labelAdded;
    }
    el.removeAttribute('aria-busy');
    el.removeAttribute('disabled');
    el.classList.remove('opacity-60', 'cursor-not-allowed', 'pointer-events-none');
    el.style.minWidth = '';
  }

  function idleAll() {
    document.querySelectorAll('[aria-busy="true"]').forEach(idle);
    document.querySelectorAll('form[aria-busy]').forEach(function (form) {
      form.removeAttribute('aria-busy');
    });
  }

  /* ── Form submits ──────────────────────────────────────────────────────── */

  document.querySelectorAll('form:not([data-no-loading])').forEach(function (form) {
    form.addEventListener('submit', function (event) {
      // onsubmit="return confirm(...)" has already run by now. If the user
      // said no the event is cancelled, and nothing is about to happen.
      if (event.defaultPrevented) return;
      var buttons = form.querySelectorAll('button[type="submit"], button:not([type])');
      var started = false;
      buttons.forEach(function (button) {
        if (busy(button)) started = true;
      });
      if (!started) return;
      form.setAttribute('aria-busy', 'true');
      // Next tick: the form has been serialised by then, so a button with a
      // name and a value is still part of the request it just started.
      window.setTimeout(function () {
        buttons.forEach(function (button) {
          button.disabled = true;
          button.classList.add('opacity-60', 'cursor-not-allowed');
        });
      }, 0);
    });
  });

  /* ── File inputs: say which file was picked ───────────────────────────── */

  document.querySelectorAll('input[type="file"]').forEach(function (input) {
    var target = document.getElementById(input.getAttribute('data-filename-target') || '');
    if (!target) return;
    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      target.textContent = file ? file.name : '';
    });
  });

  /* ── Downloads ────────────────────────────────────────────────────────── */

  function hasCookie(name) {
    return document.cookie.split('; ').some(function (pair) {
      return pair.split('=')[0] === name;
    });
  }

  function clearCookie(name) {
    document.cookie = name + '=; Max-Age=0; path=/';
  }

  document.querySelectorAll('a[data-download]').forEach(function (link) {
    link.addEventListener('click', function () {
      // Clear first: a marker left by an earlier download would read as this
      // one finishing immediately.
      clearCookie(DOWNLOAD_COOKIE);
      if (!busy(link)) return;
      link.classList.add('opacity-60', 'pointer-events-none');

      var started = Date.now();
      var poll = window.setInterval(function () {
        var done = hasCookie(DOWNLOAD_COOKIE);
        if (done || Date.now() - started > DOWNLOAD_TIMEOUT) {
          window.clearInterval(poll);
          if (done) clearCookie(DOWNLOAD_COOKIE);
          idle(link);
        }
      }, 250);
    });
  });

  /* ── Back button: the bfcache restores the spinner too ────────────────── */

  window.addEventListener('pageshow', function (event) {
    if (event.persisted) idleAll();
  });
  window.addEventListener('pagehide', idleAll);
})();
