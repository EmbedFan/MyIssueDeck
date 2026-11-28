/* FEAT-0014: the update banner, the "Check now" button, the update dialog and the outcome notice.

   Rules this script keeps:
   - a check only asks GitHub for the latest release;
   - nothing is downloaded or installed until the administrator clicked Update AND confirmed in
     the dialog;
   - while the server is replaced the dialog blocks the page and waits for the result that the
     update helper writes to updates/status.json (read through /dashboard/updates/status). */
(function () {
  'use strict';

  var KEY = 'issuedeck.update.dismissed';
  var WAIT_LIMIT_MS = 5 * 60 * 1000;
  var JOB_POLL_MS = 700;
  var STATUS_POLL_MS = 2000;

  function $(selector, root) { return (root || document).querySelector(selector); }

  function dismissedVersion() {
    try { return window.localStorage.getItem(KEY); } catch (e) { return null; }
  }

  /* A request to the dashboard: the answer is always JSON; anything else (a login page after a
     restart, a proxy page) is an error the caller treats as "not now". */
  function api(method, url, form) {
    var options = { method: method, credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } };
    if (form) options.body = new URLSearchParams(form);
    return fetch(url, options).then(function (response) {
      return response.json().then(function (body) {
        return { ok: response.ok, status: response.status, body: body };
      });
    });
  }

  function fill(template, values) {
    return String(template).replace(/\{(\w+)\}/g, function (match, name) {
      return values && values[name] !== undefined ? values[name] : match;
    });
  }

  /* ---------------------------------------------------------------- banner and check */

  var banner = $('[data-update-banner]');
  if (banner) {
    if (dismissedVersion() === banner.getAttribute('data-version')) banner.hidden = true;
    var dismiss = $('[data-update-dismiss]', banner);
    if (dismiss) {
      dismiss.addEventListener('click', function () {
        try { window.localStorage.setItem(KEY, banner.getAttribute('data-version')); } catch (e) { /* private window */ }
        banner.hidden = true;
      });
    }
  }

  var notice = $('[data-update-result]');
  if (notice) {
    var close = $('[data-update-result-dismiss]', notice);
    if (close) {
      close.addEventListener('click', function () {
        notice.hidden = true;
        api('POST', '/dashboard/updates/status/seen').catch(function () { /* not important */ });
      });
    }
  }

  var check = $('[data-update-check]');
  if (check) {
    var status = $('[data-update-check-status]');
    check.addEventListener('click', function () {
      check.disabled = true;
      if (status) status.textContent = check.getAttribute('data-busy') || '';
      api('POST', '/dashboard/updates/check').then(function (result) {
        if (!result.ok) throw new Error('HTTP ' + result.status);
        window.location.reload();
      }).catch(function () {
        check.disabled = false;
        if (status) status.textContent = check.getAttribute('data-failed') || '';
      });
    });
  }

  /* ---------------------------------------------------------------- the dialog */

  var dialog = $('[data-update-dialog]');
  if (!dialog) return;

  var texts = JSON.parse(dialog.getAttribute('data-texts') || '{}');
  var version = dialog.getAttribute('data-version');
  var els = {
    title: $('[data-ud-title]', dialog), text: $('[data-ud-text]', dialog),
    warnings: $('[data-ud-warnings]', dialog), progress: $('[data-ud-progress]', dialog),
    bar: $('[data-ud-bar]', dialog), step: $('[data-ud-step]', dialog),
    buttons: $('[data-ud-buttons]', dialog)
  };
  var closable = true;
  var timer = null;
  var buttonClasses = {
    primary: 'inline-flex items-center gap-2 px-3 py-2 rounded-md text-sm font-semibold bg-primary-600 text-white hover:bg-primary-700',
    quiet: 'inline-flex items-center gap-2 px-3 py-2 rounded-md text-sm font-semibold border border-ledger-line dark:border-ledger-darkLine bg-white dark:bg-ledger-darkPanel text-gray-700 dark:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800'
  };

  function addButton(label, kind, handler) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = buttonClasses[kind];
    button.textContent = label;
    button.addEventListener('click', handler);
    els.buttons.appendChild(button);
    return button;
  }

  /* One screen of the dialog: title, text, warnings, progress (null: hidden), buttons. */
  function view(spec) {
    window.clearTimeout(timer);
    closable = spec.closable !== false;
    els.title.textContent = spec.title || '';
    els.text.textContent = spec.text || '';
    els.warnings.textContent = '';
    (spec.warnings || []).forEach(function (line) {
      var item = document.createElement('li');
      item.textContent = line;
      els.warnings.appendChild(item);
    });
    els.progress.hidden = spec.progress === undefined || spec.progress === null;
    els.bar.style.width = (spec.progress || 0) + '%';
    els.step.textContent = spec.step || '';
    els.buttons.textContent = '';
    (spec.buttons || []).forEach(function (b) { addButton(b[0], b[1], b[2]); });
    dialog.hidden = false;
    var first = els.buttons.querySelector('button');
    if (first) first.focus();
  }

  function closeDialog() {
    window.clearTimeout(timer);
    dialog.hidden = true;
  }

  function failed(titleKey, textKey, message) {
    view({
      title: texts[titleKey] || texts.failed_title,
      text: fill(texts[textKey], { message: message || '' }),
      buttons: [[texts.close, 'primary', closeDialog]]
    });
  }

  /* 1. confirm */
  function openConfirm() {
    view({
      title: texts.confirm_title, text: texts.confirm_text,
      warnings: [texts.warn_editors],
      buttons: [[texts.start, 'primary', start], [texts.cancel, 'quiet', closeDialog]]
    });
    api('GET', '/dashboard/updates/preflight').then(function (result) {
      var count = result.ok && result.body ? result.body.count : 0;
      if (count > 0 && !dialog.hidden && els.title.textContent === texts.confirm_title) {
        var item = document.createElement('li');
        item.textContent = fill(texts.warn_sessions, { count: count });
        els.warnings.insertBefore(item, els.warnings.firstChild);
      }
    }).catch(function () { /* the warning is only advice */ });
  }

  /* 2. download and check (the old version keeps running) */
  function start() {
    view({ title: texts.installing_title, text: texts.downloading, progress: 0, closable: false });
    api('POST', '/dashboard/updates/stage', { version: version }).then(function (result) {
      if (result.status === 202) return followJob(result.body.job);
      failed('failed_title', 'failed_start', result.body && result.body.error && result.body.error.message);
    }).catch(function () { failed('failed_title', 'failed_start', ''); });
  }

  function followJob(jobId) {
    api('GET', '/dashboard/updates/stage/' + encodeURIComponent(jobId)).then(function (result) {
      var job = result.body || {};
      var last = job.last && job.last.params ? job.last.params : {};
      if (job.state === 'running') {
        els.bar.style.width = (last.percent || 0) + '%';
        timer = window.setTimeout(function () { followJob(jobId); }, JOB_POLL_MS);
      } else if (job.state === 'done' && job.result && job.result.ok) {
        install();
      } else {
        failed('failed_title', 'failed_download', (job.result && job.result.message) || job.error);
      }
    }).catch(function () {
      timer = window.setTimeout(function () { followJob(jobId); }, JOB_POLL_MS);
    });
  }

  /* 3. install: the server stops and comes back; wait for the result of the helper */
  function install() {
    api('POST', '/dashboard/updates/apply', { version: version, acknowledge: '1' }).then(function (result) {
      if (result.status === 202) return waiting(Date.now());
      failed('failed_title', 'failed_start', result.body && result.body.error && result.body.error.message);
    }).catch(function () { failed('failed_title', 'failed_start', ''); });
  }

  function waiting(since) {
    var label = texts.step_starting;
    view({ title: texts.installing_title, text: texts.installing_text, progress: 100, step: label, closable: false });
    els.bar.className = 'h-2 rounded bg-primary-600 animate-pulse';

    function schedule() {
      if (Date.now() - since > WAIT_LIMIT_MS) {
        view({ title: texts.lost_title, text: texts.lost_text, buttons: [[texts.close, 'primary', closeDialog]] });
        return;
      }
      timer = window.setTimeout(tick, STATUS_POLL_MS);
    }

    function tick() {
      api('GET', '/dashboard/updates/status').then(function (result) {
        var state = result.ok && result.body ? result.body.status : null;
        if (!state) return schedule();
        els.step.textContent = texts['step_' + state.step] || state.step || '';
        if (state.state === 'succeeded') return succeeded(state);
        if (state.state === 'rolled_back') return rolledBack(state);
        if (state.state === 'failed') return failed('failed_title', 'failed_install', state.message);
        schedule();
      }).catch(schedule); /* the server is down for a while: that is expected */
    }
    tick();
  }

  function seen() { api('POST', '/dashboard/updates/status/seen').catch(function () { /* ignore */ }); }

  function succeeded(state) {
    seen();
    view({
      title: fill(texts.success_title, { version: state.new_version || version }),
      text: texts.success_text, closable: false,
      buttons: [[texts.reload, 'primary', function () { window.location.reload(); }]]
    });
    timer = window.setTimeout(function () { window.location.reload(); }, 2500);
  }

  function rolledBack(state) {
    seen();
    view({
      title: texts.rolled_back_title,
      text: fill(texts.rolled_back_text, { version: state.old_version || '', message: state.message || '' }),
      buttons: [[texts.close, 'primary', function () { window.location.reload(); }]]
    });
  }

  /* the Update buttons (the banner and the Settings page) open the dialog */
  document.addEventListener('click', function (event) {
    var trigger = event.target.closest ? event.target.closest('[data-update-open]') : null;
    if (trigger && dialog.hidden) {
      version = trigger.getAttribute('data-version') || version;
      openConfirm();
    }
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !dialog.hidden && closable) closeDialog();
  });
})();
