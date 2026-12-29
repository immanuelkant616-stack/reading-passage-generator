# -*- coding: utf-8 -*-
r"""
로컬검토.py — 빠른 검토의 '로컬 AI' (토큰 0, 인터넷 0)

  python -I -X utf8 로컬검토.py 입력.json 결과.md 상태.json
    입력.json : {"passage": 지문, "items": 문항, "answers": "1④ 2①" (있으면), "label", "at"}

하는 일
  1) 맞춤법점검.py의 규칙·형태소 검사(그대로)
  2) Gemma(이 PC에서 도는 작은 모델)로 두 가지를 더 본다 — 모두 '권고'
     · 오타 보조: 문장마다 틀린 글자를 묻고, 글자 하나 정도만 바뀐 지적만 남겨 다시 확인한다
     · 뜻이 반대인 문장: 지문 안에서 앞의 문장과 반대로 말하는 문장 / 참이어야 하는데 지문과 반대인 선지
  모델이나 실행 도구가 없으면 1)만 하고 그 까닭을 결과 끝에 적는다.

기준값은 2024~2028 기출 40세트로 정했다(12-28): 지문 헛지적 24편에 5건, 뒤집은 문장 34개 중 31개.
선지는 다섯 번 물어 모두 '반대'일 때만 적는다(맞는 선지 24개에 헛지적 1개, 뒤집은 선지 18개 중 9개).
모델과 캐시 경로에 한글이 있으면 실행 도구가 오류를 내므로 C:\ProgramData\DokseoAI에 둔다.
"""
import sys, os, re, json, time, io, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try: import 맞춤법점검 as M
except Exception as e:                          # 시작도 못 한 까닭을 화면에 알린다
    if len(sys.argv) > 3:
        with io.open(sys.argv[3], 'w', encoding='utf-8') as f: json.dump({'state': 'error', 'engine': 'local', 'error': f'검사기를 켜지 못했습니다: {type(e).__name__}: {e}'}, f, ensure_ascii=False)
    raise

MODEL = 'gemma-4-E2B-it.litertlm'
HOME = os.path.join(os.environ.get('ProgramData', r'C:\ProgramData'), 'DokseoAI')
SIM_P = 0.5       # 지문에서 두 문장을 견줄 만큼 같은 말을 쓰는 정도(두 글자 묶음)
MARK = re.compile(r'[ⓐ-ⓩ㉠-㉻]\s*<([^<>]*)>|\[/?[A-Z]\]|[ⓐ-ⓩ㉠-㉻](?=[가-힣])')

def find_model():
    p = os.path.join(HOME, MODEL)
    if os.path.isfile(p): return p
    src = [os.path.join(HERE, '로컬AI', MODEL), os.path.join(os.path.expanduser('~'), 'Downloads', MODEL)]
    src = next((s for s in src if os.path.isfile(s)), None)
    if not src: raise RuntimeError(f'모델 파일({MODEL})이 없습니다. 다운로드 폴더에 두면 다음부터 씁니다.')
    os.makedirs(HOME, exist_ok=True)
    try: os.link(src, p)                       # 같은 드라이브면 자리를 더 차지하지 않는다
    except OSError:
        shutil.copyfile(src, p + '.tmp'); os.replace(p + '.tmp', p)
    return p

class Gemma:
    def __init__(self):
        lib = os.path.join(HERE, '로컬AI', 'lib')
        if os.path.isdir(lib): sys.path.insert(0, lib)
        try: import litert_lm as LM
        except Exception as e: raise RuntimeError(f'실행 도구(litert-lm)가 없습니다({type(e).__name__}).')
        self.LM = LM; p = find_model(); cache = os.path.join(HOME, 'cache'); os.makedirs(cache, exist_ok=True)
        try: LM.set_min_log_severity(LM.LogSeverity.ERROR)
        except Exception: pass
        err = None
        for name in ('GPU', 'CPU'):            # 그래픽카드로 안 되면 CPU로
            try:
                self.eng = LM.Engine(p, backend=getattr(LM.Backend, name)(), max_num_tokens=4096, cache_dir=cache); self.on = name; return
            except Exception as e: err = e
        raise RuntimeError(f'모델을 켜지 못했습니다({err}).')
    def ask(self, prompt, n=8):
        LM = self.LM
        with self.eng.create_conversation(sampler_config=LM.SamplerConfig(top_k=1, temperature=0.0), max_output_tokens=n) as c:
            return str(c.send_message(prompt)).strip()

# ───────── 공통 ─────────
def plain(s): return MARK.sub(lambda m: m.group(1) or '', re.sub(r'▣<([^<>]*)>', r'\1', s))   # ▣<…> = 네모 표지
def bigrams(s): return {s[i:i + 2] for i in range(len(s) - 1) if M.is_syl(s[i]) and M.is_syl(s[i + 1])}
def sim(a, b):
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / max(1, min(len(A), len(B)))
def cut(s, n=70): return s if len(s) <= n else s[:n].rstrip() + '…'

# ───────── 1. 오타 보조 ─────────
Q_TYPO = '다음 문장에 오타, 맞춤법 오류, 잘못 쓴 조사, 빠진 글자가 있는지 검사하라. 있으면 "있음: 틀린 말 → 바른 말", 없으면 "없음"이라고만 답하라.\n\n문장: {a}'
Q_AB = '두 문장 가운데 오타나 틀린 글자가 없는 바른 문장의 번호만 답하라.\n\n1) {a}\n2) {b}'
def jamo(s):
    o = []
    for c in s: o += [f'{i}{v}' for i, v in enumerate(M._dec(c)) if not (i == 2 and v == 0)] if M.is_syl(c) else [c]
    return o
def lev(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        e = [i]
        for j, y in enumerate(b, 1): e.append(min(d[j] + 1, e[-1] + 1, d[j - 1] + (x != y)))
        d = e
    return d[-1]
def typo_pair(reply, s):
    """답에서 (틀린 말, 바른 말)을 꺼낸다. 원문에 없거나, 띄어쓰기만 다르거나, 글자 하나보다 많이 바뀌면 버린다"""
    m = re.match(r'있음:\s*(.+?)\s*→\s*(.+)', reply.split('\n')[0])
    if not m: return None
    a, b = m.group(1).strip('\'"‘’“”. '), re.sub(r'\s*\(.*', '', m.group(2)).strip('\'"‘’“”. ')
    if not a or not b or s.count(a) != 1: return None
    p = 0
    while p < min(len(a), len(b)) and a[p] == b[p]: p += 1
    q = 0
    while q < min(len(a), len(b)) - p and a[-1 - q] == b[-1 - q]: q += 1
    x, y = a[p:len(a) - q], b[p:len(b) - q]
    if x.strip() == y.strip() or ' ' in x + y or len(y) < len(x) or len(y) - len(x) > 1: return None   # 글자를 빼는 고침은 뜻이 바뀐 것일 때가 많다
    if len(x) == len(y) and lev(jamo(x), jamo(y)) > 1: return None
    # 어절 단위로 넓혀 보여 준다
    i = s.index(a) + p; j = i + len(x)
    while i > 0 and not s[i - 1].isspace(): i -= 1
    while j < len(s) and not s[j].isspace(): j += 1
    k = s.index(a) + p
    return s[i:j], s[i:k] + y + s[k + len(x):j]
def ai_typo(g, s):
    r = typo_pair(g.ask(Q_TYPO.format(a=s), 80), s)
    if not r: return None
    f = s.replace(r[0], r[1], 1)
    if not (g.ask(Q_AB.format(a=s, b=f)).startswith('2') and g.ask(Q_AB.format(a=f, b=s)).startswith('1')): return None
    return r

# ───────── 2. 뜻이 반대인 문장 ─────────
Q_PAIR = '두 문장이 같은 대상에 대해 서로 정반대로 말하고 있으면 "모순", 그렇지 않으면 "아님"이라고만 답하라. 서로 다른 대상이나 서로 다른 조건을 말하면 "아님"이다.\n\n1) {a}\n2) {b}'
Q_PARA = '글을 읽고, 진술이 글의 내용과 정반대이면 "반대", 그렇지 않으면 "아님"이라고만 답하라.\n\n[글]\n{p}\n\n[진술]\n{a}'
Q_SAME = '글을 읽고, 진술이 글의 내용과 맞으면 "일치", 어긋나면 "불일치"라고만 답하라.\n\n[글]\n{p}\n\n[진술]\n{a}'
Q_TRUE = '지문을 근거로 진술이 참인지 거짓인지 판단해 "참" 또는 "거짓"이라고만 답하라.\n\n[지문]\n{p}\n\n[진술]\n{a}'
def ai_conflict(g, x, y, py):
    """x가 앞 문장 y(문단 py)와 반대로 말하는가"""
    return (g.ask(Q_PAIR.format(a=y, b=x)).startswith('모순') and g.ask(Q_PAIR.format(a=x, b=y)).startswith('모순')
            and g.ask(Q_PARA.format(p=py, a=x)).startswith('반대') and g.ask(Q_SAME.format(p=py, a=x)).startswith('불일치'))
def ai_against(g, a, paras):
    """선지 a가 지문과 반대인가 — 관련 문단 둘과 지문 전체로 다섯 번 물어 모두 그렇다고 할 때만"""
    near = '\n'.join(sorted(paras, key=lambda p: -sim(a, p))[:2]); full = '\n'.join(paras)
    return all(g.ask(q.format(p=p, a=a)).startswith(w) for q, p, w in (
        (Q_PARA, near, '반대'), (Q_SAME, near, '불일치'), (Q_TRUE, near, '거짓'), (Q_SAME, full, '불일치'), (Q_TRUE, full, '거짓')))

def true_options(ck, answers):
    """정답표로 보아 지문과 맞아야 하는 선지 Seg 목록(<보기>·어휘·이유·질문 문항은 뺌)"""
    ans = {int(n): c for n, c in re.findall(r'(\d{1,2})\s*번?\s*[(:]?\s*([①②③④⑤])', answers or '')}
    out, stem, box = {}, {}, set()
    for s in ck.segs['i']:
        m = re.match(r'(\d+)번 (발문|<보기>|[①-⑤])', s.where)
        if not m: continue
        n, k = int(m.group(1)), m.group(2)
        if k == '발문': stem[n] = ck.t['i'][s.start:s.end]
        elif k == '<보기>': box.add(n)
        else: out.setdefault(n, []).append((k, s))
    res = []
    for n, opts in out.items():
        q = stem.get(n, '')
        if n not in ans or n in box or len(opts) != 5 or '보기' in q or not re.search('적절|일치|옳', q) or re.search('문맥|의미|질문|이유|빈칸|바꿔|ㄱ', q): continue
        neg = bool(re.search('않은|않는|아닌', q))
        res += [s for k, s in opts if (k != ans[n]) == neg]
    return res

def run_ai(ck, answers, step):
    g = Gemma(); t = ck.t; n = {'typo': 0, 'flip': 0}
    P = [(s, plain(t['p'][s.start:s.end])) for s in ck.segs['p']]
    U = [plain(t['p'][a:b]) for a, b, _ in ck.units['p']]
    R = [re.sub(r'\[/?[A-Z]\]', '', t['p'][a:b]) for a, b, _ in ck.units['p']]   # 선지는 ㉠·㉡으로 가리키므로 표지를 남긴 지문과 견준다
    I = [(s, re.sub(r'^\s*[①-⑤]\s*', '', plain(t['i'][s.start:s.end]))) for s in ck.segs['i'] if '발문' not in s.where]
    T = [(s, x) for s, x in P + I if 15 <= len(x) <= 400 and re.search('[가-힣]{3}', x)]
    opts = true_options(ck, answers); total = len(T) + len(P) + len(opts); done = 0
    whole = t['p'] + '\n' + t['i']
    for s, x in T:
        done += 1; step(done, total)
        r = ai_typo(g, x)
        if not r or whole.count(r[0]) > 1: continue          # 여러 번 나오는 말은 일부러 쓴 말로 본다
        k = t[s.src].find(r[0], s.start, s.end)
        if k < 0 or any(f.src == s.src and f.a < k + len(r[0]) and f.b > k for f in ck.found): continue
        ck.add(s.src, k, k + len(r[0]), '권고', '오타(AI)', r[1], '로컬 AI가 찾은 오타 의심 — 문맥을 보고 판단', 8); n['typo'] += 1
    for i, (s, x) in enumerate(P):
        done += 1; step(done, total)
        c = max(((sim(x, y), j) for j, (_, y) in enumerate(P[:i])), default=None)
        if not c or c[0] < SIM_P or len(x) < 15: continue
        o, y = P[c[1]]
        if ai_conflict(g, x, y, U[o.unit]):
            ck.add('p', s.start, s.end, '권고', '뜻 반대(AI)', M.NO_FIX, f'{o.where}과 반대로 읽힐 수 있음: “{cut(y)}”', 9); n['flip'] += 1
    for s in opts:
        done += 1; step(done, total)
        a = re.sub(r'^\s*[①-⑤]\s*', '', t['i'][s.start:s.end])
        if R and ai_against(g, a, R):
            u = max(range(len(U)), key=lambda k: sim(a, R[k])); y = max(re.split(r'(?<=다\.)\s+', R[u]), key=lambda z: sim(a, z))
            ck.add('i', s.start, s.end, '권고', '뜻 반대(AI)', M.NO_FIX, f'정답표로는 지문과 맞아야 하는 선지인데 반대로 읽힘 — 견줄 곳({ck.units["p"][u][2]}): “{cut(y)}”', 9); n['flip'] += 1
    return f"- 로컬 AI(Gemma 4 E2B, {'그래픽카드' if g.on == 'GPU' else 'CPU'}): 오타 의심 {n['typo']}건 · 뜻 반대 의심 {n['flip']}건 — 문장 {len(T)}개, 참이어야 할 선지 {len(opts)}개를 봄{'' if opts or not t['i'].strip() else '(정답표가 없거나 볼 선지가 없음)'}"

def main(argv):
    if len(argv) < 4: print('사용: 로컬검토.py 입력.json 결과.md 상태.json'); return 2
    with io.open(argv[1], encoding='utf-8-sig') as f: d = json.load(f)
    t0 = time.time(); base = {'label': d.get('label', ''), 'at': d.get('at', ''), 'engine': 'local'}; last = [0]
    def save(o):
        tmp = argv[3] + '.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as f: json.dump({**base, **o}, f, ensure_ascii=False)
        for _ in range(20):
            try: os.replace(tmp, argv[3]); return
            except PermissionError: time.sleep(.05)     # 화면이 읽는 중
    def step(a, b):
        if time.time() - last[0] > 1: last[0] = time.time(); save({'state': 'running', 'done': a, 'total': b})
    try:
        ck = M.Checker({'p': d.get('passage') or '', 'i': d.get('items') or ''})
        ck.load_rules(); ck.load_kiwi()
        ck.run_rules(); ck.run_marks(); ck.run_consistency(); ck.run_agreement(); ck.run_kiwi(); ck.run_typos()
        try: note = run_ai(ck, d.get('answers', ''), step)
        except Exception as e: note = f'- 로컬 AI는 쓰지 못해 규칙 검사만 했습니다: {e}'
        md, must, should = M.render(ck, ck.finish(), round(time.time() - t0, 1))
        with io.open(argv[2], 'w', encoding='utf-8') as f: f.write(md.rstrip('\n') + '\n' + note + '\n')
        save({'state': 'done', 'sec': round(time.time() - t0, 1), 'must': must, 'should': should, 'note': '' if '쓰지 못해' not in note else note[2:]})
    except Exception as e:
        save({'state': 'error', 'error': f'로컬 AI 검토 중 오류: {type(e).__name__}: {e}'}); raise
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
