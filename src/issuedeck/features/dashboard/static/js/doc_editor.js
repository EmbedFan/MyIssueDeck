/* FEAT-0016: the document editor (create and edit), opened in its own window.
 *
 * Two parts:
 *  - DocEditor: pure text functions of the toolbar. Each takes (text, start, end) - the text and
 *    the selection - and returns {text, start, end}. No DOM, so they can be tested with node.
 *  - the Alpine component "docEditor": toolbar, background save (Ctrl-S), create -> edit switch
 *    and the conflict box (the document was changed meanwhile, for example by the AI via MCP).
 */
(function (root) {
  'use strict';

  function lineBounds(text, start, end) {
    var from = text.lastIndexOf('\n', start - 1) + 1;
    var to = text.indexOf('\n', end);
    if (to < 0) { to = text.length; }
    return [from, to];
  }

  function result(text, start, end) { return { text: text, start: start, end: end }; }

  // bold, italic, strikethrough, inline code: toggle the mark around the selection
  function wrap(text, start, end, mark) {
    var n = mark.length;
    var selected = text.slice(start, end);
    if (text.slice(start - n, start) === mark && text.slice(end, end + n) === mark) {
      return result(text.slice(0, start - n) + selected + text.slice(end + n), start - n, end - n);
    }
    if (selected.length >= 2 * n && selected.slice(0, n) === mark && selected.slice(-n) === mark) {
      var inner = selected.slice(n, selected.length - n);
      return result(text.slice(0, start) + inner + text.slice(end), start, start + inner.length);
    }
    return result(text.slice(0, start) + mark + selected + mark + text.slice(end),
                  start + n, end + n);
  }

  var PREFIXES = { bullet: /^[-*+] /, number: /^\d+\. /, quote: /^> ?/ };

  // bullet list, numbered list, quote: toggle on every selected line
  function prefixLines(text, start, end, kind) {
    var b = lineBounds(text, start, end);
    var lines = text.slice(b[0], b[1]).split('\n');
    var pattern = PREFIXES[kind];
    var all = lines.every(function (line) { return pattern.test(line); });
    var out = lines.map(function (line, i) {
      if (all) { return line.replace(pattern, ''); }
      var plain = line.replace(PREFIXES.bullet, '').replace(PREFIXES.number, '')
                      .replace(PREFIXES.quote, '');
      if (kind === 'bullet') { return '- ' + plain; }
      if (kind === 'number') { return (i + 1) + '. ' + plain; }
      return '> ' + plain;
    });
    var block = out.join('\n');
    return result(text.slice(0, b[0]) + block + text.slice(b[1]), b[0], b[0] + block.length);
  }

  // block style combo: level 0 = paragraph, 1-3 = heading
  function heading(text, start, end, level) {
    var b = lineBounds(text, start, end);
    var mark = level > 0 ? new Array(level + 1).join('#') + ' ' : '';
    var block = text.slice(b[0], b[1]).split('\n').map(function (line) {
      return mark + line.replace(/^#{1,6}\s+/, '');
    }).join('\n');
    return result(text.slice(0, b[0]) + block + text.slice(b[1]), b[0], b[0] + block.length);
  }

  function codeBlock(text, start, end) {
    var selected = text.slice(start, end);
    var lead = start === 0 || text[start - 1] === '\n' ? '' : '\n';
    var tail = end >= text.length || text[end] === '\n' ? '' : '\n';
    var insert = lead + '```\n' + selected + '\n```' + tail;
    var caret = start + lead.length + 4;
    return result(text.slice(0, start) + insert + text.slice(end), caret, caret + selected.length);
  }

  // [label](url): the selection becomes the label and the url is selected, ready to type
  function link(text, start, end) {
    var label = text.slice(start, end) || 'text';
    var insert = '[' + label + '](url)';
    var urlStart = start + label.length + 3;
    return result(text.slice(0, start) + insert + text.slice(end), urlStart, urlStart + 3);
  }

  function rule(text, start, end) {
    var lead = start === 0 || text[start - 1] === '\n' ? '' : '\n\n';
    var insert = lead + '---\n\n';
    var caret = start + insert.length;
    return result(text.slice(0, start) + insert + text.slice(end), caret, caret);
  }

  var COMMANDS = {
    bold: function (t, s, e) { return wrap(t, s, e, '**'); },
    italic: function (t, s, e) { return wrap(t, s, e, '*'); },
    strike: function (t, s, e) { return wrap(t, s, e, '~~'); },
    code: function (t, s, e) { return wrap(t, s, e, '`'); },
    bullet: function (t, s, e) { return prefixLines(t, s, e, 'bullet'); },
    number: function (t, s, e) { return prefixLines(t, s, e, 'number'); },
    quote: function (t, s, e) { return prefixLines(t, s, e, 'quote'); },
    p: function (t, s, e) { return heading(t, s, e, 0); },
    h1: function (t, s, e) { return heading(t, s, e, 1); },
    h2: function (t, s, e) { return heading(t, s, e, 2); },
    h3: function (t, s, e) { return heading(t, s, e, 3); },
    codeblock: codeBlock,
    link: link,
    rule: rule
  };

  // Put the new text into the textarea. Only the changed middle is replaced, with insertText when
  // the browser allows it, so the browser's own undo (Ctrl-Z, the Undo button) keeps working.
  function applyTo(textarea, name) {
    var command = COMMANDS[name];
    if (!command) { return; }
    var before = textarea.value;
    var next = command(before, textarea.selectionStart, textarea.selectionEnd);
    var prefix = 0;
    var max = Math.min(before.length, next.text.length);
    while (prefix < max && before[prefix] === next.text[prefix]) { prefix++; }
    var suffix = 0;
    while (suffix < max - prefix &&
           before[before.length - 1 - suffix] === next.text[next.text.length - 1 - suffix]) {
      suffix++;
    }
    var insert = next.text.slice(prefix, next.text.length - suffix);
    textarea.focus();
    textarea.setSelectionRange(prefix, before.length - suffix);
    var done = false;
    try {
      done = insert === '' ? document.execCommand('delete') : document.execCommand('insertText', false, insert);
    } catch (e) { done = false; }
    if (!done || textarea.value !== next.text) {
      textarea.value = next.text;
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
    }
    textarea.setSelectionRange(next.start, next.end);
  }

  root.DocEditor = { commands: COMMANDS, applyTo: applyTo };
  if (typeof module !== 'undefined' && module.exports) { module.exports = root.DocEditor; }

  // ---- the Alpine component ----
  if (typeof document === 'undefined') { return; }
  document.addEventListener('alpine:init', function () {
    Alpine.data('docEditor', function (cfg) {
      return {
        mode: cfg.mode,
        documentId: cfg.documentId,
        docName: cfg.name,
        revision: cfg.revision,
        bodyText: cfg.body,
        previewMode: false,
        saving: false,
        saveMsg: '',
        saveOk: true,
        saveTimer: null,
        conflict: null,
        pageError: cfg.error || '',

        get renderedBody() {
          if (typeof window.renderMarkdown === 'function' && this.bodyText) {
            return window.renderMarkdown(this.bodyText, cfg.projectKey);
          }
          return '';
        },

        tool: function (name) {
          if (this.previewMode) { return; }
          DocEditor.applyTo(this.$refs.body, name);
          this.bodyText = this.$refs.body.value;
        },
        undo: function () { this.$refs.body.focus(); document.execCommand('undo'); },
        redo: function () { this.$refs.body.focus(); document.execCommand('redo'); },
        style: function (event) {
          var name = event.target.value;
          event.target.value = '';
          if (name) { this.tool(name); }
        },

        showSave: function (ok, text) {
          var self = this;
          this.saveOk = ok;
          this.saveMsg = text;
          clearTimeout(this.saveTimer);
          this.saveTimer = setTimeout(function () { self.saveMsg = ''; }, ok ? 2000 : 6000);
        },

        // Ctrl-S, the Save button and Enter in a field. Create mode: the first save creates the
        // document (once) and the page turns into the editor of the new document, in place.
        save: async function () {
          if (this.saving) { return; }
          var form = this.$refs.form;
          if (!form.reportValidity()) { return; }
          this.saving = true;
          this.pageError = '';
          try {
            var creating = this.mode === 'create';
            var data = new URLSearchParams(new FormData(form));
            data.set('body', this.bodyText);
            if (!creating) { data.set('revision', String(this.revision)); }
            var url = creating ? cfg.createUrl : cfg.editUrl.replace('__ID__', this.documentId);
            var response = await fetch(url, {
              method: 'POST', body: data, credentials: 'same-origin',
              headers: { 'X-Requested-With': 'fetch', 'Accept': 'application/json' }
            });
            var out = {};
            try { out = await response.json(); } catch (e) { out = {}; }
            if (response.ok && out.ok) {
              this.conflict = null;
              this.revision = out.revision;
              form.elements.shown_priority.value = out.priority;
              form.elements.priority.value = out.priority;
              if (creating) {
                this.mode = 'edit';
                this.documentId = out.id;
                this.docName = out.name;
                try {
                  history.replaceState(null, '', cfg.editUrl.replace('__ID__', out.id));
                } catch (e) { /* the address bar is only cosmetic */ }
              }
              if (out.link_error) {
                this.pageError = cfg.messages.linkFailed + ': ' + out.link_error;
              }
              this.showSave(true, cfg.messages.saved + (creating ? ': ' + out.id : ''));
            } else if (response.status === 409 && out.conflict) {
              this.conflict = out;
            } else {
              var detail = out.error && out.error.message ? out.error.message : '';
              this.showSave(false, cfg.messages.failed + (detail ? ': ' + detail : ''));
            }
          } catch (e) {
            this.showSave(false, cfg.messages.failed);
          } finally {
            this.saving = false;
          }
        },

        // conflict box: take the newer text (mine is dropped) ...
        reloadNewer: function () {
          var newer = this.conflict;
          if (!newer) { return; }
          var form = this.$refs.form;
          this.bodyText = newer.body;
          this.revision = newer.revision;
          form.elements.title.value = newer.title;
          form.elements.kind.value = newer.kind;
          form.elements.priority.value = newer.priority;
          form.elements.shown_priority.value = newer.priority;
          this.conflict = null;
        },
        // ... or keep mine and save it over the newer revision, knowingly
        keepMine: function () {
          if (!this.conflict) { return; }
          this.revision = this.conflict.revision;
          this.conflict = null;
          return this.save();
        }
      };
    });
  });
})(typeof window !== 'undefined' ? window : globalThis);
