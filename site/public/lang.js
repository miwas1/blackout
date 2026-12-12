// Language choice for the guide. A first visit to the English home page goes to the guide in
// the browser's preferred language, if there is one. A language picked from the switcher is
// remembered, and a page opened by its own language URL is always shown as it is.
(function () {
  var KEY = 'blackout-docs-lang';
  var SUPPORTED = ['en', 'fr', 'de', 'ja'];

  function remember(lang) {
    try { localStorage.setItem(KEY, lang); } catch (error) { /* storage may be disabled */ }
  }

  document.addEventListener('click', function (event) {
    var link = event.target instanceof Element && event.target.closest('a[data-lang]');
    if (link) remember(link.getAttribute('data-lang'));
  });

  if (document.documentElement.lang !== 'en') return;

  var wanted = null;
  try { wanted = localStorage.getItem(KEY); } catch (error) { /* storage may be disabled */ }
  if (!wanted) {
    var preferred = navigator.languages && navigator.languages.length
      ? navigator.languages : [navigator.language || 'en'];
    for (var i = 0; i < preferred.length; i++) {
      var code = String(preferred[i]).toLowerCase().split('-')[0];
      if (SUPPORTED.indexOf(code) >= 0) { wanted = code; break; }
    }
  }
  if (!wanted || wanted === 'en' || SUPPORTED.indexOf(wanted) < 0) return;

  var target = new URL(wanted + '/' + (location.protocol === 'file:' ? 'index.html' : ''), location.href);
  target.hash = location.hash;
  location.replace(target.href);
})();
