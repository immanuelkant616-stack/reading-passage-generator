'use strict';
// 담당자와 채팅 — 작업방 제목에 붙은 캐릭터를 누르면 끌어 옮길 수 있는 작은 창이 뜬다.
// 답을 받을 때마다 '반영할 사항'이 갱신되고, 대화를 끝내면(✕) 서버가 그 목록을 지시로 저장해 바로 적용한다.

// ── 캐릭터 그림 (직접 그린 SVG, 96×96) ─────────────────────
const CH_INK = '#2B2F3A';
const chEyes = (y = 47, dx = 11, r = 3.4) => `<g fill="${CH_INK}"><circle cx="${48 - dx}" cy="${y}" r="${r}"/><circle cx="${48 + dx}" cy="${y}" r="${r}"/></g><g fill="#fff"><circle cx="${49.2 - dx}" cy="${y - 1.2}" r="1.1"/><circle cx="${49.2 + dx}" cy="${y - 1.2}" r="1.1"/></g>`;
const chCheek = (y = 55, dx = 18, c = '#F29B8E') => `<g fill="${c}" opacity=".55"><ellipse cx="${48 - dx}" cy="${y}" rx="4" ry="2.6"/><ellipse cx="${48 + dx}" cy="${y}" rx="4" ry="2.6"/></g>`;
const chSmile = (y = 57, w = 4, c = CH_INK) => `<path d="M${48 - w} ${y}q${w / 2} ${w * .8} ${w} 0q${w / 2} ${w * .8} ${w} 0" fill="none" stroke="${c}" stroke-width="1.8" stroke-linecap="round"/>`;
const chGlass = (y = 47, dx = 11, r = 8, c = CH_INK) => `<g fill="rgba(255,255,255,.35)" stroke="${c}" stroke-width="2"><circle cx="${48 - dx}" cy="${y}" r="${r}"/><circle cx="${48 + dx}" cy="${y}" r="${r}"/></g><path d="M${48 - dx + r} ${y}h${2 * (dx - r)}" stroke="${c}" stroke-width="2"/>`;
const CH_ART = {
  // 구조 설계자 — 안전모를 쓴 비버와 설계도
  sd: ['#DCE8F5', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#8A5A3B"/><circle cx="28" cy="35" r="7" fill="#8A5A3B"/><circle cx="68" cy="35" r="7" fill="#8A5A3B"/><ellipse cx="48" cy="50" rx="25" ry="23" fill="#A5714C"/><ellipse cx="48" cy="58" rx="13" ry="9.5" fill="#E9CBAA"/><ellipse cx="48" cy="53" rx="4.6" ry="3.2" fill="${CH_INK}"/><path d="M44 61h8v7a1.5 1.5 0 0 1-1.500 1.500h-5A1.500 1.500 0 0 1 44 68z" fill="#fff" stroke="#C9B79E" stroke-width="1"/><path d="M48 61v8" stroke="#C9B79E" stroke-width="1"/>${chEyes(44, 12)}<path d="M23 35a25 20 0 0 1 50 0z" fill="#F4B63F"/><rect x="18" y="33" width="60" height="5.500" rx="2.700" fill="#E39E22"/><rect x="44" y="14" width="8" height="19" rx="3" fill="#FBD27A"/><g transform="rotate(-7 48 84)"><rect x="25" y="76" width="46" height="17" rx="2" fill="#3F6FB5"/><path d="M30 88V81h12v7M42 84.500h11M53 88V80h12v8" fill="none" stroke="#fff" stroke-width="1.700"/></g>`],
  // 구조 검토자(지문 제작자의 눈) — 자를 든 코끼리
  sr: ['#E5E3F3', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#7F8BA6"/><ellipse cx="22" cy="46" rx="14" ry="18" fill="#8E9AB5"/><ellipse cx="74" cy="46" rx="14" ry="18" fill="#8E9AB5"/><ellipse cx="22" cy="47" rx="8.500" ry="12" fill="#E9B8C0"/><ellipse cx="74" cy="47" rx="8.500" ry="12" fill="#E9B8C0"/><ellipse cx="48" cy="43" rx="22" ry="22" fill="#A3AEC6"/><path d="M48 52c0 10-3 17 1 22 4 4 11 2 11-4" fill="none" stroke="#6F7C99" stroke-width="13" stroke-linecap="round"/><path d="M48 50c0 12-3 19 1 24 4 4 11 2 11-4" fill="none" stroke="#B3BDD2" stroke-width="10" stroke-linecap="round"/><path d="M44.500 58h7M44 64h7M45 70h6" stroke="#7F8CA9" stroke-width="1.500" stroke-linecap="round"/>${chEyes(41, 11)}${chCheek(50, 16)}<path d="M33 33q4-3 8-1M55 32q4-2 8 1" stroke="${CH_INK}" stroke-width="1.800" fill="none" stroke-linecap="round"/><g transform="rotate(-14 66 82)"><rect x="42" y="78" width="46" height="10" rx="1.500" fill="#F6D27A" stroke="#D3A73E" stroke-width="1"/><path d="M47 78v4M52 78v6M57 78v4M62 78v6M67 78v4M72 78v6M77 78v4M82 78v6" stroke="#9A6B12" stroke-width="1.200"/></g>`],
  // 지문 제작자 — 베레모를 쓰고 깃펜을 든 고양이
  pw: ['#FBE6DA', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#4B5B80"/><path d="M40 73l8 8 8-8" fill="#fff"/><path d="M25 44l2-22 16 11zM71 44l-2-22-16 11z" fill="#C9BFD6"/><path d="M29 36l1.500-9 7 5zM67 36l-1.500-9-7 5z" fill="#F2B7B7"/><ellipse cx="48" cy="50" rx="25" ry="22" fill="#DDD5E6"/><path d="M48 30v9M42 31l1.500 7M54 31l-1.500 7" stroke="#A99BBD" stroke-width="2.600" stroke-linecap="round"/>${chEyes(49, 11)}${chCheek(57, 17)}<path d="M45.500 54.500h5l-2.500 3z" fill="#E5847B"/>${chSmile(59)}<path d="M20 53l9 2M20 60l9-1M76 53l-9 2M76 60l-9-1" stroke="#8F82A3" stroke-width="1.300" stroke-linecap="round"/><path d="M27 29c3-13 33-18 44-7 3 4-3 8-10 7-12-2-22 0-34 0z" fill="#C8412E"/><path d="M52 16l2-5" stroke="#A03222" stroke-width="2.600" stroke-linecap="round"/><path d="M83 52c-12 5-17 17-18 32 9-3 18-12 18-32z" fill="#fff" stroke="#B9C2D3" stroke-width="1.200"/><path d="M81 56C73 65 68 75 63 92" stroke="#7C8AA5" stroke-width="1.600" fill="none" stroke-linecap="round"/>`],
  // 지문 검토자 — 안경 쓴 부엉이와 빨간 펜
  pr: ['#E3EEDD', `<path d="M21 96c0-17 11-26 27-26s27 9 27 26z" fill="#6E5A45"/><path d="M34 82q4 4 8 0q4 4 8 0q4 4 8 0" stroke="#A58B6C" stroke-width="1.800" fill="none"/><path d="M24 40l-1-21 17 9zM72 40l1-21-17 9z" fill="#7C654D"/><ellipse cx="48" cy="48" rx="26" ry="24" fill="#8D745A"/><circle cx="37" cy="47" r="12" fill="#F3E6CF"/><circle cx="59" cy="47" r="12" fill="#F3E6CF"/>${chEyes(47, 11, 4)}${chGlass(47, 11, 10.500, '#23395B')}<path d="M48 52l-4 6 4 5 4-5z" fill="#F0A93B"/><g transform="rotate(32 74 76)"><rect x="70.500" y="54" width="7" height="30" rx="2" fill="#D3412E"/><rect x="70.500" y="54" width="7" height="6" rx="2" fill="#8F2417"/><path d="M70.500 84h7L74 92z" fill="#F7DDC2"/><path d="M72.900 89.500h2.200L74 92z" fill="#D3412E"/></g>`],
  // 문항 제작자 — 물음표 카드를 든 여우
  iw: ['#FFF0D2', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#2F6B5E"/><path d="M22 46l1-27 19 14zM74 46l-1-27-19 14z" fill="#E0762F"/><path d="M26.500 37l.6-10 8 6.500zM69.500 37l-.6-10-8 6.500z" fill="#5B3426"/><path d="M22 46c0-14 12-19 26-19s26 5 26 19c0 12-14 25-26 25S22 58 22 46z" fill="#EE8B3C"/><path d="M23 50c8-3 17 0 25 9 8-9 17-12 25-9-3 11-15 21-25 21S26 61 23 50z" fill="#FFF7EC"/>${chEyes(47, 12)}<ellipse cx="48" cy="60" rx="3.800" ry="2.800" fill="${CH_INK}"/><path d="M44 65q4 3 9-1" stroke="${CH_INK}" stroke-width="1.700" fill="none" stroke-linecap="round"/><path d="M32 38l7 2M64 38l-7 2" stroke="#8A4517" stroke-width="2" stroke-linecap="round"/><g transform="rotate(9 72 78)"><rect x="60" y="65" width="23" height="27" rx="3" fill="#fff" stroke="#D9CFBA" stroke-width="1.300"/><path d="M67.500 74.500c0-6 9-5.600 8.600-.2-.3 3.200-4.200 3-4.200 6.700" fill="none" stroke="#C8412E" stroke-width="2.800" stroke-linecap="round"/><circle cx="71.800" cy="86" r="1.700" fill="#C8412E"/></g>`],
  // 블라인드 풀이자 — 눈을 가리고 연필을 든 두더지
  solve: ['#E8E2DA', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#4C4650"/><circle cx="29" cy="33" r="5.500" fill="#5C5560"/><circle cx="67" cy="33" r="5.500" fill="#5C5560"/><ellipse cx="48" cy="49" rx="25" ry="23" fill="#6E6673"/><ellipse cx="48" cy="60" rx="13" ry="9" fill="#C9BFC6"/><ellipse cx="48" cy="55.500" rx="6" ry="4.400" fill="#EE9AA0"/><ellipse cx="46.500" cy="54.200" rx="1.800" ry="1" fill="#fff" opacity=".7"/>${chSmile(62.500, 3.600)}<path d="M23 41c16-4 34-4 50 0v10c-16-3-34-3-50 0z" fill="#2E6FB0"/><path d="M72 43l12-5-2 7 5 5-15 0z" fill="#255A90"/><path d="M33 46.500q4 3 8 0M55 46.500q4 3 8 0" stroke="#fff" stroke-width="1.900" fill="none" stroke-linecap="round"/><g transform="rotate(-38 27 80)"><rect x="8" y="76.500" width="31" height="7" fill="#F3BE3E"/><rect x="4" y="76.500" width="6" height="7" rx="2" fill="#EE9AA0"/><path d="M39 76.500v7l8-3.500z" fill="#F7DDC2"/><path d="M44 78.700v2.600l3-1.300z" fill="${CH_INK}"/></g>`],
  // 문항 검토자 — 돋보기를 든 탐정 개
  ir: ['#DFF0F0', `<path d="M22 96c0-16 11-24 26-24s26 8 26 24z" fill="#8A6A42"/><path d="M40 73l8 9 8-9" fill="#F4EAD8"/><ellipse cx="48" cy="50" rx="24" ry="23" fill="#F0DDBF"/><path d="M27 36c-9 3-11 19-7 29 4 3 9-3 10-12zM69 36c9 3 11 19 7 29-4 3-9-3-10-12z" fill="#9C6B3F"/><ellipse cx="59" cy="47" rx="9" ry="10" fill="#C99561"/>${chEyes(47, 11)}<ellipse cx="48" cy="55" rx="5" ry="3.600" fill="${CH_INK}"/>${chSmile(60.500, 4.400)}<path d="M25 35c2-16 12-21 23-21s21 5 23 21c-14-5-32-5-46 0z" fill="#7B6A4F"/><path d="M20 38c5-7 16-9 28-9s23 2 28 9c-15-4-41-4-56 0z" fill="#5F5038"/><path d="M36 17v14M48 14v15M60 17v14M29 25h38" stroke="#978463" stroke-width="1.200" opacity=".8"/><path d="M72 80l12 13" stroke="#5B4327" stroke-width="5" stroke-linecap="round"/><circle cx="66" cy="73" r="10.500" fill="#D8F0F7" fill-opacity=".85" stroke="#E0A92E" stroke-width="3.200"/><path d="M60 70q2-4 6-4" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/>`],
  // 문장 검토자 — 가시가 연필인 고슴도치
  px: ['#FBE3E8', `<path d="M48 10l6 10 9-7 2 11 11-3-2 11 11 1-5 10 10 5-8 8 7 8-10 4 3 10H14l3-10-10-4 7-8-8-8 10-5-5-10 11-1-2-11 11 3 2-11 9 7z" fill="#7A5B49"/><g fill="#F3BE3E"><path d="M48 10l-3.200 6h6.400zM63 13l-5 3.900 6 2zM33 13l5 3.900-6 2zM76 21l-6 1.600 4.800 4zM20 21l6 1.600-4.800 4z"/></g><path d="M22 96c0-15 11-22 26-22s26 7 26 22z" fill="#EBD3B6"/><path d="M25 52c0-14 9-20 23-20s23 6 23 20-10 21-23 21-23-7-23-21z" fill="#F6E3CB"/>${chEyes(49, 10.500)}${chCheek(57, 17)}<ellipse cx="48" cy="56" rx="4" ry="3" fill="${CH_INK}"/>${chSmile(61.500, 3.600)}<rect x="30" y="77" width="36" height="16" rx="2.500" fill="#fff" stroke="#D9CFBA" stroke-width="1.200"/><path d="M35 82.500h13M35 87.500h9" stroke="#8993A6" stroke-width="1.800" stroke-linecap="round"/><path d="M52 85l3.500 3.700 6-7.200" stroke="#C8412E" stroke-width="2.600" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`],
  // 최종 검토자 — 법봉을 든 사자
  fr: ['#F8E7BF', `<path d="M20 96c0-17 11-25 28-25s28 8 28 25z" fill="#23395B"/><path d="M42 72l6 7 6-7v20H42z" fill="#fff"/><g fill="#B5651F"><circle cx="48" cy="22" r="10"/><circle cx="31" cy="27" r="10"/><circle cx="65" cy="27" r="10"/><circle cx="22" cy="42" r="10"/><circle cx="74" cy="42" r="10"/><circle cx="24" cy="58" r="10"/><circle cx="72" cy="58" r="10"/><circle cx="35" cy="68" r="9"/><circle cx="61" cy="68" r="9"/></g><ellipse cx="48" cy="47" rx="22.500" ry="22" fill="#F1B24A"/><ellipse cx="48" cy="57" rx="11" ry="8" fill="#FBE4B8"/>${chEyes(44, 10.500)}<path d="M43.500 52h9l-4.500 4.400z" fill="#6B3410"/>${chSmile(58.500, 4.400, '#6B3410')}<path d="M32 36l8 1.500M64 36l-8 1.500" stroke="#8A4A12" stroke-width="2.300" stroke-linecap="round"/><g transform="rotate(-28 73 80)"><rect x="71" y="76" width="4.600" height="20" rx="2" fill="#8A5A2B"/><rect x="60" y="66" width="27" height="12" rx="3" fill="#A66B33"/><path d="M66 66v12M81 66v12" stroke="#E8C27C" stroke-width="2.200"/></g>`],
  // 해설 작성자 — 칠판 앞의 곰 선생님
  hw: ['#D9EBDD', `<rect x="7" y="10" width="82" height="50" rx="4" fill="#2E5E4A" stroke="#B98B52" stroke-width="3.500"/><path d="M14 20h16M14 27h10M70 20h12M74 27h8" stroke="#DCEBE2" stroke-width="2" stroke-linecap="round"/><path d="M20 96c0-17 12-25 28-25s28 8 28 25z" fill="#C0563F"/><path d="M41 72l7 6 7-6 1 9-8-3-8 3z" fill="#F6D27A"/><circle cx="29" cy="32" r="8" fill="#8B5E3C"/><circle cx="67" cy="32" r="8" fill="#8B5E3C"/><circle cx="29" cy="32" r="4" fill="#D9AE86"/><circle cx="67" cy="32" r="4" fill="#D9AE86"/><ellipse cx="48" cy="50" rx="24" ry="22" fill="#A0714A"/><ellipse cx="48" cy="58" rx="11" ry="8.500" fill="#EBCFAF"/>${chEyes(46, 11)}${chGlass(46, 11, 7.500)}<ellipse cx="48" cy="54.500" rx="4.200" ry="3" fill="${CH_INK}"/>${chSmile(59.500, 3.800)}<path d="M71 82l14-22" stroke="#E9D9B8" stroke-width="3.200" stroke-linecap="round"/><circle cx="85.500" cy="59" r="2.600" fill="#C8412E"/><circle cx="71" cy="83" r="5" fill="#A0714A"/>`],
  // 해설 검토자 — 확인 도장을 든 거북이
  hr: ['#E6F1D6', `<path d="M10 96c0-22 16-32 38-32s38 10 38 32z" fill="#4F7A4A"/><path d="M30 72l9-5h18l9 5-6 13H36zM36 85l-7 11M60 85l7 11M30 72l-12 5M66 72l12 5" fill="none" stroke="#86AD6B" stroke-width="2.600" stroke-linejoin="round"/><path d="M38 60h20v12c0 5-20 5-20 0z" fill="#93BE74"/><ellipse cx="48" cy="42" rx="24" ry="23" fill="#A5CF84"/>${chEyes(41, 11)}${chCheek(50, 17, '#E98F7E')}${chGlass(41, 11, 8, '#6B4B1F')}<path d="M41 53q7 6 14 0" stroke="${CH_INK}" stroke-width="2" fill="none" stroke-linecap="round"/><circle cx="45.500" cy="48.500" r=".9" fill="#567A3C"/><circle cx="50.500" cy="48.500" r=".9" fill="#567A3C"/><path d="M40 21q8-7 16 0" stroke="#7DAA5C" stroke-width="2.200" fill="none" stroke-linecap="round"/><g transform="rotate(10 74 80)"><rect x="70" y="62" width="8" height="13" rx="4" fill="#B5472F"/><rect x="63" y="74" width="22" height="8" rx="2" fill="#D3603F"/><rect x="65" y="83" width="18" height="3.500" rx="1" fill="#8F2417"/></g>`],
};
const chFace = r => `<svg viewBox="0 0 96 96" aria-hidden="true"><rect width="96" height="96" fill="${CH_ART[r][0]}"/>${CH_ART[r][1]}</svg>`;

const CH_ROLE = {
  sd: { name: '구조 설계자', hi: '문단을 어떤 순서로 놓을지 짜는 비버예요. 바꾸고 싶은 흐름이 있으면 말해 주세요.' },
  sr: { name: '구조 검토자', hi: '샘플과 견주어 구조를 받아들일지 정하는 코끼리예요. 더 깐깐히 볼 점을 알려 주세요.' },
  pw: { name: '지문 제작자', hi: '지문을 쓰는 고양이예요. 고치고 싶은 문장이나 문단을 편하게 말해 주세요.' },
  pr: { name: '지문 검토자', hi: '지문을 꼼꼼히 읽는 부엉이예요. 왜 그렇게 판정했는지 묻거나, 더 볼 기준을 주세요.' },
  iw: { name: '문항 제작자', hi: '문항을 만드는 여우예요. 바꿀 선지, 넣고 싶은 유형, 난도를 말해 주세요.' },
  solve: { name: '블라인드 풀이자', hi: '정답을 모른 채 문항을 푸는 두더지예요. 풀이가 궁금하면 물어보세요.' },
  ir: { name: '문항 검토자', hi: '문항의 허점을 찾는 탐정 개예요. 수상한 선지가 있으면 알려 주세요.' },
  px: { name: '문장 검토자', hi: '오타와 비문을 찾는 고슴도치예요. 늘 잡아야 할 표현이나 그냥 둘 표현을 알려 주세요.' },
  fr: { name: '최종 검토자', hi: '마지막에 전체를 점검하는 사자예요. 꼭 확인할 점을 말해 주세요.' },
  hw: { name: '해설 작성자', hi: '해설지를 쓰는 곰 선생이에요. 말투나 자세함, 고칠 해설을 알려 주세요.' },
  hr: { name: '해설 검토자', hi: '해설에 도장을 찍는 거북이예요. 다시 대조할 곳을 알려 주세요.' },
};
// 상태 이름 → 지금 일하는 담당자(캐릭터가 살짝 움직인다)
const CH_WORK = { '첨부요약': ['sd'], '자료조사': ['sd', 'sr'], '구조설계': ['sd'], '구조설계분석': ['sd', 'sr'], '샘플분석': ['sr'], '구조검토': ['sr'], '집필': ['pw'], '검토': ['pr', 'px'], '문항제작': ['iw'], '블라인드풀이': ['solve'], '문항검토': ['ir', 'px'], '최종검토': ['fr'], '세트검토': ['pr', 'ir', 'solve', 'px'], 'AI지문수정': ['pw'], 'AI문항수정': ['iw'], '해설작성': ['hw'], '해설검토': ['hr'] };

// ── 작업방 제목에 캐릭터 붙이기 ────────────────────────────
function chMakeFace(role) {
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'ch-face'; b.dataset.role = role;
  b.setAttribute('aria-label', CH_ROLE[role].name + '와 대화하기');
  b.innerHTML = chFace(role) + '<i class="ch-dot"></i>';
  return b;
}
function chMount(bodyId, role, extra) {
  const body = $(bodyId); if (!body) return;
  if (!body.querySelector(`.ch-face[data-role="${role}"]`)) {
    body.querySelectorAll('.ch-title').forEach(x => x.remove());
    const wrap = body.querySelector('.wrap') || body;
    let h = wrap.querySelector('.md-h1, .md-h2');
    if (!h) {   // 아직 결과가 없는 작업방: 이름만 있는 제목을 세운다(미리 요구 사항을 말해 둘 수 있게)
      h = document.createElement('h3'); h.className = 'md-h2 ch-title'; h.textContent = CH_ROLE[role].name;
      wrap.prepend(h);
    }
    h.classList.add('ch-head'); h.prepend(chMakeFace(role));
    for (const [r, key] of extra || []) {
      if (body.querySelector(`.ch-face[data-role="${r}"]`)) continue;
      const sep = [...body.querySelectorAll('.sep')].find(s => s.textContent.trim().startsWith(key));
      if (sep) { sep.classList.add('ch-head'); sep.prepend(chMakeFace(r)); }
      else { const f = chMakeFace(r); if (!h.querySelector('.ch-side')) f.classList.add('ch-first'); f.classList.add('ch-side'); h.append(f); }
    }
  }
}
function chDecorate(js) {
  if (!js) return;
  chMount('bodySd', S.sdSeg === 'd' ? 'sd' : 'sr');
  chMount('bodyPw', 'pw');
  chMount('bodyPr', 'pr', [['px', '문장 검토']]);
  chMount('bodyIw', 'iw');
  chMount('bodyIr', 'ir', [['solve', '블라인드 풀이'], ['px', '문장 검토']]);
  chMount('bodyFr', 'fr');
  chMount('bodyHs', S.hsSeg === 'r' ? 'hr' : 'hw');
  const work = js.running ? CH_WORK[js.phase] || [] : [], due = js.chatDue || [], closing = js.chatClosing || [];
  document.querySelectorAll('.ch-face').forEach(f => {
    const r = f.dataset.role, d = due.includes(r) || closing.includes(r);
    f.classList.toggle('work', work.includes(r)); f.classList.toggle('due', d); f.classList.toggle('open', CHW.has(r));
    const t = CH_ROLE[r].name + (closing.includes(r) ? ' — 답이 오는 대로 반영합니다' : d ? ' — 아직 반영하지 않은 말이 있습니다' : work.includes(r) ? ' — 지금 일하는 중. 눌러서 대화하기' : ' — 눌러서 대화하기');
    if (f.title !== t) f.title = t;
  });
}
document.addEventListener('click', e => { const f = e.target.closest && e.target.closest('.ch-face'); if (f) { e.preventDefault(); chOpen(f.dataset.role); } });

// ── 채팅창 ─────────────────────────────────────────────────
const CHW = new Map();   // 역할 → 열린 창
const chEngine = () => { const p = payload(); return { provider: p.provider, model: p.model, effort: p.effort, maxRounds: p.maxRounds, notEditing: !S.editing }; };
function chFit(w) {   // 창이 화면 밖으로 나가지 않게
  const el = w.el, W = window.innerWidth, H = window.innerHeight, r = el.getBoundingClientRect();
  el.style.left = Math.max(6, Math.min(r.left, W - r.width - 6)) + 'px';
  el.style.top = Math.max(6, Math.min(r.top, H - Math.min(r.height, H - 12) - 6)) + 'px';
}
function chOpen(role) {
  if (!S.job) return;
  const had = CHW.get(role); if (had) { chFront(had); had.input.focus(); return; }
  const el = document.createElement('section'); el.className = 'chat-win'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', CH_ROLE[role].name + '와의 대화');
  el.innerHTML = `<header class="cw-head"><span class="cw-face">${chFace(role)}</span><div class="cw-name"><b>${CH_ROLE[role].name}</b><small></small></div><button type="button" class="cw-x" title="대화를 끝냅니다. 반영할 사항이 있으면 바로 적용합니다" aria-label="대화 끝내기">✕</button></header>
<div class="cw-msgs" aria-live="polite"></div>
<div class="cw-due" hidden><div class="cw-due-t"></div><div class="cw-due-l"></div><p class="cw-plan"></p><div class="cw-due-b"><button type="button" class="cw-drop">반영하지 않고 끝내기</button><button type="button" class="btn btn-sm btn-navy cw-end">대화 끝내고 바로 반영</button></div></div>
<div class="cw-in"><textarea rows="1" maxlength="6000" placeholder="요구 사항이나 고칠 점을 말해 주세요"></textarea><button type="button" class="btn btn-sm btn-navy cw-send">보내기</button></div>`;
  document.body.append(el);
  const w = { role, job: S.job, el, input: el.querySelector('textarea'), key: '', v: null, t: 0, ending: false, loading: false, since: 0 };
  CHW.set(role, w);
  let pos = null; try { pos = JSON.parse(localStorage.getItem('dokseo.chatPos')); } catch (e) { /* 저장된 자리가 없으면 기본 자리 */ }
  const n = CHW.size - 1;
  el.style.left = (pos ? pos.x : window.innerWidth - 470) + n * 30 + 'px'; el.style.top = (pos ? pos.y : 130) + n * 30 + 'px';
  chFit(w); chFront(w);
  el.addEventListener('pointerdown', () => chFront(w));
  const head = el.querySelector('.cw-head');
  head.addEventListener('pointerdown', e => {
    if (e.button || e.target.closest('button')) return;
    const r = el.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
    head.setPointerCapture(e.pointerId); el.classList.add('drag');
    const mv = ev => { el.style.left = ev.clientX - dx + 'px'; el.style.top = ev.clientY - dy + 'px'; chFit(w); };
    const up = () => { head.removeEventListener('pointermove', mv); el.classList.remove('drag'); const q = el.getBoundingClientRect(); localStorage.setItem('dokseo.chatPos', JSON.stringify({ x: q.left, y: q.top })); };
    head.addEventListener('pointermove', mv); head.addEventListener('pointerup', up, { once: true }); head.addEventListener('pointercancel', up, { once: true });
  });
  el.querySelector('.cw-x').onclick = () => chEnd(w, true);
  el.querySelector('.cw-end').onclick = () => chEnd(w, true);
  el.querySelector('.cw-drop').onclick = () => chEnd(w, false);
  el.querySelector('.cw-send').onclick = () => chSend(w);
  el.querySelector('.cw-msgs').onclick = e => { if (e.target.closest('.cw-retry')) chSend(w, true); };
  w.input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); chSend(w); } });
  w.input.addEventListener('input', () => chGrow(w));
  chLoad(w); w.input.focus(); chDecorate(S.last);
}
function chGrow(w) { const t = w.input; t.style.height = 'auto'; t.style.height = Math.min(130, t.scrollHeight + 2) + 'px'; }
function chFront(w) { CHW.forEach(x => x.el.classList.toggle('front', x === w)); }
function chShut(w) { w.el.remove(); CHW.delete(w.role); chDecorate(S.last); }
function chNote(w, text) { w.note = text; chDraw(w); }
async function chLoad(w) {
  if (w.loading) return; w.loading = true; w.t = Date.now();
  try {
    const v = await api.get(`/api/chat?job=${encodeURIComponent(w.job)}&role=${w.role}`);
    if (CHW.get(w.role) !== w) return;
    if (w.fails > 2) w.note = ''; w.fails = 0;
    chTake(w, v);
  } catch (e) { w.fails = (w.fails || 0) + 1; if (w.fails === 3) chNote(w, '프로그램과 연결되지 않아 다시 시도하고 있습니다.'); } finally { w.loading = false; }
}
function chTake(w, v) {
  const was = w.v; w.v = v;
  if (v.busy && !(was && was.busy)) w.since = Date.now();
  if (w.ending && !v.closing && !v.busy) {   // 끝내기를 눌러 두고 기다리던 답이 왔다
    w.ending = false; const m = v.msgs[v.msgs.length - 1];
    if (m && m.w === 'done') { chDone(w, m.t.split('\n')[0]); return; }
    if (m && m.w === 'agent') { chShut(w); toast(CH_ROLE[w.role].name + '와의 대화를 끝냈습니다. 반영할 사항은 없습니다.'); return; }
  }
  chDraw(w);
}
function chDraw(w) {
  const v = w.v || { msgs: [], pending: '' }, el = w.el;
  const box = el.querySelector('.cw-msgs');
  const key = JSON.stringify([v.msgs.length, v.msgs.length && v.msgs[v.msgs.length - 1].t, v.busy, w.note, w.ending]);
  if (key !== w.key) {
    w.key = key;
    const row = m => m.w === 'user' ? `<div class="cw-m me"><div>${esc(m.t).replace(/\n/g, '<br>')}</div></div>`
      : m.w === 'agent' ? `<div class="cw-m"><div>${md(m.t)}</div></div>`
      : m.w === 'done' ? `<div class="cw-ok"><b>✓ 반영했습니다</b> <span>${esc(m.at)}</span><p>${esc(m.t.split('\n')[0])}</p>${chList(m.t.split('\n').slice(1).join('\n'))}</div>`
      : m.w === 'err' ? `<div class="cw-err">${esc(m.t)}</div>` : `<div class="cw-sys">${esc(m.t)}</div>`;
    const lastMsg = v.msgs[v.msgs.length - 1];
    box.innerHTML = `<div class="cw-m"><div>안녕하세요. ${esc(CH_ROLE[w.role].hi)}</div></div>` + v.msgs.map(row).join('')
      + (lastMsg && lastMsg.w === 'err' && !v.busy ? '<div class="cw-sys"><button type="button" class="cw-retry">다시 물어보기</button></div>' : '')
      + (v.busy ? '<div class="cw-m"><div class="cw-dots"><i></i><i></i><i></i></div></div>' : '')
      + (w.ending ? '<div class="cw-sys">답이 오는 대로 반영하고 닫습니다. 창을 닫아도 반영됩니다.</div>' : '')
      + (w.note ? `<div class="cw-err">${esc(w.note)}</div>` : '');
    w.toEnd = true;
  }
  const items = v.pending.split('\n').filter(x => x.trim()), due = el.querySelector('.cw-due');
  due.hidden = !items.length || w.ending;
  if (items.length) {
    el.querySelector('.cw-due-t').textContent = `반영할 사항 ${items.length}가지`;
    const l = el.querySelector('.cw-due-l'), h = chList(v.pending); if (l.innerHTML !== h) l.innerHTML = h;
  }
  const plan = el.querySelector('.cw-plan'); if (plan.textContent !== (v.plan || '')) plan.textContent = v.plan || '';
  el.querySelector('.cw-end').disabled = v.can === false;
  el.querySelector('.cw-name small').textContent = v.busy ? '답을 쓰는 중' : items.length ? '대화를 끝내면 바로 반영합니다' : '무엇이든 물어보세요';
  if (w.toEnd || w.dueN !== items.length) { box.scrollTop = box.scrollHeight; w.toEnd = false; w.dueN = items.length; }
  const send = el.querySelector('.cw-send'); send.disabled = !!v.busy || w.ending || !w.v;
}
const chList = t => '<ul>' + String(t).split('\n').filter(x => x.trim()).map(x => `<li>${inline(x.trim().replace(/^[-*•]\s*/, ''))}</li>`).join('') + '</ul>';
async function chSend(w, retry) {
  const text = w.input.value.trim();
  if (!w.v || w.v.busy || w.ending || (!retry && !text)) return;
  w.note = ''; const old = w.v;
  if (!retry) { w.input.value = ''; chGrow(w); }
  chTake(w, { ...old, busy: true, msgs: retry ? old.msgs : [...old.msgs, { w: 'user', t: text, at: '' }] });
  try { chTake(w, await api.post('/api/chat', { ...chEngine(), job: w.job, role: w.role, text: retry ? '' : text, retry: !!retry })); }
  catch (e) { w.v = old; if (!retry && !w.input.value) { w.input.value = text; chGrow(w); } chNote(w, e.message); }
}
function chDone(w, msg) {
  chShut(w); toast('반영했습니다 — ' + msg, 6000);
  if (w.job === S.job) { S.sv = S.pv = S.iv = S.hv = 0; poll(); }
}
async function chEnd(w, apply) {
  if (w.ending) { chShut(w); return; }   // 답을 기다리는 중이면 창만 닫는다(답이 오면 서버가 반영)
  if (!w.v) { chShut(w); return; }
  if (apply && w.input.value.trim()) { chNote(w, '아직 보내지 않은 말이 있습니다. 보내거나 지운 뒤 대화를 끝내 주세요.'); w.input.focus(); return; }
  if (apply && S.editing && (w.v.pending.trim() || w.v.busy)) { chNote(w, '직접 수정 중입니다. 수정을 저장하거나 취소한 뒤 대화를 끝내면 바로 반영합니다.'); return; }
  if (apply && w.v.can === false && w.v.pending.trim()) { chNote(w, w.v.plan); return; }
  if (!w.v.busy && !w.v.pending.trim()) { chShut(w); return; }
  w.note = '';
  try {
    const r = await api.post('/api/chat-end', { ...chEngine(), job: w.job, role: w.role, apply });
    if (r.waiting) { w.ending = true; chDraw(w); return; }
    if (r.applied) { if (r.started && w.job === S.job) { S.runJob = S.job; S.wasRunning = true; } chDone(w, r.msg); return; }
    chShut(w); if (!apply) toast('반영하지 않고 대화를 끝냈습니다.');
    poll();
  } catch (e) { chNote(w, e.message); }
}
// 상태를 그릴 때마다(1.5초) 불린다: 캐릭터를 제목에 붙이고 열린 창을 새로 고친다
function chTick(js) {
  for (const w of [...CHW.values()]) {
    if (!js || w.job !== js.job) { chShut(w); continue; }   // 다른 작업으로 옮기면 닫는다(반영 안 한 말은 남아 있음)
    if (!w.v || w.v.busy || w.ending || Date.now() - w.t > 4000) chLoad(w);
  }
  chDecorate(js);
}
window.addEventListener('resize', () => CHW.forEach(chFit));
