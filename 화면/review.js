// review.js — 지문 검토·문항 검토 결과를 원문과 함께 두 단으로 보여 준다(app.js보다 먼저 읽힘, 그리는 때에 app.js의 esc·md·inline을 씀)
//   왼쪽 단: 검토한 그 판의 원문 — 지적한 곳에 결함 유형별 색 형광펜과 번호
//   오른쪽 단: 지적 카드(어디 / 왜 / 어떻게) — 검토자가 쓴 글을 줄이지 않고 그대로, 형광펜과 선으로 잇는다
//   검토 결과의 나머지 항목(판정·점검표·대조표·스트레스 테스트·직전 피드백)과 원문 그대로 보기도 함께 둔다
'use strict';

// 결함 유형 → 색 (앞에서부터 먼저 맞는 것이 형광펜 색)
const RV_CATS = [
  { k: 'req', name: '필수 요구 사항', color: '#DB2777', rx: /필수\s*요구|요구\s*사항/ },
  { k: 'spell', name: '맞춤법·오타', color: '#65A30D', rx: /맞춤법|띄어\s*쓰기|오타|문장\s*부호|표기/ },
  { k: 'mark', name: '표지·발문 형식', color: '#0891B2', rx: /표지|밑줄|발문|형식|기호|번호\s*체계|<보기>\s*구성/ },
  { k: 'diff', name: '난도·핵심성', color: '#4F46E5', rx: /난도|핵심성|표현\s*(과다|변형|일치)|겹침|대조로|판별|스타일|재진술|그대로\s*옮/ },
  { k: 'ans', name: '정답·오답 설계', color: '#2563EB', rx: /정답|복수|오답|근거\s*(중복|약|부족|없)|출제\s*(오류|적합)|선지화|매력|변별|시비|지문에\s*없/ },
  { k: 'struct', name: '구조·전개', color: '#9333EA', rx: /구조|전개|문단\s*(기능|수|간|연결|배치)|샘플|흐름|배치|연결|나열/ },
  { k: 'dense', name: '밀도·내용', color: '#EA580C', rx: /밀도|되풀이|정리\s*문장|새\s*정보|장식|과잉\s*(설명|정보|서술)|깊이|분량|빈약|중복\s*정보/ },
  { k: 'logic', name: '논리·개념', color: '#DC2626', rx: /논리|비약|개념|정의|인과|모순|모호|용어|맥거핀|해석|미끄러|단정|주체|전제|일반화|범위/ },
  { k: 'fact', name: '학술 정확성', color: '#A16207', rx: /학술|사실\s*(오류|관계)|정확성|고증/ },
  { k: 'style', name: '문장·표현', color: '#059669', rx: /비문|호응|지시어|군더더기|축약|번역|문체|어색|중복|한정어|표현|문장|어휘|외래어|조사|어미|중의|노출/ },
];
const RV_OTHER = { k: 'etc', name: '기타', color: '#6B7280' };
const RV_SEV = {
  must: { name: '필수 수정', rank: 5, g: 'must' },
  pmust: { name: '문장 검토 · 필수', rank: 4, g: 'proof' },
  should: { name: '정교화 제안', rank: 3, g: 'should' },
  line: { name: '문장 단위 점검', rank: 2, g: 'line' },
  pshould: { name: '문장 검토 · 권고', rank: 1, g: 'proof' },
};
const RV_SEVG = [['must', '필수 수정'], ['should', '정교화 제안'], ['line', '문장 단위·미세 수정'], ['proof', '문장 검토(오타·비문)']];
const RV = { seq: 0, data: {}, ro: null };

function rvCats(text) {
  const t = String(text || ''); const out = RV_CATS.filter(c => c.rx.test(t));
  return out.length ? out : [RV_OTHER];
}
function rvEsc(s) { return esc(s).replace(/\[(\/?[A-Z])\]/g, '<b class="mk">[$1]</b>'); }

// ── 원문 모양 ────────────────────────────────────────────────
// 글 전체를 한 문자열(text)로 잇고, 줄마다 block(종류·시작·끝)을 둔다. ㉠<구절>의 꺾쇠는 빼고 밑줄(u)로 기억한다.
function rvModel(passage, items, main) {
  const M = { text: '', blocks: [] };
  const add = (type, raw, extra) => {
    // 네모 ▣<구절>은 ㉠<…> 안에도 올 수 있어 자리만 표시해 두었다가 마지막에 뺀다
    raw = String(raw).replace(/▣<([^<>\n]+?)>/g, '\uE0F0$1\uE0F1'); let t = ''; const u = [], bx = []; let last = 0, m;
    const rx = /([㉠-㉻ⓐ-ⓩⒶ-Ⓩ])<([^<>\n]+?)>|<u>(.+?)<\/u>/g;
    while ((m = rx.exec(raw))) {
      t += raw.slice(last, m.index);
      if (m[1]) { t += m[1]; u.push([M.text.length + t.length, M.text.length + t.length + m[2].length]); t += m[2]; }
      else { u.push([M.text.length + t.length, M.text.length + t.length + m[3].length]); t += m[3]; }
      last = m.index + m[0].length;
    }
    t += raw.slice(last);
    if (t.includes('\uE0F0')) {
      const base = M.text.length, at = []; let s = '';
      for (const c of t) { if (c === '\uE0F0') { at.push(s.length); bx.push([base + s.length, 0]); } else if (c === '\uE0F1') { at.push(s.length); if (bx.length) bx[bx.length - 1][1] = base + s.length; } else { at.push(s.length); s += c; } }
      at.push(s.length); for (const r of u) { r[0] = base + at[r[0] - base]; r[1] = base + at[r[1] - base]; }
      t = s;
    }
    M.blocks.push(Object.assign({ type, a: M.text.length, b: M.text.length + t.length, u, bx }, extra));
    M.text += t + '\n';
  };
  const mark = (type, extra) => M.blocks.push(Object.assign({ type, a: M.text.length, b: M.text.length, u: [] }, extra));
  const doPassage = (src, label) => {
    if (!String(src || '').trim()) return;
    mark('sec', { label, part: 'p' });
    let sub = '', no = 0;
    for (const raw of String(src).replace(/\r\n/g, '\n').split('\n')) {
      const t = raw.trim(); if (!t || /^#/.test(t)) continue;
      const lab = /^\(([가-하])\)$/.exec(t);
      if (lab) { sub = lab[1]; no = 0; add('sub', t, { part: 'p' }); continue; }
      add('para', t, { part: 'p', no: ++no, sub });
    }
  };
  const doItems = (src, label) => {
    if (!String(src || '').trim()) return;
    mark('sec', { label, part: 'i' });
    let item = 0, inBogi = false;
    for (const raw of String(src).replace(/\r\n/g, '\n').split('\n')) {
      const t = raw.trim(); if (!t || /^#/.test(t) || /^[-=─]{3,}$/.test(t)) continue;
      const st = /^\**\s*(\d{1,2})\s*[.．]\s/.exec(t);
      if (st) { inBogi = false; item = +st[1]; add('stem', t, { part: 'i', item }); continue; }
      if (/^<\s*보\s*기\s*>$/.test(t)) { inBogi = true; mark('bogi-h', { part: 'i', item }); continue; }
      const ch = /^([①-⑤])/.exec(t);
      if (ch) { inBogi = false; add('choice', t, { part: 'i', item, ch: ch[1] }); continue; }
      add(inBogi ? 'bogi' : 'itext', t, { part: 'i', item });
    }
  };
  if (main === 'i') { doItems(items, '[문항] — 이 판의 검토 대상'); doPassage(passage, '[지문] — 참고(문항 검토가 지문을 가리킨 곳도 표시)'); }
  else if (main === 'pi') { doPassage(passage, '[지문]'); doItems(items, '[문항]'); }   // 해설 두 단(hs.js)
  else doPassage(passage, '[지문] — 이 판의 검토 대상');
  M.n = rvNorm(M.text, false); M.ns = rvNorm(M.text, true);
  return M;
}
// 대조용으로 고른다: 표지(㉠·ⓐ)·꺾쇠는 빼고, 따옴표 모양은 하나로, 빈칸은 하나로(또는 모두 뺌). map은 고른 글자 → 원래 위치
function rvNorm(s, noSpace) {
  let t = ''; const map = []; let sp = true;
  for (let i = 0; i < s.length; i++) {
    let c = s[i];
    if (/[㉠-㉻ⓐ-ⓩⒶ-Ⓩ▣<>*]/.test(c)) continue;
    if (/[‘’'`′]/.test(c)) c = "'"; else if (/[“”"]/.test(c)) c = '"'; else if (c === '·' || c === 'ㆍ') c = '·';
    else if (/\s/.test(c)) { if (noSpace || sp) continue; c = ' '; }
    sp = c === ' '; t += c; map.push(i);
  }
  return { t, map };
}
function rvSents(M, blk) {
  // 문장 끝 = 마침표·물음표·느낌표(+닫는 따옴표) 뒤에 빈칸이나 끝. "'좋은가?'라는"처럼 바로 글자가 이어지면 문장 안이다
  const t = M.text.slice(blk.a, blk.b), out = []; let s = 0, m;
  const rx = /[.?!]+["'”’」』)\]]*(?=\s|$)/g;
  const push = (x, y) => { const seg = t.slice(x, y); const l = seg.length - seg.trimStart().length, r = seg.trimEnd().length; if (r > l) out.push({ a: blk.a + x + l, b: blk.a + x + r }); };
  while ((m = rx.exec(t))) { const e = m.index + m[0].length; push(s, e); s = e; }
  if (t.slice(s).trim()) push(s, t.length);
  return out;
}

// ── 위치·인용 찾기 ───────────────────────────────────────────
// '2문단 3문장', '(가) 1문단 4번째 문장', '13번 문항 / 발문, 선지 ③·④', '3번 <보기>' 같은 위치 → 원문 자리
const RV_ORD = { '첫': 1, '첫째': 1, '둘째': 2, '셋째': 3, '넷째': 4, '다섯째': 5, '여섯째': 6, '일곱째': 7, '여덟째': 8, '아홉째': 9, '열째': 10 };
function rvLocate(loc, M) {
  const res = { ranges: [], blocks: [] }; const s = String(loc || '');
  const num = x => !x ? 0 : /[①-⑳]/.test(x) ? x.charCodeAt(0) - 0x245F : +x;
  const hasSub = M.blocks.some(b => b.type === 'para' && b.sub);
  // (가) · (가)3 · (나)4-③ · 2문단 · [A] · 3번째 문장 · 2번째~3번째 문장 · 1~3문장 · 마지막 두 문장 · [3-⑦]
  const rx = /\(\s*([가-하])\s*\)\s*(?:(\d+)(?![\d문])(?:\s*[-–]\s*([①-⑳](?:\s*[~∼,·]?\s*[①-⑳])*|\d+))?)?|(\d+)\s*문단|\[(\d+)\s*-\s*([①-⑳]|\d+)\]|(\d+)(?:\s*번째)?(?:\s*[~∼]\s*(\d+))?\s*(?:번째\s*)?문장|(첫째|첫|둘째|셋째|넷째|다섯째|여섯째|일곱째|여덟째|아홉째|열째|마지막)(?:\s*(두|세))?\s*문장/g;
  const refs = []; let sub = '', cur = null;
  for (const m of s.matchAll(rx)) {
    if (m[1]) {
      sub = m[1];
      if (m[2]) {
        cur = { sub, p: +m[2], ss: [] }; refs.push(cur);
        if (m[3]) { const cs = m[3].match(/[①-⑳]|\d+|[~∼]/g) || []; for (let q = 0; q < cs.length; q++) { if (/[~∼]/.test(cs[q])) continue; const x = num(cs[q]); if (cs[q + 1] && /[~∼]/.test(cs[q + 1]) && cs[q + 2]) { cur.ss.push([x, num(cs[q + 2])]); q += 2; } else cur.ss.push([x, x]); } }
      }
    }
    else if (m[4]) { cur = { sub, p: +m[4], ss: [] }; refs.push(cur); }
    else if (m[5]) { cur = { sub, p: +m[5], ss: [[num(m[6]), num(m[6])]] }; refs.push(cur); }
    else if (m[7] && cur) cur.ss.push([+m[7], m[8] ? +m[8] : +m[7]]);
    else if (m[9] && cur) { const n = m[10] === '두' ? 2 : m[10] === '세' ? 3 : 1; cur.ss.push(m[9] === '마지막' ? [-n, -1] : [RV_ORD[m[9]], RV_ORD[m[9]]]); }
  }
  const keyOf = r => (hasSub ? r.sub : '') + '|' + r.p;
  const withS = new Set(refs.filter(r => r.ss.length).map(keyOf));
  for (const r of refs) {
    if (!r.ss.length && withS.has(keyOf(r))) continue;
    const p = M.blocks.find(b => b.type === 'para' && b.no === r.p && (!hasSub || !r.sub || b.sub === r.sub));
    if (!p) continue;
    if (!r.ss.length) { if (!res.blocks.includes(p)) res.blocks.push(p); continue; }
    const ss = rvSents(M, p);
    for (let [x, y] of r.ss) {
      if (x < 0) { x = ss.length + x + 1; y = ss.length; }
      const a = ss[x - 1], b = ss[y - 1] || a;
      if (a) res.ranges.push({ a: a.a, b: b.b }); else if (!res.blocks.includes(p)) res.blocks.push(p);
    }
  }
  // [A] 범위처럼 표지 구간만 적은 경우
  if (!refs.length) for (const m of s.matchAll(/\[([A-Z])\]/g)) {
    const a = M.text.indexOf(`[${m[1]}]`), b = M.text.indexOf(`[/${m[1]}]`, a + 1);
    if (a >= 0 && b > a) res.ranges.push({ a, b: b + m[1].length + 3 });
  }
  const nums = [...s.matchAll(/(\d{1,2})\s*번(?!째)/g)];
  nums.forEach((m, j) => {
    const no = +m[1], seg = s.slice(m.index + m[0].length, j + 1 < nums.length ? nums[j + 1].index : s.length);
    const bl = M.blocks.filter(b => b.part === 'i' && b.item === no); if (!bl.length) return;
    let hit = false;
    for (const c of seg.match(/[①-⑤]/g) || []) { const b = bl.find(x => x.type === 'choice' && x.ch === c); if (b) { res.ranges.push({ a: b.a, b: b.b }); hit = true; } }
    if (/보\s*기/.test(seg)) for (const b of bl.filter(x => x.type === 'bogi')) { res.ranges.push({ a: b.a, b: b.b }); hit = true; }
    if (/발문/.test(seg) || !hit) { const b = bl.find(x => x.type === 'stem'); if (b) res.ranges.push({ a: b.a, b: b.b }); }
  });
  return res;
}
function rvQuotes(s, firstOnly) {
  s = String(s || ''); const out = []; let m;
  const rx = /「([^」]+)」|“([^”]+)”|"([^"\n]+)"|([㉠-㉻ⓐ-ⓩ▣])<([^<>\n]+)>/g;
  while ((m = rx.exec(s))) { const q = (m[1] || m[2] || m[3] || m[5] || '').trim(); if (q.length >= 2) out.push(q); }
  if (!out.length) { const rx2 = /‘([^’\n]{4,})’|'([^'\n]{4,})'/g; while ((m = rx2.exec(s))) out.push((m[1] || m[2]).trim()); }
  return firstOnly ? out.slice(0, 1) : out;
}
// 인용(… · ~ 로 줄였으면 앞뒤 조각)을 원문에서 찾는다. hints(위치가 가리키는 곳) 안에 있는 것을 먼저 고른다.
function rvFind(M, q, hints, strict) {
  const parts = String(q).split(/\s*(?:…+|\.{3,}|⋯|∼|~|\(중략\)|중략)\s*/).map(x => x.trim()).filter(x => rvNorm(x, true).t.length >= 1);
  if (!parts.length) return null;
  const inH = (a, b) => hints.some(h => a >= h.a && b <= h.b);
  for (const noSpace of [false, true]) {
    const N = noSpace ? M.ns : M.n, P = parts.map(p => rvNorm(p, noSpace).t).filter(Boolean);
    if (!P.length || P.join('').replace(/\s/g, '').length < 2) continue;
    let best = null, from = 0;
    for (let guard = 0; guard < 400; guard++) {
      const i = N.t.indexOf(P[0], from); if (i < 0) break;
      let end = i + P[0].length, ok = true;
      for (let j = 1; j < P.length; j++) { const k = N.t.indexOf(P[j], end); if (k < 0 || k - end > 700) { ok = false; break; } end = k + P[j].length; }
      if (ok) {
        const a = N.map[i], b = N.map[end - 1] + 1, h = hints.length && inH(a, b);
        if (!best || (h && !best.h)) best = { a, b, h };
        if (h || !hints.length) break;
      }
      from = i + 1;
    }
    // 짧은 인용(4자 미만)은 위치가 가리키는 곳 안에서 찾은 것만 믿는다
    if (best && (best.h || (P.join('').length >= 4 && !(strict && hints.length)))) return best;
  }
  return null;
}

// ── 검토 결과 읽기 ───────────────────────────────────────────
function rvSections(src) {
  const secs = []; let cur = { title: '', lines: [] };
  for (const l of String(src || '').replace(/\r\n/g, '\n').split('\n')) {
    const m = /^###\s+(.*)$/.exec(l);
    if (m) { secs.push(cur); cur = { title: m[1].trim(), lines: [] }; continue; }
    cur.lines.push(l);
  }
  secs.push(cur);
  return secs;
}
function rvSecKind(title) {
  if (/Must-Fix|필수\s*수정/i.test(title)) return 'must';
  if (/Should-Fix|정교화/i.test(title)) return 'should';
  if (/문장\s*단위|미세\s*수정|표지\s*\/?\s*미세/.test(title)) return 'line';
  return '';
}
const RV_FIELD = /^\s*[-*•]\s+\*\*\s*(결함\s*유형|유형|문제\s*원인|원인|수정\s*방향[^*]*|수정안|수정\s*제안|원문|인용|근거|위치|문제|이유)\s*\*\*\s*[:：]?/;
function rvEntries(lines, kind) {
  const out = []; let cur = null;
  for (const l of lines) {
    const top = /^(\d+[.)]|[-*•])\s+(.*)$/.exec(l);
    if (top && !(cur && RV_FIELD.test(l))) { cur = { head: top[2], body: [] }; out.push(cur); continue; }
    if (cur) cur.body.push(l); else if (l.trim()) out.push({ intro: l.trim() });
  }
  if (kind !== 'line') return out;
  // 문장 단위 점검: '- 3문단:' 아래의 하위 항목은 하나씩 따로 카드로(문단은 위치로 물려줌)
  const res = [];
  for (const e of out) {
    if (e.intro) { res.push(e); continue; }
    const pm = /^\**\s*(\(\s*[가-하]\s*\)\s*\d+(?!\s*\d)(?:\s*문단)?|\d+\s*문단)\s*\**\s*[:：]?\s*\**\s*(.*)$/.exec(e.head);
    if (!pm || (!/[:：]|\*\*/.test(e.head.slice(0, pm[1].length + 6)) && !e.body.some(x => x.trim()))) { res.push(e); continue; }
    const g = /^\(\s*([가-하])\s*\)\s*(\d+)/.exec(pm[1]);
    const ctx = g ? `(${g[1]}) ${g[2]}문단` : pm[1].replace(/\s+/g, ' ').trim(), rest = pm[2].trim();
    const none = x => /^(없음|결함\s*없음|해당\s*없음|문제\s*없음)/.test(x) || /[—–-]\s*(결함|문제)\s*없음/.test(x);
    const kids = rvEntries(e.body.map(x => x.replace(/^\s{1,6}/, '')), '');
    if (rest) {
      if (none(rest)) res.push({ intro: `${ctx}: ${rest}` });
      else res.push({ head: rest, body: kids.length && kids.every(k => k.intro) ? e.body : [], ctx });
    }
    for (const k of kids) {
      if (k.intro) { if (!rest) res.push({ intro: `${ctx}: ${k.intro}` }); continue; }
      if (none(k.head) && !k.body.some(x => x.trim())) res.push({ intro: `${ctx}: ${k.head}` }); else res.push({ head: k.head, body: k.body, ctx });
    }
  }
  return res;
}
function rvFields(body) {
  const ind = l => l.match(/^\s*/)[0].replace(/\t/g, '    ').length;
  const bl = body.filter(l => /^\s*[-*•]\s/.test(l));
  const base = bl.length ? Math.min(...bl.map(ind)) : 0;
  const out = []; let cur = null;
  for (const l of body) {
    const m = /^\s*[-*•]\s+\*\*(.+?)\*\*\s*[:：]?\s*(.*)$/.exec(l);
    if (m && ind(l) <= base) { cur = { label: m[1].replace(/[:：]\s*$/, '').trim(), lines: m[2] ? [m[2]] : [] }; out.push(cur); continue; }
    if (!cur) { if (!l.trim()) continue; cur = { label: '', lines: [] }; out.push(cur); }
    cur.lines.push(l.replace(new RegExp(`^\\s{0,${base + 2}}`), ''));
  }
  return out;
}
const rvFk = label => /원문|인용|위치/.test(label) ? 'where' : /유형/.test(label) ? 'type' : /원인|문제|근거|이유|진단/.test(label) ? 'why' : /수정|방향|제안|대안|고칠|개선/.test(label) ? 'how' : 'etc';

// 검토 항목 하나 → 카드
function rvCard(sev, e) {
  let head = String(e.head || ''), loc = '', labels = [], rest = head;
  const bm = /^\*\*(.+?)\*\*\s*/.exec(head);
  const lead = bm && /^\s*\[/.test(bm[1]) ? { src: bm[1], len: bm[0].length } : /^\s*\[/.test(head) ? { src: head, len: -1 } : null;
  if (lead) {
    const gs = []; let d = 0, st = -1, end = 0;
    for (let i = 0; i < lead.src.length; i++) {
      const ch = lead.src[i];
      if (ch === '[') { if (d++ === 0) st = i + 1; }
      else if (ch === ']' && d > 0) { if (--d === 0) { gs.push(lead.src.slice(st, i)); end = i + 1; } }
      else if (d === 0 && !/\s/.test(ch)) break;
    }
    for (const g of gs) {
      const t = g.trim();
      if (/^위치\s*[:：]/.test(t)) loc = t.replace(/^위치\s*[:：]\s*/, '');
      else if (/^\d+\s*-\s*[①-⑳\d]+$/.test(t)) loc = (loc + ` [${t}]`).trim();
      else if (!loc && /문단|문장|\d\s*번|선지|보기|발문|「|"|“/.test(t)) loc = t;
      else labels.push(t);
    }
    rest = (lead.len >= 0 ? head.slice(lead.len) : head.slice(end)).trimStart();
  }
  if (e.ctx) {   // 문장 단위: '2문장 「…」 — 명사 축약. …'
    const d = rest.split(/\s+[—–]{1,2}\s+|\s+-{1,2}\s+/);
    const lead2 = (rest.match(/^(?:\s*(?:\[\d+\s*-\s*[①-⑳\d]+\]|\d+(?:\s*[~∼-]\s*\d+)?\s*(?:번째\s*)?문장|「[^」]*」|“[^”]*”|"[^"]*")\s*[/·,]?)+/) || [''])[0];
    loc = (e.ctx + ' ' + (loc ? loc + ' ' : '') + (d.length > 1 && d[0].length <= 260 ? d[0] : lead2)).trim();
    if (d.length > 1 && d[0].length <= 260) rest = d.slice(1).join(' — ');
    else if (lead2.trim()) rest = rest.slice(lead2.length).replace(/^\s*[:：]\s*/, '');   // '"구절": 설명' — 구절은 '어디'에 보이므로 '왜'에서는 뺀다
  } else if (!loc && rest) {   // 위치 꺾쇠가 없는 한 줄 지적: 앞쪽의 '3문단 2문장 "…"'을 위치로
    const lm = /^((?:\(?[가-하]\)?\s*)?\d+\s*문단(?:\s*\d+\s*(?:번째\s*)?문장)?|\d{1,2}\s*번[^—]{0,30}?(?=\s|$))/.exec(rest);
    if (lm) {
      // '2문단 3번째 문장 "…" — 호응: …' 한 줄 형식: ' — ' 앞은 위치(인용 포함), 뒤는 설명
      const d = rest.split(/\s+[—–]{1,2}\s+/);
      if (d.length > 1 && d[0].length <= 300) { loc = d[0].trim(); rest = d.slice(1).join(' — '); } else loc = lm[1].trim();
    }
  }
  const fields = rvFields(e.body || []);
  const where = fields.filter(f => rvFk(f.label) === 'where');
  const typeTxt = fields.filter(f => rvFk(f.label) === 'type').map(f => f.lines.join(' ')).join(' ');
  const catSrc = [labels.join(' '), typeTxt].join(' ').trim() || rest || head;
  // 위치·원문 칸의 인용은 그대로 믿고, 설명 글에서 고른 인용은 위치가 가리키는 곳 안에서 찾은 것만 쓴다(수정안 문장을 잘못 짚지 않게)
  const quotes = [...rvQuotes(loc), ...where.flatMap(f => rvQuotes(f.lines.join('\n')))].map(q => ({ q, strict: false }));
  if (!quotes.length && rest) quotes.push(...rvQuotes(rest, true).map(q => ({ q, strict: true })));
  if (!quotes.length && loc === '' && !fields.length) quotes.push(...rvQuotes(head, true).map(q => ({ q, strict: true })));
  return { sev, loc, labels, rest: rest.trim(), fields, cat: rvCats(catSrc), quotes, ctxLoc: e.ctx || '' };
}
function rvProofCards(text) {
  if (!text || /^\(/.test(String(text).trim()) || typeof proofRows !== 'function') return [];
  return proofRows(text).map(r => ({
    sev: /필수/.test(r.kind) ? 'pmust' : 'pshould', loc: r.where, labels: [], rest: '', proof: r,
    fields: [], cat: rvCats(r.type + ' ' + (/오타|맞춤|띄어|부호|표기/.test(r.type) ? '맞춤법' : '')), quotes: r.from ? [{ q: r.from, strict: false }] : [],
  }));
}

// ── 그리기 ──────────────────────────────────────────────────
function rvF(cls, label, inner) { return inner ? `<div class="rv-f ${cls}"><span class="rv-l">${label}</span><div class="rv-v">${inner}</div></div>` : ''; }
function rvMd(lines) { const t = (Array.isArray(lines) ? lines.join('\n') : String(lines || '')).trim(); return t ? md(t) : ''; }
function rvCardHtml(c) {
  const col = c.cat[0].color;
  let h = `<div class="rv-card sev-${c.sev}${c.anchored ? '' : ' loose'}" data-k="${c.k}" style="--c:${col}">`;
  h += `<div class="rv-ch" title="${c.anchored ? '누르면 원문의 이 자리로 갑니다' : ''}"><span class="rv-n">${c.k}</span><span class="rv-sev">${RV_SEV[c.sev].name}</span>`
    + c.cat.slice(0, 3).map(x => `<span class="rv-cat" style="--c:${x.color}">${x.name}</span>`).join('') + '</div>';
  if (c.labels.length) h += `<div class="rv-tags">${c.labels.map(t => `<span>${inline(t)}</span>`).join('')}</div>`;
  if (c.proof) {
    const r = c.proof, manual = String(r.to || '').trim() === '—';
    h += rvF('where', '어디', `<div class="rv-loc">${inline(r.where || '')}</div><q class="rv-q">${esc(r.from)}</q>`);
    h += rvF('why', '왜', `<p><b>${esc(r.type)}</b>${r.why ? ' — ' + inline(r.why) : ''}</p>`);
    h += rvF('how', '어떻게', manual ? '<p class="rv-self">자동 수정안 없음 — 문맥을 보고 직접 고칩니다</p>' : `<p><del>${esc(r.from)}</del> → <ins>${esc(r.to)}</ins></p>`);
    return h + (c.anchored ? '' : '<div class="rv-miss">원문에서 이 구절을 찾지 못했습니다(그 뒤에 고쳤거나 검토가 다른 판을 봄)</div>') + '</div>';
  }
  const by = k => c.fields.filter(f => rvFk(f.label) === k);
  const fl = f => (f.label ? `<p class="rv-fl">${inline(f.label)}</p>` : '') + rvMd(f.lines);
  const where = (c.loc ? `<div class="rv-loc">${inline(c.loc)}</div>` : '') + by('where').map(fl).join('');
  h += rvF('where', '어디', where || '<div class="rv-loc">(위치를 적지 않음)</div>');
  const types = by('type'), whys = by('why'), hows = by('how'), etcs = by('etc');
  let why = types.map(f => `<p class="rv-type"><b>${inline(f.label)}</b>: ${inline(f.lines.join(' ').trim())}</p>`).join('') + whys.map(fl).join('');
  let how = hows.map(fl).join('');
  if (c.rest) {
    // 한 줄 지적(정교화 제안·문장 단위): 쓴 글 전체를 그대로 — 고칠 말(「…」으로 고친다)이 있으면 '어떻게'에도 그 문장을 보인다
    if (!why && !how) why = `<p>${inline(c.rest)}</p>`;
    else why = `<p>${inline(c.rest)}</p>` + why;
  }
  h += rvF('why', '왜', why);
  h += rvF('how', '어떻게', how);
  h += etcs.map(f => rvF('etc', '덧붙임', fl(f))).join('');
  if (!c.anchored) h += `<div class="rv-miss">${/전체|분량|메타|설계|해설|세트|개정|로그|문항\s*간|공통|구성/.test(c.loc + ' ' + c.labels.join(' ')) ? '원문 한 곳이 아니라 전체(분량·구성·설계 등)를 두고 한 지적입니다' : '원문에서 이 자리를 찾지 못했습니다 — 위치·인용을 보고 찾아 주세요(그 뒤에 글이 바뀌었을 수 있음)'}</div>`;
  return h + '</div>';
}
function rvSpanHtml(M, blk, R) {
  const rs = R.filter(r => r.a < blk.b && r.b > blk.a);
  const cut = new Set([blk.a, blk.b]);
  for (const r of rs) { cut.add(Math.max(r.a, blk.a)); cut.add(Math.min(r.b, blk.b)); }
  for (const [x, y] of blk.u.concat(blk.bx || [])) { cut.add(Math.max(x, blk.a)); cut.add(Math.min(y, blk.b)); }
  const pts = [...cut].sort((x, y) => x - y); let h = '';
  for (let j = 0; j < pts.length - 1; j++) {
    const x = pts[j], y = pts[j + 1]; if (x >= y) continue;
    let s = rvEsc(M.text.slice(x, y));
    if (blk.u.some(([p, q]) => p <= x && y <= q)) s = `<u>${s}</u>`;
    if ((blk.bx || []).some(([p, q]) => p <= x && y <= q)) s = `<span class="bx">${s}</span>`;
    const cov = rs.filter(r => r.a <= x && y <= r.b);
    if (cov.length) {
      const top = cov.slice().sort((p, q) => q.rank - p.rank)[0];
      s = `<mark class="rv-hl s-${top.sev}${cov.every(r => r.wide) ? ' wide' : ''}" data-ks="${[...new Set(cov.map(r => r.k))].join(' ')}" style="--c:${top.color}">${s}</mark>`;
    }
    h += s;
    for (const r of rs) if (Math.min(r.b, blk.b) === y && !r.sup) { r.sup = true; h += `<sup class="rv-sup" data-k="${r.k}" style="--c:${r.color}">${r.k}</sup>`; }
  }
  return h;
}
// 원문을 조각으로 나눈다: 지문은 문단 하나, 문항은 문항 하나(발문·<보기>·선지)가 한 조각. 머리(구획 이름·(가))는 다음 조각 앞에 붙인다
function rvSegments(M) {
  const segs = []; let pre = [], cur = null;
  const open = i => { cur = { blocks: [...pre, i], a: M.blocks[i].a, b: M.blocks[i].b }; pre = []; segs.push(cur); };
  M.blocks.forEach((b, i) => {
    if (b.type === 'sec' || b.type === 'sub') { pre.push(i); cur = null; return; }
    if (b.type === 'para' || b.type === 'stem' || !cur) { open(i); return; }
    cur.blocks.push(i); cur.b = Math.max(cur.b, b.b);
  });
  if (pre.length) segs.push({ blocks: pre, a: M.text.length, b: M.text.length });
  return segs;
}
function rvSegHtml(M, seg, R, blockKs, byK) {
  let h = '', inBogi = false;
  const closeB = () => { if (inBogi) { h += '</div>'; inBogi = false; } };
  for (const i of seg.blocks) {
    const b = M.blocks[i];
    if (b.type === 'sec') { closeB(); h += `<div class="sec">${esc(b.label)}</div>`; continue; }
    if (b.type === 'bogi-h') { closeB(); h += '<div class="bogi">'; inBogi = true; continue; }
    if (inBogi && b.type !== 'bogi') closeB();
    const ks = blockKs[i] || [];
    const top = ks.map(k => byK[k]).sort((p, q) => q.rank - p.rank)[0];
    const cls = { para: 'para', sub: 'sub', stem: 'stem', choice: 'choice', itext: 'itext', bogi: 'bp' }[b.type] || 'itext';
    const attr = ks.length ? ` data-ks="${ks.join(' ')}" style="--c:${top.color}"` : '';
    const sups = ks.map(k => `<sup class="rv-sup" data-k="${k}" style="--c:${byK[k].color}">${k}</sup>`).join('');
    h += `<p class="${cls}${ks.length ? ' rv-blk' : ''}"${attr}>${sups}${rvSpanHtml(M, b, R)}</p>`;
  }
  closeB();
  return h;
}
// 조각마다 한 줄: 왼쪽 = 그 조각 원문(읽는 동안 위에 붙어 있음), 오른쪽 = 그 조각에서 시작하는 지적 카드
function rvRowsHtml(M, R, blockKs, byK, placed) {
  const segs = rvSegments(M), by = segs.map(() => []);
  for (const c of placed) {
    let s = segs.findIndex(g => c.pos >= g.a && c.pos <= g.b);
    if (s < 0) s = segs.findIndex(g => c.pos < g.a); if (s < 0) s = segs.length - 1;
    by[s].push(c);
  }
  return segs.map((g, s) => `<div class="rv-row"><div class="rv-seg paper"><div class="rv-seg-in">${rvSegHtml(M, g, R, blockKs, byK)}</div></div><div class="rv-cards">${by[s].map(rvCardHtml).join('')}</div></div>`).join('');
}

// 검토 결과(md)와 원문 → 두 단 HTML. 원문이나 검토가 없으면 null(예전처럼 그린다)
function rvHtml(kind, reviewMd, srcMain, srcPassage, proofMd, title, opt) {
  opt = opt || {};
  const text = String(reviewMd || '').replace(/\r\n/g, '\n').trim();
  if (!text || /^\(/.test(text) || !String(srcMain || '').trim()) return null;
  const M = kind === 'i' ? rvModel(srcPassage, srcMain, 'i') : rvModel(srcMain, '', 'p');
  const secs = rvSections(text);
  let top = '', rest = '', notes = [], cards = [];
  const counts = { must: 0, should: 0, line: 0 };
  secs.forEach((s, i) => {
    const kd = rvSecKind(s.title);
    if (!kd) {
      const body = (s.title ? `### ${s.title}\n` : '') + s.lines.join('\n');
      if (i === 0 || /^1\.\s/.test(s.title) || /최종\s*판정/.test(s.title)) top += body + '\n'; else rest += body + '\n';
      return;
    }
    for (const e of rvEntries(s.lines, kd)) {
      if (e.intro) { if (!/^없음|^해당\s*없음/.test(e.intro) || kd === 'line') notes.push(`${s.title.replace(/^\d+\.\s*/, '')} — ${e.intro}`); continue; }
      if (/^(해당\s*)?없음\.?$|^(결함|문제)\s*없음\.?$/.test(String(e.head).replace(/\*/g, '').trim()) && !(e.body || []).some(x => x.trim())) { notes.push(`${s.title.replace(/^\d+\.\s*/, '')} — ${e.head}`); continue; }
      cards.push(rvCard(kd, e)); counts[kd]++;
    }
  });
  // 검토 모드는 문장 검토가 세트 전체 하나 — 지문 탭에는 지문 쪽, 문항 탭에는 문항 쪽 지적만 둔다
  let pcs = rvProofCards(proofMd), pcOut = 0;
  if (opt.proofScope) {
    const isItem = c => /\d{1,2}\s*번(?!째)|선지|발문|보기|문항/.test(c.loc);
    const keep = pcs.filter(c => opt.proofScope === 'i' ? isItem(c) : !isItem(c)); pcOut = pcs.length - keep.length; pcs = keep;
  }
  cards.push(...pcs);
  // 원문 자리 찾기
  const mainPart = kind === 'i' ? 'i' : 'p';
  for (const c of cards) {
    const hint = rvLocate(c.loc + ' ' + c.labels.join(' '), M), found = [];
    for (const { q, strict } of c.quotes) { const r = rvFind(M, q, [...hint.ranges, ...hint.blocks.map(b => ({ a: b.a, b: b.b }))], strict); if (r && !found.some(f => f.a === r.a && f.b === r.b)) found.push({ a: r.a, b: r.b }); }
    c.ranges = found.length ? found : hint.ranges.map(r => ({ a: r.a, b: r.b, wide: true }));
    c.blocks = found.length ? [] : hint.blocks.map(b => M.blocks.indexOf(b));
    c.anchored = c.ranges.length > 0 || c.blocks.length > 0;
    const firsts = [...c.ranges.map(r => r.a), ...c.blocks.map(i => M.blocks[i].a)];
    c.pos = firsts.length ? Math.min(...firsts) : Infinity;
    c.inMain = c.anchored && (c.ranges.length ? c.ranges : c.blocks.map(i => M.blocks[i])).some(r => {
      const b = M.blocks.find(x => x.a <= r.a && r.a <= x.b && x.type !== 'sec'); return b && b.part === mainPart;
    });
  }
  // 번호: 원문 순서대로(자리를 찾은 것), 그다음 찾지 못한 것
  const sevRank = c => RV_SEV[c.sev].rank;
  const placed = cards.filter(c => c.anchored).sort((p, q) => p.pos - q.pos || sevRank(q) - sevRank(p));
  const loose = cards.filter(c => !c.anchored).sort((p, q) => sevRank(q) - sevRank(p));
  [...placed, ...loose].forEach((c, i) => { c.k = i + 1; });
  const byK = {}, R = [], blockKs = {};
  for (const c of [...placed, ...loose]) {
    byK[c.k] = { k: c.k, color: c.cat[0].color, rank: sevRank(c), sev: c.sev, g: RV_SEV[c.sev].g, cat: c.cat[0].k };
    for (const r of c.ranges) R.push({ a: r.a, b: r.b, k: c.k, sev: c.sev, rank: sevRank(c), color: c.cat[0].color, wide: !!r.wide });
    for (const bi of c.blocks) (blockKs[bi] = blockKs[bi] || []).push(c.k);
  }
  RV.last = { M, cards };   // 시험용(화면에는 쓰지 않음)
  const id = 'rv' + (++RV.seq);
  RV.data[id] = { byK };
  // 범례(유형 색·개수)와 거르개
  const catN = {}; for (const c of cards) catN[c.cat[0].k] = (catN[c.cat[0].k] || 0) + 1;
  const sevN = {}; for (const c of cards) { const g = RV_SEV[c.sev].g; sevN[g] = (sevN[g] || 0) + 1; }
  const legend = [...RV_CATS, RV_OTHER].filter(c => catN[c.k]).map(c => `<button class="rv-chip" data-rvf="c:${c.k}" style="--c:${c.color}" title="누르면 이 유형을 숨기거나 다시 보입니다"><i></i>${c.name} <b>${catN[c.k]}</b></button>`).join('');
  const sevs = RV_SEVG.filter(([g]) => sevN[g]).map(([g, n]) => `<button class="rv-chip sev" data-rvf="s:${g}"><span class="rv-sw s-${g}"></span>${n} <b>${sevN[g]}</b></button>`).join('');
  const nLoose = loose.length;
  let h = `<div class="rv" data-rv="${id}" data-title="${esc(title || '')}">`;
  h += `<div class="rv-top">${md(top)}</div>`;
  h += `<div class="rv-bar"><div class="rv-legend"><span class="rv-k">유형</span>${legend || '<span class="rv-none">지적 없음</span>'}</div><div class="rv-legend"><span class="rv-k">구분</span>${sevs}<span class="grow"></span><button class="btn btn-xs btn-line" data-rvbig title="창 전체로 넓혀 봅니다(Esc로 닫기)">⤢ 크게 보기</button></div>`
    + `<div class="rv-help">형광펜 색 = 결함 유형 · 진한 칠과 실선 = 필수 수정, 옅은 칠과 점선 = 정교화 제안·문장 단위, 아주 옅은 칠 = 위치(문장·선지)만 알고 구절은 특정하지 못함 · 형광펜이나 번호를 누르면 오른쪽 설명으로, 설명 머리를 누르면 원문 자리로 갑니다. 카드를 읽는 동안 그 문단(문항)이 위에 붙어 있습니다.</div></div>`;
  if (pcOut) notes.push(`문장 검토 — ${opt.proofScope === 'i' ? '지문' : '문항'} 쪽 지적 ${pcOut}건은 ${opt.proofScope === 'i' ? '지문 검토' : '문항 검토'} 탭에 표시합니다.`);
  if (notes.length) h += `<div class="rv-notes-sum">${notes.map(n => `<p>${inline(n)}</p>`).join('')}</div>`;
  if (nLoose) h += `<div class="rv-loose"><div class="rv-loose-h">원문 한 곳에 표시하지 않은 지적 ${nLoose}건 — 전체를 두고 한 지적이거나 자리를 찾지 못한 것(내용은 줄이지 않고 그대로)</div>${loose.map(rvCardHtml).join('')}</div>`;
  h += `<div class="rv-grid"><svg class="rv-lines" aria-hidden="true"></svg><div class="rv-rows">${rvRowsHtml(M, R, blockKs, byK, placed)}</div>${placed.length ? '' : '<div class="rv-empty">원문에 표시할 지적이 없습니다.</div>'}</div>`;
  if (rest.trim()) h += `<div class="sep">검토 결과의 나머지 항목 — 점검표·대조표·스트레스 테스트·직전 피드백 처리 등(그대로)</div>${md(rest)}`;
  h += `<details class="rv-raw"><summary>검토 결과 원문 그대로 보기</summary>${md(text)}</details>`;
  if (proofMd && !/^\(/.test(String(proofMd).trim())) h += `<details class="rv-raw"><summary>문장 검토 결과 원문 그대로 보기</summary>${md(proofMd)}</details>`;
  else if (proofMd) h += `<p class="rv-proof-note">${esc(String(proofMd).trim())}</p>`;
  return h + '</div>';
}

// ── 자리 맞추기·선 긋기 ───────────────────────────────────────
function rvAnchors(scope, k) { return [...scope.querySelectorAll(`.rv-seg [data-ks~="${k}"]`)].filter(el => !el.classList.contains('dim')); }
const rvScroller = root => root.closest('.pane, .rv-full-body');
// 넓은 화면: 줄마다 카드를 자기 형광펜 높이에서 시작해 겹치지 않게 쌓는다. 원문 조각은 그 줄 안에서 위에 붙어 있다(sticky) —
// 안쪽 스크롤 칸이 없으므로 어디서 굴리거나 끌어도 탭 전체가 위아래로 움직인다
function rvLayout(root) {
  const grid = root.querySelector('.rv-grid'); if (!grid || !grid.offsetWidth) return;
  const narrow = grid.offsetWidth < 820; grid.classList.toggle('narrow', narrow);
  const sc = rvScroller(root);
  const bar = sc && sc.querySelector(':scope > .pane-bar');
  grid.style.setProperty('--rv-top', ((bar ? bar.offsetHeight : 0) + 8) + 'px');
  for (const row of grid.querySelectorAll('.rv-row')) {
    const box = row.querySelector('.rv-cards'), seg = row.querySelector('.rv-seg'), sin = row.querySelector('.rv-seg-in');
    const cards = [...box.querySelectorAll('.rv-card')].filter(c => !c.hidden);
    if (narrow) { box.style.height = ''; cards.forEach(c => { c.style.top = ''; }); continue; }
    const pad = parseFloat(getComputedStyle(seg).paddingTop) || 0, st = sin.getBoundingClientRect().top;
    let y = 0;
    for (const c of cards) {
      const a = rvAnchors(sin, c.dataset.k)[0];
      const r = a && (a.getClientRects()[0] || a.getBoundingClientRect());
      const top = Math.max(r ? pad + r.top - st - 6 : y, y);
      c.style.top = top + 'px'; y = top + c.offsetHeight + 12;
    }
    box.style.height = y ? y + 'px' : '';
  }
  rvLines(root);
}
// 선은 지금 화면에 보이는 카드(와 가리킨 카드)만 — 스크롤할 때마다 다시 긋는다
function rvLines(root) {
  const grid = root.querySelector('.rv-grid'); if (!grid) return;
  const svg = grid.querySelector('.rv-lines');
  if (grid.classList.contains('narrow')) { svg.innerHTML = ''; return; }
  const seg = grid.querySelector('.rv-seg'), box = grid.querySelector('.rv-cards'); if (!seg || !box) return;
  const sc = rvScroller(root), view = sc ? sc.getBoundingClientRect() : { top: 0, bottom: innerHeight };
  const bar = sc && sc.querySelector(':scope > .pane-bar'), vTop = view.top + (bar ? bar.offsetHeight : 0);
  const g = grid.getBoundingClientRect();
  const x0 = seg.getBoundingClientRect().right - g.left, nx = box.getBoundingClientRect().left - g.left;
  const on = root.dataset.on || '';
  let p = '';
  for (const c of grid.querySelectorAll('.rv-cards .rv-card')) {
    if (c.hidden) continue;
    const cr = c.getBoundingClientRect(), k = c.dataset.k;
    if ((cr.bottom < vTop || cr.top > view.bottom) && k !== on) continue;
    const cy = cr.top - g.top + 15, col = c.style.getPropertyValue('--c');
    for (const a of rvAnchors(grid, k).slice(0, 8)) {
      const r = a.getClientRects()[0] || a.getBoundingClientRect();
      if ((r.bottom < vTop || r.top > view.bottom) && k !== on) continue;
      const y1 = r.top - g.top + r.height / 2;
      p += `<path d="M${x0},${y1} C${x0 + 24},${y1} ${nx - 24},${cy} ${nx},${cy}" stroke="${col}" data-k="${k}"/><circle cx="${x0}" cy="${y1}" r="3" fill="${col}" data-k="${k}"/>`;
    }
  }
  svg.setAttribute('width', Math.ceil(g.width)); svg.setAttribute('height', Math.ceil(grid.offsetHeight));
  svg.innerHTML = p;
  if (on) svg.querySelectorAll(`[data-k="${on}"]`).forEach(el => el.classList.add('on'));
}
// 탭 전체를 움직여 el을 보이게 — 위쪽 고정 막대 아래로(부드러운 스크롤은 이 칸에서 멈추는 경우가 있어 바로 옮기고 반짝임으로 알린다)
function rvShow(root, el) {
  const sc = rvScroller(root); if (!sc) { el.scrollIntoView({ block: 'nearest' }); return; }
  const bar = sc.querySelector(':scope > .pane-bar'), bh = bar ? bar.offsetHeight : 0;
  const s = sc.getBoundingClientRect(), r = el.getBoundingClientRect();
  if (r.top >= s.top + bh + 4 && r.bottom <= s.bottom - 4) return;
  sc.scrollTop += r.top - s.top - bh - 16;
}
function rvQueue(root) { if (root._q) return; root._q = requestAnimationFrame(() => { root._q = 0; rvLayout(root); }); }
function rvMount(scope) {
  if (!scope) return;
  if (!RV.ro && typeof ResizeObserver !== 'undefined') RV.ro = new ResizeObserver(es => { for (const e of es) { const r = e.target.closest('.rv'); if (r) rvQueue(r); } });
  scope.querySelectorAll('.rv').forEach(root => {
    if (root._m) return; root._m = 1;
    const grid = root.querySelector('.rv-grid'); if (RV.ro && grid) RV.ro.observe(grid);
    rvFilter(root); rvQueue(root);
  });
}
function rvFilter(root) {
  const d = RV.data[root.dataset.rv]; if (!d) return;
  const off = new Set((root.dataset.off || '').split(' ').filter(Boolean));
  const vis = k => { const b = d.byK[k]; return b && !off.has('c:' + b.cat) && !off.has('s:' + b.g); };
  root.querySelectorAll('[data-rvf]').forEach(b => b.classList.toggle('off', off.has(b.dataset.rvf)));
  root.querySelectorAll('.rv-card').forEach(el => { el.hidden = !vis(el.dataset.k); });
  root.querySelectorAll('.rv-seg [data-ks]').forEach(el => {
    const ks = el.dataset.ks.split(' ').filter(vis); el.classList.toggle('dim', !ks.length);
    if (ks.length) { const t = ks.map(k => d.byK[k]).sort((p, q) => q.rank - p.rank)[0]; el.style.setProperty('--c', t.color); if (el.tagName === 'MARK') el.className = el.className.replace(/\bs-\w+/, 's-' + t.sev); }
  });
  root.querySelectorAll('.rv-sup').forEach(el => { el.hidden = !vis(el.dataset.k); });
  rvQueue(root);
}
function rvActive(root, k) {
  root.querySelectorAll('.on[data-k], .on[data-ks]').forEach(el => el.classList.remove('on'));
  const was = root.dataset.on || ''; root.dataset.on = k || '';
  if (was !== (k || '')) rvLines(root);
  if (!k) return;
  root.querySelectorAll(`[data-k="${k}"], .rv-seg [data-ks~="${k}"]`).forEach(el => el.classList.add('on'));
}
function rvFlash(el) { el.classList.remove('rv-flash'); void el.offsetWidth; el.classList.add('rv-flash'); }
function rvBig(root) {
  document.querySelectorAll('.rv-full').forEach(x => x.remove());
  const ov = document.createElement('div'); ov.className = 'rv-full';
  ov.innerHTML = `<div class="rv-full-bar"><b>${esc(root.dataset.title || '검토 결과')}</b><span class="grow"></span><button class="btn btn-sm btn-line" data-rvclose>닫기 (Esc)</button></div><div class="rv-full-body doc"><div class="wrap rv-wrap"></div></div>`;
  const c = root.cloneNode(true); c.removeAttribute('data-on');
  const big = c.querySelector('[data-rvbig]'); if (big) big.remove();
  ov.querySelector('.rv-wrap').appendChild(c); document.body.appendChild(ov);
  rvMount(ov);
}
document.addEventListener('mouseover', e => {
  const el = e.target.closest && e.target.closest('.rv [data-k], .rv .rv-seg [data-ks]'); if (!el) return;
  const root = el.closest('.rv'); const k = el.dataset.k || el.dataset.ks.split(' ')[0];
  if (root.dataset.on !== k) rvActive(root, k);
});
document.addEventListener('mouseout', e => {
  const el = e.target.closest && e.target.closest('.rv [data-k], .rv .rv-seg [data-ks]'); if (!el) return;
  if (e.relatedTarget && el.contains(e.relatedTarget)) return;
  const root = el.closest('.rv'); if (root) rvActive(root, '');
});
document.addEventListener('click', e => {
  if (!e.target.closest) return;
  if (e.target.closest('[data-rvclose]')) { e.target.closest('.rv-full').remove(); return; }
  const root = e.target.closest('.rv'); if (!root) return;
  const f = e.target.closest('[data-rvf]');
  if (f) { const off = new Set((root.dataset.off || '').split(' ').filter(Boolean)); off.has(f.dataset.rvf) ? off.delete(f.dataset.rvf) : off.add(f.dataset.rvf); root.dataset.off = [...off].join(' '); rvFilter(root); return; }
  if (e.target.closest('[data-rvbig]')) { rvBig(root); return; }
  const mk = e.target.closest('.rv-seg [data-ks], .rv-seg .rv-sup');
  if (mk) {
    // 여러 지적이 겹친 형광펜은 누를 때마다 다음 지적으로 넘어간다
    const ks = mk.dataset.k ? [mk.dataset.k] : mk.dataset.ks.split(' ').filter(x => { const c = root.querySelector(`.rv-card[data-k="${x}"]`); return c && !c.hidden; });
    const k = ks.length > 1 && root._last && ks.includes(root._last) ? ks[(ks.indexOf(root._last) + 1) % ks.length] : ks[0];
    const card = k && root.querySelector(`.rv-card[data-k="${k}"]`);
    if (card) { root._last = k; rvShow(root, card); rvFlash(card); rvActive(root, k); }
    return;
  }
  const ch = e.target.closest('.rv-card .rv-ch, .rv-card .rv-where');
  if (ch) {
    const k = ch.closest('.rv-card').dataset.k, a = rvAnchors(root, k)[0];
    if (a) { rvShow(root, a); rvFlash(a); rvActive(root, k); }
  }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') { const ov = document.querySelector('.rv-full'); if (ov) { ov.remove(); e.stopPropagation(); } } }, true);
window.addEventListener('resize', () => document.querySelectorAll('.rv').forEach(rvQueue));
document.addEventListener('scroll', e => {
  const tg = e.target; if (!tg || !tg.querySelectorAll) return;
  for (const root of tg.querySelectorAll('.rv')) {
    if (root._s) continue;
    root._s = requestAnimationFrame(() => { root._s = 0; rvLines(root); });
  }
}, true);
