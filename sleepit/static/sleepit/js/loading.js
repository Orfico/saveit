/* Busy states for anything that takes time: form submits, file uploads and
   file downloads.

   Three things make this less trivial than it looks:

   * a disabled button is not serialised, so disabling has to wait a tick or
     a button carrying name/value would drop out of the request;
   * coming back through the bfcache restores the DOM as it was, spinner and
     disabled button included, so the page would look stuck;
   * a download triggers no navigation and no load event, so the only way to
     know it started is to have the server hand back a token.
*/
(function () {
  'use strict';

  var reduced = window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var fallback = document.body.getAttribute('data-loading-label') || 'Please wait…';
  var DOWNLOAD_COOKIE = 'sleepit_download';
  var DOWNLOAD_TIMEOUT = 30000;

  function spinner() {
    if (reduced) return '';
    return '<svg class="animate-spin h-4 w-4 inline-block align-[-2px] mr-2" '
      + 'viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
      + '<circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" '
      + 'stroke-width="4" fill="none"></circle>'
      + '<path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 '
      + '0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 '
      + '7.938l3-2.647z"></path></svg>';
  }

  function busy(el) {
    if (el.dataset.busy === '1') return false;
    var label = el.getAttribute('data-loading') || fallback;
    el.dataset.busy = '1';
    el.dataset.idleHtml = el.innerHTML;
    // Freeze the width so the label swap does not make the layout jump.
    el.style.minWidth = el.offsetWidth + 'px';
    el.innerHTML = spinner() + '<span>' + label + '</span>';
    el.setAttribute('aria-busy', 'true');
    return true;
  }

  function idle(el) {
    if (el.dataset.busy !== '1') return;
    el.innerHTML = el.dataset.idleHtml;
    el.removeAttribute('aria-busy');
    el.removeAttribute('disabled');
    el.classList.remove('opacity-60', 'cursor-not-allowed');
    el.style.minWidth = '';
    delete el.dataset.busy;
    delete el.dataset.idleHtml;
  }

  function idleAll() {
    document.querySelectorAll('[data-busy="1"]').forEach(idle);
    document.querySelectorAll('[aria-busy="true"]').forEach(function (el) {
      el.removeAttribute('aria-busy');
    });
  }

  /* ── Form submits ──────────────────────────────────────────────────────── */

  document.querySelectorAll('form:not([data-no-loading])').forEach(function (form) {
    form.addEventListener('submit', function () {
      var buttons = form.querySelectorAll('button[type="submit"], button:not([type])');
      var started = false;
      buttons.forEach(function (button) {
        if (busy(button)) started = true;
      });
      if (!started) return;
      form.setAttribute('aria-busy', 'true');
      // After the current tick: the form has been serialised by then, so a
      // button with a name and value is still part of the request.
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

  function readCookie(name) {
    return document.cookie.split('; ').reduce(function (found, pair) {
      var bits = pair.split('=');
      return bits[0] === name ? decodeURIComponent(bits.slice(1).join('=')) : found;
    }, null);
  }

  function clearCookie(name) {
    document.cookie = name + '=; Max-Age=0; path=/';
  }

  document.querySelectorAll('a[data-download]').forEach(function (link) {
    var base = link.getAttribute('href');
    link.addEventListener('click', function () {
      var token = String(Date.now()) + String(Math.floor(Math.random() * 1e6));
      link.href = base + (base.indexOf('?') === -1 ? '?' : '&') + 't=' + token;
      if (!busy(link)) return;
      link.classList.add('opacity-60', 'pointer-events-none');

      var started = Date.now();
      var poll = window.setInterval(function () {
        var done = readCookie(DOWNLOAD_COOKIE) === token;
        if (done || Date.now() - started > DOWNLOAD_TIMEOUT) {
          window.clearInterval(poll);
          if (done) clearCookie(DOWNLOAD_COOKIE);
          link.classList.remove('opacity-60', 'pointer-events-none');
          link.href = base;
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
