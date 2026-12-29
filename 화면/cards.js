// cards.js — 직접 수정 창의 '지문 검토'·'문항 검토'를 수정 사항마다 칸으로 나눈다(검토 모드. review.js·apply.js 다음, app.js보다 먼저 읽힘)
//   검토자는 지적과 함께 '수정 제안본'(고친 글 전체)을 낸다. 검토한 글과 제안본을 견주어 바뀐 곳(edit)을 뽑고, 지적이 가리키는 자리와 맞춰 칸마다 나눠 준다.
//   AI를 다시 부르지 않으므로 토큰을 쓰지 않는다. 지적과 이어지지 않는 바뀐 곳은 '그 밖에 바뀐 곳' 칸으로 둔다.
//   칸에 대면·누르면 편집 칸의 그 자리에 색(누르면 고정), [변경]에 대면 미리보기, 누르면 편집 칸에 넣는다(저장은 창의 저장 버튼).
'use strict';

// ── 검토한 글과 제안본 견주기 ─────────────────────────────────
const rcNL = t => String(t || '').replace(/\r\n/g, '\n');
const rcQ = t => t.replace(/[‘’'`′]/g, "'").replace(/[“”"]/g, '"').replace(/ㆍ/g, '·');
function rcWords(t) { const o = [], rx = /[①-⑤]|[^\s①-⑤]+/g; let m; while ((m = rx.exec(t))) o.push({ a: m.index, b: m.index + m[0].length, k: rcQ(m[0]) }); return o; }
// 낱말 단위로 견준다 → [{i1,i2,j1,j2}] (앞 글 i1..i2가 뒤 글 j1..j2로)
function rcDiff(A, B) {
  let s = 0, n = A.length, m = B.length;
  while (s < n && s < m && A[s].k === B[s].k) s++;
  while (n > s && m > s && A[n - 1].k === B[m - 1].k) { n--; m--; }
  const w = m - s + 1, L = new Uint16Array((n - s + 1) * w), out = [];
  for (let i = n - s - 1; i >= 0; i--) for (let j = m - s - 1; j >= 0; j--) L[i * w + j] = A[s + i].k === B[s + j].k ? L[(i + 1) * w + j + 1] + 1 : Math.max(L[(i + 1) * w + j], L[i * w + j + 1]);
  let i = 0, j = 0, cur = null;
  while (i < n - s || j < m - s) {
    if (i < n - s && j < m - s && A[s + i].k === B[s + j].k) { cur = null; i++; j++; continue; }
    if (!cur) { cur = { i1: s + i, i2: s + i, j1: s + j, j2: s + j }; out.push(cur); }
    if (j >= m - s || (i < n - s && L[(i + 1) * w + j] >= L[i * w + j + 1])) cur.i2 = s + ++i; else cur.j2 = s + ++j;
  }
  return out;
}
const rcEnd = k => /[.?!]["')\]」』]*$/.test(k);
// 한 덩이(문단·발문·선지·보기)의 바뀐 곳. 사이에 남은 말이 짧으면 한 곳으로 묶는다(토막토막 갈리지 않게)
function rcEdits(base, prop) {
  const A = rcWords(base), B = rcWords(prop), D = rcDiff(A, B), out = [];
  const len = (x, y) => { let c = 0; for (let k = x; k < y; k++) c += A[k].k.length; return c; };
  // 문장이 절반 넘게 바뀌었으면 그 문장 안의 바뀐 곳은 하나로
  const sent = []; let no = 0; for (const w of A) { sent.push(no); if (rcEnd(w.k)) no++; }
  const chg = {}, all = {}; A.forEach((w, k) => { all[sent[k]] = (all[sent[k]] || 0) + w.k.length; });
  for (const d of D) for (let k = d.i1; k < d.i2; k++) chg[sent[k]] = (chg[sent[k]] || 0) + A[k].k.length;
  for (const d of D) {
    const p = out[out.length - 1];
    if (p) {
      const same = d.i1 > 0 && sent[p.i2 > p.i1 ? p.i2 - 1 : Math.min(p.i2, A.length - 1)] === sent[Math.min(d.i1, A.length - 1)], gap = len(p.i2, d.i1);
      if (same && (gap <= 7 && d.i1 - p.i2 <= 2 || chg[sent[d.i1 - 1]] / all[sent[d.i1 - 1]] > .5)) { p.i2 = d.i2; p.j2 = d.j2; continue; }
    }
    out.push({ ...d });
  }
  const curly = /[‘’“”]/.test(base) && !/['"]/.test(base);
  const fix = t => curly ? t.replace(/(^|[\s(<\[「『])'/g, '$1‘').replace(/'/g, '’').replace(/(^|[\s(<\[「『‘])"/g, '$1“').replace(/"/g, '”') : t;
  return out.map(d => {
    let a, b, x, y;
    if (d.i2 > d.i1 && d.j2 > d.j1) { a = A[d.i1].a; b = A[d.i2 - 1].b; x = B[d.j1].a; y = B[d.j2 - 1].b; }
    else if (d.i1 > 0) { a = A[d.i1 - 1].b; b = d.i2 > d.i1 ? A[d.i2 - 1].b : a; x = B[d.j1 - 1].b; y = d.j2 > d.j1 ? B[d.j2 - 1].b : x; }   // 넣기·빼기는 앞 빈칸까지
    else { a = 0; b = d.i2 < A.length ? A[d.i2].a : base.length; x = 0; y = d.j2 < B.length ? B[d.j2].a : prop.length; if (d.i2 === d.i1) b = a; if (d.j2 === d.j1) y = x; }
    return { a, b, from: base.slice(a, b), to: fix(prop.slice(x, y)) };
  }).filter(e => rcQ(e.from) !== rcQ(e.to));
}
// 글을 덩이로: 지문은 문단, 문항은 발문 / 보기 등 발문과 선지 사이 / 선지 하나씩
function rcParas(t) { const o = []; let at = 0; for (const raw of t.split('\n')) { const s = raw.trim(); if (s) { const a = at + raw.indexOf(s); o.push({ k: 'p' + o.length, a, b: a + s.length }); } at += raw.length + 1; } return o; }
function rcItems(t) {
  const o = []; let at = 0, no = 0, cur = null;
  for (const raw of t.split('\n')) {
    const s = raw.trim(), a = at + raw.indexOf(s), b = a + s.length; at += raw.length + 1; if (!s) continue;
    if (/^\[(해설|정답)\]/.test(s)) break;   // 제안본 끝에 해설을 붙이는 검토자가 있다
    const st = /^\**\s*(\d{1,2})\s*[.．]\s/.exec(s), ch = /^([①-⑤])/.exec(s);
    if (st) { no = +st[1]; cur = null; o.push({ k: no + '|s', item: no, what: '발문', a, b }); }
    else if (ch) { cur = null; o.push({ k: no + '|' + ch[1], item: no, what: ch[1], a, b }); }
    else if (cur) cur.b = b;
    else o.push(cur = { k: no + '|b' + o.filter(u => u.k.startsWith(no + '|b')).length, item: no, what: '<보기>', a, b });
  }
  return o;
}
function rcUnits(f, base, prop) {
  let U = (f === 'p' ? rcParas : rcItems)(base), V = (f === 'p' ? rcParas : rcItems)(prop);
  if (f === 'p' && U.length !== V.length && U.length && V.length) {   // 문단 수가 달라졌으면 지문 전체를 한 덩이로
    U = [{ k: 'p0', a: U[0].a, b: U[U.length - 1].b }]; V = [{ k: 'p0', a: V[0].a, b: V[V.length - 1].b }];
  }
  const by = {}; for (const v of V) if (!by[v.k]) by[v.k] = v;
  if (f === 'p') { let sub = '', no = 0; for (const u of U) { const g = /^\(([가-하])\)$/.exec(base.slice(u.a, u.b)); if (g) { sub = `(${g[1]}) `; no = 0; u.name = sub.trim(); } else u.name = `${sub}${++no}문단`; } }
  const seen = {}; let miss = V.filter(v => !U.some(u => u.k === v.k)).length;
  const units = U.map(u => {
    const v = seen[u.k] ? null : by[u.k]; seen[u.k] = 1; if (!v) miss++;
    const t = base.slice(u.a, u.b);
    return { f, item: u.item || 0, what: u.what || '', name: u.name || '', a: u.a, b: u.b, text: t, edits: v ? rcEdits(t, prop.slice(v.a, v.b)) : [] };
  });
  return { units, miss };
}
const rcAns = t => { const o = {}; for (const m of String(t || '').matchAll(/(\d{1,2})\s*번?\s*[:：(\s]\s*([①-⑤])/g)) o[m[1]] = m[2]; return o; };

// ── 지금 칸의 글에서 그 자리 찾기 ─────────────────────────────
const rcRx = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
// 덩이마다: 바뀌지 않은 말은 그대로, 바뀌는 곳은 '앞말|뒷말'로 맞춰 본다 → 어느 것이 이미 바뀌었는지까지 정확히 안다
function rcFind(D, texts) {
  for (const u of D.units) {
    const cur = texts[u.f], E = u.edits; let at = 0, src = '^[ \\t]*(';
    if (!u.rx) { for (const e of E) { src += rcRx(u.text.slice(at, e.a)) + `(${rcRx(e.from)}|${rcRx(e.to)})`; at = e.b; } u.rx = new RegExp(src + rcRx(u.text.slice(at)) + ')[ \\t]*$', 'md'); }
    const m = u.rx.exec(cur); u.map = null;
    if (m) {
      u.map = { a: m.indices[1][0], b: m.indices[1][1] };
      E.forEach((e, i) => { const [a, b] = m.indices[i + 2]; e.at = { a, b }; e.s = m[i + 2] === e.to ? 'done' : 'todo'; });
      continue;
    }
    // 사용자가 그 덩이를 손으로 고쳤으면 앞뒤 말로 하나씩 찾는다(한 곳뿐일 때만)
    E.forEach((e, i) => {
      const p = i ? E[i - 1].b : 0, n = i + 1 < E.length ? E[i + 1].a : u.text.length; e.at = null; e.s = 'none';
      const pre = w => u.text.slice(Math.max(p, e.a - w), e.a), post = w => u.text.slice(e.b, Math.min(n, e.b + w));
      const T = [[e.from, 'todo'], [e.to, 'done']].sort((x, y) => y[0].length - x[0].length);   // 긴 말부터('에너지라고'를 '에너지라'로 잘못 보지 않게)
      for (const [x, y] of [[pre(14), post(14)], [pre(7), post(7)], [pre(12), ''], ['', post(12)], ['', '']]) {
        for (const [t, st] of T) {
          if (x && y ? x.length + y.length < 6 : t.trim().length < (x || y ? 2 : 8)) continue;
          const k = pvAll(cur, x + t + y); if (k.length === 1) { e.at = { a: k[0] + x.length, b: k[0] + x.length + t.length }; e.s = st; break; }
        }
        if (e.at) break;
      }
    });
  }
  const A = rcAns(texts.a); for (const e of D.ans) { e.s = A[e.item] === e.to ? 'done' : A[e.item] === e.from ? 'todo' : 'none'; e.at = null; }
}
// 검토한 글의 자리 → 지금 칸의 자리
function rcMap(D, f, a, b, texts) {
  const u = D.units.find(x => x.f === f && a >= x.a && a < x.b); if (!u) return null;
  b = Math.min(b, u.b);
  if (!u.map) { const s = u.text.slice(a - u.a, b - u.a), k = pvAll(texts[f], s); return k.length === 1 ? { f, a: k[0], b: k[0] + s.length } : null; }
  const go = (x, end) => {
    let d = u.map.a;
    for (const e of u.edits) {
      if (x < e.a || (x === e.a && (end || e.b > e.a))) break;
      if (x < e.b) return e.s === 'todo' ? e.at.a + x - e.a : end ? e.at.b : e.at.a;
      d = e.at.b - e.b;
    }
    return d + x;
  };
  const x = go(a - u.a, false), y = go(b - u.a, true); return y > x ? { f, a: x, b: y } : null;
}

// ── 검토 결과 → 칸 ───────────────────────────────────────────
const RC_G = [['must', '필수 수정', '필수'], ['should', '정교화 제안', '제안'], ['line', '문장 단위·미세 수정', '문장'], ['more', '그 밖에 제안본에서 바뀐 곳', '그 밖']];
const rcStrip = t => rcNL(t).replace(/===\s*수정 제안본 시작\s*===[\s\S]*?(===\s*수정 제안본 끝\s*===|$)/, '');
// r: { k:'p'|'i', review, passage, items, answers, prop, propA } — passage·items는 '검토한 그 판'
function rcBuild(r) {
  const P = rcNL(r.passage), I = rcNL(r.items), prop = rcNL(r.prop), f = r.k, D = { k: f, cards: [], units: [], ans: [], miss: 0, hasProp: !!prop.trim() };
  const other = f === 'p' ? 'i' : 'p', src = { p: P, i: I };
  const x = rcUnits(f, src[f], D.hasProp ? prop : src[f]); D.units = x.units; D.miss = x.miss;
  D.units.push(...rcUnits(other, src[other], src[other]).units);   // 다른 쪽은 자리 표시만
  let id = 0; const E = [];
  for (const u of D.units) for (const e of u.edits) { e.id = id++; e.u = u; e.f = u.f; E.push(e); }
  if (f === 'i' && r.propA) { const a = rcAns(r.answers), b = rcAns(r.propA); for (const n in a) if (b[n] && b[n] !== a[n]) { const e = { id: id++, f: 'a', item: +n, from: a[n], to: b[n], ans: true }; D.ans.push(e); } }
  // 지적 읽기(두 단 검토 화면과 같은 방법)
  const M = pvModel(pvJoin(P, I)); M.n = rvNorm(M.text, false); M.ns = rvNorm(M.text, true);
  for (const s of rvSections(rcStrip(r.review).trim())) {
    const kd = rvSecKind(s.title); if (!kd) continue;
    for (const e of rvEntries(s.lines, kd)) {
      if (e.intro || (/^(해당\s*)?없음|^(결함|문제)\s*없음/.test(String(e.head).replace(/\*/g, '').trim()) && !(e.body || []).some(z => z.trim()))) continue;
      D.cards.push(rvCard(kd, e));
    }
  }
  const unitAt = w => D.units.find(u => u.f === w.k && w.a >= u.a && w.a < u.b);
  for (const c of D.cards) {
    let loc = c.loc + ' ' + c.labels.join(' '), hint = rvLocate(loc, M);
    if (!hint.ranges.length && !hint.blocks.length && c.rest) { loc = c.rest.slice(0, 400); hint = rvLocate(loc, M); }   // '[세트 전체] 3번 선지 ① …'
    const H = [...hint.ranges, ...hint.blocks.map(b => ({ a: b.a, b: b.b }))], Q = [];
    for (const { q, strict } of c.quotes) { const z = rvFind(M, q, H, strict); if (z && !Q.some(v => v.a === z.a && v.b === z.b)) Q.push({ a: z.a, b: z.b }); }
    const cut = z => { const w = pvSplit(P, z), v = pvSplit(P, { a: z.b, b: z.b }); return { f: w.k, a: w.a, b: v.k === w.k ? v.a : w.b }; };
    c.q = Q.map(cut); c.h = H.map(cut); c.edits = [];
    c.sec = [...c.q, ...c.h].map(z => {   // 가리킨 자리를 품은 문장(지문)·덩이(문항)
      const u = unitAt({ k: z.f, a: z.a }); if (!u) return null; if (z.f === 'i') return { f: 'i', a: u.a, b: u.b };
      const ss = rvSents({ text: src.p }, { a: u.a, b: u.b }).filter(v => v.a < z.b && v.b > z.a); return ss.length ? { f: 'p', a: ss[0].a, b: ss[ss.length - 1].b } : null;
    }).filter(Boolean);
  }
  // 옮긴 글: 뺀 말이 다른 곳에 넣은 말로 다시 나오면 한쪽만 바꿀 때 글이 빠지거나 겹치므로 늘 함께 바꾼다
  const runs = t => { const w = rcWords(t).map(x => x.k), o = []; for (let i = 0; i + 4 <= w.length; i++) o.push(w.slice(i, i + 4).join(' ')); return o; };
  const R = E.map(e => ({ e, f: runs(e.from), t: new Set(runs(e.to)) })), mate = new Map(E.map(e => [e, new Set([e])]));
  for (const x of R) for (const y of R) if (x.e !== y.e && x.f.some(k => y.t.has(k) && !x.t.has(k))) { const g = new Set([...mate.get(x.e), ...mate.get(y.e)]); for (const e of g) mate.set(e, g); }
  // 바뀐 곳을 지적에 나눠 준다: 인용한 구절과 겹치는 것 → 없으면 가리킨 문장·선지 안의 것
  const pos = e => ({ a: e.u.a + e.a, b: e.u.a + e.b }), hit = (e, z) => { const p = pos(e); return z.f === e.f && p.a <= z.b && p.b >= z.a && (p.a < z.b || p.a === p.b) && (p.b > z.a || p.a === p.b); };
  const got = new Set(), add = (c, e) => { if (!c.edits.includes(e)) c.edits.push(e); got.add(e); };
  for (const c of D.cards) for (const e of E) if (c.q.some(z => hit(e, z)) || (f === 'i' && c.h.some(z => z.f === 'i' && hit(e, z)))) add(c, e);
  for (const c of D.cards) if (!c.edits.length) for (const e of E) if (c.sec.some(z => hit(e, z))) add(c, e);
  const rank = { must: 0, should: 1, line: 2 };
  for (const e of E) if (!got.has(e)) { const c = D.cards.filter(v => v.sec.some(z => hit(e, z))).sort((p, q) => rank[p.sev] - rank[q.sev])[0]; if (c) add(c, e); }
  for (const c of D.cards) for (const e of [...c.edits]) for (const v of mate.get(e)) if (v !== e) { add(c, v); c.move = true; }
  // 정답이 바뀌는 문항은 일부만 바꾸면 답이 어긋난다: 그 문항의 바뀐 곳과 정답을 함께
  for (const a of D.ans) for (const c of D.cards) if (c.edits.some(e => e.u && e.u.item === a.item)) { for (const e of E) if (e.u.item === a.item) add(c, e); add(c, a); }
  // 어느 지적과도 이어지지 않은 곳
  const left = {};
  for (const e of [...E, ...D.ans]) if (!got.has(e)) { const key = e.ans || (e.u.item && D.ans.some(a => a.item === e.u.item)) ? 'n' + (e.item || e.u.item) : mate.get(e).size > 1 ? 'm' + Math.min(...[...mate.get(e)].map(v => v.id)) : e.u.item ? e.u.item + e.u.what : 'p' + D.units.indexOf(e.u) + '|' + rvSents({ text: src.p }, e.u).findIndex(s => s.b >= pos(e).a); (left[key] = left[key] || []).push(e); }
  for (const k in left) { const u = (left[k].find(e => e.u) || {}).u; D.cards.push({ sev: 'more', loc: '', labels: [], rest: '', fields: [], cat: [RV_OTHER], q: [], h: [], sec: [], edits: left[k], unit: u, item: left[k][0].item || (u && u.item), move: k[0] === 'm' }); }
  // 문장 단위 점검이 위의 지적과 같은 곳이면 접어 둔다
  for (const c of D.cards) {
    c.edits.sort((p, q) => p.id - q.id);
    if (c.sev === 'line') c.dup = c.edits.length ? D.cards.some(v => rank[v.sev] < 2 && c.edits.every(e => v.edits.includes(e))) : D.cards.some(v => rank[v.sev] < 2 && c.sec.length && c.sec.every(z => v.sec.some(y => y.f === z.f && y.a <= z.a && y.b >= z.b)));
  }
  const n = {}; for (const c of D.cards) { n[c.sev] = (n[c.sev] || 0) + 1; c.name = RC_G.find(g => g[0] === c.sev)[2] + ' ' + n[c.sev]; }
  // 보기·발문이 다른 칸에서 함께 바뀌면 알려 준다
  for (const c of D.cards) {
    const items = new Set(c.edits.filter(e => e.u && e.u.item).map(e => e.u.item)); c.also = [];
    for (const no of items) for (const w of ['<보기>', '발문']) { const o = E.filter(e => e.u.item === no && e.u.what === w); if (o.length && !o.some(e => c.edits.includes(e))) { const v = D.cards.find(z => !z.dup && o.some(e => z.edits.includes(e))); if (v) c.also.push(`${no}번 ${w}도 함께 바뀌는 제안입니다 — ‘${v.name}’ 칸과 같이 보세요`); } }
  }
  return D;
}
function rcState(c) {
  const n = { todo: 0, done: 0, none: 0 }; for (const e of c.edits) n[e.s]++;
  return !c.edits.length ? (c.q.length || c.h.length ? 'look' : 'whole') : n.todo ? 'todo' : n.done ? 'done' : 'none';
}
// 칸이 가리키는 곳(지금 칸의 글 기준). put: 미리보기로 바꿔 보일 말
function rcSpots(D, c, texts, mode) {
  const o = [], base = c.sev === 'must' ? 'must' : 'hl';
  for (const e of c.edits) if (e.at) {
    const put = mode === 'pv' && e.s === 'todo' ? e.to : mode === 'un' && e.s === 'done' ? e.from : null;
    if (put === null && e.at.a === e.at.b) continue;
    o.push({ f: e.f, a: e.at.a, b: e.at.b, put, cls: put === null ? (e.s === 'done' ? 'ok' : base) : mode === 'pv' ? 'ok' : 'must' });
  }
  if (mode === 'hl') for (const z of c.q.length ? c.q : o.length ? [] : c.h.length ? c.h : c.sec) {
    const m = rcMap(D, z.f, z.a, z.b, texts); if (!m) continue;
    // 이미 칠한 곳(바뀌는 말)을 뺀 나머지만 칠한다
    let parts = [m]; for (const s of o.filter(v => v.f === m.f)) parts = parts.flatMap(p => s.b <= p.a || s.a >= p.b ? [p] : [{ ...p, b: s.a }, { ...p, a: s.b }]).filter(p => p.b > p.a);
    for (const p of parts) if (texts[p.f].slice(p.a, p.b).trim()) o.push({ ...p, put: null, cls: base });
  }
  return o.sort((p, q) => p.f === q.f ? p.a - q.a || p.b - q.b : p.f < q.f ? 1 : -1);
}

// ── 화면 ────────────────────────────────────────────────────
const RC = { sets: {}, k: '', pin: -1, on: '', undo: null, timer: 0, t: 0 };
const rcTa = f => $(f === 'p' ? 'edPassage' : 'edItems');
const rcTexts = () => ({ p: $('edPassage').value, i: $('edItems').value, a: $('edAnswers').value });
// 창을 열 때: 서버가 준 검토 결과로 칸을 만든다. 만들 수 없으면 false(예전처럼 글로 보여 준다)
function rcOpen(r) {
  rcClear(); RC.sets = {}; RC.k = ''; RC.pin = -1;
  if (r.stage !== 'set') return;
  const b = r.base || r;   // 검토한 뒤 직접 고쳐 저장한 판이면 base = 검토한 그 판
  for (const k of ['p', 'i']) {
    const review = k === 'p' ? r.reviewP : r.reviewI; if (!review) continue;
    try {
      const D = rcBuild({ k, review, passage: b.passage, items: b.items, answers: b.answers, prop: k === 'p' ? b.proposalP : b.proposalI, propA: b.proposalA });
      if (D.cards.length) { D.review = review; D.from = r.base ? b.src : ''; RC.sets[k] = D; }
    } catch (e) { console.warn('검토 칸을 만들지 못함', e); }
  }
}
function rcHtml(k) {
  const D = RC.sets[k]; if (!D) return ''; rcFind(D, rcTexts());
  const secs = rvSections(rcStrip(D.review).trim()), top = secs.find(s => /최종\s*판정/.test(s.title)), say = top ? ((/총평\**\s*[:：]\**\s*(.+)/.exec(top.lines.join('\n')) || [])[1] || '') : '';
  const live = D.cards.filter(c => !c.dup), S0 = live.map(rcState), can = S0.filter(s => s === 'todo').length, done = S0.filter(s => s === 'done').length;
  let h = `<div class="px-sum"><b>필수 ${live.filter(c => c.sev === 'must').length}건</b> · 바꿀 수 있음 ${can}건${done ? ` · <span class="px-ok">✓ 변경됨 ${done}건</span>` : ''}</div>`;
  if (D.from) h += `<div class="px-note">${esc(D.from)}의 검토 결과입니다. 그 뒤에 고친 글은 아직 검토하지 않았습니다.</div>`;
  if (!D.hasProp) h += '<div class="px-note">이 검토 결과에는 수정 제안본이 없어 위치만 보여 줍니다.</div>';
  if (say) h += `<details class="px-raw rc-say"><summary>총평</summary><p>${inline(say)}</p></details>`;
  const li = (c, i) => {
    const st = rcState(c), types = c.fields.filter(f => rvFk(f.label) === 'type').map(f => f.lines.join(' ')).join(' ').trim();
    const why = c.fields.filter(f => rvFk(f.label) === 'why'), how = c.fields.filter(f => rvFk(f.label) === 'how'), etc = c.fields.filter(f => ['etc', 'where'].includes(rvFk(f.label)));
    const place = c.sev === 'more' ? (c.item ? `${c.item}번 ${[...new Set(c.edits.filter(e => e.u).map(e => e.u.what))].join('·')}` : [...new Set(c.edits.map(e => e.u.name))].join('·')) : (c.loc || '전체').replace(/\s*[/:]?\s*(?:(?:“[^”]*”|"[^"]*"|「[^」]*」|‘[^’]*’)\s*[,/·]?\s*)+/g, ' ').replace(/번째 문장/g, '문장').trim() || c.loc;
    const btn = st === 'todo' ? `<button class="btn btn-xs btn-navy px-ap" data-rcgo="${i}" title="대면 고친 모습을 미리 보고, 누르면 칸에 넣습니다(Ctrl+Z로 되돌리기)">변경</button>`
      : st === 'done' ? `<button class="btn btn-xs btn-ghost" data-rcun="${i}" title="대면 되돌린 모습을 미리 보고, 누르면 원래 글로 되돌립니다">되돌리기</button><span class="px-ok">✓ 변경됨</span>`
        : `<span class="px-no" title="${st === 'none' ? '그 자리의 글이 바뀌어 자동으로 바꿀 수 없습니다' : '제안본에 바뀐 곳이 없어 자동으로 바꿀 수 없습니다'}">${st === 'none' ? '찾지 못함' : '직접 고치기'}</span>`;
    const tag = e => e.ans ? `${e.item}번 정답` : e.u.item ? `${e.u.item}번 ${e.u.what}` : e.u.name, many = new Set(c.edits.map(tag)).size > 1;
    const diff = c.edits.map((e, n) => `<div class="px-d${n > 3 && c.edits.length > 5 ? ' rc-x' : ''}">${many && (!n || tag(c.edits[n - 1]) !== tag(e)) ? `<span class="rc-ans">${esc(tag(e))}</span> ` : ''}${e.from.trim() ? `<del>${esc(e.from.trim())}</del>` : '<i class="px-self">(넣기)</i>'}<span class="px-arrow">→</span>${e.to.trim() ? `<ins>${esc(e.to.trim())}</ins>` : '<i class="px-self">삭제</i>'}</div>`).join('') + (c.edits.length > 5 ? `<div class="px-y rc-n">외 ${c.edits.length - 4}곳 — 칸을 누르면 모두 보입니다</div>` : '');
    const body = (c.rest ? `<p>${inline(c.rest)}</p>` : '') + why.map(f => rvMd(f.lines)).join('') + (how.length ? `<div class="rc-how"><b>수정 방향</b>${how.map(f => rvMd(f.lines)).join('')}</div>` : '') + etc.map(f => `<div class="rc-how">${f.label ? `<b>${inline(f.label)}</b>` : ''}${rvMd(f.lines)}</div>`).join('');
    return `<li class="px-item rc-item ${c.sev === 'must' ? 'must' : 'should'}${st === 'done' ? ' done' : ''}${RC.pin === i ? ' pin' : ''}" data-rc="${i}" tabindex="0"><div class="px-h"><span class="px-k">${c.name}</span><span class="px-w" title="${esc(place)}">${esc(place.replace(/\*\*/g, ''))}</span>${btn}</div>`
      + (types ? `<div class="rc-type">${inline(types)}</div>` : '') + diff + (c.move ? ['다른 곳으로 옮기는 글이 있어 뺀 곳과 넣은 곳을 함께 바꿉니다', ...c.also] : c.also).map(t => `<div class="rc-also">${esc(t)}</div>`).join('') + (body ? `<div class="px-y rc-b">${body}</div>` : '') + '</li>';
  };
  for (const [g, name] of RC_G) {
    const L = D.cards.map((c, i) => [c, i]).filter(([c]) => c.sev === g), a = L.filter(([c]) => !c.dup), d = L.filter(([c]) => c.dup);
    if (a.length) h += `<div class="rc-g">${name} <b>${a.length}</b></div><ol class="px-list">${a.map(x => li(...x)).join('')}</ol>`;
    if (d.length) h += `<details class="px-raw rc-dup"><summary>위와 같은 곳을 짚은 문장 단위 지적 ${d.length}건</summary><ol class="px-list">${d.map(x => li(...x)).join('')}</ol></details>`;
  }
  if (D.miss) h += '<div class="px-note">제안본은 문항이나 선지의 개수가 달라 일부는 칸으로 나누지 못했습니다. 전체를 바꾸려면 [제안본 불러오기]를 쓰세요.</div>';
  return h + `<details class="px-raw rc-full"><summary>검토 결과 전문(점검표 포함)</summary><div class="wrap">${md(rcStrip(D.review))}</div></details>`;
}
function rcRender(keep) {
  const b = $('edFbBody'), D = RC.sets[ED.fbCur]; if (!D) return;
  const top = b.scrollTop, open = keep ? [...b.querySelectorAll('details')].map(d => d.open) : [];
  rcClear(); if (RC.k !== ED.fbCur) { RC.k = ED.fbCur; RC.pin = -1; }
  b.innerHTML = rcHtml(ED.fbCur);
  if (keep) { const ds = b.querySelectorAll('details'); if (ds.length === open.length) ds.forEach((d, i) => { d.open = open[i]; }); }
  b.scrollTop = keep ? top : 0;
}
// 글 상자에는 색을 칠할 수 없어 같은 모양의 막을 덮는다(여러 곳을 한꺼번에)
function rcPaint(spots) {
  const offs = [], firsts = [];
  for (const f of ['p', 'i']) {
    const L = spots.filter(s => s.f === f), ta = rcTa(f); if (!L.length || ta.closest('.ed-col').hidden) continue;
    const v = ta.value, d = pvLayer(ta); let h = '', at = 0;
    for (const s of L) { if (s.a < at) continue; const t = s.put === null ? v.slice(s.a, s.b) : s.put; h += esc(v.slice(at, s.a)) + `<mark class="pv ${s.cls}${t ? '' : ' gone'}">${esc(t) || '삭제'}</mark>`; at = s.b; }
    d.innerHTML = h + esc(v.slice(at)) + '\n';
    ta.parentElement.append(d); d.scrollTop = ta.scrollTop;
    const follow = () => { d.scrollTop = ta.scrollTop; }; ta.addEventListener('scroll', follow);
    firsts.push({ d, ta, els: [...d.querySelectorAll('mark')] });
    offs.push(() => { ta.removeEventListener('scroll', follow); d.remove(); });
  }
  return { firsts, off: () => offs.forEach(x => x()) };
}
function rcClear() { clearTimeout(RC.timer); const u = RC.undo; RC.undo = null; RC.on = ''; if (u) u(); }
function rcShow(i, mode, now) {
  const key = i + '|' + mode; if (RC.on === key) return;
  rcClear(); const D = RC.sets[RC.k], c = D && D.cards[i]; if (!c) return; RC.on = key;
  const texts = rcTexts(); rcFind(D, texts); let spots = rcSpots(D, c, texts, mode); if (!spots.length) return;
  const g = rcPaint(spots); RC.undo = g.off;
  // 스쳐 지나갈 때 글이 튀지 않게, 잠깐 머물면 그 자리로 옮긴다. 이미 하나라도 보이면 그대로 둔다
  RC.timer = setTimeout(() => {
    for (const { d, ta, els } of g.firsts) {
      const b = d.getBoundingClientRect(); if (els.some(e => { const r = e.getBoundingClientRect(); return r.top >= b.top + 10 && r.bottom <= b.bottom - 10; })) continue;
      pvScroll(d, els[0], true); ta.scrollTop = d.scrollTop;
    }
  }, now ? 0 : 140);
}
function rcRest() { if (RC.pin >= 0) rcShow(RC.pin, 'hl'); else if (RC.on) rcClear(); }   // 고정한 칸이 있으면 그 색으로 돌아간다
function rcPin(i) {
  RC.pin = RC.pin === i ? -1 : i;
  $('edFbBody').querySelectorAll('.rc-item').forEach(e => e.classList.toggle('pin', +e.dataset.rc === RC.pin));
  if (RC.pin >= 0) { RC.on = ''; rcShow(i, 'hl', true); }
}
function rcApply(i, undo) {
  const D = RC.sets[RC.k], c = D && D.cards[i]; if (!c) return;
  rcClear(); const texts = rcTexts(); rcFind(D, texts);
  const want = undo ? 'done' : 'todo', L = c.edits.filter(e => e.s === want); if (!L.length) { toast('그 자리를 칸에서 찾지 못했습니다.'); rcRender(true); return; }
  for (const f of ['p', 'i']) {
    const E = L.filter(e => e.f === f).sort((p, q) => p.at.a - q.at.a); if (!E.length) continue;
    const ta = rcTa(f), v = ta.value, a = E[0].at.a, b = E[E.length - 1].at.b; let s = '', at = a;   // 한 번에 바꿔야 Ctrl+Z 한 번에 돌아온다
    for (const e of E) { s += v.slice(at, e.at.a) + (undo ? e.from : e.to); at = e.at.b; }
    rcPut(ta, a, b, s);
  }
  const an = L.filter(e => e.ans);
  if (an.length) { const ta = $('edAnswers'); let v = ta.value; for (const e of an) v = v.replace(new RegExp(`(^|\\D)(${e.item}\\s*번?\\s*[:：(\\s]\\s*)[①-⑤]`), (m, x, y) => x + y + (undo ? e.from : e.to)); rcPut(ta, 0, ta.value.length, v); toast(`정답도 함께 바꿨습니다: ${an.map(e => `${e.item}번 ${undo ? e.to : e.from} → ${undo ? e.from : e.to}`).join(', ')}`); }
  clearTimeout(RC.t); rcRender(true); rcRest();
}
function rcPut(ta, a, b, s) {
  const top = ta.scrollTop; RC.mute = true; ta.focus({ preventScroll: true }); ta.setSelectionRange(a, b);
  if (!document.execCommand(s ? 'insertText' : 'delete', false, s)) { ta.setRangeText(s, a, b, 'end'); ta.dispatchEvent(new Event('input')); }
  ta.scrollTop = top; RC.mute = false;
}
document.addEventListener('mouseover', e => {
  const t = e.target instanceof Element ? e.target : null, li = t && t.closest('.rc-item'); if (!li) { if (RC.on && RC.on !== RC.pin + '|hl') rcRest(); return; }
  rcShow(+li.dataset.rc, t.closest('[data-rcgo]') ? 'pv' : t.closest('[data-rcun]') ? 'un' : 'hl');
});
document.documentElement.addEventListener('mouseleave', () => rcRest());
document.addEventListener('focusin', e => {
  const t = e.target instanceof Element ? e.target : null, li = t && t.closest('.rc-item');
  if (li && t.matches(':focus-visible')) rcShow(+li.dataset.rc, t.closest('[data-rcgo]') ? 'pv' : t.closest('[data-rcun]') ? 'un' : 'hl');
});
document.addEventListener('click', e => {
  const t = e.target instanceof Element ? e.target : null, li = t && t.closest('.rc-item'); if (!li) return;
  const b = t.closest('[data-rcgo], [data-rcun]'), i = +li.dataset.rc;
  if (b) { rcApply(i, b.dataset.rcun !== undefined); return; }
  if (t.closest('a, summary') || String(getSelection())) return;   // 글을 끌어 고르는 중이면 그대로
  rcPin(i);
});
document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target instanceof Element && e.target.matches('.rc-item')) { e.preventDefault(); rcPin(+e.target.dataset.rc); } });
// 글 칸을 누르거나 고치면 막을 걷는다(막이 커서를 가리지 않게). 고치면 칸의 상태도 다시 맞춘다
document.addEventListener('pointerdown', e => { if (RC.pin >= 0 && e.target instanceof Element && e.target.matches('#edPassage, #edItems')) { RC.pin = -1; rcClear(); $('edFbBody').querySelectorAll('.rc-item.pin').forEach(x => x.classList.remove('pin')); } });
document.addEventListener('input', e => {
  if (RC.mute || !(e.target instanceof Element) || !e.target.matches('#edPassage, #edItems, #edAnswers') || !RC.sets[ED.fbCur]) return;
  rcClear(); RC.pin = -1; clearTimeout(RC.t); RC.t = setTimeout(() => rcRender(true), 200);
});
