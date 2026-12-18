/* SleepIt registers the same root-scoped service worker SaveIt uses: one
   worker already covers /sleep/, and a second one on a narrower scope would
   only fight it for the same requests. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/sw.js')
      .catch(function (err) { console.log('SW errore:', err); });
  });
}
