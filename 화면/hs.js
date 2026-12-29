// hs.js — 해설 원고를 두 단으로 보여 준다(review.js 다음, app.js보다 먼저 읽힘. 배치·선·크게 보기는 review.js의 .rv를 그대로 씀)
//   왼쪽 단: 최종본 지문과 문항. 오른쪽 단: 그 문단·발문·<보기>·선지가 해설지에 담기는 내용
//   해설작성자.md의 출력 틀(【지문 해설】·【문단별 핵심】·【문항 N】·【정답 해설】…)을 읽어 짝을 짓는다. 글은 줄이거나 고치지 않는다.
'use strict';

const hvMd = lines => md(lines.map(l => l.replace(/^\s*>\s?/, '')).join('\n'));   // '> '는 한글 해설지에서 상자로 들어갈 자리 표시
const HV_KIND = {
  sum: { name: '지문 해설', color: '#1F3A5F' }, para: { name: '문단별 핵심', color: '#2563EB' },
  aim: { name: '출제 의도', color: '#0891B2' }, box: { name: '문항·보기 해설', color: '#A16207' },
  ok: { name: '정답 해설', color: '#059669' }, no: { name: '오답 해설', color: '#DB4B3F' }, ref: { name: '참고 의견', color: '#6B7280' },
};
// 해설 원고 → { sum:[줄], paras:[{sub,nos,label,title,lines,group}], items:[{no,ans,secs:[{name,lines}]}] }. 해설 원고가 아니면 null
function hvParse(src) {
  let t = String(src || '').replace(/\r\n/g, '\n');
  const s2 = /(?:^|\n)###\s*2\.[^\n]*\n([\s\S]*?)(?=\n###\s*\d+\.|$)/.exec(t); if (s2) t = s2[1];
  const o = { sum: [], paras: [], items: [] }; let mode = '', item = null, sec = null, para = null, sub = '', group = '';
  for (const raw of t.split('\n')) {
    const l = raw.trim(); if (/^```/.test(l)) continue;
    const h = /^\**【([^】]+)】\**\s*(.*)$/.exec(l);
    if (h) {
      const q = /^문항\s*(\d{1,2})/.exec(h[1]);
      if (q) { item = { no: +q[1], ans: (/[①-⑤]/.exec(h[2]) || [''])[0], secs: [] }; o.items.push(item); mode = 'item'; sec = null; }
      else if (item) { sec = { name: h[1].trim(), lines: h[2] ? [h[2]] : [] }; item.secs.push(sec); }
      else { mode = /지문\s*해설/.test(h[1]) ? 'sum' : /문단별/.test(h[1]) ? 'para' : ''; if (mode === 'sum' && h[2]) o.sum.push(h[2]); }
      continue;
    }
    if (!l) continue;
    if (mode === 'sum') o.sum.push(raw);
    else if (mode === 'para') {
      const m = /^(?:\(([가-하])\)\s*)?((?:\d+(?:\s*문단)?\s*[·,~∼–-]\s*)*\d+)\s*문단\s*[|:：]\s*(.*)$/.exec(l), g = /^\(([가-하])\)\s*(.*)$/.exec(l);
      if (m) {
        if (m[1]) sub = m[1];
        const nos = []; for (const p of m[2].replace(/문단|\s/g, '').split(/[·,]/)) { const r = p.split(/[~∼–-]/).map(Number); for (let k = r[0]; k <= (r[1] || r[0]); k++) nos.push(k); }
        para = { sub, nos, label: `${m[2].replace(/\s/g, '')}문단`, title: m[3], lines: [], group }; group = ''; o.paras.push(para);
      } else if (g && !/^[-|→⇒>]/.test(l)) { sub = g[1]; group = l; para = null; }
      else if (para) para.lines.push(raw); else { para = { sub, nos: [], label: '', title: '', lines: [raw], group }; group = ''; o.paras.push(para); }
    } else if (mode === 'item' && sec) sec.lines.push(raw);
  }
  return o.items.length || o.paras.length || o.sum.length ? o : null;
}
function hvCards(H, M) {
  const C = [], subs = [...new Set(M.blocks.filter(b => b.type === 'para' && b.sub).map(b => b.sub))], idx = f => M.blocks.map((b, i) => f(b) ? i : -1).filter(i => i >= 0);
  const add = (kind, title, body, blocks, at) => C.push({ kind, title, body, blocks: blocks || [], at: at === undefined ? (blocks && blocks.length ? blocks[0] : -1) : at });
  const paraAt = (sub, no) => idx(b => b.type === 'para' && b.no === no && (!subs.length || !sub || b.sub === sub));
  // 지문 해설: (가)·(나) 세트면 '(나)는 …'으로 시작하는 줄은 (나)의 첫 문단 옆에
  if (H.sum.length) {
    const by = {}; let cur = '';
    for (const l of H.sum) { const m = /^\s*\(([가-하])\)/.exec(l); cur = m && subs.includes(m[1]) ? m[1] : /^\s*→/.test(l) ? '' : cur; (by[cur] = by[cur] || []).push(l); }
    const first = idx(b => b.type === 'para')[0];
    if (by['']) add('sum', subs.length ? '지문 해설 — 요지·읽기 포인트' : '지문 해설', md(by[''].join('\n')), [], first === undefined ? -1 : first);
    for (const s of subs) if (by[s]) add('sum', `지문 해설 — (${s})`, md(by[s].join('\n')), [], paraAt(s, 1)[0]);
  }
  for (const p of H.paras) {
    const bl = p.nos.flatMap(n => paraAt(p.sub, n)), name = `${subs.length && p.sub ? `(${p.sub}) ` : ''}${p.label}`.trim();
    add('para', `문단별 핵심${name ? ' — ' + name : ''}`, (p.group ? `<p class="hv-g">${inline(p.group)}</p>` : '') + (p.title ? `<p class="hv-t">${inline(p.title)}</p>` : '') + hvMd(p.lines), bl);
  }
  // 선지가 따로 없고 활동지·<보기> 안에 ①~⑤가 끼어 있는 문항이면 그 번호가 있는 줄과 잇는다
  const chAt = (own, ch) => {
    const bl = idx(b => own(b) && b.type === 'choice' && ch.includes(b.ch)); if (bl.length) return bl;
    return idx(b => own(b) && b.type !== 'choice' && b.type !== 'bogi-h' && ch.some(c => M.text.slice(b.a, b.b).includes(c)));
  };
  for (const it of H.items) {
    const own = b => b.part === 'i' && b.item === it.no, stem = idx(b => own(b) && b.type === 'stem'), bogi = idx(b => own(b) && b.type === 'bogi');
    const list = [];
    for (const s of it.secs) {
      if (/정답\s*해설|오답\s*해설/.test(s.name)) {
        const ok = /정답/.test(s.name); let cur = null; const parts = [];
        for (const l of s.lines) { const m = /^\s*([①-⑤](?:\s*[,·]\s*[①-⑤])*)\s*(.*)$/.exec(l); if (m) parts.push(cur = { ch: m[1].match(/[①-⑤]/g), lines: [m[2]] }); else if (cur) cur.lines.push(l); else parts.push(cur = { ch: [], lines: [l] }); }
        for (const p of parts) { const bl = chAt(own, p.ch); list.push({ kind: ok ? 'ok' : 'no', title: `${p.ch.join('·')} ${ok ? '정답' : '오답'} 해설`.trim(), body: hvMd(p.lines), blocks: bl, ord: bl.length ? bl[0] : 1e6 }); }
      } else if (/의도/.test(s.name)) list.push({ kind: 'aim', title: `${it.no}번 ${s.name}`, body: hvMd(s.lines), blocks: stem, ord: -2 });
      else if (/참고/.test(s.name)) list.push({ kind: 'ref', title: `${it.no}번 ${s.name}`, body: hvMd(s.lines), blocks: [], ord: 1e7 });
      else { const bl = /보기/.test(s.name) && bogi.length ? bogi : stem; list.push({ kind: 'box', title: `${it.no}번 ${s.name}`, body: hvMd(s.lines), blocks: bl, ord: -1 }); }
    }
    list.sort((a, b) => a.ord - b.ord);
    for (const c of list) add(c.kind, c.title, c.body, c.blocks, c.blocks.length ? c.blocks[0] : stem.length ? stem[0] : -1);
  }
  return C;
}
// 빠진 곳(문단·선지) — 해설을 아직 쓰지 않았거나 최종본이 바뀐 경우
function hvMissing(M, C) {
  const got = new Set(C.flatMap(c => c.blocks)), out = [];
  const p = M.blocks.map((b, i) => [b, i]).filter(([b, i]) => b.type === 'para' && !got.has(i)).map(([b]) => `${b.sub ? `(${b.sub}) ` : ''}${b.no}문단`);
  if (p.length) out.push(`문단별 핵심에 없는 문단: ${p.join(', ')}`);
  const by = {}; M.blocks.forEach((b, i) => { if (b.type === 'choice' && !got.has(i)) (by[b.item] = by[b.item] || []).push(b.ch); });
  const c = Object.entries(by).map(([n, x]) => `${n}번 ${x.join('·')}`); if (c.length) out.push(`해설이 없는 선지: ${c.join(', ')}`);
  return out;
}
// view = 지금 최종본(지문과문항.md). 짝지을 수 없으면 null(예전처럼 이어진 글만)
function hvHtml(hw, view, title, note) {
  if (!hw || /^\(/.test(String(hw).trim())) return null;
  const src = splitView(view); if (!src.passage && !src.items) return null;
  const H = hvParse(hw); if (!H) return null;
  const M = rvModel(src.passage, src.items, 'pi'), C = hvCards(H, M); if (!C.length) return null;
  const segs = rvSegments(M), rows = segs.map(() => []), loose = [], byK = {}, ks = {};
  C.forEach((c, n) => {
    c.k = n + 1; const col = HV_KIND[c.kind].color; byK[c.k] = { k: c.k, color: col, rank: 1, sev: 'must', g: c.kind, cat: c.kind };
    for (const b of c.blocks) (ks[b] = ks[b] || []).push(c.k);
    const s = c.at < 0 ? -1 : segs.findIndex(g => g.blocks.includes(c.at)); (s < 0 ? loose : rows[s]).push(c);
  });
  const id = 'rv' + (++RV.seq); RV.data[id] = { byK };
  const card = c => `<div class="rv-card hv-card" data-k="${c.k}" style="--c:${HV_KIND[c.kind].color}"><div class="rv-ch"${c.blocks.length ? ' title="누르면 왼쪽의 이 자리로 갑니다"' : ''}><b>${esc(c.title)}</b></div><div class="hv-b">${c.body}</div></div>`;
  const num = {}; for (const c of C) num[c.kind] = (num[c.kind] || 0) + 1;
  const chips = Object.keys(HV_KIND).filter(k => num[k]).map(k => `<button class="rv-chip" data-rvf="c:${k}" style="--c:${HV_KIND[k].color}" title="누르면 숨기거나 다시 보입니다"><i></i>${HV_KIND[k].name} <b>${num[k]}</b></button>`).join('');
  const notes = [note, ...hvMissing(M, C)].filter(Boolean);
  let h = `<div class="rv hv" data-rv="${id}" data-title="${esc(title || '해설')}"><div class="rv-bar"><div class="rv-legend">${chips}<span class="grow"></span><button class="btn btn-xs btn-line" data-rvbig title="창 전체로 넓혀 봅니다(Esc로 닫기)">⤢ 크게 보기</button></div></div>`;
  if (notes.length) h += `<div class="rv-notes-sum">${notes.map(n => `<p>${esc(n)}</p>`).join('')}</div>`;
  if (loose.length) h += `<div class="rv-loose"><div class="rv-loose-h">지금 최종본에서 짝을 찾지 못한 해설 ${loose.length}건</div>${loose.map(card).join('')}</div>`;
  h += `<div class="rv-grid"><svg class="rv-lines" aria-hidden="true"></svg><div class="rv-rows">${segs.map((g, s) => `<div class="rv-row"><div class="rv-seg paper"><div class="rv-seg-in">${rvSegHtml(M, g, [], ks, byK)}</div></div><div class="rv-cards">${rows[s].map(card).join('')}</div></div>`).join('')}</div></div>`;
  return h + '</div>';
}
