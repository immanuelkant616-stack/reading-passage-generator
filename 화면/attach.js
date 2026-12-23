// 파일 첨부 — ① 소재(첨부 + 연계율)와 ③ 샘플(첨부하면 지문·문항을 갈라 자동으로 추가)
const AT = { file: null, busy: false };   // file: { name, text, chars, cut }
const AT_RATIO = 'dokseo.linkRatio';

function atRatio() { return +$('atRatio').value; }
function atPaintRatio() {
  const r = $('atRatio'), on = !!AT.file;
  $('atPct').textContent = r.value + '%';
  r.style.setProperty('--p', ((r.value - r.min) / (r.max - r.min) * 100) + '%');
  $('atLink').classList.toggle('off', !on); r.disabled = !on;
  $('atLink').title = on ? `지문 내용의 약 ${r.value}%를 첨부한 파일에서, 나머지를 따로 조사한 자료에서 가져와 구조를 짭니다` : '파일을 첨부하면 조절할 수 있습니다';
}
function setAttach(a) {
  AT.file = a && a.text ? { name: a.name || '첨부 파일', text: a.text, chars: a.chars || a.text.length, cut: !!a.cut } : null;
  if (a && a.ratio) $('atRatio').value = a.ratio;
  $('atChip').hidden = !AT.file; $('atAdd').hidden = !!AT.file;
  if (AT.file) { $('atName').textContent = AT.file.name; $('atChip').title = `${AT.file.name} — 글 ${AT.file.chars.toLocaleString()}자`; }
  atPaintRatio();
}
function attachPayload() { return AT.file ? { name: AT.file.name, text: AT.file.text, ratio: atRatio() } : null; }

async function atSend(file, use) {
  const r = await fetch(`/api/attach?use=${use}&file=${encodeURIComponent(file.name)}`, { method: 'POST', headers: { 'X-Dokseo': '1', 'Content-Type': 'application/octet-stream' }, body: file });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ('파일을 읽지 못했습니다 (오류 ' + r.status + ')'));
  return j;
}
function atBusy(btn, on) {
  AT.busy = on; btn.classList.toggle('busy', on); btn.disabled = on;
  btn.lastChild.textContent = on ? '읽는 중…' : '파일 첨부';
}
async function atTopic(file) {
  if (AT.busy || !file) return;
  const b = $('atAdd'); atBusy(b, true);
  try {
    const j = await atSend(file, 'topic');
    setAttach({ name: file.name, text: j.text, chars: j.chars, cut: j.cut });
    toast(j.cut ? `첨부했습니다. 글이 길어(${j.chars.toLocaleString()}자) 앞부분 ${j.text.length.toLocaleString()}자까지만 씁니다.` : `첨부했습니다 (글 ${j.chars.toLocaleString()}자).${S.job ? ' 새로 [시작]하는 작업부터 쓰입니다.' : ''}`, 5000);
  } finally { atBusy(b, false); }
}

// ── 샘플 합치기 ──
// 샘플 글을 지문 부분과 문항 부분으로 가른다(loop.ps1의 Split-Sample과 같은 규칙)
function splitSample(text) {
  const L = text.replace(/\r\n/g, '\n').split('\n');
  let k = -1;
  for (let i = 0; i < L.length && k < 0; i++) {
    if (/^\s*■\s*샘플 문항/.test(L[i])) { k = i; break; }
    if (!/^\s*\d{1,2}\s*[.．]\s*\S/.test(L[i])) continue;
    if (/[?？]/.test(L[i]) || L.slice(i + 1, i + 10).some(x => /^\s*①/.test(x))) k = i;
  }
  return k < 0 ? [text.trim(), ''] : [L.slice(0, k).join('\n').trim(), L.slice(k).join('\n').trim()];
}
// 있던 샘플 뒤에 새 샘플을 붙인다. 지문은 지문끼리, 문항은 문항끼리 모아야 문항이 지문에 섞이지 않는다
function mergeSample(old, add) {
  if (!old.trim()) return add;
  let [p0, i0] = splitSample(old); const [p1, i1] = splitSample(add);
  if (p0 && p1 && !/^\s*■\s*샘플 지문/m.test(p0)) p0 = '■ 샘플 지문 — 먼저 넣은 샘플\n\n' + p0;
  if (i0 && i1 && !/^\s*■\s*샘플 문항/m.test(i0)) i0 = '■ 샘플 문항 — 먼저 넣은 샘플\n\n' + i0;
  return [p0, p1, i0, i1].filter(Boolean).join('\n\n');
}
async function atSample(file) {
  if (AT.busy || !file) return;
  const b = $('atSample'); let sets;
  atBusy(b, true);
  try { sets = (await atSend(file, 'sample')).sets; } finally { atBusy(b, false); }
  let s = sets[0];
  if (sets.length > 1) {
    s = await ask('어느 세트를 샘플로 넣을까요?', `이 파일에 지문·문항이 ${sets.length}세트 들어 있습니다. 넣을 세트를 고르세요.`,
      [...sets.map(x => ({ t: `${x.title}  ${x.first}…`, v: x })), { t: '취소' }], 'stack');
    if (!s) return;
  }
  const ta = $('sample'), had = !!ta.value.trim(), hadItems = had && !!splitSample(ta.value)[1];
  const label = file.name.replace(/\.[^.]+$/, '') + (sets.length > 1 ? ` ${s.title}` : '');
  const add = [];
  if (s.passage) add.push(`■ 샘플 지문 — ${label}`, s.passage);
  if (s.items) add.push(`■ 샘플 문항 — ${label}`, s.items);
  ta.value = mergeSample(ta.value, add.join('\n\n'));
  ta.scrollTop = 0;
  let note = '';
  // 기본 틀(첫 샘플)이 (가)·(나) 지문이면 지문 유형을 주제 통합형으로 맞춘다
  if (!had && s.passage) {
    if (s.two && $('optType').value !== '1') { $('optType').value = '1'; note = ' (가)·(나) 지문이라 지문 유형을 ‘주제 통합형’으로 바꿨습니다.'; }
    else if (!s.two && $('optType').value === '1') { $('optType').value = '0'; note = ' 한 편짜리 지문이라 지문 유형을 ‘자동’으로 바꿨습니다.'; }
  }
  if (hadItems && s.count) note += ' 만들 문항 수는 샘플 문항을 모두 더한 수가 됩니다 — 다르게 하려면 ② 필수 요구 사항에 적어 주세요.';
  toast(`샘플에 추가했습니다 (${[s.passage && '지문 1', s.count && `문항 ${s.count}`].filter(Boolean).join(' · ')}).${note}`, note ? 8000 : 4500);
}

for (const [btn, inp, fn] of [['atAdd', 'atFile', atTopic], ['atSample', 'atSampleFile', atSample]]) {
  $(btn).onclick = () => { $(inp).value = ''; $(inp).click(); };
  $(inp).onchange = () => guard(() => fn($(inp).files[0]));
  // 카드 위로 파일을 끌어다 놓아도 된다
  const card = $(btn).closest('.card');
  card.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); card.classList.add('drop'); } });
  card.addEventListener('dragleave', e => { if (!card.contains(e.relatedTarget)) card.classList.remove('drop'); });
  card.addEventListener('drop', e => { card.classList.remove('drop'); if (e.dataTransfer.files.length) { e.preventDefault(); guard(() => fn(e.dataTransfer.files[0])); } });
}
$('atDel').onclick = () => setAttach(null);
{ const v = +localStorage.getItem(AT_RATIO); if (v >= 10 && v <= 80) $('atRatio').value = v; }
$('atRatio').addEventListener('input', atPaintRatio);
$('atRatio').addEventListener('change', () => {
  localStorage.setItem(AT_RATIO, $('atRatio').value);
  if (S.job && S.last && S.last.sApproved) toast('이 작업은 구조가 이미 정해져 있습니다. 바꾼 연계율은 [↺ 단계 다시 하기] → [구조부터 새로]를 고르거나 새로 시작할 때 적용됩니다.', 7000);
  else if (S.job && S.last && S.last.running) toast('바꾼 연계율은 [정지] 뒤 [이어서 하기]를 누르면 적용됩니다.', 5000);
});
window.AT_READY = true;
setAttach(S.attach || null);
