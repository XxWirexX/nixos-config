// Rendu des messages de Claude Code dans la bulle : Markdown, code, diffs,
// cartes d'outils. Tout passe par textContent : aucun HTML venu de Claude
// n'est interprété.
'use strict';

const R = (() => {
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  };

  // ---------------------------------------------------------------- Markdown
  function inline(parent, text) {
    // `code`, **gras**, *italique* / _italique_, [lien](url)
    const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\s][^*\n]*\*)|(\b_[^_\n]+_\b)|(\[[^\]\n]+\]\([^)\s]+\))/g;
    let last = 0;
    let m;
    while ((m = re.exec(text))) {
      if (m.index > last) parent.append(text.slice(last, m.index));
      const s = m[0];
      if (m[1]) parent.append(el('code', 'ic', s.slice(1, -1)));
      else if (m[2]) parent.append(el('strong', null, s.slice(2, -2)));
      else if (m[3] || m[4]) parent.append(el('em', null, s.slice(1, -1)));
      else {
        const k = s.indexOf('](');
        const a = el('span', 'link', s.slice(1, k));
        a.title = s.slice(k + 2, -1);
        parent.append(a);
      }
      last = m.index + s.length;
    }
    if (last < text.length) parent.append(text.slice(last));
  }

  function codeBlock(code, lang) {
    const box = el('div', 'code');
    const head = el('div', 'code-head');
    head.append(el('span', 'lang', lang || 'code'));
    const copy = el('button', 'copy');
    copy.type = 'button';
    copy.title = 'Copier';
    copy.append(I.icon('copy'), 'copier');
    copy.addEventListener('click', () => {
      navigator.clipboard?.writeText(code).then(() => { copy.replaceChildren(I.icon('check'), 'copié'); });
    });
    head.append(copy);
    box.append(head);
    if (lang === 'diff' || lang === 'patch') box.append(diffLines(code.split('\n')));
    else box.append(el('pre', null, code));
    return box;
  }

  function markdown(text) {
    const root = el('div', 'md');
    const lines = text.split('\n');
    let para = [];
    let list = null;
    const flush = () => {
      if (para.length) {
        const p = el('p');
        para.forEach((l, i) => { if (i) p.append(el('br')); inline(p, l); });
        root.append(p);
        para = [];
      }
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const fence = /^\s*```\s*([\w+#.-]*)/.exec(line);
      if (fence) {
        flush(); list = null;
        const code = [];
        i++;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) code.push(lines[i++]);
        root.append(codeBlock(code.join('\n'), fence[1]));
        continue;
      }
      const h = /^(#{1,6})\s+(.*)$/.exec(line);
      const li = /^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/.exec(line);
      if (h) {
        flush(); list = null;
        const e = el('div', `h h${h[1].length}`);
        inline(e, h[2]);
        root.append(e);
      } else if (li) {
        flush();
        const tag = li[1] ? 'ol' : 'ul';
        if (!list || list.tagName.toLowerCase() !== tag) { list = el(tag); root.append(list); }
        const item = el('li');
        inline(item, li[2]);
        list.append(item);
      } else if (/^\s*>\s?/.test(line)) {
        flush(); list = null;
        const q = el('blockquote');
        inline(q, line.replace(/^\s*>\s?/, ''));
        root.append(q);
      } else if (!line.trim()) {
        flush(); list = null;
      } else {
        list = null;
        para.push(line);
      }
    }
    flush();
    return root;
  }

  // ------------------------------------------------------------------ Diffs
  function diffLines(lines) {
    const pre = el('pre', 'diff');
    for (const l of lines) {
      let cls = 'ctx';
      if (l.startsWith('+++') || l.startsWith('---')) cls = 'file';
      else if (l.startsWith('@@')) cls = 'hunk';
      else if (l.startsWith('+')) cls = 'add';
      else if (l.startsWith('-')) cls = 'del';
      pre.append(el('span', cls, l + '\n'));
    }
    return pre;
  }

  // Diff ligne à ligne (plus longue sous-suite commune), contexte réduit.
  function lineDiff(oldText, newText, context = 3) {
    const a = (oldText || '').split('\n');
    const b = (newText || '').split('\n');
    let ops = [];
    if (a.length * b.length > 250000) {
      ops = a.map((l) => ['-', l]).concat(b.map((l) => ['+', l]));
    } else {
      const n = a.length; const m = b.length;
      const dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
      for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
          dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
        }
      }
      let i = 0; let j = 0;
      while (i < n && j < m) {
        if (a[i] === b[j]) { ops.push([' ', a[i]]); i++; j++; }
        else if (dp[i + 1][j] >= dp[i][j + 1]) ops.push(['-', a[i++]]);
        else ops.push(['+', b[j++]]);
      }
      while (i < n) ops.push(['-', a[i++]]);
      while (j < m) ops.push(['+', b[j++]]);
    }
    // Garde `context` lignes autour des changements.
    const keep = ops.map(() => false);
    ops.forEach(([o], k) => {
      if (o !== ' ') for (let d = -context; d <= context; d++) if (ops[k + d]) keep[k + d] = true;
    });
    const out = [];
    let skipped = false;
    ops.forEach(([o, l], k) => {
      if (keep[k]) { out.push(o + l); skipped = false; }
      else if (!skipped) { out.push('@@ …'); skipped = true; }
    });
    return diffLines(out);
  }

  // ---------------------------------------------------------- Cartes d'outils
  const home = { path: '' };
  const short = (p) => {
    const s = String(p || '');
    return home.path && s.startsWith(home.path) ? '~' + s.slice(home.path.length) : s;
  };
  const ICONS = {
    Read: 'file-text', Edit: 'pencil', MultiEdit: 'pencil', Write: 'file-plus',
    NotebookEdit: 'pencil', Bash: 'terminal', Grep: 'search', Glob: 'folder',
    WebFetch: 'globe', WebSearch: 'search', TodoWrite: 'list-checks',
    Task: 'layers', Agent: 'layers', ExitPlanMode: 'clipboard-list',
  };

  // Phrase courte : « lit ~/x.py », « lance git status »…
  function summary(name, input) {
    const i = input || {};
    switch (name) {
      case 'Read': return `lit ${short(i.file_path)}`;
      case 'Edit': case 'MultiEdit': return `modifie ${short(i.file_path)}`;
      case 'Write': return `écrit ${short(i.file_path)}`;
      case 'NotebookEdit': return `modifie ${short(i.notebook_path)}`;
      case 'Bash': return i.description || `lance ${String(i.command || '').split('\n')[0]}`;
      case 'Grep': return `cherche « ${i.pattern} »${i.path ? ` dans ${short(i.path)}` : ''}`;
      case 'Glob': return `liste ${i.pattern}${i.path ? ` dans ${short(i.path)}` : ''}`;
      case 'WebFetch': return `ouvre ${i.url}`;
      case 'WebSearch': return `cherche sur le web « ${i.query} »`;
      case 'TodoWrite': return 'met à jour sa liste de tâches';
      case 'Task': case 'Agent': return `lance un sous-agent : ${i.description || ''}`;
      case 'ExitPlanMode': return 'propose un plan';
      default: return name;
    }
  }

  // Détail de l'outil : diff, commande, plan… ou null si la phrase suffit.
  function detail(name, input) {
    const i = input || {};
    if (name === 'Edit') return lineDiff(i.old_string, i.new_string);
    if (name === 'MultiEdit') {
      const box = el('div');
      (i.edits || []).forEach((e) => box.append(lineDiff(e.old_string, e.new_string)));
      return box;
    }
    if (name === 'Write') {
      const lines = String(i.content || '').split('\n');
      return diffLines(lines.map((l) => '+' + l));
    }
    if (name === 'Bash') {
      const pre = el('pre', 'cmd', '$ ' + (i.command || ''));
      return pre;
    }
    if (name === 'ExitPlanMode') return markdown(String(i.plan || ''));
    if (name === 'TodoWrite') {
      const ul = el('ul', 'todos');
      for (const t of i.todos || []) {
        const li = el('li', t.status);
        li.append(I.icon(t.status === 'completed' ? 'circle-check' : t.status === 'in_progress' ? 'circle-dot' : 'circle'));
        li.append(String(t.content || ''));
        ul.append(li);
      }
      return ul;
    }
    if (['Read', 'Grep', 'Glob', 'WebSearch', 'WebFetch'].includes(name)) return null;
    return el('pre', 'json', JSON.stringify(i, null, 2));
  }

  function toolCard(ev) {
    const card = el('div', 'tool' + (ev.sub ? ' sub' : ''));
    card.dataset.id = ev.id || '';
    const d = detail(ev.name, ev.input);
    const head = el(d ? 'details' : 'div', 'tool-body');
    const sum = el(d ? 'summary' : 'div', 'tool-head');
    sum.append(I.icon(ICONS[ev.name] || 'wrench', 'tool-icon'));
    sum.append(el('span', 'tool-text', summary(ev.name, ev.input)));
    const badge = el('span', 'badge');
    badge.append(I.icon('ellipsis'));
    sum.append(badge);
    head.append(sum);
    if (d) {
      head.append(d);
      // Les modifs se voient ouvertes, le reste replié.
      if (['Edit', 'MultiEdit', 'ExitPlanMode'].includes(ev.name)) head.open = true;
    }
    card.append(head);
    return card;
  }

  function toolResult(card, ev) {
    if (!card) return;
    card.classList.add(ev.is_error ? 'failed' : 'ok');
    const badge = card.querySelector('.badge');
    if (badge) I.set(badge, ev.is_error ? 'x' : 'check');
    const text = String(ev.content || '').trim();
    if (!text) return;
    const det = el('details', 'result');
    det.append(el('summary', null, ev.is_error ? 'erreur' : 'résultat'));
    det.append(el('pre', null, text));
    if (ev.is_error) det.open = true;
    card.append(det);
  }

  return { el, markdown, lineDiff, toolCard, toolResult, summary, detail, short, home };
})();
