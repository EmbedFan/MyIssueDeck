/*
 * IS-0022: a filter field in front of a long <select>.
 *
 * Every <select data-filterable> gets a text field just before it. While the user types, the
 * select keeps only the options whose text contains the typed text (case-insensitive). An option
 * with an empty value (the "choose" placeholder) is always kept. The field has no name, so it is
 * never submitted, and Enter in it does not submit the form. The select is still the field that
 * is sent. Selects that appear later (a live region swapped in place) are handled too.
 */
(function () {
  'use strict';

  function setup(select) {
    if (select.dataset.filterReady) return;
    select.dataset.filterReady = '1';

    var all = Array.prototype.map.call(select.options, function (option) {
      return { value: option.value, text: option.text };
    });

    var input = document.createElement('input');
    input.type = 'search';
    input.autocomplete = 'off';
    input.placeholder = select.getAttribute('data-filter-placeholder') || '';
    input.setAttribute('aria-label', input.placeholder);
    input.setAttribute('data-filter-input', select.id || '');
    // The same look as the select, so the row stays consistent in both themes.
    input.className = select.className + (select.hasAttribute('data-filter-compact') ? ' mr-2' : ' mb-1.5');
    select.parentNode.insertBefore(input, select);

    function apply() {
      var query = input.value.trim().toLowerCase();
      var current = select.value;
      while (select.options.length) select.remove(0);
      all.forEach(function (entry) {
        if (entry.value === '' || !query || entry.text.toLowerCase().indexOf(query) !== -1) {
          select.add(new Option(entry.text, entry.value));
        }
      });
      for (var i = 0; i < select.options.length; i++) {
        if (select.options[i].value === current) { select.selectedIndex = i; break; }
      }
    }

    input.addEventListener('input', apply);
    input.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') event.preventDefault();
    });
  }

  function scan(root) {
    if (!root.querySelectorAll) return;
    root.querySelectorAll('select[data-filterable]').forEach(setup);
  }

  function start() {
    scan(document);
    new MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        mutation.addedNodes.forEach(function (node) {
          if (node.nodeType !== 1) return;
          if (node.matches && node.matches('select[data-filterable]')) setup(node);
          scan(node);
        });
      });
    }).observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
