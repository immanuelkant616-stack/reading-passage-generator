# -*- coding: utf-8 -*-
r"""
맞춤법점검.py — 토큰 없이 이 PC 안에서만 도는 내장 문장 검사기 (Claude·Gemini를 부르지 않는다)

  python -I -X utf8 맞춤법점검.py 입력.json 결과.md [상태.json]
    입력.json : {"passage": "지문", "items": "문항(발문·선지·<보기>)", "label": "설명"}
    결과.md   : 문장검토자.md와 같은 형식(### 2. 고칠 곳 표) — 화면의 빠른 검토 창에 그대로 뜬다
    상태.json : {"state": "done", "sec": .., "must": .., "should": ..}

검사
  1) 규칙 목록  맞춤법\규칙.tsv (+ 맞춤법\내규칙.tsv): 자주 틀리는 표기·띄어쓰기·이중 피동·뜻 겹침·번역 투
  2) 형태소 분석기 Kiwi (맞춤법\lib 또는 파이썬에 있으면): 띄어쓰기(의존 명사·보조 용언·조사·어미·'-어지다'),
     '의'가 이어지는 곳, 꾸밈 범위가 갈리는 곳
  3) 문장 부호: 괄호·따옴표 짝, 부호 앞 빈칸·뒤 붙음, 겹친 부호, 가운뎃점·따옴표 모양 섞임, 문장 끝 마침표
  4) 오타 신호: 같은 어절 반복, 글자에 붙은 낱자모, 조사 겹침, 두음 법칙(율/률)
  5) 호응·중의 신호: 결코·전혀·비록·만약·마치·왜냐하면 등의 호응, 부분 부정, 비교 대상
  6) 표기 일관성: 같은 말을 띄어 쓰기도 붙여 쓰기도 함, 한자·영문 병기 반복, '-다'체에 섞인 높임 종결
  7) 오타(Kiwi): 사전에 없는 말(방쉭·졍의·그러므료)과 문맥에 안 맞는 말(정보룰·따리)을 찾아, 자모 하나만 바꾼
     후보 가운데 문맥 점수가 가장 좋은 말을 고칠 말로 낸다. 지문 안에서 두 번 넘게 나오는 말(전문어)·『』「」 제목은 뺀다.
  맞춤법\내규칙.txt 에 '틀린말 → 고칠말'(내 규칙)이나 '! 말'(그냥 둘 말)을 적으면 함께 쓴다(화면 빠른 검토 창 → 로컬 AI 설명 → [내 맞춤법 규칙]).
"""
import sys, os, re, json, time, io, warnings

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '맞춤법')
NO_FIX = '—'
TYPO_COST = 2.0   # Kiwi 자모 편집 오타 비용(낮을수록 많이 잡고 오탐도 늘어남) — 기출 39세트 오탐 1건, 두벌식 자판 오타 400개 중 75%를 바르게 고침(1.5는 오탐 11건)
TYPO_GAIN = 3.0   # 고친 말이 문장의 문맥 점수를 이만큼 이상 올려야 지적
OOV_GAIN = 6.0    # 사전에 없는 말을 고칠 때의 기준(기출 오탐 0건이 되는 값)
TYPO_MASK = re.compile(r'[㉠-㉻ⓐ-ⓩⒶ-Ⓩ▣①-⑳<>\[\]/]')   # 표지·꺾쇠는 분석기를 헷갈리게 하므로 빈칸으로 바꿔 본다(위치는 그대로)
LONG_SENT = 165   # 기출 39세트 문장 길이: 중앙값 60자·상위 1% 132자·최장 161자(공백 포함) — 이보다 길면 권고

def is_syl(c): return '가' <= c <= '힣'
def jong(c): return (ord(c) - 0xAC00) % 28 if is_syl(c) else -1


# ───────────────────────── 입력 나누기 ─────────────────────────
class Seg:
    """검사 단위: 지문은 문장, 문항은 줄. where = 화면에 보일 위치"""
    __slots__ = ('src', 'start', 'end', 'where', 'unit')
    def __init__(self, src, start, end, where, unit):
        self.src, self.start, self.end, self.where, self.unit = src, start, end, where, unit

SENT_END = re.compile(r'[.?!]+["\'”’」』)\]]*(?=\s|$)')
SKIP_LINE = re.compile(r'^\s*(#|■|\[지문\]|\[문항\]|\[정답|정답\s*[:：]|```)')
LABEL = re.compile(r'^\s*\(([가-하])\)\s*')
ITEM_NO = re.compile(r'^\s*(\d{1,2})\s*\.\s')
CHOICE = re.compile(r'^\s*([①②③④⑤])')
BOX = re.compile(r'^\s*<\s*보\s*기\s*>')

def iter_lines(t):
    i = 0
    for line in t.split('\n'):
        yield i, line.rstrip('\r')
        i += len(line) + 1

def split_sents(t, a, e):
    """[a,e) 를 문장으로 나눠 (시작, 끝) 목록"""
    out = []
    while a < e and t[a].isspace(): a += 1
    for m in SENT_END.finditer(t, a, e):
        b = m.end()
        if b > a: out.append((a, b))
        a = b
        while a < e and t[a].isspace(): a += 1
    if a < e and t[a:e].strip():
        b = e
        while b > a and t[b - 1].isspace(): b -= 1
        out.append((a, b))
    return out

def split_passage(t):
    """지문 → 문장 Seg 목록, 문단 (시작, 끝, 이름) 목록"""
    segs, units = [], []
    group, counts, block = '', {}, []

    def flush():
        nonlocal group, block
        if not block: return
        s = block[0][0]; e = block[-1][0] + len(block[-1][1]); block = []
        m = LABEL.match(t, s, e)
        if m and m.end() < e:
            group = m.group(1); s = m.end()
        counts[group] = counts.get(group, 0) + 1
        pw = (f'({group}) ' if group else '') + f'{counts[group]}문단'
        units.append((s, e, pw))
        for k, (a, b) in enumerate(split_sents(t, s, e), 1):
            segs.append(Seg('p', a, b, f'{pw} {k}문장', len(units) - 1))

    for s, line in iter_lines(t):
        st = line.strip()
        if not st or SKIP_LINE.match(line):
            flush(); continue
        m = LABEL.fullmatch(st)
        if m:
            flush(); group = m.group(1); continue
        block.append((s, line))
    flush()
    return segs, units

def split_items(t):
    """문항 → 줄 Seg 목록(위치: n번 발문 / n번 ③ / n번 <보기>)"""
    segs, units = [], []
    n, inbox = '', False
    for s, line in iter_lines(t):
        if not line.strip() or SKIP_LINE.match(line): continue
        e = s + len(line)
        while e > s and line[e - s - 1].isspace(): e -= 1
        m = ITEM_NO.match(line)
        c = CHOICE.match(line)
        if m: n, inbox = m.group(1), False; where = f'{n}번 발문'
        elif BOX.match(line): inbox = True; where = f'{n}번 <보기>' if n else '<보기>'
        elif c: inbox = False; where = f'{n}번 {c.group(1)}' if n else c.group(1)
        elif inbox: where = f'{n}번 <보기>' if n else '<보기>'
        else: where = f'{n}번' if n else '문항'
        units.append((s, e, where))
        segs.append(Seg('i', s, e, where, len(units) - 1))
    return segs, units


# ───────────────────────── 지적 모으기 ─────────────────────────
class Finding:
    __slots__ = ('src', 'a', 'b', 'level', 'typ', 'fix', 'why', 'order')
    def __init__(self, src, a, b, level, typ, fix, why, order=0):
        self.src, self.a, self.b, self.level, self.typ, self.fix, self.why, self.order = src, a, b, level, typ, fix, why, order

class Checker:
    def __init__(self, texts):
        self.t = texts                      # {'p': 지문, 'i': 문항}
        self.segs = {'p': [], 'i': []}
        self.units = {'p': [], 'i': []}
        self.found = []
        self.rules = []
        self.rule_errors = []
        self.exceptions = set()
        self.kiwi = None
        self.kiwi_ver = ''
        self.kiwi_err = ''
        self.typos = None
        self.vocab = None
        if texts['p'].strip(): self.segs['p'], self.units['p'] = split_passage(texts['p'])
        if texts['i'].strip(): self.segs['i'], self.units['i'] = split_items(texts['i'])

    # 위치 → 검사 단위
    def seg_at(self, src, pos):
        for s in self.segs[src]:
            if s.start <= pos < s.end: return s
        for s in self.segs[src]:
            if s.start <= pos <= s.end: return s
        return None

    def add(self, src, a, b, level, typ, fix, why, order=0):
        if a >= b or a < 0: return
        self.found.append(Finding(src, a, b, level, typ, fix, why, order))

    # ── 자료 ──
    def load_rules(self):
        """맞춤법\규칙.tsv(기본, 탭 구분) + 맞춤법\내규칙.txt(사용자: '틀린말 → 고칠말', '! 그냥 둘 말', '구분 | 유형 | 정규식 | 고칠 말 | 이유')"""
        def add_cols(c, where):
            if len(c) < 4:
                self.rule_errors.append(f'{where}: 칸이 모자람(구분·유형·찾을 말·고칠 말·이유)'); return
            lv = '필수' if c[0].strip() == '필수' else '권고'
            try: rx = re.compile(c[2].strip())
            except re.error as e:
                self.rule_errors.append(f'{where}: 정규식 오류({e})'); return
            self.rules.append((lv, c[1].strip() or '맞춤법', rx, c[3].strip(), (c[4].strip() if len(c) > 4 else '')))
        p = os.path.join(DATA, '규칙.tsv')
        if os.path.isfile(p):
            with io.open(p, encoding='utf-8-sig') as f:
                for ln, line in enumerate(f, 1):
                    line = line.rstrip('\r\n')
                    if not line.strip() or line.lstrip().startswith('#'): continue
                    add_cols(line.split('\t'), f'규칙.tsv {ln}줄')
        p = os.path.join(DATA, '내규칙.txt')
        if os.path.isfile(p):
            with io.open(p, encoding='utf-8-sig') as f:
                for ln, line in enumerate(f, 1):
                    line = line.strip()
                    if not line or line.startswith('#'): continue
                    where = f'내규칙.txt {ln}줄'
                    if line.startswith('!'):
                        w = line[1:].strip()
                        if w: self.exceptions.add(w)
                    elif ('→' in line or '->' in line) and ' | ' not in line.replace('->', '→').partition('→')[0] and '\t' not in line:
                        a, _, rest = line.replace('->', '→').partition('→')
                        b, _, why = rest.partition('|')
                        a, b = a.strip(), b.strip()
                        if not a: self.rule_errors.append(f'{where}: 틀린 말이 비어 있음'); continue
                        self.rules.append(('필수', '맞춤법', re.compile(re.escape(a)), b if b else NO_FIX, why.strip() or '내 규칙'))
                    elif '\t' in line or ' | ' in line:
                        add_cols([c for c in re.split(r'\t| \| ', line)], where)
                    else:
                        self.rule_errors.append(f"{where}: 형식을 모름('틀린말 → 고칠말' / '! 그냥 둘 말' / '구분 | 유형 | 정규식 | 고칠 말 | 이유')")

    def load_kiwi(self):
        lib = os.path.join(DATA, 'lib')
        if os.path.isdir(lib) and lib not in sys.path: sys.path.insert(0, lib)
        try:
            warnings.filterwarnings('ignore')
            import kiwipiepy
            from kiwipiepy import Kiwi
            self.kiwi = Kiwi()
            self.kiwi_ver = getattr(kiwipiepy, '__version__', '')
        except Exception as e:
            self.kiwi = None; self.kiwi_err = type(e).__name__; return
        try:   # 0.25 이후: 자모 한 번 편집으로 생긴 오타를 사전·문맥으로 찾는다
            from kiwipiepy import TypoTransformer
            self.typos = TypoTransformer([], fuzzy_typo_cost=TYPO_COST, fuzzy_real_word_errors=True, fuzzy_min_jamo=3)
        except Exception:
            self.typos = None

    def load_vocab(self):
        """Kiwi 사전의 일반 낱말(고유 명사 제외) — 처음 한 번 만들어 맞춤법\\lib에 보관(약 3초)"""
        if self.vocab is not None or not self.kiwi: return self.vocab
        path = os.path.join(DATA, 'lib', f'낱말목록-{self.kiwi_ver or "x"}.txt')
        try:
            with io.open(path, encoding='utf-8') as f: self.vocab = set(f.read().split('\n')); return self.vocab
        except OSError:
            pass
        good = set(); i = 10
        TAGS = {'NNG', 'NNB', 'NP', 'NR', 'MAG', 'MAJ', 'MM', 'IC', 'XR', 'VV', 'VA', 'VX', 'VV-R', 'VA-R', 'VV-I', 'VA-I'}
        while True:
            try: m = self.kiwi.morpheme(i)
            except Exception: break
            i += 1
            if m.tag in TAGS: good.add(m.form)
        self.vocab = good
        try:
            with io.open(path + '.tmp', 'w', encoding='utf-8') as f: f.write('\n'.join(sorted(good)))
            os.replace(path + '.tmp', path)
        except OSError:
            pass
        return good

    # ── 1) 규칙 목록 ──
    def run_rules(self):
        for src in ('p', 'i'):
            t = self.t[src]
            for seg in self.segs[src]:
                for lv, typ, rx, rep, why in self.rules:
                    for m in rx.finditer(t, seg.start, seg.end):
                        if m.end() <= m.start(): continue
                        fix = NO_FIX if rep.strip() == NO_FIX else m.expand(rep)
                        self.add(src, m.start(), m.end(), lv, typ, fix, why, 1)

    # ── 3·4) 문장 부호·오타 신호 (정규식) ──
    def run_marks(self):
        PAIRS = [('(', ')'), ('[', ']'), ('<', '>'), ('‘', '’'), ('“', '”'), ('「', '」'), ('『', '』'), ('〈', '〉'), ('《', '》')]
        for src in ('p', 'i'):
            t = self.t[src]
            # 짝: 문단(지문)·줄(문항)마다
            for (s, e, name) in self.units[src]:
                for o, c in PAIRS:
                    stack, bad = [], []
                    for k in range(s, e):
                        ch = t[k]
                        if ch == o: stack.append(k)
                        elif ch == c:
                            if stack: stack.pop()
                            else: bad.append(k)
                    bad += stack
                    for k in bad[:2]:
                        self.add(src, k, k + 1, '필수', '문장 부호', NO_FIX,
                                 f"여는 '{o}'와 닫는 '{c}'의 짝이 맞지 않음(이 {'문단' if src == 'p' else '줄'}에서 '{o}' {t.count(o, s, e)}개·'{c}' {t.count(c, s, e)}개)", 2)
            for seg in self.segs[src]:
                a, e = seg.start, seg.end
                for m in re.finditer(r'(?<=[가-힣)」』’”])[ \t]+(?=[.,?!](?!\.))', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '문장 부호', '', '문장 부호 앞에는 빈칸을 두지 않음', 2)
                for m in re.finditer(r'(?<=[가-힣]),(?=[가-힣])', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '문장 부호', ', ', '쉼표 뒤는 띄어 씀', 2)
                for m in re.finditer(r'(?<=[가-힣])\.(?=[가-힣])', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '문장 부호', '. ', '마침표 뒤는 띄어 씀', 2)
                for m in re.finditer(r'(?<!\.)\.\.(?!\.)|,,|\?\?|,\.|\.,', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '문장 부호', m.group(0)[0], '문장 부호가 겹침', 2)
                for m in re.finditer(r'(?<=\S)[ ]{2,}(?=\S)', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '권고', '문장 부호', ' ', '빈칸이 두 칸 이상', 2)
                # 오타 신호
                for m in re.finditer(r'(?<![가-힣\w])([가-힣]{1,8})[ \t]+\1(?![가-힣])', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '오타', m.group(1), '같은 어절이 두 번 이어짐', 2)
                for m in re.finditer(r'(?<=[가-힣])[ㄱ-ㅎㅏ-ㅣ]', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '오타', NO_FIX, '글자 뒤에 낱자모가 붙어 있음', 2)
                for m in re.finditer(r'(?<=[가-힣])(을를|를을|은는|는은)(?![가-힣])', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '필수', '오타', NO_FIX, '조사가 겹침', 2)
                for m in re.finditer(r'(?<=[가-힣])[a-z](?=[가-힣])', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '권고', '오타', '', '한글 사이에 영문 소문자가 끼어 있음(자판 실수?)', 2)
                for m in re.finditer(r'([가-힣])\1\1', t[:e]):
                    if m.start() >= a: self.add(src, m.start(), m.end(), '권고', '오타', NO_FIX, '같은 글자가 세 번 이어짐', 2)
                # 두음 법칙: 모음·ㄴ 받침 뒤 '율', 그 밖의 받침 뒤 '률'
                for m in re.finditer(r'(?<=[가-힣])[율률]', t[:e]):
                    if m.start() < a: continue
                    j = jong(t[m.start() - 1]); want = '율' if j in (0, 4) else '률'
                    if m.group(0) != want:
                        self.add(src, m.start(), m.end(), '필수', '맞춤법', want, "모음이나 'ㄴ' 받침 뒤에서는 '율', 그 밖의 받침 뒤에서는 '률'", 2)
                # '-ㄹ수록'은 어미라 붙여 씀
                for m in re.finditer(r'(?<=[가-힣])\s+(?=수록(?:\s|[,.]|$))', t[:e]):
                    if m.start() >= a and jong(t[m.start() - 1]) == 8:
                        self.add(src, m.start(), m.end(), '필수', '띄어쓰기', '', "'-ㄹ수록'은 어미라 붙여 씀", 2)
        # 문장 끝 마침표 (지문 문단 끝, 문항 선지·<보기> 줄 끝)
        for (s, e, name) in self.units['p']:
            t = self.t['p']; txt = t[s:e].rstrip()
            if txt and is_syl(txt[-1]) and txt[-1] in '다요까군네음함':
                k = s + len(txt) - 1; self.add('p', k, k + 1, '권고', '문장 부호', t[k] + '.', '문단 끝 문장에 마침표가 없음', 2)
        for (s, e, name) in self.units['i']:
            t = self.t['i']; txt = t[s:e].rstrip()
            if len(txt) > 15 and not ITEM_NO.match(txt) and txt[-1] in '다군네':
                k = s + len(txt) - 1; self.add('i', k, k + 1, '권고', '문장 부호', t[k] + '.', '문장 끝에 마침표가 없음', 2)

    # ── 6) 표기 일관성 (지문·문항 전체) ──
    def run_consistency(self):
        # 가운뎃점·따옴표 모양 섞임
        dots = '·ㆍ・‧∙'
        allt = self.t['p'] + '\n' + self.t['i']
        cnt = {d: allt.count(d) for d in dots if allt.count(d)}
        if len(cnt) > 1:
            major = max(cnt, key=cnt.get)
            names = ' · '.join(f"'{d}' {n}개" for d, n in cnt.items())
            n = 0
            for src in ('p', 'i'):
                t = self.t[src]
                for k, ch in enumerate(t):
                    if ch in cnt and ch != major and n < 4:
                        self.add(src, k, k + 1, '권고', '표기 일관성', major, f'가운뎃점 모양이 섞임({names}) → 하나로', 3); n += 1
        curly = sum(allt.count(c) for c in '‘’“”')
        if curly:
            n = 0
            for src in ('p', 'i'):
                t = self.t[src]
                for m in re.finditer(r"(?:(?<=\s)|^)['\"](?=[가-힣])|(?<=[가-힣])['\"](?=[\s,.)]|$)", t, re.M):
                    if n < 4:
                        self.add(src, m.start(), m.end(), '권고', '표기 일관성', NO_FIX, "곧은따옴표(' \")와 둥근따옴표(‘ ’ “ ”)가 섞임 → 하나로", 3); n += 1
        # 같은 말 띄어 쓰기/붙여 쓰기 섞임
        pairs = {}
        for src in ('p', 'i'):
            t = self.t[src]
            for m in re.finditer(r'(?<![가-힣])([가-힣]{2,})(?=([ \t]+)([가-힣]{2}))', t):
                pairs.setdefault((m.group(1), m.group(3)), []).append((src, m.start(), m.end() + len(m.group(2)) + 2))
        for (w1, w2), sp in pairs.items():
            joined = w1 + w2
            jo = []
            for src in ('p', 'i'):
                tt = self.t[src]
                for m in re.finditer(re.escape(joined), tt):
                    # 「법령」·『책』 같은 고유 이름 안에 붙여 쓴 것은 세지 않는다
                    o = max(tt.rfind('「', 0, m.start()), tt.rfind('『', 0, m.start()))
                    if o >= 0 and max(tt.rfind('」', o, m.start()), tt.rfind('』', o, m.start())) < 0: continue
                    jo.append((src, m.start(), m.end()))
            if not jo: continue
            if f'{w1} {w2}' in self.exceptions or joined in self.exceptions: continue
            why = f"'{w1} {w2}…'(띄어 씀 {len(sp)}번)과 '{joined}…'(붙여 씀 {len(jo)}번)이 섞임 → 하나로"
            if len(sp) < len(jo):
                for (src, a, b) in sp[:3]: self.add(src, a, b, '권고', '표기 일관성', joined, why, 3)
            else:
                for (src, a, b) in jo[:3]: self.add(src, a, b, '권고', '표기 일관성', f'{w1} {w2}', why, 3)
        # 한자·영문 병기 반복 (지문만, 말마다 한 번만 알림 — '이(理)'처럼 한 글자 말은 뜻 구별용이라 뺀다)
        t = self.t['p']; occ = {}
        for m in re.finditer(r'([가-힣]*)\(([一-鿿]{1,12}|[A-Za-z][A-Za-z0-9 .\-]{1,40})\)', t):
            base = m.group(1)
            if len(base) == 1: continue
            occ.setdefault(m.group(2), []).append(m)
        for key, ms in occ.items():
            if len(ms) > 1:
                m = ms[1]
                self.add('p', m.start(2) - 1, m.end(), '권고', '표기 일관성', '', f"'({key})' 병기가 {len(ms)}번 나옴 → 처음 한 번만(뜻 구별에 필요하면 그대로)", 3)
        # '-다'체에 섞인 높임 종결 (지문)
        t = self.t['p']
        for seg in self.segs['p']:
            sx = t[seg.start:seg.end]
            m = re.search(r'(니다|어요|아요|해요|예요|에요|지요|네요|군요|죠)(?=[.?!]["’”)]*$)', sx)
            if m and m.group(1) == '니다' and not (m.start() > 0 and jong(sx[m.start() - 1]) == 17): m = None   # '아니다' 등은 빼고 '-ㅂ니다'만
            if m: self.add('p', seg.start + m.start(), seg.start + m.end(), '권고', '문체', NO_FIX, "'-다'체 지문에 높임 종결이 섞임", 3)

    # ── 5) 호응·중의 신호 (문장마다) ──
    def run_agreement(self):
        NEG = r'(않|못|없|아니|아닌|아닐|안\s|모르|말아|말고|말라|마라|불가|어렵|드물|드문|금지)'
        RULES = [
            (r'결코', NEG, "'결코'는 부정 표현과 어울림"),
            (r'전혀', NEG[:-1] + r'|다르|다른|딴|새로운|반대)', "'전혀'는 부정 표현과 어울림"),
            (r'별로', NEG, "'별로'는 부정 표현과 어울림"),
            (r'그다지', NEG, "'그다지'는 부정 표현과 어울림"),
            (r'좀처럼', NEG, "'좀처럼'은 부정 표현과 어울림"),
            (r'도무지', NEG, "'도무지'는 부정 표현과 어울림"),
            (r'도저히', NEG, "'도저히'는 부정 표현과 어울림"),
            (r'추호도', NEG, "'추호도'는 부정 표현과 어울림"),
            (r'조금도', NEG, "'조금도'는 부정 표현과 어울림"),
            (r'차마', NEG, "'차마'는 부정 표현과 어울림"),
            (r'여간', r'(않|아니|만만)', "'여간'은 '~지 않다'와 어울림"),
            (r'비단', r'(뿐|아니라|만이\s아니)', "'비단'은 '~뿐 아니라/~만이 아니라'와 어울림"),
            (r'비록', r'(지만|더라도|라도|어도|아도|여도|워도|와도|해도|돼도|지언정|으나|이나|나[\s,]|면서도|ㄴ들|지라도)', "'비록'은 '-지만/-더라도/-ㄹ지라도'와 어울림"),
            (r'왜냐하면|왜냐면', r'(때문|까닭|기에|서이다|서다|이므로|므로|라서)', "'왜냐하면'은 '~ 때문이다'와 어울림"),
            (r'만약|만일', r'(면|거든|경우|때|더라도|어도|라도)', "'만약/만일'은 '-면/-다면'과 어울림"),
            (r'마치', r'(처럼|듯|같|양|흡사)', "'마치'는 '~처럼/~ 듯/~ 같다'와 어울림"),
            (r'하물며', r'(랴|겠는가|겠느냐|는가|느냐|야)', "'하물며'는 '-랴/-겠는가'와 어울림"),
            (r'모름지기', r'(야\s?하|야\s?한|야\s?할|야만)', "'모름지기'는 '-어야 한다'와 어울림"),
        ]
        RULES = [(re.compile(r'(?<![가-힣])(' + a + r')(?![가-힣])'), re.compile(b), w) for a, b, w in RULES]
        for src in ('p', 'i'):
            t = self.t[src]
            for seg in self.segs[src]:
                for (a, e) in split_sents(t, seg.start, seg.end):
                    s = t[a:e]
                    for rx, need, why in RULES:
                        m = rx.search(s)
                        if m and not need.search(s[m.end():]):
                            self.add(src, a + m.start(), a + m.end(), '권고', '호응', NO_FIX, why + ' — 서술어를 확인', 4)
                    if re.search(r'원인은', s) and re.search(r'때문이다', s):
                        k = s.find('원인은'); self.add(src, a + k, a + k + 3, '권고', '호응', NO_FIX, "'원인은 ~ 때문이다'는 뜻이 겹침 → '원인은 ~이다' 또는 '~ 때문이다'", 4)
                    # 부분 부정/전체 부정
                    m = re.search(r'(?<![가-힣])(모두|전부|다|모든)(?=\s)', s)
                    if m and re.search(r'지\s?(않|못|아니)', s[m.end():]):
                        self.add(src, a + m.start(), a + m.end(), '권고', '중의', NO_FIX, "'모두 ~지 않다'는 부분 부정·전체 부정으로 갈려 읽힐 수 있음", 4)
                    # 비교 대상
                    m = re.search(r'[가-힣]보다\s[^.?!]{0,25}?[을를]\s(더|덜)\s', s)
                    if m:
                        self.add(src, a + m.start(), a + m.end(), '권고', '중의', NO_FIX, "'A가 B보다 C를 더 ~'는 비교 대상(A와 B / B와 C)이 갈려 읽힐 수 있음", 4)
                    if src == 'p' and e - a > LONG_SENT:
                        self.add(src, a, min(e, a + 12), '권고', '문장 길이', NO_FIX, f'문장이 {e - a}자로 깁니다(기출 최장 수준 {LONG_SENT}자 초과) — 주어와 서술어의 호응을 확인', 5)

    # ── 2) 형태소 분석기 ──
    def run_kiwi(self):
        if not self.kiwi: return
        AMBIG_NNB = ('데', '지', '가', '바', '걸', '게', '중', '이')   # '-는데/-는 데', '-ㄴ지/-ㄴ 지' 처럼 어미와 갈리는 것
        CONTENT = ('NNG', 'NNP', 'NNB', 'NP', 'NR', 'VV', 'VA', 'MAG', 'MAJ', 'MM', 'XPN', 'XR')
        for src in ('p', 'i'):
            t = self.t[src]
            for (s, e, name) in self.units[src]:
                text = t[s:e]
                if not re.search('[가-힣]', text): continue
                try:
                    toks = self.kiwi.tokenize(text)
                    spaced = self.kiwi.space(text, reset_whitespace=False)
                except Exception:
                    continue
                ends, starts = {}, {}
                for k, tk in enumerate(toks):
                    ends[tk.end] = k            # 같은 끝이면 뒤엣것(ㄴ·ㄹ 관형사형 어미가 줄기와 겹침)
                    starts.setdefault(tk.start, k)
                for kind, p, q in space_diffs(text, spaced):
                    if p <= 0 or p >= len(text): continue
                    L = text[q - 1] if q > 0 else ''
                    R = text[p]
                    if not (is_syl(L) and is_syl(R)): continue
                    ia = ends.get(q); ib = starts.get(p)
                    if ia is None or ib is None: continue
                    A, B = toks[ia], toks[ib]
                    at, bt = A.tag, B.tag
                    if kind == 'ins':
                        # 분석기가 제안해도 아래처럼 규범이 분명한 경우만 지적한다(나머지는 분석기 오판이 많음 — 기출 39세트로 확인)
                        if at == 'ETM' and B.form not in AMBIG_NNB and (bt == 'NNB' or B.form == '때' or (bt.startswith('NN') and q - word_start(text, q) >= 2)):
                            lv, why = '필수', "관형어(-ㄴ/-는/-ㄹ) 뒤의 말은 띄어 씀"   # '준실재론'처럼 한 글자 관형어+명사는 접두 합성어일 수 있어 뺀다
                        elif at == 'EC' and bt == 'VX' and A.form in ('고', '지', '게'): lv, why = '필수', "'-고 있다' '-지 않다' '-게 하다'의 보조 용언은 띄어 씀"
                        elif at[0] == 'J' and bt in CONTENT: lv, why = '필수', '조사 뒤의 말은 띄어 씀'
                        else: continue
                        self.add(src, s + p - 1, s + p, lv, '띄어쓰기', text[p - 1] + ' ', why, 6)
                    else:
                        if bt[0] == 'J': lv, why = '필수', '조사는 앞말에 붙여 씀'
                        elif bt[0] == 'E' or bt.startswith('XS') or bt == 'VCP': lv, why = '필수', '어미·접미사는 앞말에 붙여 씀'
                        elif bt == 'VX' and B.form in ('지', '하') and at == 'EC' and A.form in ('어', '아', '여'): lv, why = '필수', "'-어지다' '-어하다'는 붙여 씀"
                        elif at == 'XPN': lv, why = '필수', '접두사는 붙여 씀'
                        else: continue
                        self.add(src, s + q, s + p, lv, '띄어쓰기', '', why, 6)
                # '의'가 세 번 이어짐
                jkg = [k for k, tk in enumerate(toks) if tk.tag == 'JKG']
                used = -1
                for x in range(len(jkg) - 2):
                    k0, k2 = jkg[x], jkg[x + 2]
                    if k0 <= used or k2 - k0 > 8: continue
                    mid = toks[k0:k2 + 1]
                    if any(tk.tag[0] in 'VE' for tk in mid): continue
                    a0 = toks[k0 - 1].start if k0 > 0 else toks[k0].start
                    self.add(src, s + a0, s + toks[k2].end, '권고', '중의', NO_FIX, "'의'가 세 번 이어져 꾸밈 관계가 흐림", 7)
                    used = k2
                # 꾸밈 범위: [-ㄴ/-는 관형어] 명사 와/과 명사 (선지·<보기>에서만 — 판단이 갈리면 정답 시비)
                if src == 'i':
                    for k in range(len(toks) - 3):
                        if toks[k].tag == 'ETM' and toks[k + 1].tag.startswith('NN') and toks[k + 2].tag == 'JC' and toks[k + 2].form in ('와', '과') and toks[k + 3].tag.startswith('NN'):
                            a0 = toks[k].start
                            while a0 > 0 and not text[a0 - 1].isspace(): a0 -= 1
                            self.add(src, s + a0, s + toks[k + 3].end, '권고', '중의', NO_FIX, "관형어가 뒤 명사까지 꾸미는지 갈려 읽힐 수 있음(예: '젊은 학자와 기자')", 7)

    # ── 8) 오타(사전에 없는 말·문맥에 안 맞는 말) ──
    def run_typos(self):
        if not self.kiwi: return
        K = self.kiwi
        whole = TYPO_MASK.sub(' ', self.t['p'] + '\n' + self.t['i'])
        words = {}
        for w in re.findall('[가-힣]+', whole): words[w] = words.get(w, 0) + 1
        def repeated(f):   # 지문·문항에서 두 번 넘게 나오면 일부러 쓴 말(전문어·이름)로 본다
            if len(f) >= 2: return sum(v for w, v in words.items() if f in w) >= 2
            return len(f) == 1 and sum(v for w, v in words.items() if w.startswith(f)) >= 2   # 한 글자 말(휨·홋)은 그 글자로 시작하는 어절을 센다
        def score(x):
            try: return K.analyze(x, top_n=1)[0][1]
            except Exception: return None
        vocab = None
        for src in ('p', 'i'):
            t = self.t[src]
            for (s, e, name) in self.units[src]:
                text = TYPO_MASK.sub(' ', t[s:e])
                if not re.search('[가-힣]', text): continue
                try: plain = K.tokenize(text)
                except Exception: continue
                eojs = [(m.start(), m.end()) for m in re.finditer(r'\S+', text)]
                def eoj_at(pos):
                    for a, b in eojs:
                        if a <= pos < b: return a, b
                    return None
                oov_at = [(tk.start, tk.end) for tk in plain if tk.id < 10 and any(is_syl(c) for c in tk.form)]
                def has_oov(a, b):   # 문맥 속에서도, 어절만 따로 떼어도 사전에 없는 말이어야 '사전에 없는 말'(역수이다: 문장 속에서만 잘못 쪼개짐)
                    if not any(x < b and y > a for x, y in oov_at): return False
                    try: iso = K.tokenize(text[a:b])
                    except Exception: return True
                    return any(u.id < 10 and any(is_syl(c) for c in u.form) for u in iso)
                done = []
                def report(a, b, lo, hi, cand, alts):
                    word = cand.strip(TRIM)
                    alts = [x.strip(TRIM) for x in alts]
                    nonword = has_oov(a, b) or bool(SHIFT_SYL.search(text[a:b]))
                    if nonword: lv, typ, why = '필수', '오타', f"사전에 없는 말 — 문맥상 '{word}'의 오타로 보임"
                    else: lv, typ, why = '권고', '오타 의심', f"문맥상 '{word}'(이)가 자연스러움 — 맞게 쓴 말이면 그냥 두세요"
                    if alts: why += f" (다른 후보: {'·'.join(alts)})"
                    self.add(src, s + a, s + b, lv, typ, cand, why, 2)
                    done.append((a, b))
                # (가) 사전·문맥 오타: Kiwi 자모 편집 교정이 고친 어절
                if self.typos is not None:
                    flagged = {}
                    try: toks = K.tokenize(text, typos=self.typos, typo_cost_threshold=TYPO_COST)
                    except Exception: toks = []
                    for tk in toks:
                        if tk.typo_cost <= 0: continue
                        ab = eoj_at(tk.start)
                        if not ab: continue
                        if repeated(text[tk.start:tk.end]) or in_title(text, tk.start): continue
                        lo, hi = max(ab[0], tk.start), min(ab[1], max(tk.end, tk.start + 1))
                        f = flagged.setdefault(ab, [lo, hi]); f[0] = min(f[0], lo); f[1] = max(f[1], hi)
                    for (a, b), (lo, hi) in sorted(flagged.items()):
                        best = self._best_edit(text, a, b, lo, hi, score, None)
                        if best and best[0][0] >= TYPO_GAIN: report(a, b, lo, hi, best[0][1], [c for g, c in best[1:3] if g >= TYPO_GAIN])
                # (나) 사전에 없는 말: 자모 하나 바꾼 사전 낱말 가운데 문맥 점수가 가장 좋은 것
                for n, tk in enumerate(plain):
                    if tk.id >= 10 or not any(is_syl(c) for c in tk.form): continue
                    a = n
                    while a > 0 and plain[a - 1].end == plain[a].start and plain[a - 1].tag in ('NNG', 'NNP', 'XPN', 'XSN'): a -= 1
                    b = n
                    while b + 1 < len(plain) and plain[b + 1].start == plain[b].end and plain[b + 1].tag in ('NNG', 'NNP', 'XSN'): b += 1
                    rs, re_ = plain[a].start, plain[b].end
                    run_ = text[rs:re_]
                    if not all(is_syl(c) for c in run_) or any(x < re_ and y > rs for x, y in done): continue
                    if repeated(text[tk.start:tk.end]) or text[re_:re_ + 1] == '(' or in_title(text, rs): continue
                    ab = eoj_at(rs)
                    if ab and not has_oov(*ab): continue
                    if text[rs - 1:rs] in ('‘', '“', "'", '"') and text[re_:re_ + 1] in ('’', '”', "'", '"'): continue
                    if vocab is None: vocab = self.load_vocab() or set()
                    best = self._best_edit(text, rs, re_, tk.start, tk.end, score, vocab)
                    if best and best[0][0] >= OOV_GAIN: report(rs, re_, tk.start, tk.end, best[0][1], [c for g, c in best[1:3] if g >= OOV_GAIN])
                # (다) 과거·추측 표시의 받침 ㅅ(하엿다·일어낫다·하겟다) — 분석기는 구어 꼴로 받아들이므로 따로 본다
                for tk in plain:
                    if tk.tag != 'EP': continue
                    for p in range(tk.start, max(tk.end, tk.start + 1)):
                        c = text[p] if p < len(text) else ''
                        if jong(c) == 19 and not any(x <= p < y for x, y in done):
                            self.add(src, s + p, s + p + 1, '필수', '오타', chr(ord(c) + 1), "과거·추측 표시는 받침 'ㅆ'(-었·-았·-였·-겠)", 2)
                            done.append((p, p + 1))

    def _best_edit(self, text, a, b, lo, hi, score, vocab):
        """text[a:b] 어절(또는 명사 덩이)의 lo~hi 음절에서 자모 하나를 바꾼 후보를 문장 문맥 점수로 줄 세운다"""
        x0 = max(text.rfind('.', 0, a), text.rfind('?', 0, a), text.rfind('!', 0, a)) + 1
        ends = [q for q in (text.find('.', b), text.find('?', b), text.find('!', b)) if q >= 0]
        x1 = min(ends) + 1 if ends else len(text)
        base = score(text[x0:x1])
        if base is None: return None
        w = text[a:b]; out = []
        cands = jamo_edits(w, lo - a, hi - a)
        if vocab is not None:
            cands = [c for c in cands if known_word(c, vocab)]
        for c in cands[:600]:
            sent = text[x0:a] + c + text[b:x1]
            if vocab is not None:
                try: toks = self.kiwi.tokenize(sent)
                except Exception: continue
                L, R = a - x0, a - x0 + len(c)
                if any(u.id < 10 and u.start < R and u.end > L for u in toks): continue
            g = score(sent)
            if g is not None: out.append((round(g - base, 1), c))
        out.sort(reverse=True)
        return out or None

    # ── 정리·출력 ──
    def finish(self):
        LV = {'필수': 0, '권고': 1}
        keep = []
        for f in sorted(self.found, key=lambda f: (LV[f.level], f.order, f.src, f.a)):
            if f.typ != '표기 일관성':
                word = word_of(self.t[f.src], f.a, f.b)
                if self.t[f.src][f.a:f.b] in self.exceptions or word in self.exceptions or word.strip('.,?!()‘’“”') in self.exceptions:
                    continue
            clash = False
            for g in keep:
                if g.src == f.src and f.a < g.b and g.a < f.b:
                    if (f.fix != NO_FIX and g.fix != NO_FIX) or f.typ == g.typ: clash = True; break
            if not clash: keep.append(f)
        rows = []
        for f in keep:
            seg = self.seg_at(f.src, f.a)
            if not seg: continue
            t = self.t[f.src]
            x, y = snippet(t, f.a, f.b, seg.start, seg.end, lambda v: self.t['p'].count(v) + self.t['i'].count(v))
            orig = t[x:y]
            fix = NO_FIX if f.fix == NO_FIX else t[x:f.a] + f.fix + t[f.b:y]
            if fix == orig: continue
            rows.append((LV[f.level], 0 if f.src == 'p' else 1, f.a, f.level, f.typ, seg.where, orig, fix, f.why))
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        return rows


def _dec(c): v = ord(c) - 0xAC00; return v // 588, (v % 588) // 28, v % 28
def _comp(a, b, c): return chr(0xAC00 + a * 588 + b * 28 + c)

def jamo_edits(w, lo, hi):
    """w의 lo~hi 음절에서 초성·중성·종성 하나를 바꾼 꼴(받침 넣기·빼기 포함)"""
    out = []
    seen = {w}
    for i in range(max(lo, 0), min(hi, len(w))):
        if not is_syl(w[i]): continue
        a, b, c = _dec(w[i])
        for x in [(x, b, c) for x in range(19)] + [(a, x, c) for x in range(21)] + [(a, b, x) for x in range(28)]:
            v = w[:i] + _comp(*x) + w[i + 1:]
            if v not in seen: seen.add(v); out.append(v)
    return out

TRIM = '.,?!…·:;()[]{}<>「」『』‘’“”\'" '
# Shift를 잘못 눌러 생기는 글자(쌍자음+ㅒ·ㅖ: 떄·꺠·뺴·썌·쨰·꼐·뗴·뼤·쎼·쪠) — 표준어에 쓰이지 않음
SHIFT_SYL = re.compile('[' + ''.join(chr(0xAC00 + c * 588 + v * 28) + '-' + chr(0xAC00 + c * 588 + v * 28 + 27) for c in (1, 4, 8, 10, 13) for v in (3, 7)) + ']')
SUFFIX1 = set('적성화론자들상형식계권류감력법학')
def known_word(c, vocab):
    if c in vocab: return True
    if len(c) >= 3 and c[-1] in SUFFIX1 and c[:-1] in vocab: return True
    return any(c[:j] in vocab and c[j:] in vocab for j in range(2, len(c) - 1))

def in_title(t, pos):
    for o, c in ('『』', '「」', '《》', '〈〉'):
        a = t.rfind(o, 0, pos + 1)
        if a >= 0 and t.find(c, a) >= pos: return True
    return False

def space_diffs(orig, spaced):
    """Kiwi가 띄어 쓴 글과 원문을 맞대어 ('ins', p, p) = p 앞에 빈칸이 필요 / ('del', p, q) = q~p 빈칸을 빼야 함"""
    out = []; i = j = 0; n, m = len(orig), len(spaced)
    while i < n and j < m:
        oc, sc = orig[i], spaced[j]
        if oc == sc: i += 1; j += 1; continue
        if sc == ' ' and not oc.isspace():
            out.append(('ins', i, i)); j += 1; continue
        if oc.isspace() and not sc.isspace():
            k = i
            while k < n and orig[k].isspace(): k += 1
            out.append(('del', k, i)); i = k; continue
        if oc.isspace() and sc.isspace(): i += 1; j += 1; continue
        break   # 분석기가 글자를 바꿨으면 거기서 멈춘다
    return out

def word_start(t, q):
    while q > 0 and not t[q - 1].isspace(): q -= 1
    return q

def word_of(t, a, b):
    x, y = a, b
    while x > 0 and not t[x - 1].isspace(): x -= 1
    while y < len(t) and not t[y].isspace(): y += 1
    return t[x:y]

def snippet(t, a, b, lo, hi, count):
    """지적한 곳을 어절 단위로 넓히고, 글 안에서 한 번만 나오도록 앞뒤 어절을 더 붙인다(화면 [적용]용)"""
    def left(x):
        while x > lo and t[x - 1] in ' \t': x -= 1
        while x > lo and not t[x - 1].isspace(): x -= 1
        return x
    def right(y):
        while y < hi and t[y] in ' \t': y += 1
        while y < hi and not t[y].isspace(): y += 1
        return y
    x, y = a, b
    while x > lo and not t[x - 1].isspace(): x -= 1
    while y < hi and not t[y].isspace(): y += 1
    if a == b or t[x:y].strip() == '':
        x, y = left(x), right(y)
    for step in range(10):
        if count(t[x:y]) <= 1 and (y - x) >= 2: break
        if step % 2 == 0 and x > lo: x = left(x)
        elif y < hi: y = right(y)
        elif x > lo: x = left(x)
        else: break
    return x, y


def cell(v):
    return str(v).replace('|', '│').replace('\r', ' ').replace('\n', ' ').strip()

def render(ck, rows, sec):
    must = sum(1 for r in rows if r[3] == '필수'); should = len(rows) - must
    p_paras = len(ck.units['p']); p_sents = len(ck.segs['p']); i_lines = len(ck.segs['i'])
    eng = (f"형태소 분석기 Kiwi {ck.kiwi_ver}" + (" · 오타 교정(자모 편집)" if ck.typos is not None else " · 오타는 사전에 없는 말만(자모 편집 교정은 Kiwi 0.25 이상)")) if ck.kiwi else "형태소 분석기 없음(띄어쓰기는 규칙에 있는 것만 봄 — 설치는 README '내장 검사')"
    L = ['### 1. 요약', f'- 필수: {must}건', f'- 권고: {should}건',
         f'- 내장 검사기(토큰 0, 인터넷 0)로 본 결과입니다. 규칙·사전·문맥 점수로 잡히는 오타·맞춤법·띄어쓰기·문장 부호와 호응·중의 신호만 보므로, 문맥을 읽어야 하는 비문·어색한 표현은 ‘외부 AI’로 보세요.',
         '', '### 2. 고칠 곳']
    if rows:
        L += ['| 번호 | 구분 | 유형 | 위치 | 원문 | 수정안 | 이유 |', '| --- | --- | --- | --- | --- | --- | --- |']
        for k, r in enumerate(rows, 1):
            L.append('| ' + ' | '.join([str(k), r[3], cell(r[4]), cell(r[5]), cell(r[6]), cell(r[7]), cell(r[8])]) + ' |')
    else:
        L.append('없음')
    L += ['', '### 3. 확인한 범위']
    rng = []
    if p_paras: rng.append(f'지문 {p_paras}문단 {p_sents}문장')
    if i_lines: rng.append(f'문항 {i_lines}줄(발문·선지·<보기>)')
    L.append('- ' + (', '.join(rng) or '글 없음') + f' · 규칙 {len(ck.rules)}개 · {eng} · {sec}초')
    L.append("- 수정안이 '—'인 곳은 자동으로 고칠 수 없어 직접 판단합니다. 그냥 두어도 되는 말은 빠른 검토 창의 로컬 AI 설명에 있는 [내 맞춤법 규칙]에 '! 그 말'로 적으면 다음부터 지적하지 않습니다.")
    for e in ck.rule_errors[:5]: L.append(f'- 규칙 파일 오류: {e}')
    return '\n'.join(L) + '\n', must, should


def run(passage, items):
    t0 = time.time()
    ck = Checker({'p': passage or '', 'i': items or ''})
    ck.load_rules(); ck.load_kiwi()
    ck.run_rules(); ck.run_marks(); ck.run_consistency(); ck.run_agreement(); ck.run_kiwi(); ck.run_typos()
    rows = ck.finish()
    sec = round(time.time() - t0, 1)
    md, must, should = render(ck, rows, sec)
    return md, must, should, sec, ck


def main(argv):
    if len(argv) < 3:
        print('사용: 맞춤법점검.py 입력.json 결과.md [상태.json]'); return 2
    with io.open(argv[1], encoding='utf-8-sig') as f: d = json.load(f)
    st = argv[3] if len(argv) > 3 else ''
    try:
        md, must, should, sec, ck = run(d.get('passage', ''), d.get('items', ''))
    except Exception as e:
        if st:
            with io.open(st, 'w', encoding='utf-8') as f:
                json.dump({'state': 'error', 'error': f'내장 검사 중 오류: {type(e).__name__}: {e}', 'label': d.get('label', ''), 'at': d.get('at', '')}, f, ensure_ascii=False)
        raise
    with io.open(argv[2], 'w', encoding='utf-8') as f: f.write(md)
    if st:
        with io.open(st, 'w', encoding='utf-8') as f:
            json.dump({'state': 'done', 'sec': sec, 'must': must, 'should': should, 'label': d.get('label', ''), 'at': d.get('at', ''),
                       'engine': 'local', 'kiwi': ck.kiwi_ver}, f, ensure_ascii=False)
    print(f'필수 {must} 권고 {should} {sec}초')
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
