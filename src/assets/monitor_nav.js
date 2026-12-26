/* The monitors row on a Dash page (.monitor-page nav.sites, the news-failure page) is one
   scrolling row on a phone (custom.css). This brings the current page's entry into view
   there, once per row, moving the row's own scroll position and never the page's. Dash
   draws the row after load and again on navigation, so it is watched for, not run once. */
(function () {
  'use strict';
  var seen = new WeakSet();
  function show() {
    document.querySelectorAll('.monitor-page nav.sites').forEach(function (n) {
      var c = n.querySelector('[aria-current]');
      if (!c || seen.has(n)) { return; }
      seen.add(n);
      n.scrollLeft += c.getBoundingClientRect().left - n.getBoundingClientRect().left -
        (n.clientWidth - c.offsetWidth) / 2;
    });
  }
  new MutationObserver(show).observe(document.documentElement, {childList: true, subtree: true});
  show();
})();
