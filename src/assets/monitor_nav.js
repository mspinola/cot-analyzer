/* The monitors row on a Dash page (.monitor-page nav.sites, the news-failure page) is one
   scrolling row on a phone (custom.css). This brings the current page's entry into view
   there, once per row, moving the row's own scroll position and never the page's. Dash
   draws the row after load and again on navigation, so it is watched for, not run once. */
(function () {
  'use strict';
  var seen = new WeakSet();
  // The "?" help: Dash cannot write popover attributes, so the row carries them as data-*
  // and they are set here. The trigger reports open or closed, and where popover="hint"
  // is unknown (Safari) the list turns "auto" as it opens so a click outside closes it.
  function help(n) {
    var b = n.querySelector('.navhelp'), t = b && document.getElementById(b.dataset.popovertarget);
    if (!t) { return; }
    t.setAttribute('popover', t.dataset.popover || 'hint');
    t.setAttribute('role', 'tooltip');
    b.setAttribute('popovertarget', t.id);
    b.setAttribute('popovertargetaction', 'show');
    b.setAttribute('interestfor', t.id);
    b.setAttribute('aria-expanded', 'false');
    t.addEventListener('toggle', function (e) { b.setAttribute('aria-expanded', String(e.newState === 'open')); });
    t.addEventListener('beforetoggle', function (e) {
      if (e.newState === 'open' && t.getAttribute('popover') === 'hint' && t.popover !== 'hint') { t.popover = 'auto'; }
    });
  }
  function show() {
    document.querySelectorAll('.monitor-page nav.sites').forEach(function (n) {
      var c = n.querySelector('[aria-current]');
      if (!c || seen.has(n)) { return; }
      seen.add(n);
      help(n);
      n.scrollLeft += c.getBoundingClientRect().left - n.getBoundingClientRect().left -
        (n.clientWidth - c.offsetWidth) / 2;
    });
  }
  new MutationObserver(show).observe(document.documentElement, {childList: true, subtree: true});
  show();
})();
