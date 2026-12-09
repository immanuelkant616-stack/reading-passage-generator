'use strict';
// 독서 지문 제작기 화면 — server.ps1(localhost)에 1.5초마다 상태를 묻고 그린다.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const last = a => (a && a.length ? a[a.length - 1] : 0);

const api = {
  async get(path) {
    const r = await fetch(path, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || ('오류 ' + r.status));
    return j;
  },
  async post(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Dokseo': '1' }, body: JSON.stringify(body || {}) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || ('오류 ' + r.status));
    return j;
  },
};

const S = {
  job: null, newMode: false, tab: 'view', sv: 0, pv: 0, iv: 0, sdSeg: 'd',
  last: null, runJob: null, wasRunning: false,
  cache: {}, inputsFor: null, jobsKey: '', fails: 0, polling: false,
};

// ── 글 모양 ────────────────────────────────────────────────
function inline(s) {
  let h = esc(s);
  h = h.replace(/([ⓐ-ⓩ㉠-㉯])&lt;(.+?)&gt;/g, '$1<u>$2</u>');
  h = h.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  h = h.replace(/`([^`]+)`/g, '<code>$1</code>');
  h = h.replace(/<code>(APPROVE|ACCEPT|PASS)<\/code>/g, '<span class="st-approve">$1</span>').replace(/<code>(REVISE|REJECT|FAIL)<\/code>/g, '<span class="st-revise">$1</span>');
  h = h.replace(/\[(\/?[A-Z])\]/g, '<b class="mk">[$1]</b>');
  h = h.replace(/\[3점\]/g, '<b>[3점]</b>').replace(/&lt;보\s*기&gt;/g, '<b>&lt;보기&gt;</b>');
  return h;
}

// 에이전트 출력(마크다운) → HTML
function md(src) {
  const text = String(src || '').replace(/\r\n/g, '\n').trim();
  if (!text) return '';
  if (/^\([^\n]*\)$/.test(text)) return `<div class="placeholder">${esc(text)}</div>`;
  const L = text.split('\n'); const out = []; let i = 0;
  const isTable = l => /^\s*\|/.test(l);
  const isSep = l => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);
  const isHr = l => /^\s*(-{3,}|\*{3,}|_{3,}|─{3,})\s*$/.test(l);
  const isHead = l => /^#{1,6}\s/.test(l);
  const isLi = l => /^(\s*)([-*•]|\d+[.)])\s+/.test(l);
  const cells = l => { let s = l.trim(); if (s.startsWith('|')) s = s.slice(1); if (s.endsWith('|')) s = s.slice(0, -1); return s.split('|').map(c => c.trim()); };
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,6})\s+(.*)$/))) { const n = m[1].length, tag = 'h' + Math.min(n + 1, 5); out.push(`<${tag} class="md-h${n}">${inline(m[2])}</${tag}>`); i++; continue; }
    if (isHr(l)) { out.push('<hr>'); i++; continue; }
    if (isTable(l)) {
      const rows = []; while (i < L.length && isTable(L[i])) { rows.push(L[i]); i++; }
      let h = '<table>'; let head = true;
      rows.forEach((r, k) => {
        if (isSep(r)) return;
        const tag = head && k === 0 && rows[1] && isSep(rows[1]) ? 'th' : 'td';
        h += '<tr>' + cells(r).map(c => `<${tag}>${inline(c)}</${tag}>`).join('') + '</tr>';
        head = false;
      });
      out.push(h + '</table>'); continue;
    }
    if ((m = l.match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/))) {
      const ind = Math.min(4, Math.floor(m[1].replace(/\t/g, '  ').length / 2));
      const bul = /^\d/.test(m[2]) ? esc(m[2]) : '•';
      out.push(`<div class="li" style="--ind:${ind}"><span class="bul">${bul}</span>${inline(m[3])}</div>`); i++; continue;
    }
    const para = [];
    while (i < L.length && L[i].trim() && !isHead(L[i]) && !isTable(L[i]) && !isHr(L[i]) && !isLi(L[i])) { para.push(inline(L[i].trim())); i++; }
    out.push(`<p>${para.join('<br>')}</p>`);
  }
  return out.join('\n');
}

// 지문과문항.md → 시험지 모양
function paper(src) {
  const lines = String(src || '').replace(/\r\n/g, '\n').split('\n');
  let h = '', sec = 'head', inBogi = false, inBrk = false;
  const closeBogi = () => { if (inBogi) { h += '</div>'; inBogi = false; } };
  const closeBrk = () => { if (inBrk) { h += '</div>'; inBrk = false; } };
  const openBrk = k => { closeBrk(); h += `<div class="brk"><span class="brk-k">[${k}]</span>`; inBrk = true; };
  for (const raw of lines) {
    let t = raw.trim(); if (!t) continue;
    if (/^[■□]/.test(t)) { h += `<div class="badge${t[0] === '■' ? ' final' : ''}">${inline(t.slice(1).trim())}</div>`; continue; }
    if (t === '[지문]') { closeBogi(); closeBrk(); sec = 'passage'; h += '<div class="sec">[지문]</div>'; continue; }
    if (t === '[문항]') { closeBogi(); closeBrk(); sec = 'items'; h += '<div class="sec items">[문항]</div>'; continue; }
    if (/^\[정답\]/.test(t) || sec === 'answer') { closeBogi(); closeBrk(); sec = 'answer'; h += `<div class="answer">${inline(t)}</div>`; continue; }
    if (sec === 'items') {
      if (/^<\s*보\s*기\s*>$/.test(t)) { closeBogi(); h += '<div class="bogi">'; inBogi = true; continue; }
      if (/^[①-⑤]/.test(t)) { closeBogi(); h += `<p class="choice">${inline(t)}</p>`; continue; }
      if (/^\d{1,2}\.\s/.test(t)) { closeBogi(); h += `<p class="stem">${inline(t)}</p>`; continue; }
      h += `<p class="itext">${inline(t)}</p>`; continue;
    }
    if (/^\((가|나|다|라)\)$/.test(t)) { closeBrk(); h += `<p class="sub">${esc(t)}</p>`; continue; }
    const open = t.match(/^\[([A-Z])\]\s*/);
    if (open) { openBrk(open[1]); t = t.slice(open[0].length); }
    const close = t.match(/\s*\[\/([A-Z])\]$/);
    if (close) t = t.slice(0, t.length - close[0].length);
    if (t) h += `<p class="${sec === 'passage' ? 'para' : 'itext'}">${inline(t)}</p>`;
    if (close) closeBrk();
  }
  closeBogi(); closeBrk();
  return h;
}

function emptyPaper(title, body) { return `<div class="empty"><b class="ttl">${esc(title)}</b>${body}</div>`; }
const NEW_HTML = emptyPaper('새 지문', '① 소재와 ③ 샘플(필요하면 ② 필수 요구 사항)을 넣고 <b>[▶ 시작]</b>을 누르세요.<br>지문이 나오면 여기에 시험지처럼 지문과 문항만 정리되어 보입니다.<br><br>지난 작업은 위쪽 ‘작업’ 목록에서 다시 열 수 있고,<br>결과 폴더에 작업마다 폴더 하나로 모두 저장되어 있습니다.');

// 내용이 바뀐 칸만 다시 그린다(읽던 위치 유지)
function setPane(el, key, html, ver) {
  const c = S.cache[el.id];
  if (c && c.key === key) return;
  const sc = el.closest('.pane') || el;
  const keep = c && c.ver === ver ? sc.scrollTop : 0;
  el.innerHTML = html;
  sc.scrollTop = keep;
  S.cache[el.id] = { key, ver };
}

// ── 그리기 ─────────────────────────────────────────────────
const STEPS = [['구조설계', '구조 설계'], ['구조검토', '구조 검토'], ['집필', '지문 집필'], ['검토', '지문 검토'], ['문항제작', '문항 제작'], ['블라인드풀이', '블라인드 풀이'], ['문항검토', '문항 검토'], ['최종검토', '최종 검토'], ['완료', '완료']];
// 상태.txt의 단계 이름 → 진행 표시줄 칸 번호
const PHASE_STEP = { '구조설계': 0, '구조설계분석': 0, '샘플분석': 1, '구조검토': 1, '집필': 2, '검토': 3, '문항제작': 4, '블라인드풀이': 5, '문항검토': 6, '최종검토': 7 };
const STRUCT_PHASES = ['구조설계', '구조설계분석', '샘플분석', '구조검토'];

function frVerdict(t) { const m = /Status\W{0,8}(PASS|FLAG)/i.exec(t || ''); return m ? (m[1].toUpperCase() === 'PASS' ? '통과' : '확인 필요') : ''; }

function renderSteps(js) {
  let cur = -1;
  const allDone = js && js.final && js.frOk && !js.running;
  if (js && !allDone) {
    cur = js.phase in PHASE_STEP ? PHASE_STEP[js.phase] : -1;
    if (cur < 0) cur = typeof js.resume === 'number' ? js.resume : (js.pApproved ? 4 : 0);
  }
  const run = js && js.running;
  const subs = js ? [
    js.svs.length ? 'v' + ((js.phase === '구조설계' || js.phase === '구조설계분석') && run ? js.cur : last(js.svs)) : (js.sLegacy ? '생략' : ''),
    js.sApproved ? '수용' : js.sLegacy ? '생략' : ((js.phase === '구조검토' || js.phase === '샘플분석') && run ? 'v' + js.cur : ''),
    js.pvs.length ? 'v' + (js.phase === '집필' && run ? js.cur : last(js.pvs)) : '',
    js.pApproved ? '승인' : (js.phase === '검토' && run ? 'v' + js.cur : ''),
    js.ivs.length ? 'v' + (js.phase === '문항제작' && run ? js.cur : last(js.ivs)) : '',
    js.phase === '블라인드풀이' && run ? 'v' + js.cur : '',
    js.final ? '승인' : (js.phase === '문항검토' && run ? 'v' + js.cur : ''),
    js.phase === '최종검토' && run ? 'v' + js.cur : (js.frOk && js.frs.length ? frVerdict(js.fr) : (js.final ? '대기' : '')),
    '',
  ] : ['', '', '', '', '', '', '', '', ''];
  $('steps').innerHTML = STEPS.map((s, i) => {
    const done = allDone || (cur >= 0 && i < cur);
    const now = i === cur;
    const cls = done ? 'done' : now ? ('now ' + (js.running ? 'run' : 'paused')) : '';
    return `<li class="${cls}"><span class="chip"><span class="d">${done ? '✓' : i + 1}</span>${s[1]}${subs[i] ? `<small>${esc(subs[i])}</small>` : ''}</span></li>`;
  }).join('');
}

function renderLive(js) {
  const live = $('live');
  let kind = 'idle', text = '새 지문 — 소재와 샘플을 넣고 [시작]을 누르세요.', time = '';
  if (js) {
    kind = js.statusKind; text = js.statusText; time = js.elapsed ? '경과 ' + js.elapsed : '';
    if (kind === 'done') text = '완료 — ' + text.replace(/^멈춤 — /, '');
    if (js.stopRequested) text += ' · 정지 예약됨';
  }
  live.className = 'live ' + kind;
  if ($('liveText').textContent !== text) { $('liveText').textContent = text; live.title = text; }
  $('liveTime').textContent = time;
  document.title = js && js.running ? `● ${js.statusText.replace(/…$/, '')} — 독서 지문 제작기` : '독서 지문 제작기';
}

function renderButtons(js) {
  const run = !!(js && js.running);
  $('btnExport').disabled = !(js && js.canExport);
  $('btnExport').title = js && js.canExport ? '지문·문항을 OMEGA 독서 문제지 양식의 한글 파일로 만듭니다' : '문항까지 나오면 한글 파일로 추출할 수 있습니다';
  $('btnStart').disabled = run;
  $('btnCont').disabled = run || !js;
  $('btnStop').disabled = !run;
  $('btnStop').classList.toggle('armed', run && js.stopRequested);
  $('stopLabel').textContent = run && js.stopRequested ? '즉시 정지' : '정지';
}

function fillVer(sel, vers, want) {
  const key = vers.join(',');
  if (sel.dataset.key !== key) {
    sel.innerHTML = '<option value="0"></option>' + vers.map(v => `<option value="${v}">v${v}</option>`).join('');
    sel.dataset.key = key;
  }
  sel.options[0].textContent = vers.length ? `최신 (v${last(vers)})` : '없음';
  sel.value = String(vers.includes(want) ? want : 0);
  sel.disabled = !vers.length;
}

function tabTitle(id, html) { const el = $(id); if (el.innerHTML !== html) el.innerHTML = html; }

function render(js) {
  S.last = js;
  renderSteps(js); renderLive(js); renderButtons(js);
  const ok = '<span class="ok">✓</span>';
  if (!js) {
    tabTitle('tabView', '지문·문항'); tabTitle('tabSd', '구조 설계'); tabTitle('tabPw', '지문 제작'); tabTitle('tabPr', '지문 검토'); tabTitle('tabIw', '문항 제작'); tabTitle('tabIr', '문항 검토'); tabTitle('tabFr', '최종 검토');
    fillVer($('svSel'), [], 0); fillVer($('pvSel'), [], 0); fillVer($('ivSel'), [], 0);
    $('sdVerdict').textContent = '';
    setPane($('paper'), 'new', NEW_HTML, 'new');
    renderEditBar(null);
    for (const id of ['bodySd', 'bodyPw', 'bodyPr', 'bodyIw', 'bodyIr', 'bodyFr']) setPane($(id), 'new', '<div class="wrap"><div class="placeholder">(새 지문을 시작하면 여기에 차례로 나타납니다.<br>위쪽 버튼으로 지침은 미리 고쳐 둘 수 있습니다)</div></div>', 'new');
    setPane($('logText'), 'new', '', 'new');
    return;
  }
  fillVer($('svSel'), js.svs, S.sv); fillVer($('pvSel'), js.pvs, S.pv); fillVer($('ivSel'), js.ivs, S.iv);
  tabTitle('tabView', js.final && js.frOk ? '✓ 최종 지문·문항' : js.final ? '최종 지문·문항' : '지문·문항');
  tabTitle('tabSd', '구조 설계' + (js.sv ? ' v' + js.sv : '') + (js.sApproved && js.sv === last(js.svs) ? ok : ''));
  tabTitle('tabPw', '지문 제작' + (js.pv ? ' v' + js.pv : '') + (js.pApproved && js.pv === last(js.pvs) ? ok : ''));
  tabTitle('tabPr', '지문 검토' + (js.pv ? ' v' + js.pv : ''));
  tabTitle('tabIw', '문항 제작' + (js.iv ? ' v' + js.iv : '') + (js.final && js.iv === last(js.ivs) ? ok : ''));
  tabTitle('tabIr', '문항 검토' + (js.iv ? ' v' + js.iv : ''));
  tabTitle('tabFr', '최종 검토' + (js.frs.length ? ' v' + last(js.frs) : '') + (js.frOk && js.frs.length ? ok : ''));
  renderEditBar(js);

  const ver = js.job;
  const inStruct = js.running && (STRUCT_PHASES.includes(js.phase) || js.phase === '준비');
  const viewHtml = js.view && js.view.trim() ? paper(js.view)
    : inStruct ? emptyPaper('지문 구조를 짜는 중입니다…', '구조 설계자가 소재 자료를 탐색해 지문 구조를 짜고,<br>지문 제작자가 샘플 구조와 사실 관계를 기준으로 수용·거부합니다.<br>과정은 위쪽 ‘구조 설계’ 탭에서 볼 수 있습니다.')
    : emptyPaper(js.running ? '지문 v1을 쓰는 중입니다…' : '아직 지문이 없습니다', js.running ? '지문이 나오면 여기에 시험지처럼 정리되어 보입니다.<br>쓰는 과정은 위쪽 탭에서 볼 수 있습니다.' : '[이어서 하기]를 누르면 계속합니다.');
  setPane($('paper'), js.view + '|' + js.running + '|' + inStruct, viewHtml, ver);
  const vm = /Status\W{0,8}(ACCEPT|REJECT)/i.exec(js.sr || '');
  const sdV = $('sdVerdict'); const vt = vm ? vm[1].toUpperCase() : '';
  if (sdV.textContent !== vt) { sdV.textContent = vt; sdV.className = 'seg-v ' + (vt === 'ACCEPT' ? 'acc' : vt === 'REJECT' ? 'rej' : ''); }
  const sdSrc = S.sdSeg === 'r' ? js.sr : S.sdSeg === 'a' ? js.sa : js.sd;
  setPane($('bodySd'), S.sdSeg + '|' + sdSrc, `<div class="wrap">${md(sdSrc)}</div>`, ver + ':s' + js.sv + S.sdSeg);
  setPane($('bodyPw'), js.pw, `<div class="wrap">${md(js.pw)}</div>`, ver + ':p' + js.pv);
  setPane($('bodyPr'), js.pr, `<div class="wrap">${md(js.pr)}</div>`, ver + ':p' + js.pv);
  setPane($('bodyIw'), js.iw, `<div class="wrap">${md(js.iw)}</div>`, ver + ':i' + js.iv);
  const irHtml = md(js.ir) + (js.solve ? `<div class="sep">블라인드 풀이 — 출제자의 정답·해설을 보지 않은 풀이자의 결과</div>${md(js.solve)}` : '');
  setPane($('bodyIr'), js.ir + '|' + js.solve, `<div class="wrap">${irHtml}</div>`, ver + ':i' + js.iv);
  const frHtml = md(js.fr) + (js.userEdits && js.userEdits.trim() ? `<div class="sep">사용자 직접 수정 내역 — 제작자는 유지하고, 검토자는 포함해서 검토합니다</div>${md(js.userEdits)}` : '');
  setPane($('bodyFr'), js.fr + '|' + js.userEdits, `<div class="wrap">${frHtml}</div>`, ver + ':f' + last(js.frs));
  const log = $('logText'), box = $('paneLog');
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  if (log.textContent !== js.log) { log.textContent = js.log || '(아직 기록이 없습니다)'; if (atBottom || S.tab !== 'log') box.scrollTop = box.scrollHeight; }
}

function renderJobs(jobs) {
  const key = (S.newMode ? 'N' : '') + '|' + S.job + '|' + jobs.map(j => j.name + ':' + j.status).join('/');
  if (key === S.jobsKey) return;
  S.jobsKey = key;
  let o = (S.newMode || !jobs.length) ? '<option value="">＋ 새 지문 (입력 중)</option>' : '';
  for (const j of jobs) {
    const mark = j.status === '진행 중' ? '● ' : j.status === '완료' ? '✓ ' : '';
    o += `<option value="${esc(j.name)}">${mark}${esc(j.label)} — ${esc(j.status)}</option>`;
  }
  const sel = $('jobSel'); sel.innerHTML = o; sel.value = S.newMode ? '' : (S.job || '');
}

// ── 상태 묻기 ──────────────────────────────────────────────
async function poll() {
  if (S.polling) return;
  S.polling = true;
  try {
    const q = S.newMode ? '' : (S.job || '__latest__');
    const st = await api.get(`/api/state?job=${encodeURIComponent(q)}&sv=${S.sv}&pv=${S.pv}&iv=${S.iv}`);
    S.fails = 0; $('banner').hidden = true;
    const js = st.job;
    if (js) {
      if (S.job !== js.job) { S.job = js.job; S.cache = {}; }
      if (S.inputsFor !== S.job) await loadInputs(S.job);
      if (S.runJob === js.job && S.wasRunning && !js.running) {
        if (!S.editing) { chime(); toast(js.final && js.frOk ? '모든 단계가 끝났습니다. 최종 지문·문항과 최종 검토를 확인하세요.' : '작업이 멈췄습니다. ' + js.statusText); }
      }
      S.runJob = js.job; S.wasRunning = js.running;
      watchExport(js);
    } else if (!S.newMode) { S.newMode = true; S.job = null; S.runJob = null; S.wasRunning = false; }
    renderJobs(st.jobs);
    render(js || null);
  } catch (e) {
    if (++S.fails >= 3) $('banner').hidden = false;
  } finally { S.polling = false; }
}

async function loadInputs(job) {
  try {
    const r = await api.get('/api/inputs?job=' + encodeURIComponent(job));
    $('topic').value = r.topic || ''; $('sample').value = r.sample || ''; $('optType').value = String(r.type || 0);
    $('req').value = r.req || ''; S.reqSaved = r.req || ''; reqBadge();
  } catch (e) { /* 입력 파일이 없으면 그대로 둔다 */ }
  S.inputsFor = job;
}

function payload() {
  return { topic: $('topic').value, req: $('req').value, sample: $('sample').value, type: +$('optType').value, model: $('optModel').value, effort: $('optEffort').value, maxRounds: +$('optMax').value || 0 };
}

function selectTab(t) {
  S.tab = t;
  const map = { view: 'paneView', sd: 'paneSd', pw: 'panePw', pr: 'panePr', iw: 'paneIw', ir: 'paneIr', fr: 'paneFr', log: 'paneLog' };
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('on', p.id === map[t]));
  // 버전 고르기는 지금 탭에 맞는 것만 보인다
  document.querySelectorAll('.ver[data-for]').forEach(v => { v.hidden = !v.dataset.for.split(' ').includes(t); });
  if (t === 'log') { const b = $('paneLog'); b.scrollTop = b.scrollHeight; }
}

function resetView() { S.sv = 0; S.pv = 0; S.iv = 0; S.cache = {}; selectTab('view'); }

function enterNewMode() {
  S.newMode = true; S.job = null; S.inputsFor = null; S.runJob = null; S.wasRunning = false;
  $('topic').value = ''; $('sample').value = ''; $('req').value = ''; S.reqSaved = ''; reqBadge(); $('optType').value = '0';
  resetView(); S.jobsKey = ''; render(null); poll();
  $('topic').focus();
}

// ── 작은 창들 ──────────────────────────────────────────────
let toastTimer = 0;
function toast(msg, ms = 3600) {
  const t = $('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}

function ask(title, msg, buttons) {
  return new Promise(resolve => {
    $('modalTitle').textContent = title; $('modalMsg').textContent = msg;
    const box = $('modalBtns'); box.innerHTML = '';
    const done = v => { $('modal').hidden = true; document.removeEventListener('keydown', onKey); resolve(v); };
    const onKey = e => { if (e.key === 'Escape') done(undefined); };
    buttons.forEach(b => {
      const el = document.createElement('button');
      el.className = 'btn ' + (b.cls || 'btn-line'); el.textContent = b.t;
      el.onclick = () => done(b.v); box.appendChild(el);
    });
    document.addEventListener('keydown', onKey);
    $('modal').hidden = false; box.lastChild.focus();
  });
}

function chime() {
  try {
    const a = new (window.AudioContext || window.webkitAudioContext)(); const t = a.currentTime;
    [[660, 0], [880, 0.16]].forEach(([f, d]) => {
      const o = a.createOscillator(), g = a.createGain(); o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t + d); g.gain.exponentialRampToValueAtTime(0.18, t + d + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.5);
      o.connect(g).connect(a.destination); o.start(t + d); o.stop(t + d + 0.55);
    });
  } catch (e) { }
}

async function guard(fn) { try { await fn(); } catch (e) { toast(e.message || String(e)); } }

// ── 버튼 ───────────────────────────────────────────────────
$('btnStart').onclick = () => guard(async () => {
  if (!$('topic').value.trim()) { toast('① 소재를 먼저 입력해 주세요.'); $('topic').focus(); return; }
  if (!$('sample').value.trim()) {
    const ok = await ask('샘플 없이 시작할까요?', '③ 샘플이 비어 있습니다.\n샘플 없이 일반 기출 수준을 기준으로 시작할까요?', [{ t: '취소' }, { t: '샘플 없이 시작', v: true, cls: 'btn-navy' }]);
    if (!ok) { $('sample').focus(); return; }
  }
  const r = await api.post('/api/start', payload());
  S.newMode = false; S.job = r.job; S.inputsFor = r.job; S.runJob = r.job; S.wasRunning = true; S.jobsKey = ''; S.reqSaved = $('req').value; reqBadge();
  resetView(); toast('시작했습니다. 결과 폴더: ' + r.job); poll();
});

$('btnCont').onclick = () => guard(async () => {
  if (!S.job) { toast('이어서 할 작업이 없습니다. 먼저 [시작]을 눌러 주세요.'); return; }
  let r = await api.post('/api/continue', { ...payload(), job: S.job });
  let reopen = '';
  if (r.choose) {
    reopen = await ask('필수 요구 사항 적용 범위', r.choose, [{ t: '취소' }, { t: '문항만 수정', v: 'items', cls: 'btn-line' }, { t: '지문부터 다시', v: 'passage', cls: 'btn-navy' }]);
    if (!reopen) return;
    r = await api.post('/api/continue', { ...payload(), job: S.job, reopen });
  }
  if (r.confirm) {
    const ok = await ask('이어서 하기', r.confirm, [{ t: '취소' }, { t: '한 번 더 다듬기', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
    r = await api.post('/api/continue', { ...payload(), job: S.job, force: true });
  }
  if (reopen === 'passage') toast('지문 승인을 풀었습니다 — 지문 검토자가 최근 지문을 필수 요구 사항으로 다시 검토한 뒤 수정하고, 승인되면 문항을 다시 만듭니다.');
  else if ($('req').value.trim() !== (S.reqSaved || '').trim()) toast('필수 요구 사항을 반영합니다 — 검토자가 최근 판을 다시 검토해 수정 지시를 내립니다.');
  S.reqSaved = $('req').value; reqBadge();
  S.runJob = S.job; S.wasRunning = true; resetView(); poll();
});

$('btnStop').onclick = () => guard(async () => {
  const js = S.last; if (!js || !js.running) return;
  if (!js.stopRequested) {
    await api.post('/api/stop', { job: S.job });
    toast('정지를 예약했습니다. 지금 단계가 끝나면 멈춥니다. 바로 멈추려면 한 번 더 누르세요.');
  } else {
    const ok = await ask('즉시 정지', '지금 진행 중인 단계를 바로 끊습니다.\n그 단계의 결과는 저장되지 않고, 나중에 [이어서 하기]로 그 단계부터 다시 할 수 있습니다.', [{ t: '취소' }, { t: '즉시 정지', v: true, cls: 'btn-danger' }]);
    if (!ok) return;
    await api.post('/api/stop', { job: S.job, now: true });
  }
  poll();
});

$('btnNew').onclick = () => guard(async () => {
  const js = S.last;
  if (S.newMode) {
    if (($('topic').value.trim() || $('req').value.trim() || $('sample').value.trim())) {
      const ok = await ask('새 지문', '입력 칸을 모두 비울까요?', [{ t: '취소' }, { t: '비우기', v: true, cls: 'btn-navy' }]);
      if (!ok) return;
    }
    enterNewMode(); return;
  }
  if (js && js.running) {
    const v = await ask('새 지문', `지금 작업이 아직 진행 중입니다.\n\n• 멈추고 새 지문: 지금 작업을 바로 멈춥니다. 나중에 [이어서 하기]로 계속할 수 있습니다.\n• 계속 두고 새 지문: 지금 작업은 뒤에서 계속 돌고, 화면만 새 지문으로 바뀝니다.\n\n어느 쪽이든 지금 작업은 결과 폴더의 ‘${S.job}’ 폴더에 그대로 남습니다.`,
      [{ t: '취소' }, { t: '계속 두고 새 지문', v: 'keep', cls: 'btn-line' }, { t: '멈추고 새 지문', v: 'stop', cls: 'btn-danger' }]);
    if (!v) return;
    if (v === 'stop') await api.post('/api/stop', { job: S.job, now: true });
  } else if (S.job) {
    const ok = await ask('새 지문', `지금 작업은 결과 폴더의 ‘${S.job}’ 폴더 하나에 지문·문항·검토 의견·진행 기록까지 모두 저장되어 있습니다.\n\n입력 칸과 화면을 비우고 새 지문을 준비할까요?\n(지난 작업은 위쪽 ‘작업’ 목록에서 언제든 다시 열 수 있습니다)`,
      [{ t: '취소' }, { t: '새 지문 준비', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  enterNewMode();
  toast('새 지문을 준비했습니다. ① 소재와 ③ 샘플을 넣고 [시작]을 누르세요.');
});

$('btnFolder').onclick = () => guard(() => api.post('/api/open', { job: S.job || '' }));

$('jobSel').onchange = e => {
  const v = e.target.value;
  if (!v) return;
  S.newMode = false; S.job = v; S.inputsFor = null; S.runJob = null; S.wasRunning = false; S.jobsKey = '';
  resetView(); poll();
};

document.querySelectorAll('.tab').forEach(b => { b.onclick = () => selectTab(b.dataset.tab); });
$('svSel').onchange = e => { S.sv = +e.target.value; poll(); };
$('pvSel').onchange = e => { S.pv = +e.target.value; poll(); };
document.querySelectorAll('#sdSeg [data-seg]').forEach(b => {
  b.onclick = () => {
    S.sdSeg = b.dataset.seg;
    document.querySelectorAll('#sdSeg [data-seg]').forEach(x => x.classList.toggle('on', x === b));
    if (S.last) render(S.last);
  };
});
$('ivSel').onchange = e => { S.iv = +e.target.value; poll(); };

document.querySelectorAll('[data-paste]').forEach(b => {
  b.onclick = () => guard(async () => {
    const r = await api.get('/api/clipboard');
    if (!r.text) { toast('클립보드가 비어 있습니다.'); return; }
    const ta = $(b.dataset.paste); ta.value = r.text; ta.focus(); ta.scrollTop = 0; reqBadge();
  });
});
document.querySelectorAll('[data-clear]').forEach(b => { b.onclick = () => { const ta = $(b.dataset.clear); ta.value = ''; ta.focus(); reqBadge(); }; });

// 필수 요구 사항: 작업에 저장된 것과 다르면 표시(이어서 하기를 눌러야 반영됨)
function reqBadge() { const b = $('reqBadge'); if (b) b.hidden = S.newMode || !S.job || $('req').value.trim() === (S.reqSaved || '').trim(); }
$('req').addEventListener('input', reqBadge);

// 모델·노력·최대 회차는 다음에 열어도 그대로
for (const id of ['optModel', 'optEffort', 'optMax']) {
  const saved = localStorage.getItem('dokseo.' + id);
  if (saved !== null) $(id).value = saved;
  $(id).addEventListener('change', () => localStorage.setItem('dokseo.' + id, $(id).value));
}

// ── 직접 수정 ──────────────────────────────────────────────
const ED_STAGE = { passage: '지문 단계', items: '문항 단계', final: '최종본' };
function renderEditBar(js) {
  const b = $('btnEdit'), fr = $('btnFinalReview'), note = $('vbNote');
  const st = js && js.editStage;
  b.disabled = !st || S.editing;
  b.textContent = st && js.running ? '✎ 일시 정지하고 직접 수정' : '✎ 직접 수정';
  b.title = !st ? '지문 v1이 나온 뒤부터 직접 고칠 수 있습니다' : st === 'final' && !js.running ? '최종본을 자유롭게 고칩니다(정지 없음). 고친 뒤 [최종 검토 요청]을 누르면 최종 검토만 다시 합니다.' : '진행 중이면 일시 정지하고, 저장하면 고친 내용까지 포함해 검토를 이어 갑니다.';
  fr.hidden = !(js && js.final && !js.running);
  fr.textContent = js && js.final && !js.frOk ? '최종 검토 요청' : '최종 검토 다시';
  fr.classList.toggle('btn-navy', !!(js && js.final && !js.frOk)); fr.classList.toggle('btn-line', !(js && js.final && !js.frOk));
  const t = !js ? '' : js.editPaused ? '일시 정지 — 직접 수정 중' : js.final && !js.frOk && !js.running ? '최종본이 바뀌었습니다 — 최종 검토 전' : '';
  if (note.textContent !== t) note.textContent = t;
  note.className = 'vb-note' + (t ? ' warn' : '');
}

const ED = { stage: '', paused: false, orig: '' };
const edValue = () => [$('edPassage').value, $('edItems').value, $('edAnswers').value].join('\u0001');
function edDirty() { $('edDirty').hidden = edValue() === ED.orig; }
['edPassage', 'edItems', 'edAnswers'].forEach(id => $(id).addEventListener('input', edDirty));

$('btnEdit').onclick = () => guard(async () => {
  const js = S.last; if (!js || !js.editStage) return;
  if (js.running && js.editStage !== 'final' || js.running && js.phase === '최종검토') {
    const what = js.statusText.replace(/…$/, '');
    const ok = await ask('직접 수정', `지금 진행 중인 단계(${what})를 일시 정지하고 직접 고칩니다.\n\n• 지금 돌고 있던 단계의 결과는 저장되지 않습니다.\n• 저장하면 고친 내용까지 포함해 검토부터 다시 이어 갑니다.\n• 취소하면 멈췄던 단계부터 그대로 다시 진행합니다.`, [{ t: '취소' }, { t: '일시 정지하고 고치기', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  S.editing = true; S.wasRunning = false; renderEditBar(js);
  let r;
  try { r = await api.post('/api/edit/begin', { job: S.job }); } catch (e) { S.editing = false; renderEditBar(S.last); throw e; }
  ED.stage = r.stage; ED.paused = r.paused;
  $('edPassage').value = r.passage || ''; $('edItems').value = r.items || ''; $('edAnswers').value = r.answers || '';
  const hasItems = r.stage !== 'passage' && (r.items || r.stage === 'final');
  $('edColI').hidden = !hasItems;
  $('edTitle').textContent = `직접 수정 — ${ED_STAGE[r.stage]}`;
  $('edSub').textContent = `불러온 판: ${r.src}${r.paused ? ' · 진행을 일시 정지했습니다' : ''}`;
  const final = r.stage === 'final';
  $('edHint').innerHTML = final
    ? '모든 단계가 끝난 최종본입니다. 자유롭게 고치고 [저장만] 하거나, [저장하고 최종 검토]로 최종 검토만 다시 할 수 있습니다.<br>고친 내용은 ‘최종 검토’ 탭 아래 ‘사용자 직접 수정 내역’에 남고, 최종 검토자는 이를 되돌리지 않습니다.'
    : r.stage === 'passage'
      ? '저장하면 새 지문 판(사용자 직접 수정)이 되고, 지문 검토자가 고친 내용까지 포함해 검토합니다. 이후 집필자는 고친 내용을 유지합니다.'
      : '저장하면 새 문항 판(사용자 직접 수정)이 되고, 블라인드 풀이·문항 검토를 고친 내용까지 포함해 다시 합니다. 지문을 고치면 승인된 지문이 바뀝니다.';
  $('edSave').textContent = final ? '저장하고 최종 검토' : '저장하고 검토 이어 가기';
  $('edSaveOnly').hidden = ED.paused && !final;
  $('edSaveOnly').textContent = final ? '저장만' : '저장만 (멈춘 채로)';
  ED.orig = edValue(); edDirty();
  $('edModal').hidden = false; $('edPassage').focus(); $('edPassage').scrollTop = 0;
});

async function edClose(cancel) {
  if (cancel && edValue() !== ED.orig) {
    const ok = await ask('직접 수정 취소', '고친 내용을 버리고 닫을까요?', [{ t: '계속 고치기' }, { t: '버리고 닫기', v: true, cls: 'btn-danger' }]);
    if (!ok) return;
  }
  $('edModal').hidden = true; S.editing = false;
  if (cancel) {
    const r = await api.post('/api/edit/cancel', { ...payload(), job: S.job });
    if (r.resumed) { S.runJob = S.job; S.wasRunning = true; toast('수정을 취소했습니다. 멈췄던 단계부터 다시 진행합니다.'); }
  }
  poll();
}
async function edSave(review) {
  const r = await api.post('/api/edit/save', { ...payload(), job: S.job, stage: ED.stage, passage: $('edPassage').value, items: $('edItems').value, answers: $('edAnswers').value, review });
  $('edModal').hidden = true; S.editing = false;
  if (r.started) { S.runJob = S.job; S.wasRunning = true; S.pv = 0; S.iv = 0; }
  toast(r.msg || '저장했습니다.'); poll();
}
$('edCancel').onclick = () => guard(() => edClose(true));
$('edSave').onclick = () => guard(() => edSave(true));
$('edSaveOnly').onclick = () => guard(() => edSave(false));
$('edModal').addEventListener('keydown', e => {
  if (e.key === 'Escape') { e.preventDefault(); guard(() => edClose(true)); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); guard(() => edSave(ED.stage !== 'final')); }
});
$('btnFinalReview').onclick = () => guard(async () => {
  if (!S.job) return;
  await api.post('/api/final-review', { ...payload(), job: S.job });
  S.runJob = S.job; S.wasRunning = true; toast('최종 검토를 시작합니다. 구조·지문·문항 기준을 다시 적용하고 오타·비문까지 살핍니다.'); poll();
});

// ── 지침 수정 ──────────────────────────────────────────────
const G = { key: null, orig: '' };
const gDirty = () => G.key !== null && $('gmText').value !== G.orig;

async function loadGuideMeta() {
  try {
    const r = await api.get('/api/guides');
    for (const g of r.guides) document.querySelectorAll(`[data-meta="${g.key}"]`).forEach(el => { el.textContent = `${g.file} · ${g.modified} 수정`; });
  } catch (e) { }
}

async function openGuide(key) {
  const r = await api.get('/api/guide?key=' + encodeURIComponent(key));
  G.key = key; G.orig = r.text;
  $('gmTitle').textContent = r.title;
  $('gmSub').textContent = `${r.file} · 마지막 수정 ${r.modified}`;
  $('gmText').value = r.text; $('gmDirty').hidden = true; $('gmReset').disabled = !r.hasDefault;
  $('guideModal').hidden = false;
  const ta = $('gmText'); ta.focus(); ta.setSelectionRange(0, 0); ta.scrollTop = 0;
}

async function saveGuide() {
  if (G.key === null) return;
  const text = $('gmText').value;
  const r = await api.post('/api/guide', { key: G.key, text });
  G.orig = text; $('gmDirty').hidden = true;
  $('gmSub').textContent = `${r.file} · 마지막 수정 ${r.modified}`;
  const when = S.last && S.last.running ? ' 지금 진행 중인 단계가 끝난 뒤, 다음 단계부터 적용됩니다.' : ' 다음 실행부터 적용됩니다.';
  toast(r.warn ? '저장했습니다. 주의: ' + r.warn : '저장했습니다.' + when, r.warn ? 9000 : 4000);
  loadGuideMeta();
}

async function closeGuide() {
  if (gDirty()) {
    const v = await ask('지침 수정', '저장하지 않은 수정 내용이 있습니다.', [{ t: '계속 수정' }, { t: '저장하지 않고 닫기', v: 'discard', cls: 'btn-danger' }, { t: '저장하고 닫기', v: 'save', cls: 'btn-navy' }]);
    if (!v) return;
    if (v === 'save') await saveGuide();
  }
  $('guideModal').hidden = true; G.key = null;
}

$('gmText').addEventListener('input', () => { $('gmDirty').hidden = !gDirty(); });
$('gmSave').onclick = () => guard(saveGuide);
$('gmClose').onclick = () => guard(closeGuide);
$('gmReset').onclick = () => guard(async () => {
  const ok = await ask('기본값으로 되돌리기', '이 지침을 기본값(처음 설치된 판)으로 되돌립니다.\n지금 내용은 ‘지침백업’ 폴더에 보관됩니다.', [{ t: '취소' }, { t: '되돌리기', v: true, cls: 'btn-danger' }]);
  if (!ok) return;
  const r = await api.post('/api/guide-reset', { key: G.key });
  G.orig = r.text; $('gmText').value = r.text; $('gmDirty').hidden = true;
  $('gmSub').textContent = `${r.file} · 마지막 수정 ${r.modified}`;
  toast('기본값으로 되돌렸습니다.'); loadGuideMeta();
});
document.querySelectorAll('[data-guide]').forEach(b => { b.onclick = () => guard(() => openGuide(b.dataset.guide)); });
document.addEventListener('keydown', e => {
  if ($('guideModal').hidden || !$('modal').hidden) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); guard(saveGuide); }
  else if (e.key === 'Escape') { e.preventDefault(); guard(closeGuide); }
});
window.addEventListener('beforeunload', e => { if (gDirty()) { e.preventDefault(); e.returnValue = ''; } });

// ── 기출에서 고르기 ─────────────────────────────────────────
//   선택 열쇠: '<세트id>|P<묶음 번호>'(지문), '<세트id>|Q<문항 번호>'(문항). 담은 순서대로 GC.sel에 쌓인다.
const GC = { data: null, byId: {}, area: '', q: '', cur: null, sel: [] };
const EXAM_ORDER = { '06': 1, '09': 2, '11': 3, '예시': 4 };
const CIRC = '①②③④⑤';
const shortLabel = s => `${s.year} ${s.exam}`;
const gcSorted = () => (GC.data ? GC.data.sets.slice().sort((a, b) =>
  (b.year || '').localeCompare(a.year || '') || (EXAM_ORDER[b.mon] || 0) - (EXAM_ORDER[a.mon] || 0) || ['인문', '사회', '과학'].indexOf(a.area) - ['인문', '사회', '과학'].indexOf(b.area)) : []);
const gcHas = k => GC.sel.includes(k);
const gcSetKeys = s => [...s.groups.map((g, i) => `${s.id}|P${i}`), ...s.items.map(it => `${s.id}|Q${it.no}`)];
function gcToggle(keys, on) {
  for (const k of keys) {
    const i = GC.sel.indexOf(k);
    if (on && i < 0) GC.sel.push(k);
    if (!on && i >= 0) GC.sel.splice(i, 1);
  }
}
// 기본 틀 = 가장 먼저 담은 지문의 세트
function gcMainSet() { const k = GC.sel.find(x => /\|P\d+$/.test(x)); return k ? k.split('|')[0] : null; }

async function loadGichul(reload) {
  $('gcSub').textContent = reload ? '기출 폴더를 다시 읽는 중…' : '기출 목록을 불러오는 중…';
  $('gcList').innerHTML = '<div class="gc-empty">불러오는 중…</div>';
  try {
    if (reload) {
      const r = await api.post('/api/gichul-reload', { src: $('gcSrc').value.trim() });
      if (r.problems && r.problems.length) toast(`다시 읽었습니다. 확인할 곳 ${r.problems.length}개: ${r.problems.slice(0, 2).join(' / ')}`, 7000);
      else toast(`다시 읽었습니다. ${r.count}세트`);
    }
    const d = await api.get('/api/gichul');
    GC.data = d; GC.byId = Object.fromEntries(d.sets.map(s => [s.id, s]));
    GC.sel = GC.sel.filter(k => GC.byId[k.split('|')[0]]);
    if (!GC.cur || !GC.byId[GC.cur]) GC.cur = (gcSorted()[0] || {}).id || null;
    const by = {}; d.sets.forEach(s => { by[s.area] = (by[s.area] || 0) + 1; });
    const years = d.sets.map(s => s.year).filter(Boolean).sort();
    $('gcSub').textContent = `평가원 기출 ${d.count}세트 (${years[0] || ''}~${years[years.length - 1] || ''}학년도 · 인문 ${by['인문'] || 0} · 사회 ${by['사회'] || 0} · 과학 ${by['과학'] || 0})` + (d.warn ? ' · ⚠ ' + d.warn : '');
    $('gcSrc').value = d.src || '';
  } catch (e) {
    GC.data = GC.data || null;
    $('gcSub').textContent = '⚠ ' + (e.message || e);
    $('gcList').innerHTML = `<div class="gc-empty">기출 목록을 읽지 못했습니다.<br>아래 칸에 기출 폴더 경로를 넣고<br>[다시 읽기]를 누르세요.</div>`;
  }
  renderGc();
}

function renderGc() { renderGcList(); renderGcView(); renderGcBasket(); }

function renderGcList() {
  if (!GC.data) return;
  const toks = GC.q.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = s => (s._hay ||= `${s.year} ${s.exam} ${s.label} ${s.area} ${s.topic} ${s.numbers} ${s.groups.map(g => g.paras.join(' ')).join(' ')}`.toLowerCase());
  const list = gcSorted().filter(s => (!GC.area || s.area === GC.area) && toks.every(t => hay(s).includes(t)));
  let h = '', year = '';
  for (const s of list) {
    if (s.year !== year) { year = s.year; h += `<div class="gc-year">${esc(year)}학년도</div>`; }
    const np = s.groups.filter((g, i) => gcHas(`${s.id}|P${i}`)).length, nq = s.items.filter(it => gcHas(`${s.id}|Q${it.no}`)).length;
    const pk = np || nq ? `<span class="pk">${gcMainSet() === s.id ? '기본 틀 · ' : ''}${np ? '지문' + (s.groups.length > 1 && np < s.groups.length ? ` ${np}/${s.groups.length}` : '') : ''}${np && nq ? ' · ' : ''}${nq ? '문항 ' + nq : ''}</span>` : '';
    const kind = s.groups.filter(g => g.title).length > 1 ? s.groups.filter(g => g.title).map(g => g.title).join('') : '';
    h += `<button class="gc-item${s.id === GC.cur ? ' on' : ''}" data-id="${s.id}">
      <span class="l1"><span class="gc-tag a-${esc(s.area)}">${esc(s.area)}</span><b>${esc(s.exam)}</b><small>${esc(s.numbers)}번${kind ? ' · ' + esc(kind) : ''}</small></span>
      <span class="l2">${esc(s.topic)}</span>${pk}</button>`;
  }
  $('gcList').innerHTML = h || '<div class="gc-empty">맞는 기출이 없습니다.</div>';
  $('gcList').querySelectorAll('.gc-item').forEach(b => { b.onclick = () => { GC.cur = b.dataset.id; renderGcList(); renderGcView(true); }; });
}

function gcItemHtml(it) {
  let h = `<p class="stem">${esc(it.no)}. ${inline(it.stem)}</p>`;
  for (const l of it.lines) h += /^<\s*보\s*기\s*>$/.test(l) ? '<p class="ln bogi-k">&lt;보 기&gt;</p>' : `<p class="ln">${inline(l)}</p>`;
  it.options.forEach((o, k) => { h += `<p class="opt">${CIRC[k] || '·'} ${inline(o)}</p>`; });
  return h;
}

function renderGcView(top) {
  const box = $('gcView');
  const s = GC.byId[GC.cur];
  if (!s) { box.innerHTML = `<div class="gc-empty">${GC.data ? '왼쪽에서 기출을 고르세요.' : ''}</div>`; return; }
  const keep = top ? 0 : box.scrollTop;
  const main = gcMainSet() === s.id;
  const titled = s.groups.length > 1;
  const allOn = gcSetKeys(s).every(gcHas);
  let h = `<div class="gc-head"><span class="gc-tag a-${esc(s.area)}">${esc(s.area)}</span>
    <div><h4>${esc(s.label)} · ${esc(s.numbers)}번</h4><p>${esc(s.topic)} · ${titled ? s.groups.map(g => g.title || '머리').join('') + ' · ' : ''}${s.chars.toLocaleString()}자 · 문항 ${s.items.length}개</p></div>
    <div class="grow"></div>
    <button class="btn btn-sm btn-line" data-act="${allOn ? 'none' : 'all'}">${allOn ? '이 세트 모두 빼기' : '지문+문항 모두 담기'}</button></div>`;
  const pOn = s.groups.every((g, i) => gcHas(`${s.id}|P${i}`));
  h += `<div class="gc-sec">지문 <small>${titled ? '묶음마다 따로 담을 수 있습니다' : '클릭하면 담기/빼기'}</small>${titled ? `<div class="grow"></div><button class="btn btn-sm btn-ghost" data-act="${pOn ? 'pnone' : 'pall'}">${pOn ? '지문 모두 빼기' : '지문 모두 담기'}</button>` : ''}</div>`;
  s.groups.forEach((g, i) => {
    const k = `${s.id}|P${i}`;
    h += `<div class="gc-card gc-p${gcHas(k) ? ' on' : ''}" data-key="${esc(k)}"><span class="gc-ck">${gcHas(k) ? '✓' : ''}</span>
      <div class="gc-k">${esc(g.title || (titled ? '앞머리' : '지문'))} · ${g.paras.length}문단 · ${g.paras.join('').length.toLocaleString()}자${gcHas(k) && main ? '<span class="main">기본 틀</span>' : ''}</div>
      ${g.paras.map(p => `<p>${inline(p)}</p>`).join('')}</div>`;
  });
  h += `<div class="gc-sec">문항 <small>문항은 3단계 문항 제작부터 참고합니다</small></div>`;
  for (const it of s.items) {
    const k = `${s.id}|Q${it.no}`;
    h += `<div class="gc-card gc-q${gcHas(k) ? ' on' : ''}" data-key="${esc(k)}"><span class="gc-ck">${gcHas(k) ? '✓' : ''}</span>${gcItemHtml(it)}</div>`;
  }
  box.innerHTML = h; box.scrollTop = keep;
  box.querySelectorAll('.gc-card').forEach(c => { c.onclick = () => { gcToggle([c.dataset.key], !gcHas(c.dataset.key)); renderGc(); }; });
  box.querySelectorAll('[data-act]').forEach(b => {
    b.onclick = () => {
      const a = b.dataset.act;
      if (a === 'all' || a === 'none') gcToggle(gcSetKeys(s), a === 'all');
      else gcToggle(s.groups.map((g, i) => `${s.id}|P${i}`), a === 'pall');
      renderGc();
    };
  });
}

// 담은 것을 세트별로 묶어 보여 준다
function gcGroups() {
  const order = [];
  GC.sel.forEach(k => { const id = k.split('|')[0]; if (!order.includes(id) && GC.byId[id]) order.push(id); });
  return order.map(id => {
    const s = GC.byId[id];
    return { s, gi: s.groups.map((g, i) => i).filter(i => gcHas(`${id}|P${i}`)), items: s.items.filter(it => gcHas(`${id}|Q${it.no}`)) };
  });
}

function renderGcBasket() {
  const gs = gcGroups();
  const nP = gs.filter(g => g.gi.length).length, nQ = gs.reduce((a, g) => a + g.items.length, 0);
  $('gcApply').disabled = !GC.sel.length; $('gcClear').disabled = !GC.sel.length;
  if (!GC.sel.length) { $('gcBasket').innerHTML = '아직 담은 것이 없습니다.'; return; }
  const main = gcMainSet();
  let h = `<b>담은 것</b> 지문 ${nP} · 문항 ${nQ}`;
  for (const g of gs) {
    const part = g.gi.length ? '지문' + (g.s.groups.length > 1 && g.gi.length < g.s.groups.length ? ' ' + g.gi.map(i => g.s.groups[i].title).join('') : '') : '';
    const qs = g.items.length ? '문항 ' + g.items.map(it => it.no).join('·') : '';
    h += `<span class="gc-chip${g.s.id === main ? ' main' : ''}" title="${esc(g.s.topic)}">${g.s.id === main ? '기본 틀 · ' : ''}${esc(shortLabel(g.s))} ${esc(g.s.area)} — ${[part, qs].filter(Boolean).join(', ')}<button data-rm="${g.s.id}" title="이 세트에서 담은 것 빼기">×</button></span>`;
  }
  $('gcBasket').innerHTML = h;
  $('gcBasket').querySelectorAll('[data-rm]').forEach(b => { b.onclick = () => { gcToggle(gcSetKeys(GC.byId[b.dataset.rm]), false); renderGc(); }; });
}

// 샘플 칸에 넣을 글: 지문(담은 세트 순서, '■ 샘플 지문' 머리) → 문항('■ 샘플 문항' 머리, 'N. 발문' / <보기> / ①…)
function composeSample() {
  const gs = gcGroups(), out = [];
  for (const g of gs) {
    if (!g.gi.length) continue;
    const s = g.s, part = s.groups.length > 1 && g.gi.length < s.groups.length ? ' ' + g.gi.map(i => s.groups[i].title).join('') : '';
    out.push(`■ 샘플 지문 — ${s.label} ${s.area} 「${s.topic}」${part}`);
    for (const i of g.gi) { const gr = s.groups[i]; if (g.gi.length > 1 && gr.title) out.push(gr.title); out.push(...gr.paras); }
  }
  for (const g of gs) {
    if (!g.items.length) continue;
    const s = g.s;
    out.push(`■ 샘플 문항 — ${s.label} ${s.area} 「${s.topic}」 ${g.items.map(it => it.no).join('·')}번`);
    for (const it of g.items) {
      const L = [`${it.no}. ${it.stem}`, ...it.lines];
      it.options.forEach((o, k) => L.push(`${CIRC[k] || '·'} ${o}`));
      out.push(L.join('\n'));
    }
  }
  return out.join('\n\n');
}

async function applyGichul() {
  if (!GC.sel.length) return;
  const text = composeSample();
  const ta = $('sample');
  let mode = 'replace';
  if (ta.value.trim()) {
    mode = await ask('샘플 칸에 넣기', '샘플 칸에 이미 글이 있습니다.\n고른 기출로 바꿀까요, 뒤에 붙일까요?', [{ t: '취소' }, { t: '뒤에 붙이기', v: 'append', cls: 'btn-line' }, { t: '바꾸기', v: 'replace', cls: 'btn-navy' }]);
    if (!mode) return;
  }
  ta.value = mode === 'append' ? ta.value.replace(/\s+$/, '') + '\n\n' + text : text;
  ta.scrollTop = 0;
  // 기본 틀이 (가)·(나) 지문이면 지문 유형을 주제 통합형으로 맞춘다
  const main = gcGroups().find(g => g.gi.length);
  let note = '';
  if (main) {
    const two = main.gi.length > 1 && main.s.groups.filter((g, i) => main.gi.includes(i) && g.title).length > 1;
    if (two && $('optType').value !== '1') { $('optType').value = '1'; note = ' 기본 틀이 (가)·(나) 지문이라 지문 유형을 ‘주제 통합형’으로 바꿨습니다.'; }
    else if (!two && $('optType').value === '1') { $('optType').value = '0'; note = ' 기본 틀이 한 편짜리 지문이라 지문 유형을 ‘자동’으로 바꿨습니다.'; }
  }
  $('gcModal').hidden = true;
  const gs = gcGroups();
  toast(`샘플 칸에 넣었습니다 (지문 ${gs.filter(g => g.gi.length).length} · 문항 ${gs.reduce((a, g) => a + g.items.length, 0)}).${note}`, note ? 7000 : 4000);
}

$('btnGichul').onclick = () => guard(async () => {
  $('gcModal').hidden = false;
  if (!GC.data) await loadGichul(false); else renderGc();
  $('gcSearch').focus();
});
$('gcClose').onclick = () => { $('gcModal').hidden = true; };
$('gcApply').onclick = () => guard(applyGichul);
$('gcClear').onclick = () => { GC.sel = []; renderGc(); };
$('gcReload').onclick = () => guard(() => loadGichul(true));
$('gcSearch').addEventListener('input', e => { GC.q = e.target.value; renderGcList(); });
document.querySelectorAll('#gcAreas [data-area]').forEach(b => {
  b.onclick = () => {
    GC.area = b.dataset.area;
    document.querySelectorAll('#gcAreas [data-area]').forEach(x => x.classList.toggle('on', x === b));
    renderGcList();
  };
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('gcModal').hidden && $('modal').hidden) $('gcModal').hidden = true; });

// ── 한글 파일 추출 ─────────────────────────────────────────
const EX = { job: null, last: '' };
const DEFAULT_COVER = '2028학년도 OMEGA 모의고사 문제지 1회';

function renderExport(js) {
  const st = $('exStatus'), e = js && js.exp;
  const running = !!(e && e.state === 'running');
  $('exGo').disabled = running || !(js && js.canExport);
  $('exGo').textContent = e && e.state === 'done' ? '다시 추출' : '추출';
  ['exHwp', 'exPdf', 'exFolder'].forEach(id => { $(id).hidden = !(e && e.state === 'done'); });
  if (!e) { st.hidden = true; return; }
  st.hidden = false;
  if (running) { st.className = 'ex-status run'; st.innerHTML = `<span class="spin"></span>${esc(e.step || '추출하는 중')}…`; return; }
  if (e.state === 'done') {
    const name = String(e.hwp || '').split(/[\\/]/).pop();
    const w = (e.warnings || []).length ? `<ul>${e.warnings.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
    st.className = 'ex-status ok'; st.innerHTML = `<b>✓ ${esc(name)}</b>${esc(e.summary || '')}${w}`; return;
  }
  st.className = 'ex-status err'; st.innerHTML = `<b>추출하지 못했습니다</b>${esc(e.error || '알 수 없는 오류')}`;
}

// 추출이 끝나면 알린다(창을 닫아 두었어도)
function watchExport(js) {
  const e = js.exp, key = e ? e.state + '|' + (e.hwp || e.error || '') : '';
  if (EX.job === js.job && EX.last.startsWith('running') && e && e.state !== 'running') {
    chime();
    if ($('exModal').hidden) toast(e.state === 'done' ? '한글 파일을 만들었습니다: ' + String(e.hwp || '').split(/[\\/]/).pop() : '한글 파일 추출 실패: ' + (e.error || ''), 6000);
  }
  EX.job = js.job; EX.last = key;
  if (!$('exModal').hidden) renderExport(js);
}

$('btnExport').onclick = () => {
  const js = S.last; if (!js) return;
  $('exCover').value = localStorage.getItem('dokseo.exCover') || DEFAULT_COVER;
  $('exStart').value = localStorage.getItem('dokseo.exStart') || '1';
  $('exGap').value = localStorage.getItem('dokseo.exGap') || '2';
  $('exSrc').innerHTML = js.final
    ? `<b>최종 승인된 지문·문항</b>(${esc(js.job)})으로 만듭니다.`
    : `<span class="warn">아직 최종 승인 전입니다.</span> 지금까지 나온 지문·문항(지문과문항.md)으로 만듭니다.`;
  renderExport(js);
  $('exModal').hidden = false;
};
$('exClose').onclick = () => { $('exModal').hidden = true; };
$('exGo').onclick = () => guard(async () => {
  localStorage.setItem('dokseo.exCover', $('exCover').value.trim() || DEFAULT_COVER);
  localStorage.setItem('dokseo.exStart', $('exStart').value || '1');
  localStorage.setItem('dokseo.exGap', $('exGap').value || '2');
  await api.post('/api/export', { job: S.job, cover: $('exCover').value.trim() || DEFAULT_COVER, start: +$('exStart').value || 1, gap: +$('exGap').value });
  EX.job = S.job; EX.last = 'running';
  $('exStatus').hidden = false; $('exStatus').className = 'ex-status run'; $('exStatus').innerHTML = '<span class="spin"></span>시작하는 중…';
  $('exGo').disabled = true;
  poll();
});
for (const [id, what] of [['exHwp', 'hwp'], ['exPdf', 'pdf'], ['exFolder', 'folder']]) {
  $(id).onclick = () => guard(() => api.post('/api/export-open', { job: S.job, what }));
}
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('exModal').hidden && $('modal').hidden) $('exModal').hidden = true; });

loadGuideMeta();
poll();
setInterval(poll, 1500);
