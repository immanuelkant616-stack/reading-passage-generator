// apply.js — 빠른 검토 결과 칸 ↔ 지문·문항 잇기 (app.js보다 먼저 읽힘, 그리는 때에 app.js의 $·esc·paper를 씀)
//   칸에 마우스를 대면   → 지문·문항의 그 자리에 색을 칠하고, 안 보이면 그 자리로 옮긴다
//   [반영]에 대면        → 고친 모습을 지문·문항에 미리 보여 준다(저장하지 않음). 떼면 원래대로
//   [반영]을 누르면      → 저장한다(직접 수정과 같은 길: 사용자수정.md에 남고, 단계에 따라 새 판이 됨). [되돌리기]로 물린다
//   오른쪽 창은 '지문·문항' 탭의 시험지에, 직접 수정 창은 편집 칸 위에 그린다.
'use strict';

// ── 글 속에서 자리 찾기 ───────────────────────────────────────
// 지문과문항 글(또는 편집 칸 둘을 이은 글)을 줄 단위 block으로 나눈다. 위치는 모두 원래 글의 자리(offset)
function pvModel(text) {
  const M = { text, blocks: [] }; let sec = 'head', sub = '', no = 0, item = 0, bogi = false, at = 0, fresh = true;
  for (const raw of text.split('\n')) {
    const a0 = at; at += raw.length + 1;
    const t = raw.trim(); if (!t) { fresh = true; continue; }
    if (t === '[지문]') { sec = 'p'; continue; }
    if (t === '[문항]') { sec = 'i'; continue; }
    if (/^\[정답\]/.test(t)) { sec = 'done'; continue; }
    if (sec !== 'p' && sec !== 'i') continue;
    const a = a0 + raw.indexOf(t), blk = { a, b: a + t.length, part: sec };
    if (sec === 'p') {
      const lab = /^\(([가-하])\)$/.exec(t);
      if (lab) { sub = lab[1]; no = 0; blk.type = 'sub'; } else { blk.type = 'para'; blk.no = ++no; blk.sub = sub; }
    } else {
      const st = /^\**\s*(\d{1,2})\s*[.．]\s/.exec(t), ch = /^([①-⑤])/.exec(t);
      if (st) { item = +st[1]; bogi = false; blk.type = 'stem'; }
      else if (/^<\s*보\s*기\s*>$/.test(t)) { bogi = true; blk.type = 'bogi'; }
      else if (ch) { bogi = false; blk.type = 'choice'; blk.ch = ch[1]; }
      else blk.type = bogi ? 'bogi' : 'itext';
      blk.item = item;
    }
    M.blocks.push(blk);
  }
  return M;
}
// 찾은 자리가 검토 결과의 '위치'(3문단 4문장, 2번 ③ …)와 얼마나 맞는가
function pvLoc(M, where) {
  const loc = rvLocate(where, M), w = String(where || '');
  const n = +((/(\d{1,2})\s*번(?!째)/.exec(w) || [])[1] || 0);
  return { ranges: loc.ranges, blocks: loc.blocks.concat(M.blocks.filter(b => loc.ranges.some(r => r.a >= b.a && r.b <= b.b))), item: n, part: n ? 'i' : /문단/.test(w) ? 'p' : '' };
}
function pvScore(M, L, a, b) {
  const blk = M.blocks.find(x => a >= x.a && a < x.b); if (!blk) return -1;
  if (L.ranges.some(r => a < r.b && b > r.a)) return 3;
  if (L.blocks.includes(blk) || (L.item && blk.item === L.item)) return 2;
  return L.part && L.part === blk.part ? 1 : 0;
}
function pvAll(text, s) { const o = []; if (s) for (let i = text.indexOf(s); i >= 0; i = text.indexOf(s, i + 1)) o.push(i); return o; }
// s가 있는 자리. other = 고친 말(이미 고친 자리는 건너뜀: '에너지라'→'에너지라고'), 
//   위치를 아는데 그곳에는 없고 다른 곳에 여러 번 나오면 고르지 않는다(엉뚱한 문항을 고치지 않게)
function pvFind(M, s, where, other) {
  if (!s) return null;
  const L = pvLoc(M, where); let best = null, n = 0;
  const take = (a, b) => { const score = pvScore(M, L, a, b); if (score >= 0) n++; if (score >= 0 && (!best || score > best.score)) best = { a, b, score }; };
  const inner = other && other !== s ? pvAll(other, s) : [];
  for (const a of pvAll(M.text, s)) if (!inner.some(k => M.text.startsWith(other, a - k))) take(a, a + s.length);
  if (!best && !(other && inner.length)) {
    // 따옴표 모양·빈칸만 다르게 옮겨 적은 구절: 표지(㉠·[A]·꺾쇠)가 걸리지 않을 때만
    const N = M.nz || (M.nz = rvNorm(M.text, true)), q = rvNorm(s, true).t;
    if (q.length >= 4) for (const k of pvAll(N.t, q)) {
      const a = N.map[k], b = N.map[k + q.length - 1] + 1;
      if (!/[㉠-㉻ⓐ-ⓩⒶ-Ⓩ▣<>*\n]/.test(M.text.slice(a, b)) && !/[㉠-㉻ⓐ-ⓩⒶ-Ⓩ▣<>*]/.test(s)) take(a, b);
    }
  }
  if (best && best.score < 2 && (s.length < 2 || (n > 1 && (L.ranges.length || L.blocks.length || L.item)))) return null;
  return best;
}
// 이 지적의 지금 상태: todo(고칠 수 있음) · done(반영됨) · look(직접 판단) · none(글에서 못 찾음)
function pvState(M, r) {
  if (r.ctx) { const i = M.text.indexOf(r.ctx.pre + r.to + r.ctx.post); if (i >= 0) { const a = i + r.ctx.pre.length; return { s: 'done', hit: { a, b: a + r.to.length } }; } }
  const manual = pxManual(r), hit = pvFind(M, r.from, r.where, manual ? '' : r.to);
  if (manual) return hit ? { s: 'look', hit } : { s: 'none' };
  const to = r.to && (!hit || hit.score < 2) ? pvFind(M, r.to, r.where) : null;   // 그 자리에 고친 말이 이미 있으면 반영된 것
  if (to && to.score >= 2) return { s: 'done', hit: to };
  if (!hit || (!r.to && hit.score < 2)) return { s: 'none' };   // 말을 빼는 수정은 위치가 확실할 때만
  // 말을 빼는 수정은 뒤에 남는 빈칸도 하나 거둔다
  if (!r.to && /^$|\s/.test(M.text.slice(hit.a - 1, hit.a)) && M.text[hit.b] === ' ') hit.b++;
  return { s: 'todo', hit };
}

// ── 어디에 그리나 ────────────────────────────────────────────
// dock: 지금 시험지에 그려져 있는 글, ed: 편집 칸 둘을 이은 글
const pvEdHead = '[지문]\n', pvEdMid = '\n[문항]\n';
function pvJoin(p, i) { return pvEdHead + p + pvEdMid + i; }
function pvSplit(p, hit) { const at = pvEdHead.length + p.length + pvEdMid.length; return hit.a < at ? { k: 'p', a: hit.a - pvEdHead.length, b: hit.b - pvEdHead.length } : { k: 'i', a: hit.a - at, b: hit.b - at }; }
function pvText(kind) {
  if (kind === 'ed') { const f = edProofFields(), v = id => f.includes(id) ? $(id).value : ''; return pvJoin(v('edPassage'), v('edItems')); }
  return (S.last ? String(S.last.view || '') : S.importSet ? joinSet(S.importSet, IMPORT_HEAD) : '').replace(/\r\n/g, '\n');
}
const pvModels = {};
function pvGet(kind) { const t = pvText(kind); if (!pvModels[kind] || pvModels[kind].text !== t) pvModels[kind] = pvModel(t); return pvModels[kind]; }

// ── 색칠·미리보기 ────────────────────────────────────────────
const PV = { on: '', undo: null, timer: 0, busy: false };
const PV_A = '\uE000', PV_B = '\uE001';
function pvClear() { clearTimeout(PV.timer); const u = PV.undo; PV.undo = null; PV.on = ''; if (u) u(); }
function pvScroll(box, el, now) {
  const b = box.getBoundingClientRect(), r = el.getBoundingClientRect();
  if (r.top >= b.top + 30 && r.bottom <= b.bottom - 30) return;
  const top = box.scrollTop + r.top - b.top - Math.max(40, (b.height - r.height) / 2);
  box.scrollTo({ top, behavior: now || matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}
// 시험지: 그 줄만 새로 그린 것으로 잠깐 바꾸고, 원래 줄은 간직했다가 되돌린다
function pvPaper(view, hit, put, cls) {
  let a = hit.a, b = hit.b, s = put === null ? view.slice(a, b) : put, pre = '', post = '';
  const ls = view.lastIndexOf('\n', a - 1) + 1;
  if (!view.slice(ls, a).trim()) { const m = /^\s*(?:[①-⑤]\s*|\d{1,2}[.．]\s+|\[[A-Z]\]\s*)/.exec(s); if (m) { pre = m[0]; s = s.slice(pre.length); } }
  const tail = /\s*\[\/[A-Z]\]\s*$/.exec(s); if (tail) { post = tail[0]; s = s.slice(0, tail.index); }
  const tmp = document.createElement('div'); tmp.innerHTML = paper(view.slice(0, a) + pre + PV_A + s + PV_B + post + view.slice(b));
  const sel = 'p, .answer, .badge', T = [...tmp.querySelectorAll(sel)], R = [...$('paper').querySelectorAll(sel)];
  if (T.length !== R.length) return null;
  const x = T.findIndex(e => e.textContent.includes(PV_A)), y = T.findIndex(e => e.textContent.includes(PV_B));
  if (x < 0 || y < x) return null;
  const saved = []; let first = null, inside = false;
  for (let k = x; k <= y; k++) {
    const walk = document.createTreeWalker(T[k], NodeFilter.SHOW_TEXT), nodes = []; while (walk.nextNode()) nodes.push(walk.currentNode);
    for (const n of nodes) {
      const f = document.createDocumentFragment();
      for (const piece of n.data.split(/([\uE000\uE001])/)) {
        if (piece === PV_A) { inside = true; if (!s) { const e = document.createElement('mark'); e.className = 'pv ' + cls + ' gone'; e.textContent = '삭제'; f.append(e); first = first || e; } }
        else if (piece === PV_B) inside = false;
        else if (piece) { if (!inside) f.append(piece); else { const e = document.createElement('mark'); e.className = 'pv ' + cls; e.textContent = piece; f.append(e); first = first || e; } }
      }
      n.replaceWith(f);
    }
    saved.push([R[k], [...R[k].childNodes]]); R[k].replaceChildren(...T[k].childNodes);
  }
  return { el: first, box: $('paper').closest('.pane'), undo: () => { for (const [e, n] of saved) if (e.isConnected) e.replaceChildren(...n); } };
}
// 편집 칸: 글 상자에는 색을 칠할 수 없으므로 같은 모양의 얇은 막을 그 위에 덮는다
function pvLayer(ta) {
  const cs = getComputedStyle(ta), d = document.createElement('div'); d.className = 'ed-pv'; d.setAttribute('aria-hidden', 'true');
  for (const k of ['font', 'letterSpacing', 'lineHeight', 'padding', 'textIndent', 'wordBreak', 'overflowWrap', 'tabSize', 'textAlign', 'color']) d.style[k] = cs[k];
  Object.assign(d.style, { left: ta.offsetLeft + ta.clientLeft + 'px', top: ta.offsetTop + ta.clientTop + 'px', width: ta.clientWidth + 'px', height: ta.clientHeight + 'px' });
  return d;
}
function pvField(hit, put, cls) {
  const w = pvSplit($('edColP').hidden ? '' : $('edPassage').value, hit), ta = $(w.k === 'p' ? 'edPassage' : 'edItems'), v = ta.value, d = pvLayer(ta);
  const s = put === null ? v.slice(w.a, w.b) : put;
  d.innerHTML = `${esc(v.slice(0, w.a))}<mark class="pv ${cls}${s ? '' : ' gone'}">${esc(s) || '삭제'}</mark>${esc(v.slice(w.b))}\n`;
  ta.parentElement.append(d); d.scrollTop = ta.scrollTop;
  return { el: d.firstElementChild, box: d, now: true, undo: () => { ta.scrollTop = d.scrollTop; d.remove(); } };
}
// mode: hl(자리만) · pv(반영한 모습) · un(되돌린 모습)
function pvShow(kind, i, mode) {
  const key = `${kind}|${i}|${mode}`; if (PV.on === key) return;
  pvClear(); PV.on = key;
  const x = PX[kind], r = x && x.rows && x.rows[i]; if (!r || PV.busy) return;
  const M = pvGet(kind), st = pvState(M, r); if (!st.hit) return;
  let put = null, cls = st.s === 'done' ? 'ok' : /필수/.test(r.kind) ? 'must' : 'hl';
  if (mode === 'pv' && st.s === 'todo') { put = r.to; cls = 'ok'; }
  else if (mode === 'un' && st.s === 'done') { put = pvOld(r); cls = 'must'; }
  if (kind === 'dock' && S.tab !== 'view') return;
  const g = kind === 'ed' ? pvField(st.hit, put, cls) : pvPaper(M.text, st.hit, put, cls);
  if (!g) return;
  PV.undo = g.undo;
  // 스쳐 지나갈 때 글이 튀지 않게, 잠깐 머물면 그 자리로 옮긴다
  if (g.el) PV.timer = setTimeout(() => { if (g.el.isConnected) pvScroll(g.box, g.el, g.now); }, 140);
}
function pvOver(e) {
  const t = e.target instanceof Element ? e.target : null, li = t && t.closest('.px-item[data-i]');
  if (!li) { if (PV.on) pvClear(); return; }
  const b = t.closest('[data-px], [data-un]');
  pvShow(li.dataset.k, +li.dataset.i, !b ? 'hl' : b.dataset.px !== undefined ? 'pv' : 'un');
}
document.addEventListener('mouseover', pvOver);
document.addEventListener('focusin', e => { if (e.target instanceof Element && e.target.closest('.px-item[data-i]') && e.target.matches(':focus-visible')) pvOver(e); });
document.addEventListener('focusout', e => { if (PV.on && e.target instanceof Element && e.target.closest('.px-item[data-i]')) pvClear(); });
document.documentElement.addEventListener('mouseleave', () => pvClear());

// ── 칸 오른쪽 위의 버튼 ──────────────────────────────────────
// 되돌리기는 '반영됨' 왼쪽에 둔다: 누른 자리(오른쪽 끝)에 되돌리기가 오면 곧바로 되돌린 미리보기가 떠서 헷갈린다
function pvButtons(kind, i, st) {
  const why = kind === 'dock' ? pvBlocked() : '';
  const off = why ? ` aria-disabled="true"` : '';
  if (st.s === 'todo') return `<button class="btn btn-xs btn-navy px-ap" data-px="${i}"${off} title="${esc(why || (kind === 'ed' ? '대면 고친 모습을 미리 보고, 누르면 칸에 반영합니다(Ctrl+Z로 되돌리기)' : '대면 고친 모습을 미리 보고, 누르면 지문·문항에 저장합니다'))}">반영</button>`;
  if (st.s === 'done') return `<button class="btn btn-xs btn-ghost" data-un="${i}"${off} title="${esc(why || '대면 되돌린 모습을 미리 보고, 누르면 원래 글로 되돌립니다')}">되돌리기</button><span class="px-ok">✓ 반영됨</span>`;
  if (st.s === 'look') return kind === 'ed' ? `<button class="btn btn-xs btn-ghost" data-pf="${i}" title="칸에서 이 구절을 선택합니다(자동 수정안 없음 — 직접 고치기)">찾기</button>` : '';
  return '<span class="px-no" title="원문 구절을 지금 글에서 찾지 못했습니다(이미 고쳤거나 글이 바뀜)">찾지 못함</span>';
}
function pvBlocked() {
  if (!S.last) return S.importSet ? '' : '고칠 지문·문항이 없습니다';
  if (S.last.running) return '작업이 진행 중이라 지금은 반영할 수 없습니다. [■ 정지] 뒤나 작업이 끝난 뒤에 눌러 주세요';
  return S.last.editStage ? '' : '아직 고칠 수 있는 단계가 아닙니다';
}
// 오른쪽 창: 저장까지 한다. 저장된 최신 글을 다시 읽어 그 글에서 자리를 찾는다(화면의 글이 묵었을 때 덮어쓰지 않게)
async function pvApplyDock(i, undo) {
  const x = PX.dock, r = x && x.rows && x.rows[i]; if (!r || PV.busy) return;
  const why = pvBlocked(); if (why) { toast(why + '.'); return; }
  pvClear(); PV.busy = true;
  try {
    const job = S.last ? S.job : '';
    const src = job ? await api.post('/api/edit/begin', { job, peek: true }) : S.importSet;
    const p = String(src.passage || '').replace(/\r\n/g, '\n'), q = String(src.items || '').replace(/\r\n/g, '\n'), M = pvModel(pvJoin(p, q)), st = pvState(M, r);
    if (st.s !== (undo ? 'done' : 'todo')) { toast(undo ? '반영한 자리를 찾지 못해 되돌리지 못했습니다.' : '원문 구절을 지금 글에서 찾지 못해 반영하지 못했습니다.'); return; }
    const w = pvSplit(p, st.hit), cur = w.k === 'p' ? p : q, put = undo ? pvOld(r) : r.to, next = cur.slice(0, w.a) + put + cur.slice(w.b);
    const o = { passage: w.k === 'p' ? next : p, items: w.k === 'i' ? next : q, answers: src.answers || '' };
    let msg = '';
    if (job) msg = (await api.post('/api/edit/save', { job, stage: src.stage, ...o, review: false, quiet: true })).msg || '';
    else setImport(o);
    r.ctx = undo ? null : pvCtx(cur, w);
    toast(`${undo ? '되돌렸습니다' : '반영했습니다'}. ${msg}`.trim());
    if (job) { while (S.polling) await new Promise(f => setTimeout(f, 60)); if (S.job === job) await poll(); } else render(null);
  } finally { PV.busy = false; FX.key = ''; fxRender(); }
}
// 반영한 자리의 앞뒤 글과 원래 말 — 되돌릴 때 그 자리를 그대로 찾는다
const pvCtx = (t, w) => ({ pre: t.slice(Math.max(0, w.a - 14), w.a), post: t.slice(w.b, w.b + 14), old: t.slice(w.a, w.b) });
const pvOld = r => r.ctx ? r.ctx.old : r.from;
// 직접 수정 창: 편집 칸만 바꾼다(저장은 창의 저장 버튼)
function pvApplyEd(i, undo) {
  const r = PX.ed && PX.ed.rows && PX.ed.rows[i]; if (!r) return;
  pvClear();
  const st = pvState(pvGet('ed'), r); if (st.s !== (undo ? 'done' : 'todo')) { toast('원문 구절을 칸에서 찾지 못했습니다.'); proofRender('ed'); return; }
  const w = pvSplit($('edColP').hidden ? '' : $('edPassage').value, st.hit), ta = $(w.k === 'p' ? 'edPassage' : 'edItems'), put = undo ? pvOld(r) : r.to, ctx = pvCtx(ta.value, w);
  const top = ta.scrollTop; r.ctx = undo ? null : ctx;
  ta.focus({ preventScroll: true }); ta.setSelectionRange(w.a, w.b);
  if (!document.execCommand(put ? 'insertText' : 'delete', false, put)) { ta.setRangeText(put, w.a, w.b, 'end'); ta.dispatchEvent(new Event('input')); }
  ta.scrollTop = top; proofRender('ed');
}
document.addEventListener('click', e => {
  const t = e.target instanceof Element ? e.target : null, li = t && t.closest('.px-item[data-i]'); if (!li) return;
  const i = +li.dataset.i, kind = li.dataset.k, b = t.closest('[data-px], [data-un]');
  if (b) { const undo = b.dataset.un !== undefined; if (kind === 'ed') pvApplyEd(i, undo); else guard(() => pvApplyDock(i, undo)); return; }
  if (t.closest('button')) return;
  // 다른 탭을 보고 있었으면 칸을 눌러 '지문·문항' 탭의 그 자리로 간다
  if (kind === 'dock' && S.tab !== 'view') { selectTab('view'); PV.on = ''; pvShow('dock', i, 'hl'); }
});
