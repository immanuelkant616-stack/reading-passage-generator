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
  job: null, newMode: false, tab: 'view', sv: 0, pv: 0, iv: 0, hv: 0, sdSeg: 'd', hsSeg: 'w',
  last: null, runJob: null, wasRunning: false,
  cache: {}, inputsFor: null, jobsKey: '', fails: 0, polling: false,
  importSet: null, edFocus: 'edPassage',
};
// 창마다 보던 작업을 기억한다(새로 고쳐도 다른 창의 작업으로 바뀌지 않게)
try { S.job = S.savedJob = sessionStorage.getItem('dokseo.job') || null; } catch (e) { }
function keepJob() { try { if (S.newMode || !S.job) sessionStorage.removeItem('dokseo.job'); else sessionStorage.setItem('dokseo.job', S.job); } catch (e) { } }
// 넣은 검토용 세트는 이 컴퓨터(브라우저 저장소)에 보관 — 창을 새로 고치거나 다시 열어도 시작 전까지 남는다
function setImport(v) {
  S.importSet = v || null;
  try { if (S.importSet) localStorage.setItem('dokseo.importSet', JSON.stringify(S.importSet)); else localStorage.removeItem('dokseo.importSet'); } catch (e) { }
}
try { const v = JSON.parse(localStorage.getItem('dokseo.importSet') || 'null'); if (v && v.passage) S.importSet = v; } catch (e) { }
// 검토 모드: 넣은 세트를 지문과문항 모양으로
function joinSet(o, head) {
  let t = `${head}\n\n[지문]\n\n${String(o.passage || '').trim()}`;
  if (String(o.items || '').trim()) t += `\n\n[문항]\n\n${String(o.items).trim()}`;
  if (String(o.answers || '').trim()) t += `\n\n[정답] ${String(o.answers).trim()}`;
  return t;
}

const IMPORT_HEAD = '□ 검토할 세트 (시작 전) — [▶ 시작]을 누르면 지문 검토와 문항 검토를 동시에 합니다';

// ── 글 모양 ────────────────────────────────────────────────
function inline(s) {
  let h = esc(s);
  h = h.replace(/▣&lt;(.+?)&gt;/g, '<span class="bx">$1</span>');
  h = h.replace(/([ⓐ-ⓩ㉠-㉻Ⓐ-Ⓩ])&lt;(.+?)&gt;/g, '$1<u>$2</u>');
  h = h.replace(/&lt;u&gt;(.+?)&lt;\/u&gt;/g, '<u>$1</u>');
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
        h += '<tr>' + cells(r).map(c => `<${tag}>${inline(c).replace(/&lt;br\s*\/?&gt;/g, '<br>')}</${tag}>`).join('') + '</tr>';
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
const NEW_HTML = emptyPaper('새 지문', '① 소재와 ③ 샘플(필요하면 ② 필수 요구 사항)을 넣고 <b>[▶ 시작]</b>을 누르세요.<br>지문이 나오면 여기에 시험지처럼 지문과 문항만 정리되어 보입니다.<br><br><b>남이 만든 세트를 검토하려면</b> 위쪽 <b>[✎ 검토할 지문·문항 넣기]</b>로 지문·문항을 넣고 [▶ 시작]을 누르세요.<br>처음부터 만들지 않고 지문 검토와 문항 검토를 동시에 한 뒤, 고칠 방법을 직접 고르게 멈춥니다.<br><br>지난 작업은 위쪽 ‘작업’ 목록에서 다시 열 수 있고,<br>결과 폴더에 작업마다 폴더 하나로 모두 저장되어 있습니다.');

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
const STEPS = [['구조설계', '구조 설계'], ['구조검토', '구조 검토'], ['집필', '지문 집필'], ['검토', '지문 검토'], ['문항제작', '문항 제작'], ['블라인드풀이', '블라인드 풀이'], ['문항검토', '문항 검토'], ['최종검토', '최종 검토'], ['해설작성', '해설 작성'], ['해설검토', '해설 검토'], ['완료', '완료']];
// 상태.txt의 단계 이름 → 진행 표시줄 칸 번호
const PHASE_STEP = { '첨부요약': 0, '자료조사': 0, '구조설계': 0, '구조설계분석': 0, '샘플분석': 1, '구조검토': 1, '집필': 2, '검토': 3, '문항제작': 4, '블라인드풀이': 5, '문항검토': 6, '최종검토': 7, '해설작성': 8, '해설검토': 9 };
const STRUCT_PHASES = ['첨부요약', '자료조사', '구조설계', '구조설계분석', '샘플분석', '구조검토'];

function hsVerdict(t) { const m = /Status\W{0,8}(APPROVE|REVISE)/i.exec(t || ''); return m ? m[1].toUpperCase() : ''; }
// 해설 단계 칸에 붙는 작은 글씨
function hsSubs(js, run) {
  return [js.hvs.length ? 'v' + (js.phase === '해설작성' && run ? js.cur : last(js.hvs)) : (js.frOk && !js.hsOk ? '대기' : ''),
    js.hsOk ? '승인' : (js.phase === '해설검토' && run ? 'v' + js.cur : '')];
}
function frVerdict(t) { const m = /Status\W{0,8}(PASS|FLAG)/i.exec(t || ''); return m ? (m[1].toUpperCase() === 'PASS' ? '통과' : '확인 필요') : ''; }

const RSTEPS = ['세트 입력', '지문 ‖ 문항 검토', '사용자 결정', 'AI 수정', '최종 확정', '최종 검토', '해설 작성·검토', '완료'];
function renderStepsReview(js) {
  const rm = js.rm || {}, run = js.running;
  const allDone = js.final && js.frOk && js.hsOk && !run;
  let cur = 1;
  if (allDone) cur = 99;
  else if (run) cur = js.phase === '세트검토' ? 1 : /^AI/.test(js.phase) ? 3 : js.phase === '최종검토' ? 5 : /^해설/.test(js.phase) ? 6 : 1;
  else if (js.final) cur = js.frOk && !js.frFlag ? 6 : 5;
  else if (js.decide === 'reviewed') cur = 2;
  else if (rm.aiReq && rm.reviewed) cur = 3;
  const vv = v => v === 'APPROVE' ? '승인' : v === 'REVISE' ? '수정' : '';
  const subs = ['v1',
    rm.setV ? 'v' + (run && js.phase === '세트검토' ? js.cur : rm.setV) : '',
    js.decide === 'reviewed' ? [vv(rm.pVerdict), rm.hasItems ? vv(rm.iVerdict) : ''].filter(Boolean).join('·') : '',
    run && /^AI/.test(js.phase) ? '→ v' + js.cur : '',
    js.final ? '확정' : '',
    js.phase === '최종검토' && run ? 'v' + js.cur : (js.frFlag ? `지적 ${js.frFlag}건` : js.frOk && js.frs.length ? frVerdict(js.fr) : (js.final ? '대기' : '')),
    hsSubs(js, run).filter(Boolean).join(' · '), ''];
  $('steps').innerHTML = RSTEPS.map((t, i) => {
    const done = i < cur, now = i === cur;
    const cls = done ? 'done' : now ? ('now ' + (run ? 'run' : 'paused')) : '';
    return `<li class="${cls}"><span class="chip"><span class="d">${done ? '✓' : i + 1}</span>${t}${subs[i] ? `<small>${esc(subs[i])}</small>` : ''}</span></li>`;
  }).join('');
}

function renderSteps(js) {
  if (js && js.reviewMode) { renderStepsReview(js); return; }
  let cur = -1;
  const allDone = js && js.final && js.frOk && js.hsOk && !js.running;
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
    js.phase === '최종검토' && run ? 'v' + js.cur : (js.frFlag ? `지적 ${js.frFlag}건` : js.frOk && js.frs.length ? frVerdict(js.fr) : (js.final ? '대기' : '')),
    ...hsSubs(js, run),
    '',
  ] : ['', '', '', '', '', '', '', '', '', '', ''];
  $('steps').innerHTML = STEPS.map((s, i) => {
    const done = allDone || (cur >= 0 && i < cur);
    const now = i === cur;
    const cls = done ? 'done' : now ? ('now ' + (js.running ? 'run' : 'paused')) : '';
    return `<li class="${cls}"><span class="chip"><span class="d">${done ? '✓' : i + 1}</span>${s[1]}${subs[i] ? `<small>${esc(subs[i])}</small>` : ''}</span></li>`;
  }).join('');
}

function renderLive(js) {
  const live = $('live');
  let kind = 'idle', text = S.importSet ? '검토 모드 준비 — 넣은 지문·문항으로 [▶ 시작]하면 지문 검토와 문항 검토를 동시에 합니다 (소재·샘플은 선택).' : '새 지문 — 소재와 샘플을 넣고 [시작]을 누르세요.', time = '';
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
  $('btnExport').title = js && js.canExport ? '지문·문항(문제지) 또는 해설(해설지)을 한글 파일로 만듭니다. 고른 한글 양식에 맞춥니다' : '문항까지 나오면 한글 파일로 추출할 수 있습니다';
  $('btnStart').disabled = run;
  $('btnCont').disabled = run || !js;
  $('btnStop').disabled = !run;
  $('btnStop').classList.toggle('armed', run && js.stopRequested);
  $('stopLabel').textContent = run && js.stopRequested ? '즉시 정지' : '정지';
  // 입력·실행 창을 닫았을 때 왼쪽 띠의 작은 단추도 같은 상태로
  $('leftCont').disabled = $('btnCont').disabled; $('leftStop').disabled = $('btnStop').disabled;
  $('leftStop').classList.toggle('armed', run && js.stopRequested); $('leftStop').title = run && js.stopRequested ? '즉시 정지' : '정지 (한 번 더 누르면 즉시 정지)';
  $('leftDot').hidden = !run;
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

function verLabels(rm) {
  const a = document.querySelector('.ver[data-for="pw pr"] span'), b = document.querySelector('.ver[data-for="iw ir"] span');
  if (a) a.textContent = rm ? '세트' : '지문'; if (b) b.textContent = rm ? '세트' : '문항';
}

// 검토 모드: 검토가 끝나면(또는 검토 전이면) 다음에 할 일을 고르는 막대
function renderDecide(js) {
  const bar = $('decideBar');
  const d = js && js.reviewMode && !js.final && !js.running ? js.decide : '';
  bar.hidden = !d || !!S.editing;
  if (!d) return;
  const rm = js.rm || {};
  const vv = v => v === 'APPROVE' ? '승인' : v === 'REVISE' ? '수정 필요' : '판정 불명';
  const t = d === 'reviewed' ? `세트 v${rm.setV} 검토 완료 — 지문 ${vv(rm.pVerdict)}${rm.hasItems ? ' · 문항 ' + vv(rm.iVerdict) : ''}` : `세트 v${rm.setV} — 아직 검토 전`;
  const sub = d === 'reviewed' ? '피드백과 수정 제안본은 ‘지문 검토’·‘문항 검토’ 탭에 있습니다. 내가 고칠지, AI에게 맡길지, 이대로 확정할지 고르세요.' : '[검토 시작]을 누르면 지문 검토와 문항 검토(블라인드 풀이 포함)를 동시에 진행하고, 끝나면 다시 여기서 멈춥니다.';
  if ($('dbTitle').textContent !== t) $('dbTitle').textContent = t;
  if ($('dbSub').textContent !== sub) $('dbSub').textContent = sub;
  const allOk = d === 'reviewed' && rm.pVerdict === 'APPROVE' && (!rm.hasItems || rm.iVerdict === 'APPROVE');
  $('btnRvReview').textContent = d === 'reviewed' ? '다시 검토' : '검토 시작';
  $('btnRvReview').className = 'btn btn-sm ' + (d === 'reviewed' ? 'btn-ghost' : 'btn-navy');
  $('btnRvAi').hidden = d !== 'reviewed';
  $('btnRvAi').className = 'btn btn-sm ' + (allOk ? 'btn-line' : 'btn-navy');
  $('btnRvFinal').className = 'btn btn-sm ' + (allOk ? 'btn-navy' : 'btn-line');
}

function tabTitle(id, html) { const el = $(id); if (el.innerHTML !== html) el.innerHTML = html; }

function render(js) {
  renderMain(js);
  if (typeof chTick === 'function') chTick(js);   // 작업방 제목의 캐릭터와 채팅창(chat.js)
  fxRestore(); fxRender();   // 오른쪽 빠른 검토 창(작업이 바뀌면 그 작업의 마지막 결과)
}
function renderMain(js) {
  S.last = js;
  renderSteps(js); renderLive(js); renderButtons(js);
  const ok = '<span class="ok">✓</span>';
  if (!js) {
    tabTitle('tabView', '지문·문항'); tabTitle('tabSd', '구조 설계'); tabTitle('tabPw', '지문 제작'); tabTitle('tabPr', '지문 검토'); tabTitle('tabIw', '문항 제작'); tabTitle('tabIr', '문항 검토'); tabTitle('tabFr', '최종 검토'); tabTitle('tabHs', '해설');
    fillVer($('svSel'), [], 0); fillVer($('pvSel'), [], 0); fillVer($('ivSel'), [], 0); fillVer($('hvSel'), [], 0);
    $('sdVerdict').textContent = '';
    if (S.importSet) { const t = joinSet(S.importSet, IMPORT_HEAD); setPane($('paper'), 'imp|' + t, paper(t), 'new'); }
    else setPane($('paper'), 'new', NEW_HTML, 'new');
    $('tabSd').hidden = false; verLabels(false); renderDecide(null);
    renderEditBar(null);
    for (const id of ['bodySd', 'bodyPw', 'bodyPr', 'bodyIw', 'bodyIr', 'bodyFr', 'bodyHs']) setPane($(id), 'new', '<div class="wrap"><div class="placeholder">(새 지문을 시작하면 여기에 차례로 나타납니다.<br>위쪽 버튼으로 지침은 미리 고쳐 둘 수 있습니다)</div></div>', 'new');
    setPane($('logText'), 'new', '', 'new');
    return;
  }
  fillVer($('svSel'), js.svs, S.sv); fillVer($('pvSel'), js.pvs, S.pv); fillVer($('ivSel'), js.ivs, S.iv); fillVer($('hvSel'), js.hvs || [], S.hv);
  tabTitle('tabView', js.final && js.frOk && !js.frFlag ? '✓ 최종 지문·문항' : js.final ? '최종 지문·문항' : '지문·문항');
  tabTitle('tabSd', '구조 설계' + (js.sv ? ' v' + js.sv : '') + (js.sApproved && js.sv === last(js.svs) ? ok : ''));
  tabTitle('tabPw', '지문 제작' + (js.pv ? ' v' + js.pv : '') + (js.pApproved && js.pv === last(js.pvs) ? ok : ''));
  tabTitle('tabPr', '지문 검토' + (js.pv ? ' v' + js.pv : ''));
  tabTitle('tabIw', '문항 제작' + (js.iv ? ' v' + js.iv : '') + (js.final && js.iv === last(js.ivs) ? ok : ''));
  tabTitle('tabIr', '문항 검토' + (js.iv ? ' v' + js.iv : ''));
  tabTitle('tabFr', '최종 검토' + (js.frs.length ? ' v' + last(js.frs) : '') + (js.frOk && !js.frFlag && js.frs.length ? ok : ''));
  tabTitle('tabHs', '해설' + (js.hv ? ' v' + js.hv : '') + (js.hsOk && js.hv === last(js.hvs) ? ok : ''));
  const rmode = !!js.reviewMode;
  $('tabSd').hidden = rmode; if (rmode && S.tab === 'sd') selectTab('view');
  verLabels(rmode);
  if (rmode) {
    const sv = n => n ? ' · 세트 v' + n : '';
    tabTitle('tabView', js.final && js.frOk && !js.frFlag ? '✓ 최종 지문·문항' : js.final ? '최종 지문·문항' : '세트' + (js.rm && js.rm.setV ? ' v' + js.rm.setV : ''));
    tabTitle('tabPw', 'AI 지문 수정' + sv(js.pv)); tabTitle('tabPr', '지문 검토' + sv(js.pv));
    tabTitle('tabIw', 'AI 문항 수정' + sv(js.iv)); tabTitle('tabIr', '문항 검토' + sv(js.iv));
  }
  renderDecide(js);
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
  // 지문 검토: 원문(왼쪽)과 지적(오른쪽)을 두 단으로 — 원문이 없거나 아직 검토 전이면 예전처럼 글로
  const prTwo = rvHtml('p', js.pr, js.prSrc, '', js.px, `${js.reviewMode ? '세트' : '지문'} v${js.pv || ''} 지문 검토`, { proofScope: js.reviewMode ? 'p' : '' });
  const prHtml = prTwo || (md(js.pr) + proofSep(js.px, js.reviewMode ? '세트 전체' : '지문'));
  setPane($('bodyPr'), js.pr + '|' + js.px + '|' + js.prSrc, `<div class="wrap${prTwo ? ' rv-wrap' : ''}">${prHtml}</div>`, ver + ':p' + js.pv);
  if (prTwo) rvMount($('bodyPr'));
  setPane($('bodyIw'), js.iw, `<div class="wrap">${md(js.iw)}</div>`, ver + ':i' + js.iv);
  // 문항 검토: 문항 원문(+표지를 넣은 지문)과 지적을 두 단으로. 블라인드 풀이는 그 아래 그대로
  const irTwo = rvHtml('i', js.ir, js.irSrc, js.irPass, js.ipx, `${js.reviewMode ? '세트' : '문항'} v${js.iv || ''} 문항 검토`, { proofScope: js.reviewMode ? 'i' : '' });
  const solveHtml = js.solve ? `<div class="sep">블라인드 풀이 — 출제자의 정답·해설을 보지 않은 풀이자의 결과</div>${md(js.solve)}` : '';
  const irHtml = (irTwo || (md(js.ir) + proofSep(js.ipx, js.reviewMode ? '세트 전체' : '발문·선지·<보기>'))) + solveHtml;
  setPane($('bodyIr'), js.ir + '|' + js.solve + '|' + js.ipx + '|' + js.irSrc + '|' + js.irPass, `<div class="wrap${irTwo ? ' rv-wrap' : ''}">${irHtml}</div>`, ver + ':i' + js.iv);
  if (irTwo) rvMount($('bodyIr'));
  const frHtml = md(js.fr) + (js.userEdits && js.userEdits.trim() ? `<div class="sep">사용자 직접 수정 내역 — 제작자는 유지하고, 검토자는 포함해서 검토합니다</div>${md(js.userEdits)}` : '');
  setPane($('bodyFr'), js.fr + '|' + js.userEdits, `<div class="wrap">${frHtml}</div>`, ver + ':f' + last(js.frs));
  const hv = hsVerdict(js.hr), hvEl = $('hsVerdict');
  if (hvEl.textContent !== hv) { hvEl.textContent = hv; hvEl.className = 'seg-v ' + (hv === 'APPROVE' ? 'acc' : hv === 'REVISE' ? 'rej' : ''); }
  const hsSrc = S.hsSeg === 'r' ? js.hr : js.hw;
  // 해설 원고: 위에는 최종본(왼쪽)과 해설(오른쪽)을 두 단으로, 아래에는 이어진 해설 원고를 그대로(hs.js)
  const hsNote = S.hsSeg === 'r' ? '' : js.hv !== last(js.hvs) ? `왼쪽은 지금의 지문·문항입니다. 해설 v${js.hv}은 그 전 판을 보고 쓴 것일 수 있습니다.` : js.hsOk ? '' : '아직 해설 검토 승인 전이거나, 해설을 쓴 뒤 지문·문항이 바뀌었습니다. 왼쪽은 지금의 지문·문항입니다.';
  const hsKey = S.hsSeg + '|' + hsSrc + (S.hsSeg === 'r' ? '' : '|' + js.view + '|' + hsNote);
  if ($('bodyHs')._hsKey !== hsKey) {
    $('bodyHs')._hsKey = hsKey;
    const two = S.hsSeg === 'r' ? null : hvHtml(hsSrc, js.view, `해설 v${js.hv}`, hsNote);
    S.hsHtml = `<div class="wrap${two ? ' rv-wrap' : ''}">${two ? two + '<div class="sep">이어서 보기 — 해설 원고 전체</div><div class="hv-all">' + md(hsSrc) + '</div>' : md(hsSrc)}</div>`;
  }
  setPane($('bodyHs'), hsKey, S.hsHtml, ver + ':h' + js.hv + S.hsSeg);
  rvMount($('bodyHs'));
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
    const asked = performance.now();
    const st = await api.get(`/api/state?job=${encodeURIComponent(q)}&sv=${S.sv}&pv=${S.pv}&iv=${S.iv}&hv=${S.hv || 0}`);
    S.fails = 0; $('banner').hidden = true;
    // 묻는 사이에 [새 지문]·다른 작업으로 바뀌었으면 늦게 온 답은 버린다(옛 입력이 새 지문 칸을 다시 채우지 않게)
    if ((S.newMode ? '' : (S.job || '__latest__')) !== q) { setTimeout(poll, 0); return; }
    const js = st.job;
    if (!js && S.savedJob && S.job === S.savedJob) { S.job = S.savedJob = null; setTimeout(poll, 0); return; }   // 기억해 둔 작업 폴더가 없어졌으면 최근 작업으로
    if (js) {
      if (S.job !== js.job) { S.job = js.job; S.cache = {}; }
      if (S.inputsFor !== S.job) await loadInputs(S.job);
      if (S.runJob === js.job && S.wasRunning && !js.running) {
        if (!S.editing) { chime(); toast(js.final && js.frOk && js.hsOk ? '모든 단계가 끝났습니다. 최종 지문·문항과 해설을 확인하세요. 해설지는 [⇩ 파일 추출]에서 받을 수 있습니다.' : '작업이 멈췄습니다. ' + js.statusText); }
      }
      S.runJob = js.job; S.wasRunning = js.running;
      watchExport(js);
    } else if (!S.newMode) { S.newMode = true; S.job = null; S.runJob = null; S.wasRunning = false; }
    keepJob(); engFollow(js || null, asked);
    renderJobs(st.jobs);
    render(js || null); renderCcAsk(st.jobs);
  } catch (e) {
    if (++S.fails >= 3) $('banner').hidden = false;
  } finally { S.polling = false; }
}

// ── 영역 (인문·사회·과학) — 고른 영역의 담당자 지침 한 벌로 통째로 바뀐다(영역지침\<영역>\<담당자>.md) ──
const AREAS = { '인문': { t: '인문', one: '단일 다관점 비교형 — 3~4문항' }, '사회': { t: '사회', one: '단일 사례 적용형 — 4문항' }, '과학': { t: '과학·기술', one: '단일 원리·응용형 — 4문항' } };
function setArea(v, auto) {
  S.area = AREAS[v] ? v : ''; S.areaAuto = !!auto;   // auto = 샘플을 따라 저절로 맞춘 것(샘플을 바꾸면 다시 맞춘다)
  document.querySelectorAll('#optArea [data-v]').forEach(b => { const on = b.dataset.v === S.area; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  const need = !S.area, row = $('areaRow');
  row.classList.toggle('need', need); $('areaLbl').textContent = need ? '영역 선택' : '영역';
  row.title = need && !S.newMode && S.job ? '영역을 고르지 않은 작업입니다 — 공통 지침으로 진행합니다. 고르면 다음 단계부터 담당자마다 그 영역의 지침을 씁니다.' : '';
  $('optType').options[2].textContent = (AREAS[S.area] || AREAS['인문']).one;
  loadGuideMeta();
}
async function pickArea(v) {
  if (v === S.area) return;
  if (S.newMode || !S.job) { setArea(v); toast(`담당자 지침을 모두 ‘${AREAS[v].t}’용으로 바꿨습니다.`); return; }
  // 진행 중인 작업은 엔진처럼 바로 저장해 다음 단계부터 쓴다. 멈춘 작업은 다시 시작할 때 함께 저장한다(끝난 작업의 기록은 바꾸지 않음)
  if (!(S.last && S.last.running)) { setArea(v); toast(`영역을 ‘${AREAS[v].t}’(으)로 골랐습니다. [이어서 하기]나 [시작]을 누르면 담당자마다 ${AREAS[v].t} 지침으로 일합니다.`); return; }
  const job = S.job, r = await api.post('/api/area', { job, area: v });
  if (S.job === job) setArea(v);
  toast(`영역을 ‘${AREAS[v].t}’(으)로 바꿨습니다. ${r.running ? '지금 단계가 끝나면 다음 단계부터' : '[이어서 하기]부터'} 담당자마다 ${AREAS[v].t} 지침으로 일합니다.`);
}
document.querySelectorAll('#optArea [data-v]').forEach(b => { b.onclick = () => guard(() => pickArea(b.dataset.v)); });
$('btnAreaGuide').onclick = () => guard(() => openGuide('sd'));

async function loadInputs(job) {
  try {
    const r = await api.get('/api/inputs?job=' + encodeURIComponent(job));
    if (S.newMode || S.job !== job) return;
    $('topic').value = r.topic || ''; $('sample').value = r.sample || ''; $('optType').value = String(r.type || 0); setArea(r.area);
    $('req').value = r.req || ''; S.reqSaved = r.req || ''; reqBadge();
    S.attach = r.attach || null; if (window.AT_READY) setAttach(S.attach);
  } catch (e) { /* 입력 파일이 없으면 그대로 둔다 */ }
  S.inputsFor = job;
}

function payload() {
  return { attach: window.AT_READY ? attachPayload() : null, topic: $('topic').value, req: $('req').value, sample: $('sample').value, type: +$('optType').value, area: S.area || '', ...engRead() };
}

function selectTab(t) {
  S.tab = t;
  const map = { view: 'paneView', sd: 'paneSd', pw: 'panePw', pr: 'panePr', iw: 'paneIw', ir: 'paneIr', fr: 'paneFr', hs: 'paneHs', log: 'paneLog' };
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('on', p.id === map[t]));
  // 버전 고르기는 지금 탭에 맞는 것만 보인다
  document.querySelectorAll('.ver[data-for]').forEach(v => { v.hidden = !v.dataset.for.split(' ').includes(t); });
  if (t === 'log') { const b = $('paneLog'); b.scrollTop = b.scrollHeight; }
  // 두 단 검토 화면은 보일 때 자리를 다시 맞춘다(숨어 있을 때는 크기가 0)
  const pe = $(map[t]); if (pe && typeof rvQueue === 'function') pe.querySelectorAll('.rv').forEach(rvQueue);
}

function resetView() { S.sv = 0; S.pv = 0; S.iv = 0; S.hv = 0; S.cache = {}; selectTab('view'); }

function enterNewMode(clearImport) {
  S.newMode = true; S.job = null; S.inputsFor = null; S.runJob = null; S.wasRunning = false;
  $('topic').value = ''; $('sample').value = ''; $('req').value = ''; S.reqSaved = ''; reqBadge(); $('optType').value = '0'; setArea(''); S.attach = null; if (window.AT_READY) setAttach(null); if (clearImport) setImport(null);
  resetView(); S.jobsKey = ''; keepJob(); engFollow(null, performance.now()); render(null); poll();
  $('topic').focus();
}

// ── 작은 창들 ──────────────────────────────────────────────
let toastTimer = 0;
function toast(msg, ms = 3600) {
  const t = $('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}

function ask(title, msg, buttons, cls = '') {
  return new Promise(resolve => {
    $('modalTitle').textContent = title; $('modalMsg').textContent = msg;
    const box = $('modalBtns'); box.innerHTML = ''; box.className = 'modal-btns ' + cls;
    const done = v => { $('modal').hidden = true; document.removeEventListener('keydown', onKey); resolve(v); };
    const onKey = e => { if (e.key === 'Escape') done(undefined); };
    buttons.forEach(b => {
      const el = document.createElement('button');
      el.className = 'btn ' + (b.cls || 'btn-line'); el.textContent = b.t;
      el.onclick = () => done(b.v); box.appendChild(el);
    });
    document.addEventListener('keydown', onKey);
    $('modal').hidden = false; (cls === 'stack' || cls === 'pick' ? box.firstChild : box.lastChild).focus();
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
  const imp = S.importSet;
  if (!imp && !$('topic').value.trim() && !attachPayload()) {
    // 이미 만들어진 지문을 검토할 때는 소재가 필요 없다 — 검토할 세트를 넣는 창으로 바로 안내
    const go = await ask('소재가 비어 있습니다', '새 지문을 만들려면 ① 소재를 적거나 파일을 첨부해야 합니다.\n이미 만들어진 지문(·문항)을 검토하려는 것이라면 소재 없이, 그 지문·문항을 넣고 바로 시작할 수 있습니다.', [{ t: '소재 입력하기' }, { t: '검토할 지문·문항 넣기', v: true, cls: 'btn-navy' }]);
    if (go) openEditor({ stage: 'import' }); else $('topic').focus();
    return;
  }
  if (!imp && !$('sample').value.trim()) {
    const ok = await ask('샘플 없이 시작할까요?', '③ 샘플이 비어 있습니다.\n샘플 없이 일반 기출 수준을 기준으로 시작할까요?', [{ t: '취소' }, { t: '샘플 없이 시작', v: true, cls: 'btn-navy' }]);
    if (!ok) { $('sample').focus(); return; }
  }
  if (!S.area) {
    const v = await ask('어느 영역의 지문인가요?', `고른 영역에 맞는 지침으로 ${imp ? '검토합니다' : '만들고 검토합니다'}.\n\n• 인문: 철학·사상·역사·예술\n• 사회: 법·경제·정책·미디어·사회학\n• 과학·기술: 물리·화학·생명·공학·컴퓨터`, [{ t: '취소' }, ...Object.keys(AREAS).map(k => ({ t: AREAS[k].t, v: k, cls: 'btn-navy' }))], 'pick');
    if (!v) return;
    setArea(v);
  }
  if (imp) {
    // 화면 파일만 새것이고 서버가 옛 코드로 떠 있으면 넣은 세트를 무시하고 처음부터 만든다 — 시작 전에 막는다
    const h = await api.get('/api/hello').catch(() => ({}));
    if (!h.review) {
      await ask('화면 서버가 옛 버전입니다', '지금 떠 있는 화면 서버가 검토 모드가 생기기 전 버전이라, 이대로 시작하면 넣은 지문·문항을 무시하고 소재로 처음부터 만듭니다.\n\n프로그램 창을 닫고 바탕화면의 ‘독서 지문 제작기’로 다시 열면 서버가 새 버전으로 바뀝니다. 돌던 작업은 그대로 이어집니다.\n\n넣어 둔 지문·문항은 이 컴퓨터에 보관되어 있어, 다시 열고 [＋ 새 지문]을 누르면 그대로 남아 있습니다.', [{ t: '확인', cls: 'btn-navy' }]);
      return;
    }
  }
  const r = await api.post('/api/start', imp ? { ...payload(), set: imp } : payload());
  if (imp && !r.review) toast('검토 모드로 시작되지 않았습니다 — 넣은 세트는 그대로 보관해 두었습니다.');
  else setImport(null);
  S.newMode = false; S.job = r.job; S.inputsFor = r.job; S.runJob = r.job; S.wasRunning = true; S.jobsKey = ''; S.reqSaved = $('req').value; reqBadge();
  resetView(); toast((r.review ? '검토 모드로 시작했습니다 — 지문 검토와 문항 검토를 동시에 진행합니다. ' : '시작했습니다. ') + '결과 폴더: ' + r.job); poll();
});

$('btnCont').onclick = () => guard(async () => {
  if (!S.job) { toast('이어서 할 작업이 없습니다. 먼저 [시작]을 눌러 주세요.'); return; }
  let r = await api.post('/api/continue', { ...payload(), job: S.job });
  if (r.decide) {
    const v = await ask('다음 단계 고르기', r.decide, [{ t: '취소' }, { t: '✎ 직접 수정', v: 'edit' }, { t: '✔ 이대로 확정', v: 'finalize' }, { t: 'AI에게 수정 맡기기', v: 'ai', cls: 'btn-navy' }]);
    if (v === 'edit') await editBegin(); else if (v) await rvDecide(v);
    return;
  }
  let reopen = '';
  if (r.choose) {
    reopen = await ask('필수 요구 사항 적용 범위', r.choose, [{ t: '취소' }, { t: '문항만 수정', v: 'items', cls: 'btn-line' }, { t: '지문부터 다시', v: 'passage', cls: 'btn-navy' }]);
    if (!reopen) return;
    r = await api.post('/api/continue', { ...payload(), job: S.job, reopen });
  }
  if (r.confirm) {
    const ok = await ask('이어서 하기', r.confirm, [{ t: '취소' }, { t: S.last && S.last.reviewMode ? '최종 검토 다시' : '한 번 더 다듬기', v: true, cls: 'btn-navy' }]);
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
    if ((attachPayload() || $('topic').value.trim() || $('req').value.trim() || $('sample').value.trim() || S.importSet)) {
      const ok = await ask('새 지문', '입력 칸을 모두 비울까요?', [{ t: '취소' }, { t: '비우기', v: true, cls: 'btn-navy' }]);
      if (!ok) return;
    }
    enterNewMode(true); return;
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
$('hvSel').onchange = e => { S.hv = +e.target.value; poll(); };
document.querySelectorAll('#hsSeg [data-seg]').forEach(b => {
  b.onclick = () => {
    S.hsSeg = b.dataset.seg;
    document.querySelectorAll('#hsSeg [data-seg]').forEach(x => x.classList.toggle('on', x === b));
    if (S.last) render(S.last);
  };
});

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

// AI 엔진·모델·노력·최대 회차는 다음에 열어도 그대로
// gemini = agy(Google Antigravity), cc = Claude Code(Claude 앱의 토큰). 노력 칸은 Claude일 때만 있고, Gemini는 모델 이름 끝(Medium·High)이 노력이다
const PROVIDER_MODELS = {
  cc: [
    ['', '기본 모델 (Sonnet 5.6)'],
    ['opus', 'Opus 5.6'],
    ['sonnet', 'Sonnet 5.6']
  ],
  gemini: [
    ['', '기본 모델 (계정 기본값 · 추천)'],
    ['gemini-4-hydrogen-medium', 'Gemini 4 Hydrogen (Medium)'],
    ['gemini-4-hydrogen-high', 'Gemini 4 Hydrogen (High)'],
    ['gemini-4-neon-medium', 'Gemini 4 Neon (Medium · Pro+)'],
    ['gemini-4-neon-high', 'Gemini 4 Neon (High · Pro+)'],
    ['gemini-4-carbon-high', 'Gemini 4 Carbon (High · Pro+)'],
    ['gemini-pro-orchestrator', 'Gemini Pro Orchestrator (Pro+)']
  ]
};
// 엔진 설정은 작업마다 서버(엔진.json)에 저장된다. 화면의 고르는 칸은 이 창이 보고 있는 작업의 설정을 보여 주고,
// 돌고 있을 때 바꾸면 그 작업만 다음 단계부터 바뀐다. 새 지문을 쓸 때는 이 창에서 마지막으로 고른 값(sessionStorage)을 쓴다.
const ENG = { key: '', at: 0, busy: 0, using: null, old: false };
const engStore = {
  get(k) { try { return sessionStorage.getItem('dokseo.' + k); } catch (e) { return null; } },
  set(k, v) { try { sessionStorage.setItem('dokseo.' + k, v); localStorage.setItem('dokseo.' + k, v); } catch (e) { } },   // localStorage는 다음에 새로 여는 창의 처음 값
};
const engRead = () => ({ provider: $('optProvider').value, model: $('optModel').value, effort: $('optProvider').value === 'cc' ? $('optEffort').value : '', maxRounds: +$('optMax').value || 0 });
const engLabel = v => { const m = /^gemini-(?:4-)?(.+)-(low|medium|high|xhigh)$/.exec(v); return m ? `Gemini 4 ${m[1][0].toUpperCase() + m[1].slice(1)} (${m[2][0].toUpperCase() + m[2].slice(1)})` : v; };
const engName = e => { const m = (PROVIDER_MODELS[e.provider] || []).find(([v]) => v === e.model); if (e.provider === 'cc') return 'Claude · ' + (e.model && m ? m[1] : 'Sonnet 5.6'); if (e.provider === 'claude') return 'agy의 Claude Sonnet'; return e.model ? (m ? m[1] : engLabel(e.model)) : 'Gemini · 기본 모델'; };
const engSame = (a, b) => a.provider === b.provider && (a.model || '') === (b.model || '') && (a.effort || '') === (b.effort || '');
function syncProviderUI(provider, model) {
  const p = provider === 'cc' ? 'cc' : 'gemini';
  const sel = $('optModel'), list = PROVIDER_MODELS[p];
  sel.innerHTML = '';
  for (const [val, label] of list) sel.add(new Option(label, val));
  const want = model !== undefined ? model : (engStore.get('optModel.' + p) ?? '');
  // 목록에 없는 모델로 돌고 있는 작업이면 항목을 만들어 그대로 보여 준다
  if (model && !list.some(([v]) => v === model)) sel.add(new Option(engLabel(model), model));
  sel.value = [...sel.options].some(o => o.value === want) ? want : '';
  $('fldEffort').hidden = p !== 'cc';
}
function engShow(e) {
  $('optProvider').value = e.provider === 'cc' ? 'cc' : 'gemini';
  syncProviderUI(e.provider, e.model || '');
  if (e.provider === 'cc') $('optEffort').value = e.effort || '';
  const mx = String(+e.maxRounds || 0);
  if (![...$('optMax').options].some(o => o.value === mx)) $('optMax').add(new Option(mx, mx));
  $('optMax').value = mx;
}
function engDraft() {
  const p = engStore.get('optProvider') === 'cc' ? 'cc' : 'gemini', mx = engStore.get('optMax');
  return { provider: p, model: engStore.get('optModel.' + p) || '', effort: p === 'cc' && engStore.get('optEffort') || '', maxRounds: mx !== null && /^\d{1,2}$/.test(mx) ? +mx : 5 };
}
// 상태를 받을 때마다: 보고 있는 작업이 바뀌었거나 그 작업의 설정이 (다른 창에서) 바뀌었으면 칸을 맞춘다
function engFollow(js, asked) {
  if (js) { ENG.using = js.running && js.engine ? js.engine.using : null; ENG.old = !!(js.engine && js.engine.old); } else { ENG.using = null; ENG.old = false; }
  if (!ENG.busy && asked >= ENG.at) {   // 바꾸는 중이거나 바꾸기 전에 물은 답이면 건드리지 않는다
    const e = (js && js.engine) || engDraft(), key = (js ? js.job : '') + '|' + JSON.stringify([e.provider, e.model, e.effort, e.maxRounds]);
    if (key !== ENG.key) { ENG.key = key; engShow(e); }
  }
  engNote();
}
function engNote() {
  const n = $('engNote'); let t = '';
  if (ENG.old) t = '업데이트 전에 시작한 실행이라, 여기서 바꾼 설정은 [정지] → [이어서 하기] 뒤부터 적용됩니다.';
  else if (ENG.using && ENG.using.auto) {
    const d = new Date(ENG.using.until), h = d.getHours(), day = d.toDateString() === new Date().toDateString() ? '' : `${d.getMonth() + 1}월 ${d.getDate()}일 `;
    t = `Gemini 한도가 바닥나 지금은 agy 안의 Claude Sonnet으로 진행 중(Claude 앱 토큰은 쓰지 않음) — ${day}${h < 12 ? '오전' : '오후'} ${h % 12 || 12}:${String(d.getMinutes()).padStart(2, '0')}에 풀리면 Gemini로 돌아갑니다.`;
  } else if (ENG.using && !engSame(ENG.using, engRead())) t = `지금 단계는 ${engName(ENG.using)}로 진행 중 — 다음 단계부터 위 설정으로 바뀝니다.`;
  if (n.textContent !== t) n.textContent = t;
  n.hidden = !t;
  $('optModel').title = engName(engRead());   // 칸이 좁아 잘리므로 올리면 전체 이름
}
async function engChanged() {
  const e = engRead();
  engStore.set('optProvider', e.provider); engStore.set('optModel.' + e.provider, e.model); if (e.provider === 'cc') engStore.set('optEffort', e.effort); engStore.set('optMax', String(e.maxRounds));
  engNote();
  if (S.newMode || !S.job) return;
  const job = S.job; ENG.busy++;
  try {
    const r = await api.post('/api/engine', { ...e, job });
    if (S.job === job && r.running && !ENG.old) toast(`이 작업만 다음 단계부터 ${engName(e)}로 진행합니다.`);
  } catch (x) { ENG.key = ''; throw x;   // 받아들여지지 않았으면 저장된 설정으로 되돌려 보여 준다
  } finally { ENG.busy--; ENG.at = performance.now(); }
}
// 창을 열 때 마지막 값을 이 창의 것으로 떠 둔다 — 그 뒤 다른 창에서 바꿔도 따라가지 않는다
for (const k of ['optProvider', 'optModel.cc', 'optModel.gemini', 'optEffort', 'optMax']) {
  try { if (sessionStorage.getItem('dokseo.' + k) === null) sessionStorage.setItem('dokseo.' + k, localStorage.getItem('dokseo.' + k) ?? (k === 'optMax' ? '5' : '')); } catch (e) { }
}
engShow(engDraft());
$('optProvider').addEventListener('change', () => { syncProviderUI($('optProvider').value); guard(engChanged); });
for (const id of ['optModel', 'optEffort', 'optMax']) $(id).addEventListener('change', () => guard(engChanged));

// ── 직접 수정 ──────────────────────────────────────────────
const ED_STAGE = { passage: '지문 단계', items: '문항 단계', final: '최종본' };
function renderEditBar(js) {
  const b = $('btnEdit'), fr = $('btnFinalReview'), note = $('vbNote');
  $('btnImportClear').hidden = !!js || !S.importSet;
  // 검토 모드(넣은 세트)에서는 ① 소재가 선택 사항
  const opt = !!S.importSet && (!js || !!js.reviewMode); $('topicOpt').hidden = !opt; $('atRow').hidden = opt;
  $('topic').placeholder = opt ? '검토 모드에서는 비워 둬도 됩니다 — 적으면 검토자가 소재·의도를 참고합니다.' : '예) 직관주의에 대한 반발로서 힐베르트의 형식주의\n쟁점·대립 축·꼭 들어갈 개념을 자유롭게 적어 주세요.';
  if (!js) {
    b.hidden = false; b.disabled = !!S.editing;
    b.textContent = S.importSet ? '✎ 넣은 지문·문항 고치기' : '✎ 검토할 지문·문항 넣기';
    b.title = '남이 만든 지문·문항 세트를 넣고 [▶ 시작]을 누르면, 처음부터 만들지 않고 검토 모드(지문 검토 ‖ 문항 검토 → 사용자 결정)로 진행합니다';
    fr.hidden = true; $('btnRewind').hidden = true;
    const t = S.importSet ? `검토 모드 — 지문 ${S.importSet.passage.replace(/\s/g, '').length}자${S.importSet.items.trim() ? ' · 문항 ' + itemCount(S.importSet.items) + '개' : ''} 넣음` : '';
    if (note.textContent !== t) note.textContent = t;
    note.className = 'vb-note' + (t ? ' warn' : '');
    return;
  }
  b.hidden = !$('decideBar').hidden;
  const st = js && js.editStage;
  b.disabled = !st || S.editing;
  b.textContent = st && js.running ? '✎ 일시 정지하고 직접 수정' : '✎ 직접 수정';
  b.title = !st ? '지문 v1이 나온 뒤부터 직접 고칠 수 있습니다' : st === 'final' && !js.running ? '최종본을 자유롭게 고칩니다(정지 없음). 고친 뒤 [최종 검토 요청]을 누르면 최종 검토만 다시 합니다.' : '진행 중이면 일시 정지하고, 저장하면 고친 내용까지 포함해 검토를 이어 갑니다.';
  const rw = $('btnRewind'); rw.hidden = !js || !js.editStage && !js.final; rw.disabled = !!S.editing;
  fr.hidden = !(js && js.final && !js.running);
  fr.textContent = js && js.final && !js.frOk ? '최종 검토 요청' : '최종 검토 다시';
  fr.classList.toggle('btn-navy', !!(js && js.final && !js.frOk)); fr.classList.toggle('btn-line', !(js && js.final && !js.frOk));
  const t = !js ? '' : js.editPaused ? '일시 정지 — 직접 수정 중' : js.final && !js.frOk && !js.running ? (js.reviewMode && !js.frs.length ? '확정함 — 최종 검토 전' : '최종본이 바뀌었습니다 — 최종 검토 전') : js.reviewMode && !js.final ? '검토 모드 — 남이 만든 세트 검토' : '';
  if (note.textContent !== t) note.textContent = t;
  note.className = 'vb-note' + (t ? ' warn' : '');
}

const ED = { stage: '', paused: false, orig: '', fb: [], fbKey: '', base: '' };
const edValue = () => [$('edPassage').value, $('edItems').value, $('edAnswers').value].join('\u0001');
function edDirty() { $('edDirty').hidden = edValue() === ED.orig; }
['edPassage', 'edItems', 'edAnswers'].forEach(id => {
  $(id).addEventListener('input', edDirty);
  $(id).addEventListener('focus', () => { S.edFocus = id; symTarget(); });
});
const itemCount = t => String(t || '').split('\n').filter(l => /^\s*\**\s*\d{1,2}\s*[.．]\s*\S/.test(l) && /[?？]/.test(l)).length;

// 직접 수정 창 열기 (stage: passage · items · final · set(검토 모드) · import(시작 전 넣기))
function openEditor(r) {
  ED.stage = r.stage; ED.paused = !!r.paused;
  $('edPassage').value = r.passage || ''; $('edItems').value = r.items || ''; $('edAnswers').value = r.answers || '';
  const hasItems = r.stage !== 'passage' && (r.items || ['final', 'set', 'import'].includes(r.stage));
  $('edColI').hidden = !hasItems;
  const titles = { passage: '지문 단계', items: '문항 단계', final: '최종본', set: '검토 모드', import: '검토할 지문·문항 넣기' };
  $('edTitle').textContent = r.stage === 'import' ? '검토할 지문·문항 넣기' : `직접 수정 — ${titles[r.stage]}`;
  ED.base = r.stage === 'import' ? '남이 만든 지문·문항을 붙여 넣으세요. [▶ 시작]을 누르면 검토 모드로 진행합니다.' : `불러온 판: ${r.src}${r.paused ? ' · 진행을 일시 정지했습니다' : ''}`;
  $('edSub').textContent = ED.base;
  const hints = {
    final: '모든 단계가 끝난 최종본입니다. 자유롭게 고치고 [저장만](Ctrl+S) 하거나, [저장하고 최종 검토]로 최종 검토만 다시 할 수 있습니다.<br>고친 내용은 ‘최종 검토’ 탭 아래 ‘사용자 직접 수정 내역’에 남고, 최종 검토자는 이를 되돌리지 않습니다.',
    passage: '저장하면 새 지문 판(사용자 직접 수정)이 되고, 지문 검토자가 고친 내용까지 포함해 검토합니다. 이후 집필자는 고친 내용을 유지합니다.',
    items: '저장하면 새 문항 판(사용자 직접 수정)이 되고, 블라인드 풀이·문항 검토를 고친 내용까지 포함해 다시 합니다. 지문을 고치면 승인된 지문이 바뀝니다.',
    set: '오른쪽 칸에 마우스를 대거나 누르면 그 자리에 색이 나타나고, [변경]에 대면 미리보기, 누르면 글에 들어갑니다. 검토자의 수정 제안본 전체는 [제안본 불러오기]로 한 번에 넣습니다(모두 Ctrl+Z로 되돌리기).<br>[저장만](Ctrl+S)은 새 세트로 저장만 하고, [저장하고 다시 검토]는 저장한 세트를 지문 검토·문항 검토로 다시 검토한 뒤 멈춥니다.',
    import: '지문은 문단마다 빈 줄로 나누고, 문항은 ‘1. … ?’ 머리와 ①~⑤ 선지 모양으로 넣으세요. 정답은 알면 적고, 모르면 비워 두세요(블라인드 풀이로 확인).<br>소재·샘플은 비워도 됩니다. 샘플을 넣으면 그 지문 구조·문항 방식을 기준으로 검토합니다.',
  };
  $('edHint').innerHTML = hints[r.stage] || '';
  $('edSave').textContent = { final: '저장하고 최종 검토', set: '저장하고 다시 검토', import: '넣기' }[r.stage] || '저장하고 검토 이어 가기';
  $('edSaveOnly').hidden = r.stage === 'import' || (ED.paused && r.stage !== 'final');
  $('edSaveOnly').textContent = r.stage === 'final' || r.stage === 'set' ? '저장만 (Ctrl+S)' : '저장만 (멈춘 채로)';
  // 검토 제안본·피드백
  ED.prop = { p: r.proposalP || '', i: r.proposalI || '', a: r.proposalA || '' };
  $('edPropP').hidden = !ED.prop.p; $('edPropI').hidden = !ED.prop.i || !hasItems;
  ED.fb = r.stage === 'set' ? [['p', '지문 검토', r.reviewP], ['i', '문항 검토', r.reviewI]].filter(x => x[2]) : r.stage === 'final' && r.reviewF ? [['f', '최종 검토', r.reviewF]] : [];
  PX.ed = null; ED.fbCur = ''; $('edPxBtn').disabled = $('edPxLocal').disabled = false;
  // 제작 중에 자동으로 돈 문장 검토(같은 판)가 있으면 피드백 칸에 "빠른 검토"로 넣는다([반영] 가능)
  if (String(r.proofX || '').trim()) { PX.ed = { state: 'done', text: r.proofX, rows: proofRows(r.proofX), loop: true }; ED.fb.push(['x', '빠른 검토', '']); }
  rcOpen(r);   // 검토 모드: 지문 검토·문항 검토를 수정 사항마다 칸으로(cards.js)
  renderFbSeg();
  showFb(ED.fb.length ? ED.fb[0][0] : ''); edFbOpen(r.stage === 'set' && ED.fb.length > 0);
  $('edSym').hidden = true; S.edFocus = 'edPassage';
  ED.orig = edValue(); edDirty();
  S.editing = true; renderDecide(S.last);
  $('edModal').hidden = false; $('edPassage').focus(); $('edPassage').setSelectionRange(0, 0); $('edPassage').scrollTop = 0;
}
function renderFbSeg() {
  $('edFbBtn').hidden = !ED.fb.length;
  $('edFbSeg').innerHTML = ED.fb.map((x, i) => `<button data-fb="${x[0]}" class="${i ? '' : 'on'}">${x[1]}</button>`).join('');
  $('edFbSeg').querySelectorAll('[data-fb]').forEach(b => { b.onclick = () => showFb(b.dataset.fb); });
}
function showFb(k) {
  const x = ED.fb.find(f => f[0] === k);
  ED.fbCur = k;
  $('edFbSeg').querySelectorAll('[data-fb]').forEach(b => b.classList.toggle('on', b.dataset.fb === k));
  pvClear(); rcClear();
  if (RC.sets[k]) { rcRender(false); return; }
  if (k === 'x') { $('edFbBody').innerHTML = proofHtml(PX.ed, 'ed'); $('edFbBody').scrollTop = 0; return; }
  const t = x ? String(x[2]).replace(/===\s*수정 제안본 시작\s*===[\s\S]*?===\s*수정 제안본 끝\s*===/, '\n(수정 제안본은 위쪽 [제안본 불러오기] 버튼으로 편집 칸에 넣을 수 있습니다)') : '';
  $('edFbBody').innerHTML = t ? `<div class="wrap">${md(t)}</div>` : '<div class="placeholder">(피드백이 없습니다)</div>';
  $('edFbBody').scrollTop = 0;
}
function edFbOpen(on) { $('edColF').hidden = !on; $('edFbBtn').textContent = on ? '피드백 닫기' : '피드백 보기'; }
$('edFbBtn').onclick = () => edFbOpen($('edColF').hidden);
$('edFbClose').onclick = () => edFbOpen(false);

// 칸 전체를 바꾸되 Ctrl+Z로 되돌릴 수 있게
function replaceField(id, text) {
  const ta = $(id); ta.focus(); ta.select();
  if (!document.execCommand('insertText', false, text)) { ta.value = text; ta.dispatchEvent(new Event('input')); }
  ta.setSelectionRange(0, 0); ta.scrollTop = 0;
}
$('edPropP').onclick = () => guard(async () => {
  const ok = await ask('지문 검토 제안본', '지문 칸을 지문 검토자의 수정 제안본으로 바꿀까요?\n(바꾼 뒤 Ctrl+Z로 되돌릴 수 있습니다)', [{ t: '취소' }, { t: '바꾸기', v: true, cls: 'btn-navy' }]);
  if (ok) { replaceField('edPassage', ED.prop.p); toast('지문 칸에 제안본을 넣었습니다. 저장해야 반영됩니다.'); }
});
$('edPropI').onclick = () => guard(async () => {
  const ok = await ask('문항 검토 제안본', `문항 칸${ED.prop.a ? '과 정답 칸' : ''}을 문항 검토자의 수정 제안본으로 바꿀까요?\n(바꾼 뒤 Ctrl+Z로 되돌릴 수 있습니다)`, [{ t: '취소' }, { t: '바꾸기', v: true, cls: 'btn-navy' }]);
  if (!ok) return;
  replaceField('edItems', ED.prop.i); if (ED.prop.a) replaceField('edAnswers', ED.prop.a);
  $('edItems').focus(); toast('문항 칸에 제안본을 넣었습니다. 저장해야 반영됩니다.');
});

async function editBegin() {
  if (S.newMode || !S.last) { openEditor({ stage: 'import', ...(S.importSet || {}) }); return; }
  const js = S.last; if (!js || !js.editStage) return;
  if (js.running && js.editStage !== 'final' || js.running && js.phase === '최종검토') {
    const what = js.statusText.replace(/…$/, '');
    const ok = await ask('직접 수정', `지금 진행 중인 단계(${what})를 일시 정지하고 직접 고칩니다.\n\n• 지금 돌고 있던 단계의 결과는 저장되지 않습니다.\n• 저장하면 고친 내용까지 포함해 검토부터 다시 이어 갑니다.\n• 취소하면 멈췄던 단계부터 그대로 다시 진행합니다.`, [{ t: '취소' }, { t: '일시 정지하고 고치기', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  S.editing = true; S.wasRunning = false; renderEditBar(js);
  let r;
  try { r = await api.post('/api/edit/begin', { job: S.job }); } catch (e) { S.editing = false; renderEditBar(S.last); throw e; }
  openEditor(r);
}
$('btnEdit').onclick = () => guard(editBegin);
$('btnRvEdit').onclick = () => guard(editBegin);
$('btnImportClear').onclick = () => guard(async () => {
  const ok = await ask('넣은 세트 지우기', '넣어 둔 검토용 지문·문항을 지울까요?\n지우면 [▶ 시작]은 소재로 처음부터 만드는 작업이 됩니다.', [{ t: '취소' }, { t: '지우기', v: true, cls: 'btn-danger' }]);
  if (ok) { setImport(null); render(null); }
});

async function edClose(cancel) {
  if (cancel && edValue() !== ED.orig) {
    const ok = await ask('직접 수정 취소', ED.stage === 'import' ? '넣은 내용을 버리고 닫을까요?' : '고친 내용을 버리고 닫을까요?', [{ t: '계속 고치기' }, { t: '버리고 닫기', v: true, cls: 'btn-danger' }]);
    if (!ok) return;
  }
  $('edModal').hidden = true; S.editing = false;
  if (ED.stage === 'import') { render(null); return; }
  if (cancel) {
    const r = await api.post('/api/edit/cancel', { ...payload(), job: S.job });
    if (r.resumed) { S.runJob = S.job; S.wasRunning = true; toast('수정을 취소했습니다. 멈췄던 단계부터 다시 진행합니다.'); }
  }
  poll();
}
// keep: Ctrl+S — 창을 닫지 않고 저장만
async function edSave(review, keep) {
  if (ED.stage === 'import') {
    const p = $('edPassage').value;
    setImport(p.trim() ? { passage: p, items: $('edItems').value, answers: $('edAnswers').value } : null);
    if (keep) { ED.orig = edValue(); edDirty(); toast(S.importSet ? '넣어 두었습니다. [▶ 시작]을 누르면 검토 모드로 진행합니다.' : '지문이 비어 있어 넣은 세트를 지웠습니다.'); return; }
    $('edModal').hidden = true; S.editing = false; render(null);
    toast(S.importSet ? '넣어 두었습니다. 필요하면 ② 필수 요구 사항·③ 샘플을 넣고 [▶ 시작]을 누르세요.' : '지문이 비어 있어 넣은 세트를 지웠습니다.');
    return;
  }
  const r = await api.post('/api/edit/save', { ...payload(), job: S.job, stage: ED.stage, passage: $('edPassage').value, items: $('edItems').value, answers: $('edAnswers').value, review });
  if (keep && !r.started) {
    ED.orig = edValue(); edDirty();
    const tm = new Date().toTimeString().slice(0, 5);
    $('edSub').textContent = `${ED.base} · ${tm} ${r.changed ? '저장함' : '바뀐 내용 없음'}`;
    toast(r.msg || '저장했습니다.'); poll(); return;
  }
  $('edModal').hidden = true; S.editing = false;
  if (r.started) { S.runJob = S.job; S.wasRunning = true; S.pv = 0; S.iv = 0; S.hv = 0; }
  toast(r.msg || '저장했습니다.'); poll();
}
const isSaveKey = e => (e.ctrlKey || e.metaKey) && !e.altKey && (e.code === 'KeyS' || /^[sSㄴ]$/.test(e.key));
$('edCancel').onclick = () => guard(() => edClose(true));
$('edSave').onclick = () => guard(() => edSave(true));
$('edSaveOnly').onclick = () => guard(() => edSave(false));
$('edModal').addEventListener('keydown', e => {
  if (!$('modal').hidden) return;
  if (e.key === 'Escape') { e.preventDefault(); if (!$('edSym').hidden) { $('edSym').hidden = true; return; } guard(() => edClose(true)); return; }
  if (isSaveKey(e)) {
    e.preventDefault();
    if (ED.stage !== 'import' && $('edSaveOnly').hidden) { toast('일시 정지 중에는 [저장하고 검토 이어 가기]로 저장합니다.'); return; }
    guard(() => edSave(false, true));
  }
});
$('btnFinalReview').onclick = () => guard(async () => {
  if (!S.job) return;
  await api.post('/api/final-review', { ...payload(), job: S.job });
  S.runJob = S.job; S.wasRunning = true; toast('최종 검토를 시작합니다. 구조·지문·문항 기준을 다시 적용하고 오타·비문까지 살핍니다.'); poll();
});

// ── 단계 다시 하기 ─────────────────────────────────────────
// 지금 어느 단계에 있든, 고른 단계부터 다시 만들거나 다시 검토받는다(서버가 파일을 보관 폴더로 옮기거나 검토 전 판을 만든 뒤 이어서 하기).
const RW = { key: '', opts: [] };
async function rwOpen() {
  if (!S.job) return;
  const r = await api.get('/api/rewind?job=' + encodeURIComponent(S.job));
  RW.key = ''; RW.opts = r.options || [];
  const js = S.last;
  $('rwNow').innerHTML = `지금: <b>${esc(r.now)}</b>${r.src ? ' · 기준이 되는 지문·문항: <b>' + esc(r.src) + '</b>' : ''}${js && js.running ? '<br><span class="warn">진행 중 — 고르면 지금 단계를 바로 멈추고 되돌립니다.</span>' : ''}`;
  const box = $('rwList'); box.innerHTML = '';
  RW.opts.forEach(o => {
    const el = document.createElement('button'); el.type = 'button';
    el.className = 'rw-opt'; el.disabled = !o.ok;
    el.innerHTML = `<b>${esc(o.title)}</b><span>${esc(o.desc)}</span>${o.ok ? '' : `<span class="rw-why">${esc(o.why)}</span>`}`;
    el.onclick = () => {
      RW.key = o.key; box.querySelectorAll('.rw-opt').forEach(x => x.classList.toggle('on', x === el));
      $('rwGo').disabled = false; $('rwPause').disabled = !o.pause; if (!o.pause) $('rwPause').checked = false;
    };
    box.appendChild(el);
  });
  $('rwGo').disabled = true; $('rwPause').checked = false; $('rwPause').disabled = false;
  $('rwModal').hidden = false;
}
$('btnRewind').onclick = () => guard(rwOpen);
$('rwClose').onclick = () => { $('rwModal').hidden = true; };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('rwModal').hidden && $('modal').hidden) $('rwModal').hidden = true; });
$('rwGo').onclick = () => guard(async () => {
  const o = RW.opts.find(x => x.key === RW.key); if (!o || !S.job) return;
  const js = S.last;
  if (js && js.running) {
    const ok = await ask('진행 중인 작업 멈추기', `지금 진행 중인 단계를 바로 멈추고 ‘${o.title}’(으)로 되돌립니다.\n멈춘 단계의 결과는 저장되지 않습니다.`, [{ t: '취소' }, { t: '멈추고 되돌리기', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  const r = await api.post('/api/rewind', { ...payload(), job: S.job, target: o.key, pause: $('rwPause').checked });
  $('rwModal').hidden = true;
  S.reqSaved = $('req').value; reqBadge();
  S.runJob = S.job; S.wasRunning = true; resetView(); toast(r.msg || '다시 시작합니다.', 7000); poll();
});

// ── 검토 모드: 다음 단계 고르기 ─────────────────────────────
async function rvDecide(action) {
  if (!S.job) return;
  const js = S.last, k = js && js.rm ? js.rm.setV : '';
  if (action === 'finalize') {
    const ok = await ask('이대로 확정', `세트 v${k}을 최종본으로 정할까요?\n\n확정한 뒤에도 [✎ 직접 수정]으로 자유롭게 고칠 수 있고, [최종 검토 요청]으로 구조·지문·문항·형식(오타·비문)을 한 번에 점검할 수 있습니다.`, [{ t: '취소' }, { t: '확정', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  const r = await api.post('/api/review/decide', { ...payload(), job: S.job, action });
  if (r.started) { S.runJob = S.job; S.wasRunning = true; S.pv = 0; S.iv = 0; S.hv = 0; }
  S.reqSaved = $('req').value; reqBadge();
  toast(r.msg || '진행합니다.'); poll();
}
$('btnRvAi').onclick = () => guard(() => rvDecide('ai'));
$('btnRvFinal').onclick = () => guard(() => rvDecide('finalize'));
$('btnRvReview').onclick = () => guard(() => rvDecide('review'));

// ── 자주 쓰는 기호 ─────────────────────────────────────────
const SYMC = { ga: '㉠㉡㉢㉣㉤㉥㉦㉧㉨㉩㉪㉫㉬㉭', a: 'ⓐⓑⓒⓓⓔⓕⓖⓗⓘⓙⓚⓛ', gaa: '㉮㉯㉰㉱㉲㉳㉴㉵', A: 'ⒶⒷⒸⒹⒺ' };
const MARKS = [
  { k: 'ga', t: '㉠<구절>', d: '구절을 선택하고 누르면 감쌉니다 → 한글 파일: ‘㉠ 구절’처럼 원문자 뒤 구절에 밑줄 (다음 기호 자동)' },
  { k: 'a', t: 'ⓐ<구절>', d: '어휘 문항용 → 한글 파일: ‘ⓐ 구절’ + 밑줄 (다음 기호 자동)' },
  { k: 'u', t: '<u>구절</u>', d: '기호 없는 밑줄 → 한글 파일: 밑줄만 그은 구절' },
  { k: 'bx', t: '▣<구절>', d: '네모 → 한글 파일: 구절에 네모(글자 테두리). 발문이 묻는 표현이 지문에 처음 나온 자리에는 문항 제작 때 자동으로 붙습니다' },
  { k: 'brk', t: '[A] … [/A]', d: '문장·문단 구간을 선택해 감쌉니다 → 한글 파일: 구간 왼쪽에 [A] 대괄호(구간 높이에 맞춤). 이미 있으면 [B]로' },
  { k: 'bogi', t: '<보기>', d: '문항 칸에 한 줄로 → 한글 파일: <보기> 상자(표). 아래 줄부터 선지 ① 앞까지가 상자 안에 들어감' },
  { k: 'pt', t: '[3점]', d: '발문 끝에 → 한글 파일: ‘기호’ 글자 모양의 [3점]' },
  { k: 'ga2', t: '(가) · (나)', d: '지문 칸에 한 줄로 → 한글 파일: (가)·(나) 지문 제목 (주제 통합형). 다음 차례 자동' },
];
const PUNCT = ['·', '…', '―', '–', '※', '→', '←', '↔', '⇒', '⇔', '∴', '∵', '×', '÷', '±', '≠', '≤', '≥', '≒', '∼', '°', '℃', '%', '○', '●', '◎', '□', '■', '△', '▲', '▽', '▼', '◇', '◆', '☆', '★', '√', '∞'];
const PAIRS = ['‘’', '“”', '「」', '『』', '〈〉', '《》', '()', '[]'];
function fieldText() { return $('edPassage').value + '\n' + $('edItems').value; }
function nextCirc(k) { const t = fieldText(); for (const c of SYMC[k]) if (!t.includes(c)) return c; return SYMC[k][0]; }
function nextLetter() { const t = $('edPassage').value; for (const c of 'ABCDEFGH') if (!t.includes(`[${c}]`)) return c; return 'A'; }
function nextSub() { const t = $('edPassage').value; for (const c of '가나다라마') if (!new RegExp(`^\\s*\\(${c}\\)\\s*$`, 'm').test(t)) return c; return '가'; }

function buildSym() {
  const btn = (label, data, title, cls = 'sym') => `<button type="button" class="${cls}" ${data} title="${esc(title)}">${label}</button>`;
  let h = `<div class="sym-top"><b>자주 쓰는 기호</b><span id="symWhere"></span><span>· 구절을 드래그해 선택하고 누르면 감싸고, 선택 없이 누르면 그 자리에 넣습니다 · Esc 닫기</span></div>`;
  h += `<div class="sym-g"><div class="sym-h">한글 파일에서 모양이 바뀌는 표지</div><div class="sym-mk">` +
    MARKS.map(m => btn(`<span data-mklabel="${m.k}">${esc(m.t)}</span><em>${esc(m.d)}</em>`, `data-mk="${m.k}"`, m.d)).join('') + `</div>` +
    `<p class="sym-note">이 밖에 발문의 ‘적절하지 <u>않은</u>’·‘<u>아닌</u>’은 한글 파일에서 자동으로 밑줄이 그어지고, 곧은 따옴표(' ")는 둥근 따옴표(‘ ’ “ ”)로 바뀝니다. 발문·선지·&lt;보기&gt; 안의 [A]·&lt;보기&gt;는 ‘기호’ 글자 모양으로 바뀝니다.</p></div>`;
  const circ = (k, title) => `<div class="sym-g"><div class="sym-h">${title}</div><div class="sym-row">${[...SYMC[k]].map(c => btn(c, `data-circ="${c}"`, `${c} — 선택한 구절이 있으면 ${c}<구절>로 감쌈`)).join('')}</div></div>`;
  h += circ('ga', '원문자 ㉠ <small>선택한 구절이 있으면 ㉠<구절>(한글: 원문자 + 밑줄)로 감싸고, 없으면 기호만 넣습니다</small>');
  h += circ('a', '원문자 ⓐ <small>어휘 문항 표지</small>') + circ('gaa', '원문자 ㉮') + circ('A', '원문자 Ⓐ');
  h += `<div class="sym-g"><div class="sym-h">선지 번호</div><div class="sym-row">${[...'①②③④⑤⑥⑦⑧⑨⑩'].map(c => btn(c, `data-ins="${c}"`, c)).join('')}</div></div>`;
  h += `<div class="sym-g"><div class="sym-h">문장 부호·기호 <small>짝 기호는 선택한 글을 감쌉니다</small></div><div class="sym-row">` +
    PAIRS.map(p => btn(`${p[0]} ${p[1]}`, `data-pair="${esc(p)}"`, `${p[0]}…${p[1]} — 선택한 글을 감쌈`)).join('') +
    PUNCT.map(c => btn(c, `data-ins="${esc(c)}"`, c === '·' ? '가운뎃점 (·)' : c)).join('') + `</div></div>`;
  $('edSym').innerHTML = h;
  // 버튼을 눌러도 편집 칸의 커서·선택이 그대로 남게
  $('edSym').addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
  $('edSym').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.circ) symCirc(b.dataset.circ, true);
    else if (b.dataset.ins) edInsert(b.dataset.ins);
    else if (b.dataset.pair) edInsert(b.dataset.pair[0], b.dataset.pair[1]);
    else if (b.dataset.mk) symMark(b.dataset.mk);
    symLabels();
  });
}
function symTarget() {
  const w = $('symWhere'); if (!w) return;
  w.textContent = '넣을 칸: ' + ({ edPassage: '지문', edItems: '문항', edAnswers: '정답' }[S.edFocus] || '지문');
}
function symLabels() {
  const set = (k, t) => { const el = document.querySelector(`[data-mklabel="${k}"]`); if (el) el.textContent = t; };
  set('ga', `${nextCirc('ga')}<구절>`); set('a', `${nextCirc('a')}<구절>`);
  const L = nextLetter(); set('brk', `[${L}] … [/${L}]`); set('ga2', `(${nextSub()})`);
}
$('edSymBtn').onclick = () => { const p = $('edSym'); p.hidden = !p.hidden; if (!p.hidden) { symTarget(); symLabels(); } $(S.edFocus || 'edPassage').focus(); };

function edField() { const id = S.edFocus || 'edPassage'; const el = $(id); return el && !el.closest('[hidden]') ? el : $('edPassage'); }
// before + (선택한 글) + after 를 넣는다. 선택이 없으면 커서를 before와 after 사이에 둔다.
function edInsert(before, after = '', opt = {}) {
  const ta = edField(); ta.focus();
  const s = ta.selectionStart, e = ta.selectionEnd, v = ta.value, sel = v.slice(s, e);
  let pre = before, post = after;
  if (opt.line) { if (s > 0 && v[s - 1] !== '\n') pre = '\n' + pre; if (e < v.length && v[e] !== '\n') post += '\n'; else if (e >= v.length) post += '\n'; }
  const text = pre + sel + post;
  if (!document.execCommand('insertText', false, text)) { ta.setRangeText(text, s, e, 'end'); ta.dispatchEvent(new Event('input')); }
  if (!sel && after && !opt.line) { const p = s + pre.length; ta.setSelectionRange(p, p); }
}
function symCirc(c, wrapIfSel) {
  const ta = edField(); const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd);
  if (wrapIfSel && sel) {
    if (/[\n<>]/.test(sel)) { toast('표지로 감쌀 구절은 한 줄 안에서, < > 없이 골라 주세요.'); return; }
    edInsert(c + '<', '>');
  } else edInsert(c);
}
function symMark(k) {
  const ta = edField(); const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd);
  if (k === 'ga' || k === 'a') {
    if (/[\n<>]/.test(sel)) { toast('표지로 감쌀 구절은 한 줄 안에서, < > 없이 골라 주세요.'); return; }
    edInsert(nextCirc(k) + '<', '>');
  } else if (k === 'bx') {
    if (/[\n<>]/.test(sel)) { toast('네모를 칠 구절은 한 줄 안에서, < > 없이 골라 주세요.'); return; }
    edInsert('▣<', '>');
  } else if (k === 'u') edInsert('<u>', '</u>');
  else if (k === 'brk') { const L = nextLetter(); edInsert(`[${L}]`, `[/${L}]`); }
  else if (k === 'bogi') edInsert('<보기>', '', { line: true });
  else if (k === 'pt') edInsert(sel ? '' : ' [3점]', sel ? ' [3점]' : '');
  else if (k === 'ga2') edInsert(`(${nextSub()})`, '', { line: true });
}
buildSym();

// ── 지침 수정 ──────────────────────────────────────────────
const G = { key: null, area: '', orig: '', list: [] };
const gDirty = () => G.key !== null && $('gmText').value !== G.orig;
const gFile = f => f.replace(/^영역지침\\/, '').replace(/\\/g, ' · ').replace(/^과학 · /, '과학·기술 · ');
const gUrl = (p, area) => `${p}area=${encodeURIComponent(area || '')}`;

// 탭 위의 지침 이름도 고른 영역의 것으로
async function loadGuideMeta() {
  const area = S.area || '';
  document.querySelectorAll('[data-gk]').forEach(el => { el.textContent = AREAS[area] ? AREAS[area].t + ' 지침' : '지침'; });
  try {
    const r = await api.get(gUrl('/api/guides?', area));
    if (area !== (S.area || '')) return;
    G.list = r.guides;
    for (const g of r.guides) document.querySelectorAll(`[data-meta="${g.key}"]`).forEach(el => { el.textContent = `${gFile(g.file)} · ${g.modified} 수정`; });
  } catch (e) { }
}

// 지금 고른 영역의 지침을 연다. 영역을 아직 고르지 않은 새 작업이면 어느 영역의 것인지 묻는다
async function openGuide(key, area) {
  if (area === undefined) area = S.area || '';
  if (!G.list.length) await loadGuideMeta();
  const byArea = (G.list.find(g => g.key === key) || {}).byArea;
  if (byArea && !area && (S.newMode || !S.job) && $('guideModal').hidden) {
    area = await ask('어느 영역의 지침을 볼까요?', '영역마다 담당자 지침이 따로 있습니다.', Object.keys(AREAS).map(k => ({ t: AREAS[k].t, v: k })));
    if (!area) return;
  }
  const r = await api.get(gUrl(`/api/guide?key=${encodeURIComponent(key)}&`, area));
  G.key = key; G.area = r.area; G.orig = r.text = r.text.replace(/\r\n?/g, '\n');   // 입력 칸은 줄바꿈을 \n으로 바꾸므로 맞춰 둔다(고치지 않았는데 '수정됨'으로 보이던 문제)
  $('gmTitle').textContent = r.title;
  $('gmSub').textContent = `${gFile(r.file)} · 마지막 수정 ${r.modified}`;
  $('gmText').value = r.text; $('gmDirty').hidden = true; $('gmReset').disabled = !r.hasDefault;
  $('gmPick').hidden = !r.byArea;
  if (r.byArea) {
    $('gmRole').innerHTML = G.list.filter(g => g.byArea).map(g => `<option value="${g.key}">${esc(g.name)}</option>`).join('');
    $('gmRole').value = key;
    document.querySelectorAll('#gmArea [data-v]').forEach(b => { const on = b.dataset.v === G.area; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); if (!b.dataset.v) b.hidden = !on && !(S.job && !S.newMode && !S.area); });
    $('gmNote').textContent = G.area ? `${AREAS[G.area].t} 작업에만 쓰는 지침입니다. 다른 영역의 지침은 바뀌지 않습니다.` : '영역을 고르지 않은 작업이 쓰는 지침입니다.';
  }
  $('guideModal').hidden = false;
  const ta = $('gmText'); ta.focus(); ta.setSelectionRange(0, 0); ta.scrollTop = 0;
}
// 창 안에서 영역이나 담당자를 바꾼다(고치던 것이 있으면 먼저 묻는다)
async function switchGuide(key, area) {
  if (key !== G.key || area !== G.area) { if (await leaveGuide()) await openGuide(key, area); }
  $('gmRole').value = G.key;
}
document.querySelectorAll('#gmArea [data-v]').forEach(b => { b.onclick = () => guard(() => switchGuide(G.key, b.dataset.v)); });
$('gmRole').onchange = () => guard(() => switchGuide($('gmRole').value, G.area));

async function saveGuide() {
  if (G.key === null) return;
  const text = $('gmText').value;
  const r = await api.post('/api/guide', { key: G.key, area: G.area, text });
  G.orig = text; $('gmDirty').hidden = true;
  $('gmSub').textContent = `${gFile(r.file)} · 마지막 수정 ${r.modified}`;
  const when = S.last && S.last.running ? ' 지금 진행 중인 단계가 끝난 뒤, 다음 단계부터 적용됩니다.' : ' 다음 실행부터 적용됩니다.';
  toast(r.warn ? '저장했습니다. 주의: ' + r.warn : '저장했습니다.' + when, r.warn ? 9000 : 4000);
  loadGuideMeta();
}

// 저장하지 않은 것이 있으면 묻는다. 계속 고치겠다면 false
async function leaveGuide(what = '넘어가기') {
  if (!gDirty()) return true;
  const v = await ask('지침 수정', '저장하지 않은 수정 내용이 있습니다.', [{ t: '계속 수정' }, { t: `저장하지 않고 ${what}`, v: 'discard', cls: 'btn-danger' }, { t: `저장하고 ${what}`, v: 'save', cls: 'btn-navy' }]);
  if (!v) return false;
  if (v === 'save') await saveGuide();
  return true;
}
async function closeGuide() {
  if (!(await leaveGuide('닫기'))) return;
  $('guideModal').hidden = true; G.key = null;
}

$('gmText').addEventListener('input', () => { $('gmDirty').hidden = !gDirty(); });
$('gmSave').onclick = () => guard(saveGuide);
$('gmClose').onclick = () => guard(closeGuide);
$('gmReset').onclick = () => guard(async () => {
  const ok = await ask('기본값으로 되돌리기', '이 지침을 기본값(처음 설치된 판)으로 되돌립니다.\n지금 내용은 ‘지침백업’ 폴더에 보관됩니다.', [{ t: '취소' }, { t: '되돌리기', v: true, cls: 'btn-danger' }]);
  if (!ok) return;
  const r = await api.post('/api/guide-reset', { key: G.key, area: G.area });
  G.orig = r.text = r.text.replace(/\r\n?/g, '\n'); $('gmText').value = r.text; $('gmDirty').hidden = true;
  $('gmSub').textContent = `${gFile(r.file)} · 마지막 수정 ${r.modified}`;
  toast('기본값으로 되돌렸습니다.'); loadGuideMeta();
});
document.querySelectorAll('[data-guide]').forEach(b => { b.onclick = () => guard(() => openGuide(b.dataset.guide)); });
document.addEventListener('keydown', e => {
  if ($('guideModal').hidden || !$('modal').hidden) return;
  if (isSaveKey(e)) { e.preventDefault(); guard(saveGuide); }
  else if (e.key === 'Escape') { e.preventDefault(); guard(closeGuide); }
});
window.addEventListener('beforeunload', e => { if (gDirty()) { e.preventDefault(); e.returnValue = ''; } });

// ── 기출에서 고르기 ─────────────────────────────────────────
//   선택 열쇠: '<세트id>|P<묶음 번호>'(지문), '<세트id>|Q<문항 번호>'(문항). 담은 순서대로 GC.sel에 쌓인다.
const GC = { data: null, byId: {}, area: '', q: '', cur: null, sel: [] };
const EXAM_ORDER = { '06': 1, '09': 2, '11': 3, '예시': 4 };
const GC_AREAS = ['인문', '사회', '과학', '독서·작문'];
const CIRC = '①②③④⑤';
const shortLabel = s => `${s.year} ${s.exam}`;
const gcSorted = () => (GC.data ? GC.data.sets.slice().sort((a, b) =>
  (b.year || '').localeCompare(a.year || '') || (EXAM_ORDER[b.mon] || 0) - (EXAM_ORDER[a.mon] || 0) || GC_AREAS.indexOf(a.area) - GC_AREAS.indexOf(b.area)) : []);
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
    $('gcSub').textContent = `평가원 기출 ${d.count}세트 (${years[0] || ''}~${years[years.length - 1] || ''}학년도 · 인문 ${by['인문'] || 0} · 사회 ${by['사회'] || 0} · 과학 ${by['과학'] || 0}${by['독서·작문'] ? ' · 독서·작문 ' + by['독서·작문'] : ''})` + (d.warn ? ' · ⚠ ' + d.warn : '');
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
  ta.value = mode === 'append' ? mergeSample(ta.value, text) : text;
  ta.scrollTop = 0;
  // 기본 틀이 (가)·(나) 지문이면 지문 유형을 주제 통합형으로 맞춘다
  const main = gcGroups().find(g => g.gi.length);
  let note = '';
  if (main) {
    const two = main.gi.length > 1 && main.s.groups.filter((g, i) => main.gi.includes(i) && g.title).length > 1;
    if (two && $('optType').value !== '1') { $('optType').value = '1'; note = ' 기본 틀이 (가)·(나) 지문이라 지문 유형을 ‘주제 통합형’으로 바꿨습니다.'; }
    else if (!two && $('optType').value === '1') { $('optType').value = '0'; note = ' 기본 틀이 한 편짜리 지문이라 지문 유형을 ‘자동’으로 바꿨습니다.'; }
    // 영역을 아직 고르지 않았으면 기본 틀 샘플의 영역으로 맞춘다. 이미 고른 것은 바꾸지 않고 알려만 준다
    if (AREAS[main.s.area] && main.s.area !== S.area) {
      if ((!S.area || S.areaAuto) && (S.newMode || !S.job)) { setArea(main.s.area, true); note += ` 영역을 샘플과 같은 ‘${AREAS[main.s.area].t}’(으)로 맞췄습니다.`; }
      else if (S.area) note += ` 기본 틀 샘플은 ‘${AREAS[main.s.area].t}’ 지문인데 영역은 ‘${AREAS[S.area].t}’(으)로 골라 두었습니다.`;
    }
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

// ── 빠른 검토 = 문장 검토 (오타·맞춤법·띄어쓰기·비문·어색한 표현·중의) ─────────
//   제작 중에는 loop가 지문 검토·문항 검토와 함께 돌리고(탭 아래에 보임),
//   사용자는 오른쪽 '빠른 검토' 창이나 직접 수정 창의 [외부 AI 검토]·[로컬 AI 검토]로 언제든 따로 부른다(진행 중인 작업은 멈추지 않음).
//   엔진은 고른 것을 따르고 모델·노력만 가벼운 것으로 고정(Claude면 Sonnet 5.6·낮음, Gemini면 Hydrogen·낮음 — loop.ps1 Get-UseEngine).
const PX = { dock: null, ed: null };
let pxTimer = 0;
function proofRows(text) {
  const sec = (/###\s*2\.[^\n]*\n([\s\S]*?)(?=\n###\s*\d+\.|$)/.exec(String(text || '').replace(/\r\n/g, '\n')) || [])[1] || '';
  const strip = v => v.replace(/^`+|`+$/g, '');
  return sec.split('\n').map(l => l.trim()).filter(l => l.startsWith('|'))
    .map(l => l.replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim()))
    .filter(c => c.length >= 7 && c[0] !== '번호' && !/^:?-{2,}:?$/.test(c[0]))
    .map(c => ({ kind: c[1], type: c[2], where: c[3], from: strip(c[4]), to: strip(c[5]), why: c.slice(6).join(' | '), ctx: null }));
}
function proofSep(text, what) {
  if (!text) return '';
  const rows = proofRows(text), m = rows.filter(r => /필수/.test(r.kind)).length;
  const cnt = /^\(/.test(text.trim()) ? '' : ` — 필수 ${m}건 · 권고 ${rows.length - m}건${m ? ' (필수가 남으면 승인되지 않음)' : ''}`;
  return `<div class="sep">문장 검토 (${esc(what)}) — 오타·맞춤법·비문·어색한 표현·중의${cnt}</div>${md(text)}`;
}
const pxManual = r => String(r.to || '').trim() === '—';   // 수정안 '—' = 자동으로 고칠 수 없음(직접 판단)
const edProofFields = () => ['edPassage', 'edItems'].filter(id => !$(id).closest('.ed-col').hidden);
// kind: dock(오른쪽 창) · ed(직접 수정 창). 자리 찾기·색칠·반영은 apply.js
function proofHtml(x, kind) {
  if (!x) return '<div class="placeholder">(아직 검토하지 않았습니다. [외부 AI 검토]나 [로컬 AI 검토]를 누르면 지금 칸의 글을 검토합니다)</div>';
  if (x.state === 'running') {
    const loc = x.engine === 'local', pct = x.total ? Math.round(x.done / x.total * 100) : 0;
    return `<div class="px-run" role="status"><img src="${FX_WHO[loc ? 'local' : 'ext'].img}" alt=""><b>${loc ? '로컬 AI' : '외부 AI'}가 읽고 있어요</b><span>${Math.round((Date.now() - x.started) / 1000)}초${x.total ? ` · ${pct}%` : ''}</span><div class="px-bar${x.total ? '' : ' wait'}"><i style="width:${x.total ? pct : 30}%"></i></div><small>보통 ${loc ? '1분 안팎' : '30초~2분'} 걸립니다. 그동안 글을 고쳐도 됩니다(검토는 시작할 때의 글로 합니다).</small></div>`;
  }
  if (x.state === 'error') return `<div class="px-err"><b>검토하지 못했습니다</b><br>${esc(x.error || '')}</div>`;
  const rows = x.rows || [], must = rows.filter(r => /필수/.test(r.kind)).length;
  let h = `<div class="px-sum"><b>필수 ${must}건</b> · 권고 ${rows.length - must}건${x.sec ? ` · ${x.sec}초` : ''}${x.loop ? '' : x.engine === 'local' ? ' · 로컬 AI' : ' · 외부 AI'}${x.loop ? '<br><small>제작 중 검토와 함께 돈 결과입니다. 위쪽 [외부 AI 검토]·[로컬 AI 검토]를 누르면 지금 칸의 글로 다시 검토합니다.</small>' : ''}</div>`;
  if (x.note) h += `<div class="px-note">${esc(x.note)}</div>`;
  if (!rows.length) h += '<div class="placeholder">고칠 곳이 없습니다.</div>';
  const M = rows.length ? pvGet(kind) : null;
  h += '<ol class="px-list">' + rows.map((r, i) => {
    const manual = pxManual(r);
    const st = pvState(M, r);
    const diff = manual ? `<mark class="px-m">${esc(r.from)}</mark><span class="px-arrow">→</span><i class="px-self">직접 판단</i>`
      : `<del>${esc(r.from)}</del><span class="px-arrow">→</span><ins>${esc(r.to)}</ins>`;
    return `<li class="px-item ${/필수/.test(r.kind) ? 'must' : 'should'}${st.s === 'done' ? ' done' : ''}" data-i="${i}" data-k="${kind}"><div class="px-h"><span class="px-k">${esc(r.kind)}</span><span class="px-t">${esc(r.type)}</span><span class="px-w" title="${esc(r.where)}">${esc(r.where)}</span>${pvButtons(kind, i, st)}</div>`
      + `<div class="px-d">${diff}</div>${r.why ? `<div class="px-y">${esc(r.why)}</div>` : ''}</li>`;
  }).join('') + '</ol>';
  return h + `<details class="px-raw"><summary>검토 결과 전문</summary><div class="wrap">${md(x.text)}</div></details>`;
}
// 오른쪽 빠른 검토 창
const FX_WHO = {
  ext: { t: '외부 AI', img: 'study-gemini.svg', more: () => `<ul><li>왼쪽에서 고른 AI 엔진의 가벼운 모델이 읽습니다(지금 ${payload().provider === 'cc' ? 'Claude Sonnet' : 'Gemini Hydrogen'} · 노력 낮음).</li><li>문맥까지 읽고 오타·맞춤법·띄어쓰기·비문·어색한 표현·중의적 표현을 찾습니다.</li><li>보통 30초~2분 걸리고, 고른 엔진의 사용량을 조금 씁니다.</li></ul><button class="btn btn-xs btn-line" id="fxGuide">검토 지침 보기</button>` },
  local: { t: '로컬 AI', img: 'study-local.svg', more: () => '<ul><li>이 PC 안에서만 돕니다. 토큰도 인터넷도 쓰지 않고, 보통 1분 안팎 걸립니다.</li><li><b>규칙 검사</b>: 맞춤법·띄어쓰기·문장 부호, 호응·중의 신호</li><li><b>오타 보조</b>: 규칙으로 못 잡는 틀린 글자와 조사</li><li><b>뜻이 반대인 문장</b>: 지문에서 앞뒤가 반대인 문장, 참이어야 하는데 지문과 반대인 선지</li><li>작은 모델이라 놓치는 것이 있습니다. ‘(AI)’가 붙은 지적은 참고로만 보세요. 정답이나 논리는 판단하지 않습니다.</li></ul><button class="btn btn-xs btn-line" id="fxRules">내 맞춤법 규칙</button>' },
};
const FX = { open: localStorage.getItem('dokseo.fxOpen') === '1', key: '', tried: {}, more: '', text: '', n: 0 };
function fxSetOpen(v) {
  FX.open = v; localStorage.setItem('dokseo.fxOpen', v ? '1' : '0');
  $('fxDock').classList.toggle('open', v); FX.key = ''; fxRender();
}
function fxSourceInfo() {
  // 지금 '지문·문항'에 보이는 글: 작업이면 최신 지문·문항(최종본), 새 지문 화면이면 넣어 둔 검토용 세트
  const src = pxSource();
  if (!src || (!src.passage.trim() && !src.items.trim())) return null;
  const label = !S.newMode && S.job ? `작업 ‘${S.job.replace(/^\d{8}-\d{6}_/, '')}’의 지문·문항` : '넣어 둔 검토용 지문·문항';
  return { ...src, label, answers: pxAnswers(), job: !S.newMode && S.job ? S.job : '' };
}
function fxRestore() {
  // 작업을 바꾸면 그 작업에서 마지막으로 한 빠른 검토 결과를 다시 불러온다
  const job = !S.newMode && S.job ? S.job : '';
  if (!job || FX.tried[job] || (PX.dock && PX.dock.job === job)) return;
  FX.tried[job] = true;
  const id = localStorage.getItem('dokseo.fxLast.' + job); if (!id) return;
  api.get(`/api/proofread?job=${encodeURIComponent(job)}&id=${encodeURIComponent(id)}`).then(r => {
    if (PX.dock && PX.dock.state === 'running') return;
    const label = r.label || `작업 ‘${job.replace(/^\d{8}-\d{6}_/, '')}’의 지문·문항`;
    if (r.state === 'done') { PX.dock = { id, job, state: 'done', text: r.text, sec: r.sec, rows: proofRows(r.text), label, at: r.at, engine: r.engine, note: r.note }; FX.key = ''; fxRender(); }
    else if (r.state === 'running') { PX.dock = { id, job, state: 'running', started: Date.now(), label, engine: r.engine, done: r.done, total: r.total }; FX.key = ''; fxRender(); proofTick(); }
  }).catch(() => { });
}
function fxRender() {
  const x = PX.dock, job = !S.newMode && S.job ? S.job : '';
  const dot = $('fxDot'); dot.hidden = !x || x.state === 'error' || (x.state === 'done' && !(x.rows || []).length);
  dot.classList.toggle('run', !!(x && x.state === 'running'));
  dot.title = x && x.state === 'running' ? '빠른 검토 중' : '빠른 검토 결과가 있습니다';
  if (!FX.open) return;
  const stale = x && x.job !== job, show0 = x && !stale;
  const text = show0 && x.state === 'done' ? pvText('dock') : ''; if (text !== FX.text) { FX.text = text; FX.n++; }   // 글이 바뀌면 [반영]·[반영됨]을 다시 맞춘다
  const key = [FX.n, text ? pvBlocked() : '', S.editing, FX.more, payload().provider, !!fxSourceInfo(), x ? x.id + x.state + (x.rows || []).length : '-', job, stale, x && x.state === 'running' ? Math.round((Date.now() - x.started) / 1000) : ''].join('|');
  if (key === FX.key) return;
  FX.key = key;
  const b = $('fxBody'), keep = b.scrollTop, can = !!fxSourceInfo();
  const run = !!x && x.state === 'running', show = x && (!stale || run);
  const card = k => `<div class="fx-card ${k}${FX.more === k ? ' more' : ''}"><button class="fx-pick" data-fx="${k}"${can && !run ? '' : ' disabled'} aria-label="${FX_WHO[k].t}로 검토하기"><img src="${FX_WHO[k].img}" alt=""><b>${FX_WHO[k].t}</b></button><button class="fx-q" data-fxq="${k}" aria-expanded="${FX.more === k}" aria-controls="fxMore">설명<i></i></button></div>`;
  let h = `<div class="fx-cards${show ? ' mini' : ''}">${card('ext')}${card('local')}</div>`;
  if (FX.more) h += `<div class="fx-more ${FX.more}" id="fxMore">${FX_WHO[FX.more].more()}</div>`;
  if (!show) h += `<p class="fx-say">${can ? '지금 ‘지문·문항’에 있는 글을 검토해 문제가 있는 곳을 여기에 띄웁니다.' : '검토할 지문·문항이 없습니다. 작업을 고르거나, [✎ 검토할 지문·문항 넣기]로 글을 넣으세요.'}</p>`;
  else {
    const fix = x.state === 'done' && (x.rows || []).length && S.last && S.last.editStage && !S.editing
      ? '<button class="btn btn-sm btn-line" id="fxEdit" title="직접 수정 창을 열고 이 결과를 피드백 칸에 넣습니다. 자동 수정안이 없는 곳도 바로 고칠 수 있습니다">✎ 직접 수정 창에서 고치기</button>' : '';
    h += `<div class="fx-src${stale ? ' stale' : ''}">${esc(x.label || '')}${x.at ? ' · ' + esc(String(x.at).replace('T', ' ').slice(5, 16)) : ''}${stale ? ' — 다른 작업의 결과입니다' : ''}</div>` + proofHtml(x, 'dock') + fix;
  }
  if (!PV.on.startsWith('ed')) pvClear();   // 직접 수정 창의 색은 건드리지 않는다
  b.innerHTML = h;
  b.scrollTop = keep;
  b.querySelectorAll('[data-fx]').forEach(e => { e.onclick = () => guard(e.dataset.fx === 'ext' ? fxStart : fxLocalStart); });
  b.querySelectorAll('[data-fxq]').forEach(e => { e.onclick = () => { const k = e.dataset.fxq; FX.more = FX.more === k ? '' : k; fxRender(); const q = b.querySelector(`[data-fxq="${k}"]`); if (q) q.focus(); }; });
  if ($('fxGuide')) $('fxGuide').onclick = () => guard(() => openGuide('px'));
  if ($('fxRules')) $('fxRules').onclick = () => guard(() => openGuide('pl'));
  if ($('fxEdit')) $('fxEdit').onclick = () => guard(fxToEditor);
}
async function fxStart() {
  const src = fxSourceInfo();
  if (!src) { toast('검토할 지문·문항이 없습니다.'); return; }
  const r = await api.post('/api/proofread', { provider: payload().provider, job: src.job, passage: src.passage, items: src.items, label: src.label });
  PX.dock = { id: r.id, job: src.job, state: 'running', started: Date.now(), label: src.label };
  if (src.job) localStorage.setItem('dokseo.fxLast.' + src.job, r.id);
  FX.key = ''; fxRender(); proofTick();
}
// 로컬 AI(토큰 0): 서버가 로컬검토.py를 띄우고, 화면은 외부 AI와 똑같이 상태를 물으며 기다린다
async function fxLocalStart() {
  const src = fxSourceInfo();
  if (!src) { toast('검사할 지문·문항이 없습니다.'); return; }
  const r = await api.post('/api/proofread-local', { job: src.job, passage: src.passage, items: src.items, answers: src.answers, label: src.label });
  PX.dock = { id: r.id, job: src.job, state: 'running', started: Date.now(), label: r.label || src.label, engine: 'local' };
  if (src.job) localStorage.setItem('dokseo.fxLast.' + src.job, r.id);
  FX.key = ''; fxRender(); proofTick();
}
async function fxToEditor() {
  const x = PX.dock; if (!x || x.state !== 'done') return;
  await editBegin();
  if ($('edModal').hidden) return;
  PX.ed = { state: 'done', text: x.text, rows: proofRows(x.text), sec: x.sec, engine: x.engine, note: x.note };
  if (!ED.fb.find(f => f[0] === 'x')) { ED.fb.push(['x', '빠른 검토', '']); renderFbSeg(); }
  showFb('x'); edFbOpen(true); proofRender('ed');
}
function proofRender(k) {
  if (k === 'dock') { FX.key = ''; fxRender(); }
  else if (!$('edModal').hidden && ED.fbCur === 'x') {
    const b = $('edFbBody'), keep = b.scrollTop;
    pvClear(); b.innerHTML = proofHtml(PX.ed, 'ed'); b.scrollTop = keep;
  }
  $('edPxBtn').disabled = $('edPxLocal').disabled = !!(PX.ed && PX.ed.state === 'running');
}
async function proofStart(k) {
  const fields = edProofFields();
  const val = id => fields.includes(id) ? $(id).value : '';
  const passage = val('edPassage'), items = val('edItems');
  if (!passage.trim() && !items.trim()) { toast('검토할 글이 없습니다.'); return; }
  const r = await api.post('/api/proofread', { provider: payload().provider, job: S.newMode ? '' : (S.job || ''), passage, items, label: '직접 수정 창의 지문·문항' });
  PX.ed = { id: r.id, job: r.job || '', state: 'running', started: Date.now() };
  if (!ED.fb.find(f => f[0] === 'x')) { ED.fb.push(['x', '빠른 검토', '']); renderFbSeg(); }
  showFb('x'); edFbOpen(true);
  proofRender('ed'); proofTick();
}
async function proofLocalStart() {
  const fields = edProofFields();
  const val = id => fields.includes(id) ? $(id).value : '';
  const passage = val('edPassage'), items = val('edItems');
  if (!passage.trim() && !items.trim()) { toast('검사할 글이 없습니다.'); return; }
  const r = await api.post('/api/proofread-local', { job: S.newMode ? '' : (S.job || ''), passage, items, answers: $('edAnswers').value, label: '직접 수정 창의 지문·문항' });
  PX.ed = { id: r.id, job: r.job || '', state: 'running', started: Date.now(), engine: 'local' };
  if (!ED.fb.find(f => f[0] === 'x')) { ED.fb.push(['x', '빠른 검토', '']); renderFbSeg(); }
  showFb('x'); edFbOpen(true); proofRender('ed'); proofTick();
}
function proofTick() {
  clearTimeout(pxTimer);
  if (!['dock', 'ed'].some(k => PX[k] && PX[k].state === 'running')) return;
  pxTimer = setTimeout(async () => {
    for (const k of ['dock', 'ed']) {
      const x = PX[k];
      if (!x || x.state !== 'running') continue;
      try {
        const r = await api.get(`/api/proofread?job=${encodeURIComponent(x.job)}&id=${encodeURIComponent(x.id)}`);
        if (PX[k] !== x) continue;
        if (r.state === 'done') {
          Object.assign(x, { state: 'done', text: r.text, sec: r.sec, rows: proofRows(r.text), at: r.at || x.at, note: r.note });
          const m = x.rows.filter(w => /필수/.test(w.kind)).length;
          chime();
          const away = k === 'dock' ? !FX.open : $('edModal').hidden;
          if (away) toast(`빠른 검토가 끝났습니다 — 필수 ${m}건 · 권고 ${x.rows.length - m}건${k === 'dock' ? '. 오른쪽 [빠른 검토] 창을 펼쳐 보세요.' : ''}`, 6000);
        } else if (r.state === 'error') Object.assign(x, { state: 'error', error: r.error });
        else { x.done = r.done; x.total = r.total; }
      } catch (e) { /* 다음 번에 다시 묻는다 */ }
      proofRender(k);
    }
    proofTick();
  }, 2000);
}
function proofClick(e) {
  const f = e.target.closest('[data-pf]');
  if (f) {
    const row = PX.ed && PX.ed.rows && PX.ed.rows[+f.dataset.pf], hit = row && pvState(pvGet('ed'), row).hit;
    if (!hit) { toast('원문 구절을 칸에서 찾지 못했습니다.'); return; }
    pvClear(); const w = pvSplit($('edColP').hidden ? '' : $('edPassage').value, hit), ta = $(w.k === 'p' ? 'edPassage' : 'edItems'); ta.focus(); ta.setSelectionRange(w.a, w.b);
  }
}
$('edFbBody').addEventListener('click', e => { if (ED.fbCur === 'x') proofClick(e); });
$('edPxBtn').onclick = () => guard(() => proofStart('ed'));
$('edPxLocal').onclick = () => guard(proofLocalStart);
$('edNara').onclick = () => { const f = edProofFields(); naraOpen(f.includes('edPassage') ? $('edPassage').value : '', f.includes('edItems') ? $('edItems').value : ''); };

// ── 바른한글(나라 맞춤법 검사기) ─────────────────────────────
//   사이트가 프로그램 접속을 막아 두었으므로(봇 확인) 자동 검사는 하지 않는다.
//   글을 1,000자 이하 조각으로 나눠 복사해 주고, 기본 브라우저로 사이트를 연다 → 사용자가 붙여 넣고 [검사하기].
const NARA = { chunks: [], done: {}, opened: false, src: { passage: '', items: '' }, clean: localStorage.getItem('dokseo.naraClean') !== '0' };
const NARA_LIMIT = 1000;
function naraPrep(s) { return NARA.clean ? s.replace(/[㉠-㉻ⓐ-ⓩⒶ-Ⓩ▣]/g, '').replace(/<(?!\s*보\s*기\s*>)([^<>\n]{1,40})>/g, '$1') : s; }
function naraChunks(passage, items) {
  const blocks = [];
  String(passage || '').replace(/\r\n/g, '\n').split(/\n\s*\n/).map(b => b.trim()).filter(Boolean)
    .forEach((b, i) => blocks.push({ t: naraPrep(b), w: `지문 ${i + 1}문단` }));
  String(items || '').replace(/\r\n/g, '\n').split(/\n(?=\s*\d{1,2}\s*\.\s)/).map(b => b.trim()).filter(Boolean)
    .forEach(b => { const m = /^\s*(\d{1,2})\s*\./.exec(b); blocks.push({ t: naraPrep(b), w: m ? `문항 ${m[1]}번` : '문항' }); });
  const parts = [];
  for (const b of blocks) {
    if (b.t.length <= NARA_LIMIT) { parts.push(b); continue; }
    let cur = '';   // 긴 덩어리는 문장 끝에서 자른다
    for (const s of b.t.split(/(?<=[.?!])\s+/)) {
      if (cur && (cur + ' ' + s).length > NARA_LIMIT) { parts.push({ t: cur, w: b.w + '(나눔)' }); cur = ''; }
      cur = cur ? cur + ' ' + s : s;
      while (cur.length > NARA_LIMIT) { parts.push({ t: cur.slice(0, NARA_LIMIT), w: b.w + '(나눔)' }); cur = cur.slice(NARA_LIMIT); }
    }
    if (cur) parts.push({ t: cur, w: b.w + '(나눔)' });
  }
  const out = [];
  for (const p of parts) {
    const last = out[out.length - 1];
    if (last && last.t.length + 2 + p.t.length <= NARA_LIMIT) { last.t += '\n\n' + p.t; last.w2 = p.w; }
    else out.push({ t: p.t, w: p.w, w2: '' });
  }
  return out;
}
function naraOpen(passage, items) {
  NARA.src = { passage: passage || '', items: items || '' };
  NARA.chunks = naraChunks(NARA.src.passage, NARA.src.items); NARA.done = {};
  if (!NARA.chunks.length) { toast('검사할 글이 없습니다.'); return; }
  naraRender(); $('naraModal').hidden = false;
}
function naraRender() {
  const n = NARA.chunks.length;
  $('naraSub').textContent = `글을 ${n}조각(조각마다 ${NARA_LIMIT.toLocaleString()}자 이하)으로 나눴습니다. [복사]한 뒤 사이트 입력 칸에 붙여 넣고(Ctrl+V) [검사하기]를 누르세요. 결과는 사이트에서 봅니다.`;
  $('naraBody').innerHTML = NARA.chunks.map((c, i) => `<div class="nara-row${NARA.done[i] ? ' done' : ''}"><div class="nara-h"><b>조각 ${i + 1}</b><span>${esc(c.w)}${c.w2 ? ' ~ ' + esc(c.w2) : ''} · ${c.t.length.toLocaleString()}자</span><div class="grow"></div>`
    + `<button class="btn btn-sm ${NARA.done[i] ? 'btn-line' : 'btn-navy'}" data-nara="${i}">${NARA.done[i] ? '다시 복사' : (NARA.opened ? '복사' : '복사하고 사이트 열기')}</button></div>`
    + `<div class="nara-p">${esc(c.t.slice(0, 160))}${c.t.length > 160 ? '…' : ''}</div></div>`).join('');
  $('naraClean').checked = NARA.clean;
}
async function naraCopy(i) {
  const c = NARA.chunks[i]; if (!c) return;
  let ok = false;
  try { await navigator.clipboard.writeText(c.t); ok = true; } catch (e) {
    const ta = document.createElement('textarea'); ta.value = c.t; document.body.appendChild(ta); ta.select();
    try { ok = document.execCommand('copy'); } catch (e2) { ok = false; }
    ta.remove();
  }
  if (!ok) { toast('복사하지 못했습니다. 조각 글을 직접 선택해 복사해 주세요.'); return; }
  NARA.done[i] = true;
  if (!NARA.opened) { NARA.opened = true; try { await api.post('/api/open-nara', {}); } catch (e) { window.open('https://nara-speller.co.kr/speller/', '_blank'); } }
  naraRender();
  toast(`조각 ${i + 1}(전체 ${NARA.chunks.length}개)을 복사했습니다 — 바른한글 입력 칸에 붙여 넣고(Ctrl+V) [검사하기]를 누르세요.`, 6000);
}
$('naraBody').addEventListener('click', e => { const b = e.target.closest('[data-nara]'); if (b) naraCopy(+b.dataset.nara); });
$('naraClose').onclick = () => { $('naraModal').hidden = true; };
$('naraOpenSite').onclick = () => guard(async () => { NARA.opened = true; await api.post('/api/open-nara', {}); naraRender(); });
$('naraClean').onchange = e => { NARA.clean = e.target.checked; localStorage.setItem('dokseo.naraClean', NARA.clean ? '1' : '0'); NARA.chunks = naraChunks(NARA.src.passage, NARA.src.items); NARA.done = {}; naraRender(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('naraModal').hidden) $('naraModal').hidden = true; });
['edPassage', 'edItems'].forEach(id => $(id).addEventListener('input', () => { if (PX.ed && PX.ed.state === 'done') proofRender('ed'); }));
function splitView(t) {
  t = String(t || '').replace(/\r\n/g, '\n');
  const p = /\[지문\][^\n]*\n([\s\S]*?)(?=\n\[문항\]|\n\[정답\]|$)/.exec(t), i = /\[문항\][^\n]*\n([\s\S]*?)(?=\n\[정답\]|$)/.exec(t);
  return { passage: p ? p[1].trim() : '', items: i ? i[1].trim() : '' };
}
// 정답표(로컬 AI가 '참이어야 할 선지'를 고르는 데 쓴다)
function pxAnswers() {
  if (!S.newMode && S.last && S.last.view) return (/\n\[정답\]\s*([^\n]*)/.exec(String(S.last.view)) || [])[1] || '';
  return (S.importSet && S.importSet.answers) || '';
}
function pxSource() {
  if (!S.newMode && S.last && S.last.view && S.last.view.trim()) return splitView(S.last.view);
  if (S.importSet) return { passage: S.importSet.passage || '', items: S.importSet.items || '' };
  return null;
}
$('fxTab').onclick = () => fxSetOpen(true);
// 입력·실행 창(왼쪽) 열고 닫기 — 닫은 상태는 다음에 열어도 유지
function leftSetOpen(v) {
  localStorage.setItem('dokseo.leftOpen', v ? '1' : '0');
  document.querySelector('main.body').classList.toggle('left-closed', !v);
}
$('leftClose').onclick = () => leftSetOpen(false);
$('leftOpen').onclick = () => leftSetOpen(true);
$('leftCont').onclick = () => $('btnCont').click();
$('leftStop').onclick = () => $('btnStop').click();
leftSetOpen(localStorage.getItem('dokseo.leftOpen') !== '0');
$('fxClose').onclick = () => fxSetOpen(false);
$('fxDock').classList.toggle('open', FX.open);
setInterval(() => { if (FX.open && PX.dock && PX.dock.state === 'running') fxRender(); }, 1000);

// ── 한글 파일 추출 ─────────────────────────────────────────
const EX = { job: null, last: '' };
EX.errors = { q: '', hs: '' }; EX.loaded = { q: false, hs: false };
const DEFAULT_COVER = '2028학년도 OMEGA 모의고사 문제지 1회';
const DEFAULT_COVER_H = '국어　영역　1회　해설';
EX.kind = localStorage.getItem('dokseo.exKind') === 'hs' ? 'hs' : 'q';
// 양식은 종류마다 따로: q = 문제지(기본 OMEGA_독서), hs = 해설지(기본 해설지). 기본 양식이 없는 설치본은 직접 넣은 양식만 쓴다
const TPL_DEF = { q: 'OMEGA_독서', hs: '해설지' };
const TPL_BUILTIN_LABEL = { q: 'OMEGA 독서 문제지 (기본)', hs: 'OMEGA 국어 해설지 (기본)' };
const TPL_KEY = { q: 'dokseo.exTpl', hs: 'dokseo.exTplH' };
EX.sel = { q: localStorage.getItem(TPL_KEY.q) || TPL_DEF.q, hs: localStorage.getItem(TPL_KEY.hs) || TPL_DEF.hs };
EX.lists = { q: [], hs: [] };
Object.defineProperty(EX, 'tpl', { get() { return EX.sel[EX.kind]; }, set(v) { EX.sel[EX.kind] = v; } });
Object.defineProperty(EX, 'tpls', { get() { return EX.lists[EX.kind]; }, set(v) { EX.lists[EX.kind] = v; } });
const exTplInfo = () => EX.tpls.find(t => t.name === EX.tpl) || null;
const exCoverKey = () => (EX.kind === 'hs' ? 'dokseo.exCoverH' : 'dokseo.exCover') + (EX.tpl === TPL_DEF[EX.kind] ? '' : '.' + EX.tpl);
const exCoverDef = () => {
  const t = exTplInfo(), def = EX.kind === 'hs' ? DEFAULT_COVER_H : DEFAULT_COVER;
  return !t ? '' : t.builtin || !t.cover ? def : t.cover;
};
const exGapKey = () => EX.tpl === 'OMEGA_독서' ? 'dokseo.exGap' : 'dokseo.exGap.' + EX.tpl;
function hasTemplate() {
  const t = exTplInfo();
  return !!t && !t.error && !$('exTplAdd').disabled;
}
const exReady = js => !!(js && (EX.kind === 'hs' ? js.hasHs : js.canExport));

function exSrcHtml(js) {
  if (EX.kind === 'hs') {
    if (js.hsOk) return `<b>검토를 통과한 해설</b>(최종_해설.md)로 만듭니다.`;
    if (js.hsPending && js.hasHs) return `<span class="warn">해설을 쓴 뒤 최종본이 바뀌었거나 아직 해설 검토 승인 전입니다.</span> 가장 최근 해설로 만듭니다. [이어서 하기]로 해설을 마친 뒤 다시 추출하는 것이 좋습니다.`;
    if (js.hasHs) return `<span class="warn">아직 해설 검토 승인 전입니다.</span> 가장 최근 해설 원고로 만듭니다.`;
    return `<span class="warn">아직 해설이 없습니다.</span> 최종 검토가 끝난 뒤 [이어서 하기]를 누르면 해설 작성·검토(5단계)를 하고, 그다음 추출할 수 있습니다.`;
  }
  return js.final
    ? `<b>최종 승인된 지문·문항</b>(${esc(js.job)})으로 만듭니다.`
    : `<span class="warn">아직 최종 승인 전입니다.</span> 지금까지 나온 지문·문항(지문과문항.md)으로 만듭니다.`;
}
function setExKind(k, js) {
  EX.kind = k;
  if (!$('exTplAdd').disabled) $('exTplStatus').hidden = true;
  document.querySelectorAll('#exKind [data-kind]').forEach(b => b.classList.toggle('on', b.dataset.kind === k));
  $('exCover').value = localStorage.getItem(exCoverKey()) || exCoverDef();
  $('exGapF').hidden = k === 'hs';
  fillTplSel(); renderTpl(true);
  if (!EX.lists[k].length && !$('exModal').hidden) loadTpls().catch(() => { });
  $('exHintQ').hidden = k === 'hs'; $('exHintH').hidden = k !== 'hs';
  if (js) { $('exSrc').innerHTML = exSrcHtml(js); renderExport(js); }
}
document.querySelectorAll('#exKind [data-kind]').forEach(b => { b.onclick = () => { localStorage.setItem('dokseo.exKind', b.dataset.kind); setExKind(b.dataset.kind, S.last); }; });

function renderExport(js) {
  const st = $('exStatus'), e = js && js.exp;
  const running = !!(e && e.state === 'running');
  $('exGo').disabled = running || !exReady(js) || !hasTemplate();
  $('exGo').textContent = e && e.state === 'done' ? '다시 추출' : '추출';
  ['exHwp', 'exPdf', 'exFolder'].forEach(id => { $(id).hidden = !(e && e.state === 'done'); });
  if (!e) { st.hidden = true; return; }
  st.hidden = false;
  if (running) { st.className = 'ex-status run'; st.innerHTML = `<span class="spin"></span>${esc(e.step || '추출하는 중')}…`; return; }
  if (e.state === 'done') {
    const name = String(e.hwp || '').split(/[\\/]/).pop();
    const w = (e.warnings || []).length ? `<ul>${e.warnings.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
    st.className = 'ex-status ok'; st.innerHTML = `<b>✓ ${esc(name)}</b>${esc(e.summary || '')}${e.source ? ' · ' + esc(e.source) + '로 만듦' : ''}${w}`; return;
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

// ── 사용자가 등록한 한글 양식 ──
async function loadTpls(select) {
  const k = EX.kind;
  let list;
  EX.errors[k] = '';
  try { list = (await api.get('/api/templates?kind=' + k)).templates || []; }
  catch (e) { list = []; EX.errors[k] = e.message; }
  EX.lists[k] = list; EX.loaded[k] = true;
  if (select) EX.sel[k] = select;
  if (!list.some(t => t.name === EX.sel[k])) EX.sel[k] = (list.find(t => t.builtin) || list.find(t => !t.error) || list[0])?.name || '';
  if (EX.kind !== k) return;            // 그사이 종류를 바꿨으면 화면은 그대로
  fillTplSel();
  renderTpl(true);
}
function fillTplSel() {
  const list = EX.tpls;
  $('exTplSel').disabled = !list.length;
  if (!list.length) {
    $('exTplSel').innerHTML = `<option value="">${EX.loaded[EX.kind] ? '넣은 양식 없음' : '양식 목록을 읽는 중…'}</option>`;
    return;
  }
  $('exTplSel').innerHTML = list.map(t => `<option value="${esc(t.name)}">${esc(t.builtin ? TPL_BUILTIN_LABEL[EX.kind] : t.name)}${t.source && !t.builtin ? ' — ' + esc(t.source) : ''}${t.error ? ' (읽기 실패)' : ''}</option>`).join('');
  $('exTplSel').value = EX.tpl;
}
function renderTpl(reset) {
  const t = exTplInfo();
  $('exTplDel').hidden = !t || t.builtin;
  $('exGo').disabled = !hasTemplate() || !exReady(S.last) || S.last?.exp?.state === 'running';
  $('exCover').disabled = !hasTemplate();
  $('exTplRep').innerHTML = !t && !EX.loaded[EX.kind] ? '<li>양식 목록을 읽는 중…</li>' : !t ? '<li>위의 ‘＋ 한글 파일로 양식 추가’에서 .hwp 또는 .hwpx 파일을 선택하세요.</li>' : t.error ? `<li class="err">${esc(t.error)}</li>` : (t.report || []).map(x => `<li>${esc(x)}</li>`).join('');
  $('exTplSum').textContent = !t ? (EX.loaded[EX.kind] ? EX.errors[EX.kind] || '한글 파일을 추가하면 추출할 수 있습니다.' : '양식에서 찾은 것') : t.builtin ? '양식에서 찾은 것' : `양식에서 찾은 것 (${t.source || t.name})`;
  if (reset) {
    $('exCover').value = localStorage.getItem(exCoverKey()) || exCoverDef();
    if (EX.kind !== 'hs') $('exGap').value = localStorage.getItem(exGapKey()) || String(t && t.gap != null ? t.gap : 2);
  }
}
$('exTplSel').onchange = () => { $('exTplStatus').hidden = true; EX.tpl = $('exTplSel').value; localStorage.setItem(TPL_KEY[EX.kind], EX.tpl); renderTpl(true); };
$('exTplAdd').onclick = () => { $('exTplFile').value = ''; $('exTplFile').click(); };
$('exTplFile').onchange = () => guard(async () => {
  const f = $('exTplFile').files[0]; if (!f) return;
  const name = f.name.replace(/\.hwpx?$/i, '').replace(/[\\/:*?"<>|\s]+/g, ' ')
    .replace(/^[ ._]+/, '').slice(0, 40).replace(/[ .]+$/, '') || '내 양식';
  if (EX.tpls.some(t => t.name.toLowerCase() === name.toLowerCase())) {
    const ok = await ask('양식 추가', `'${name}' 양식이 이미 있습니다. 이 파일로 바꿀까요?`, [{ t: '취소' }, { t: '바꾸기', v: true, cls: 'btn-navy' }]);
    if (!ok) return;
  }
  const st = $('exTplStatus');
  st.hidden = false; st.className = 'ex-status run'; st.innerHTML = '<span class="spin"></span>양식 파일을 보내는 중…';
  const kind = EX.kind;
  function setUploading(busy) {
    $('exTplAdd').disabled = $('exTplDel').disabled = busy;
    document.querySelectorAll('#exKind [data-kind]').forEach(b => { b.disabled = busy; });
    $('exGo').disabled = !hasTemplate() || !exReady(S.last) || S.last?.exp?.state === 'running';
  }
  setUploading(true);
  try {
    const r = await fetch(`/api/template-add?name=${encodeURIComponent(name)}&file=${encodeURIComponent(f.name)}&kind=${kind}`, { method: 'POST', headers: { 'X-Dokseo': '1', 'Content-Type': 'application/octet-stream' }, body: f });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { st.className = 'ex-status err'; st.innerHTML = `<b>양식을 넣지 못했습니다</b>${esc(j.error || ('오류 ' + r.status))}`; return; }
    for (let i = 0; i < 200; i++) {
      await new Promise(res => setTimeout(res, 1500));
      const s = await api.get('/api/template-add?id=' + encodeURIComponent(j.id)).catch(() => ({ state: 'running' }));
      if (s.state === 'running') { st.innerHTML = `<span class="spin"></span>${esc(s.step || '양식을 읽는 중')}…`; continue; }
      if (s.state === 'done') {
        localStorage.setItem(TPL_KEY[kind], s.name);
        EX.sel[kind] = s.name;
        if (EX.kind === kind) await loadTpls(s.name);
        $('exTplInfo').open = true;
        st.className = 'ex-status ok'; st.innerHTML = `<b>✓ 양식 '${esc(s.name)}'을 넣었습니다</b>‘양식에서 찾은 것’을 확인하고 [추출]을 누르세요.`;
      } else { st.className = 'ex-status err'; st.innerHTML = `<b>양식을 넣지 못했습니다</b>${esc(s.error || '알 수 없는 오류')}`; }
      return;
    }
    throw new Error('양식 등록 시간이 초과되었습니다. 한글 창을 확인해 주세요.');
  } catch (e) {
    st.className = 'ex-status err';
    st.textContent = e.message;
  } finally {
    setUploading(false);
  }
});
$('exTplDel').onclick = () => guard(async () => {
  const t = exTplInfo(); if (!t || t.builtin) return;
  const ok = await ask('양식 지우기', `양식 '${t.name}'을 이 프로그램에서 지울까요?\n(넣었던 원래 한글 파일과 이미 만든 ${EX.kind === 'hs' ? '해설지' : '문제지'}는 그대로입니다)`, [{ t: '취소' }, { t: '지우기', v: true, cls: 'btn-danger' }]);
  if (!ok) return;
  await api.post('/api/template-del', { name: t.name, kind: EX.kind });
  $('exTplStatus').hidden = true;
  localStorage.removeItem(TPL_KEY[EX.kind]);
  await loadTpls();
  toast(`양식 '${t.name}'을 지웠습니다.`);
});

$('btnExport').onclick = () => {
  const js = S.last; if (!js) return;
  $('exStart').value = localStorage.getItem('dokseo.exStart') || '1';
  $('exGap').value = localStorage.getItem(exGapKey()) || '2';
  setExKind(EX.kind, js);
  $('exModal').hidden = false;
  loadTpls().catch(() => { });
};
$('exClose').onclick = () => { $('exModal').hidden = true; };
$('exGo').onclick = () => guard(async () => {
  const cover = $('exCover').value.trim() || exCoverDef();
  localStorage.setItem(exCoverKey(), cover);
  localStorage.setItem('dokseo.exStart', $('exStart').value || '1');
  if (EX.kind === 'q' && $('exGap').value !== '') localStorage.setItem(exGapKey(), $('exGap').value);
  await api.post('/api/export', { job: S.job, kind: EX.kind, cover, start: +$('exStart').value || 1, gap: $('exGap').value === '' ? -1 : +$('exGap').value, template: EX.tpl });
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
