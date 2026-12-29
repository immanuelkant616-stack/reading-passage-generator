# -*- coding: utf-8 -*-
"""독서 지문 제작기 → OMEGA 국어 해설지 한글 파일 (내장 TR 엔진 + 양식\\해설지).

파일추출.py --kind hs 가 부른다. 작업 폴더의 최종_해설.md(없으면 최근 해설vNN-작성.md의 '### 2. 해설 원고')를
해설지 양식(바탕화면 해설지_샘플_국어_261209의 TR 프로젝트 복사본)의 원고.md 자리에 끼워 넣고,
TR 편집 명령으로 원본 한글 서식 그대로 새 한글 파일을 만든다.

양식 자리 (원고.md 표지):
  T0001 표지(OMEGA / 국어 영역 N회 해설), T0002 세트 머리([1~6] 분야 / 세트 제목), T0003 EBS 연계 상자,
  T0004 지문 해설 틀(P0019 머리, P0020 요지, P0021·P0022 요약, P0024 읽기 포인트), P0025 '| 문단별 핵심 |',
  P0026 (가) 묶음 제목, P0027 문단 제목, P0041 →·⇒ 줄, P0043 - 줄, P0107 본문,
  T0008 문항 머리 표(번호 | 정답), 소제목 P0102 '| 출제 의도 |'·P0104 '| 문항/보기 해설 |'·P0135 '| 정답 해설 |'·
  P0137 '| 오답 해설 |'(위 여백이 서로 달라 각각 본뜸), P0103 출제 의도 글, T0009 상자, P0106 상자 글,
  P0138 선지 해설(① …), P0142 빈 줄, 표는 열 수에 따라 T0014(2열)·T0006/T0010(3열)·T0019(4열)을 본뜬다.
첫 문항 머리 표가 있는 문단에는 단 나눔을 넣는다(견본처럼 문항 해설은 새 단에서 시작).

--template <이름>(양식\\사용자_해설지\\<이름>, 화면에서 넣은 한글 해설지)이면 양식분석.analyze_hs가 찾은
역할별 견본(세트 머리·EBS·지문 해설 틀/소제목·문단별 핵심·문항 머리·소제목·선지 해설·상자·표·정답표)을 복제해 채운다.
"""
import hashlib
import re
import shutil
import tempfile
from pathlib import Path

import tr_core  # noqa: E402  (파일추출.py가 TR엔진을 sys.path에 넣은 뒤 부른다)
from tr_manuscript import compile_for_project  # noqa: E402

TEMPLATE_DIR = Path(__file__).resolve().parent / "양식" / "해설지"
HS_BUILTIN_NAME = "해설지"          # 기본 양식 이름(양식분석.HS_BUILTIN). 다른 이름이면 양식\\사용자_해설지\\<이름>
DEFAULT_COVER = "국어　영역　N회　해설"
BODY_START = "{#T0001}"
BODY_END = "<!-- ===== 쪽마다"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
TABLE_CORE = {2: "T0014", 3: "T0006", 4: "T0019"}
TABLE_ITEM = {2: "T0014", 3: "T0010", 4: "T0019"}
EMITTED = []          # 원고에 넣은 내용 표(순서대로): 칸 글 [[행0 칸들], [행1 칸들], …]
P = {"묶음": "P0026", "문단": "P0027", "화살표": "P0041", "목록": "P0043", "본문": "P0107",
     "소제목": "P0102", "의도": "P0103", "상자글": "P0106", "선지": "P0138", "빈줄": "P0142", "요약": "P0021"}


# ---------------------------------------------------------------- 해설 원고 읽기
def text_hash(t):
    t = t.replace("\r\n", "\n").strip()
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def section2(raw):
    m = re.search(r"###\s*2\.[^\n]*\n(.*?)(?=\n###\s*\d+\.|\Z)", raw.replace("\r\n", "\n"), re.S)
    return m.group(1) if m else raw


def parse_hs(raw, warn):
    d = {"분야": "", "제목": "", "EBS": [], "요지": "", "요약": [], "읽기": "", "핵심": [], "문항": []}
    sec, cur, part = None, None, None
    for line in raw.replace("\r\n", "\n").split("\n"):
        t = line.strip()
        if not t or t.startswith("■") or t.startswith("```") or re.match(r"^#{1,6}\s", t):
            continue
        m = re.match(r"^【([^】]+)】\s*(.*)$", t)
        if m:
            k, rest = re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()
            mq = re.match(r"문항\s*(\d{1,2})$", k)
            if k == "분야":
                d["분야"], sec = rest, None
            elif k == "세트 제목":
                d["제목"], sec = rest, None
            elif k == "EBS 연계":
                sec = "EBS"
                if rest and rest not in ("없음", "(없음)"):
                    d["EBS"].append(rest)
            elif k == "지문 해설":
                sec = "지문"
            elif k == "문단별 핵심":
                sec = "핵심"
            elif mq:
                a = re.search(r"[①-⑩]", rest)
                cur = {"n": int(mq.group(1)), "정답": a.group(0) if a else "", "의도": [], "해설제목": "",
                       "해설": [], "정답해설": [], "오답해설": [], "참고": []}
                d["문항"].append(cur)
                sec, part = "문항", None
            elif sec == "문항" and cur is not None:
                part = {"출제 의도": "의도", "문항 해설": "해설", "보기 해설": "해설", "정답 해설": "정답해설",
                        "오답 해설": "오답해설", "참고 의견": "참고"}.get(k)
                if part == "해설":
                    cur["해설제목"] = k
                if part is None:
                    warn(f"문항 {cur['n']}: 모르는 제목 【{k}】은 건너뜀")
                elif rest:
                    cur[part].append(rest)
            else:
                warn(f"모르는 제목 【{k}】은 건너뜀")
            continue
        if sec == "EBS":
            if t not in ("없음", "(없음)"):
                d["EBS"].append(t)
        elif sec == "지문":
            mm = re.match(r"^요지\s*[:：]\s*(.*)$", t)
            if mm:
                d["요지"] = mm.group(1).strip()
            elif re.match(r"^→\s*읽기\s*포인트", t):
                d["읽기"] = t
            else:
                d["요약"].append(t)
        elif sec == "핵심":
            d["핵심"].append(t)
        elif sec == "문항" and cur is not None and part:
            cur[part].append(t)
    return d


# ---------------------------------------------------------------- 원고 만들기
def clean(fx, s):
    """해설 글 한 줄 → 원고 글(따옴표 둥글게, 꾸밈 기호는 글자 그대로)."""
    s = re.sub(r"\s+", " ", s.replace("**", "")).strip()
    return fx.esc(fx.smart_quotes(fx.BOX_RE.sub(r"\1", s)))


def para(text, pid, new=True):
    tag = ("{+%s}" if new else "{#%s}") % pid
    return f"{text} {tag}" if text else tag


def head_label(name):
    """'출제 의도' → '\\|　출제　의도　|' (견본 소제목 모양)."""
    return "\\|　" + "　".join(name.split()) + "　|"


def table_block(fx, rows_text, kind, warn):
    rows = []
    for t in rows_text:
        cells = [c.strip() for c in t.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and any(cells):
            continue                      # 구분 줄
        rows.append(cells)
    if not rows:
        return ""
    cols = max(len(r) for r in rows)
    if cols > 4:
        warn(f"{cols}열 표는 4열 표 모양을 본떠 넣었습니다(칸 너비는 같게 나뉨).")
    pick = TABLE_CORE if kind == "core" else TABLE_ITEM
    like = pick.get(min(max(cols, 2), 4))
    if cols == 2 and max(len(re.sub(r"<br\s*/?>", "", r[0])) for r in rows) > 8:
        # 2열 견본(T0014)은 왼쪽이 좁은 항목 칸이다. 왼쪽 글이 길면 3열 견본을 본떠
        # (열 수가 다르면 TR이 칸 너비를 똑같이 나눈다) 반반 표로 만든다.
        like = pick[3]
    out = ["{+%s}" % like]
    EMITTED.append([[re.split(r"<br\s*/?>", c) for c in (r + [""] * (cols - len(r)))] for r in rows])
    for i, r in enumerate(rows):
        r = r + [""] * (cols - len(r))
        cells = ["<br>".join(clean(fx, x) for x in re.split(r"<br\s*/?>", c)) if c else " " for c in r]
        out.append("| " + " | ".join(cells) + " |")
        if i == 0:
            out.append("| " + " | ".join(["---"] * cols) + " |")
    return "\n".join(out)


def blocks_of(lines):
    """연속한 표 줄은 하나로 묶는다: [('table', [...]) | ('line', text)]"""
    out = []
    for t in lines:
        if t.startswith("|"):
            if out and out[-1][0] == "table":
                out[-1][1].append(t)
            else:
                out.append(("table", [t]))
        else:
            out.append(("line", t))
    return out


PARA_HEAD = re.compile(r"^(\d[\d·‧ㆍ,\s~∼\-–]*문단)\s*(?:[|｜]\s*|\s{2,}|　+\s*)(.+)$")
GROUP = re.compile(r"^\(([가-하])\)\s+(\S.*)$")


def core_blocks(fx, lines, warn):
    out = []
    for kind, v in blocks_of(lines):
        if kind == "table":
            tb = table_block(fx, v, "core", warn)
            if tb:
                out.append(tb)
            continue
        m = PARA_HEAD.match(v)
        g = GROUP.match(v)
        if m:
            out.append(para(f"{clean(fx, m.group(1))} 　{clean(fx, m.group(2))}", P["문단"]))
        elif g:
            out.append(para(f"({g.group(1)}) {clean(fx, g.group(2))}", P["묶음"]))
        elif v[0] in "→⇒":
            out.append(para(clean(fx, v), P["화살표"]))
        elif v.startswith("-"):
            out.append(para("- " + clean(fx, v.lstrip("-").strip()), P["목록"]))
        else:
            out.append(para(clean(fx, v), P["본문"]))
    return out


def option_line(fx, t):
    m = re.match(r"^([①-⑩])\s*(.*)$", t)
    if not m:
        return None
    return f"{m.group(1)}\t{clean(fx, m.group(2))}"


def item_blocks(fx, q, number, first, warn):
    """문항 하나. first=True면 견본 문항(5번)의 자리 표지를 순서대로 다시 쓴다."""
    reuse = list(["T0008", "P0102", "P0103", "P0104", "T0009", "P0106", "P0107", "P0135", "P0137",
                  "P0138", "P0139", "P0140", "P0141"]) if first else []

    def use(label, proto):
        if label in reuse:
            reuse.remove(label)
            return label, False
        return proto, True

    out = []
    lab, new = use("T0008", "T0008")
    out.append(("{+%s}" if new else "{#%s}") % lab + f"\n| {number} | 정답 {q['정답'] or '?'} |\n| --- | --- |")
    lab, new = use("P0102", P["소제목"])
    out.append(para(head_label("출제 의도"), lab, new))
    for i, t in enumerate(q["의도"] or [""]):
        lab, new = use("P0103", P["의도"]) if i == 0 else (P["의도"], True)
        out.append(para(clean(fx, t), lab, new))
    if q["해설"]:
        lab, new = use("P0104", "P0104")
        out.append(para(head_label(q["해설제목"] or "문항 해설"), lab, new))
        body_first = True
        for kind, v in blocks_of(q["해설"]):
            if kind == "table":
                tb = table_block(fx, v, "item", warn)
                if tb:
                    out.append(tb)
            elif v.startswith(">"):
                text = clean(fx, v.lstrip(">").strip())
                if out and isinstance(out[-1], list):          # 앞 줄과 같은 상자
                    out[-1].append(para(text, P["상자글"]))
                else:
                    blab, bnew = use("T0009", "T0009")
                    plab, pnew = use("P0106", P["상자글"])
                    out.append([("::: 상자 {+%s}" if bnew else "::: 상자 {#%s}") % blab, para(text, plab, pnew)])
            else:
                lab, new = use("P0107", P["본문"]) if body_first else (P["본문"], True)
                body_first = False
                out.append(para(clean(fx, v), lab, new))
    lab, new = use("P0135", "P0135")
    out.append(para(head_label("정답 해설"), lab, new))
    for t in q["정답해설"]:
        o = option_line(fx, t)
        out.append(para(o, P["선지"]) if o else para(clean(fx, t), P["본문"]))
    lab, new = use("P0137", "P0137")
    out.append(para(head_label("오답 해설"), lab, new))
    slots = ["P0138", "P0139", "P0140", "P0141"]
    for t in q["오답해설"]:
        o = option_line(fx, t)
        if o:
            s = slots.pop(0) if slots and slots[0] in reuse else None
            if s:
                reuse.remove(s)
            out.append(para(o, s or P["선지"], s is None))
        else:
            out.append(para(clean(fx, t), P["본문"]))
    # 상자 블록(list)을 원고 글로
    res = []
    for b in out:
        res.append("\n\n".join(b) + "\n\n:::" if isinstance(b, list) else b)
    return res


def build(fx, d, template, start, cover):
    head_i = template.index(BODY_START)
    tail_i = template.index(BODY_END)
    head, tail = template[:head_i], template[tail_i:]
    qs = d["문항"]
    end = start + max(len(qs), 1) - 1
    blocks = [
        "{#T0001}\n| OMEGA<br>" + fx.esc(cover) + " |\n| --- |\n|  |",
        "{#T0002}\n| [%d~%d] | %s |\n| --- | --- |\n|  | <br>%s |" % (start, end, clean(fx, d["분야"] or "인문"), clean(fx, d["제목"])),
    ]
    if d["EBS"]:
        box = ["::: 상자 {#T0003}", para("EBS 연계", "P0014", False), para(clean(fx, d["EBS"][0]), "P0015", False)]
        rest = " ".join(d["EBS"][1:])
        if rest:
            box.append(para(clean(fx, rest), "P0016", False))
        blocks.append("\n\n".join(box) + "\n\n:::")
    blocks.append(para("", "P0017", False))
    cell = []
    if d["요지"]:
        cell.append(para(clean(fx, d["요지"]), "P0020", False))
    for i, t in enumerate(d["요약"]):
        lab, new = ("P0021", False) if i == 0 else (("P0022", False) if i == 1 else (P["요약"], True))
        cell.append(para("  " + clean(fx, t), lab, new))
    cell.append(para("", "P0023", False))
    if d["읽기"]:
        cell.append(para(clean(fx, d["읽기"]), "P0024", False))
    blocks.append("::: 표 {#T0004}\n\n:::: 칸 1,1\n\n" + para("지문　해설", "P0019", False) +
                  "\n\n::::\n\n:::: 칸 2,1\n\n" + "\n\n".join(cell) + "\n\n::::\n\n:::")
    blocks.append(para(head_label("문단별 핵심"), "P0025", False))
    blocks += core_blocks(fx, d["핵심"], fx.WARN.append)
    for i, q in enumerate(qs):
        if i > 0:
            blocks += [para("", P["빈줄"]), para("", P["빈줄"])]
        blocks += item_blocks(fx, q, start + i, i == 0, fx.WARN.append)
    return head + "\n\n".join(blocks) + "\n\n" + tail


# ---------------------------------------------------------------- 후처리
def column_break_before(document, label):
    el = document.ids.get(label)
    if el is None:
        return False
    parents = {c: p for p in document.root.iter() for c in p}
    node = el
    while node is not None and node.tag != "P":
        node = parents.get(node)
    if node is None:
        return False
    node.set("ColumnBreak", "true")
    return True


def _vis_len(t):
    """한 줄 글의 대략 너비(한글·전각 1, 영문·숫자·공백·문장 부호 0.55)."""
    return sum(1.0 if ord(ch) > 0x2E7F else 0.55 for ch in t.strip())


def _plain(t):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t)


def fit_columns(root, warn):
    """내용 표의 칸 너비를 글 길이에 맞춘다: 표 전체 너비는 그대로, 줄바꿈이 가장 적은 나눔을 고른다.
    견본 표는 견본 내용에 맞춘 너비라(예: 4열 표의 첫 열이 넓음) 새 내용에서는 한 칸만 심하게 줄바꿈되기 쉽다."""
    import itertools
    CHAR_W, MARGIN, STEP = 1000, 1100, 24       # 글자 너비는 넉넉히 잡는다(짧은 항목 이름이 쪼개지지 않게)
    want = list(EMITTED)
    fitted = 0
    for table in root.iter("TABLE"):
        if not want:
            break
        rows = [r for r in table if r.tag == "ROW"]
        if not rows:
            continue
        cells0 = [c for c in rows[0] if c.tag == "CELL"]
        head = _plain("".join("".join(c.itertext()) for c in cells0))
        if head != _plain("".join("".join(x) for x in want[0][0])):
            continue
        data = want.pop(0)
        cols = len(data[0])
        cells = [[c for c in r if c.tag == "CELL"] for r in rows]
        if any(len(r) != cols for r in cells) or any(c.get("ColSpan", "1") != "1" for r in cells for c in r):
            continue
        total = sum(int(c.get("Width", "0")) for c in cells[0])
        if total <= cols * (MARGIN + CHAR_W * 2):
            continue
        lens = [[[_vis_len(x) for x in cell] for cell in row] for row in data]

        def height(parts):
            h = 0.0
            for row in lens:
                best = 1
                for ci, lines in enumerate(row):
                    fit = max(1.0, (total * parts[ci] / STEP - MARGIN) / CHAR_W)
                    n = sum(max(1, -(-int(L * 100) // int(fit * 100))) for L in lines)
                    best = max(best, n)
                    h += 0.4 * sum(1 for L in lines if 0 < L <= 8 and L > fit)   # 짧은 항목 이름이 쪼개지면 벌점
                h += best
            return h

        best_parts, best_key = None, None
        for cut in itertools.combinations(range(1, STEP), cols - 1):
            parts = [b - a for a, b in zip((0,) + cut, cut + (STEP,))]
            if min(parts) < 2:
                continue
            key = (height(parts), max(parts) - min(parts))      # 줄 수가 같으면 고른 나눔
            if best_key is None or key < best_key:
                best_parts, best_key = parts, key
        if not best_parts:
            continue
        widths = [total * p_ // STEP for p_ in best_parts]
        widths[-1] = total - sum(widths[:-1])
        for r in cells:
            for ci, c in enumerate(r):
                c.set("Width", str(widths[ci]))
        fitted += 1
    if want:
        warn(f"내용 표 {len(want)}개는 칸 너비를 맞추지 못해 견본 너비 그대로 두었습니다.")
    return fitted


# ---------------------------------------------------------------- 넣은 해설지 양식 (양식분석.py --kind hs)
# 양식분석.analyze_hs가 찾아 둔 역할별 견본(문단·표·상자)을 복제해 해설 원고를 채운다.
# 기본 OMEGA 해설지(양식\해설지)는 위의 build()가 그대로 맡는다.
HEAD_MARK = ""          # 첫 문항 머리 표시(단 나눔을 넣을 자리) — 저장 전에 지운다


def tr_md_mod():
    import tr_md
    return tr_md


class TplText:
    """양식 원고.md를 맨 위 노드 단위로 자른다."""

    def __init__(self, mtext):
        tr_md = tr_md_mod()
        self.lines = mtext.replace("\r\n", "\n").split("\n")
        self.root, info = tr_md.parse_manuscript(mtext)
        self.top = list(self.root.children)
        self.starts = []
        for n in self.top:
            s = n.line - 1
            if n.kind == "table" and s > 0 and re.fullmatch(r"\{#[A-Z]\d{4}\}", self.lines[s - 1].strip()):
                s -= 1
            self.starts.append(s)
        self.furn = (info.get("furniture_at") or info.get("end_at") or len(self.lines) + 1) - 1
        self.index = {n.ident: i for i, n in enumerate(self.top) if n.ident}
        self.nodes = {n.ident: n for n in tr_md.walk_nodes(self.root) if n.ident}

    def slice(self, i):
        a, b = self.starts[i], (self.starts[i + 1] if i + 1 < len(self.top) else self.furn)
        chunk = self.lines[a:min(b, self.furn)]
        while chunk and (not chunk[-1].strip() or re.fullmatch(r"⟦(쪽|단) 나눔⟧", chunk[-1].strip())):
            chunk.pop()
        return "\n".join(chunk)

    def at_line(self, line):
        return next((i for i, n in enumerate(self.top) if n.line == line), None)


def _flex(phrase):
    return r"\s*".join(re.escape(ch) for ch in phrase.replace(" ", ""))


def relabel(lab, words, keep_group=False):
    """양식 소제목 글(꾸밈 포함)에서 낱말만 바꾼다: '[정답 해설]' + '보기 해설' → '[보기 해설]'."""
    raw = lab["prefix"] if lab["inline"] else lab["text"]
    new = lab["sep"].join(words.split()) if lab.get("sep") else words.replace(" ", "")
    m = re.search(_flex(lab["word"]), raw)
    out = raw[:m.start()] + new + raw[m.end():] if m else raw
    if not keep_group:
        out = re.sub(r"\(\s*[가-하]\s*\)\s*", "", out, count=1)
    return out


def g_table(fx, rows_text, proto, warn):
    """내용 표: 양식 표(proto)를 본떠 넣는다. 양식에 표가 없으면 줄글."""
    rows = []
    for t in rows_text:
        cells = [c.strip() for c in t.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and any(cells):
            continue
        rows.append(cells)
    if not rows:
        return []
    cols = max(len(r) for r in rows)
    if not proto:
        return [("line", " / ".join(re.sub(r"<br\s*/?>", " ", c).strip() for c in r if c.strip())) for r in rows]
    EMITTED.append([[re.split(r"<br\s*/?>", c) for c in (r + [""] * (cols - len(r)))] for r in rows])
    out = ["{+%s}" % proto]
    for i, r in enumerate(rows):
        r = r + [""] * (cols - len(r))
        cells = ["<br>".join(clean(fx, x) for x in re.split(r"<br\s*/?>", c)) if c else " " for c in r]
        out.append("| " + " | ".join(cells) + " |")
        if i == 0:
            out.append("| " + " | ".join(["---"] * cols) + " |")
    return [("raw", "\n".join(out))]


def table_proto(cfg, kind, cols):
    pools = [cfg["tables"].get(kind, {}), cfg["tables"].get("item" if kind == "core" else "core", {})]
    for pool in pools:
        if str(cols) in pool:
            return pool[str(cols)]
    allp = {int(k): v for pool in pools for k, v in pool.items() if k.isdigit()}
    return allp[min(allp, key=lambda c: abs(c - cols))] if allp else None


def build_hs_generic(fx, d, mtext, cfg, start, cover, warn):
    T = TplText(mtext)
    qs = d["문항"]
    end_no = start + max(len(qs), 1) - 1
    r0, r1 = cfg["region"]
    i0 = T.at_line(r0)
    i1 = T.at_line(r1)
    head_t = "\n".join(T.lines[:T.starts[i0]])
    if i1 is None:
        tail_t, tail_break = "\n".join(T.lines[T.furn:]), ""
    else:
        tail_t = "\n".join(T.lines[T.starts[i1]:])
        tail_break = "⟦쪽 나눔⟧\n\n" if T.top[i1].page_break else ("⟦단 나눔⟧\n\n" if T.top[i1].column_break else "")

    # 표지 문구
    cv = cfg.get("cover") or {}
    if cover and cv.get("text") and cover.strip() != cv["text"]:
        for pid in cv.get("ids", []):
            if pid.startswith("P"):
                head_t = re.sub(r"^(.*)\{#%s\}$" % pid, lambda m: fx.esc(cover) + " {#%s}" % pid, head_t, flags=re.M)
            else:
                head_t = head_t.replace(cv["text"], fx.esc(cover), 1)
    # 정답표: 우리 문항 번호 칸 옆 빈 칸에 정답
    answers = {start + i: (q["정답"] or "") for i, q in enumerate(qs)}
    filled = set()
    for tid in cfg.get("answer_tables", []):
        lines = head_t.split("\n")
        try:
            k = next(i for i, l in enumerate(lines) if l.strip() == "{#%s}" % tid)
        except StopIteration:
            continue
        j = k + 1
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                changed = False
                for ci in range(len(cells) - 1):
                    if re.fullmatch(r"\d{1,2}", cells[ci]) and int(cells[ci]) in answers and int(cells[ci]) not in filled \
                            and not cells[ci + 1]:
                        cells[ci + 1] = answers[int(cells[ci])]
                        filled.add(int(cells[ci]))
                        changed = True
                if changed:
                    lines[j] = "| " + " | ".join(c if c else " " for c in cells) + " |"
            j += 1
        head_t = "\n".join(lines)

    blocks = []
    used = set()

    def P(text, ident):
        """견본 문단: 처음 쓰면 그 문단을 다시 쓰고(#), 또 쓰면 복제(+)."""
        if not ident:
            return None
        new = ident in used
        used.add(ident)
        tag = ("{+%s}" if new else "{#%s}") % ident
        return f"{esc_start(text)} {tag}" if text else tag

    def C(text, ident):
        """견본 문단을 복제한 새 문단."""
        if not ident:
            return None
        return f"{esc_start(text)} {{+{ident}}}" if text else "{+%s}" % ident

    def lead(ident):
        n = T.nodes.get(ident)
        return re.match(r"^[ \t　]*", (n.text if n else "") or "").group(0)

    it = cfg["item"]
    lab = it.get("labels", {})
    ps = cfg.get("passage", {})

    def nonempty(ident):
        """글이 있는 견본만(빈 문단은 글자 크기가 작게 잡혀 있기 쉽다)."""
        n = T.nodes.get(ident) if ident else None
        return ident if n is not None and fx_visible(n.text) else None

    inline_lab = next((lab[r]["id"] for r in ("correct", "explain", "intent", "wrong") if r in lab and lab[r]["inline"]), None)
    body_any = (nonempty(it.get("body")) or inline_lab or nonempty(ps.get("body"))
                or next((v["id"] for v in lab.values()), None))

    # ── 세트 머리·EBS·첫 지문 해설 앞 빈 줄: 양식 순서대로
    pstart = None
    for key in ("container", "label"):
        v = ps.get(key)
        if v and v.get("id") in T.index:
            pstart = T.index[v["id"]]
            break
    if pstart is None and ps.get("table") in T.index:
        pstart = T.index[ps["table"]]
    if pstart is None:
        cand = [T.index[x] for x in [(cfg.get("core") or {}).get("label", {}).get("id"), (it.get("head") or {}).get("id")]
                if x in T.index]
        pstart = min(cand) if cand else i0 + 1
    ebs_lines = [clean(fx, x) for x in d["EBS"]]
    ebs_done = False
    sh = cfg.get("set_head")
    for i in range(i0, pstart):
        n = T.top[i]
        if sh and n.ident == sh["id"]:
            if sh["node"] == "para":
                t = fx.set_head_text(sh["raw"], start, end_no, [])
                m = re.match(r"^(.*?\])([\s　]*)([^(（⟦{]*?)([\s　]*)([(（].*)?$", t)
                if m:
                    field = clean(fx, d["분야"]) if d["분야"] and m.group(3).strip() else m.group(3)
                    paren = m.group(5) or ""
                    if paren and re.search(r"연\s*계", paren):
                        if ebs_lines:
                            paren = re.sub(r"([:：][\s　]*).*?([)）][^)）]*)$",
                                           lambda mm: mm.group(1) + ebs_lines[0] + mm.group(2), paren)
                            ebs_done = True
                        else:
                            paren = ""
                    t = (m.group(1) + m.group(2) + field + (m.group(4) if paren else "") + paren).rstrip()
                blocks.append(((sh.get("prefix") or "") + " " if sh.get("prefix") else "") + P(t, sh["id"]))
            else:
                s = T.slice(i)
                cells = [c.get("text", "") for row in (n.rows or []) for c in row if isinstance(c, dict)]
                vis = [re.sub(r"<[^>]+>", "", c).strip() for c in cells]
                bare = [re.sub(r"\{\.[^}]*\}|[\[\]\\]", "", v).strip() for v in vis]      # '[\\[]{.c8}1~3…'처럼 꾸민 번호 칸도 알아본다
                num_i = next((k for k, v in enumerate(vis) if re.match(r"^\[\s*\d", v)
                              or re.fullmatch(r"\d{1,2}\s*[~～∼\-–]\s*\d{1,2}", bare[k])), None)
                rest = [k for k in range(len(cells)) if k != num_i and vis[k]]
                if num_i is not None:
                    s = s.replace(cells[num_i], fx.set_head_text(cells[num_i], start, end_no, []), 1)
                short = [k for k in rest if len(bare[k]) <= 12]
                if short and d["분야"]:
                    s = s.replace(cells[short[0]], clean(fx, d["분야"]), 1)
                longs = [k for k in rest if k not in short[:1]]
                if longs and d["제목"]:
                    k = max(longs, key=lambda k: len(vis[k]))
                    s = s.replace(vis[k], clean(fx, d["제목"]), 1)
                blocks.append(s)
            continue
        if cfg.get("ebs") and n.ident == cfg["ebs"]["id"]:
            if ebs_lines:
                e = cfg["ebs"]
                inner = [P(T.nodes[e["label"]].text, e["label"])]
                bodies = list(e["body"]) or [e["label"]]
                for k, line in enumerate(ebs_lines):
                    proto = bodies[min(k, len(bodies) - 1)]
                    inner.append(P(line, proto) if k < len(bodies) else C(line, proto))
                blocks.append(f"::: {n.label} {{#{n.ident}}}\n\n" + "\n\n".join(inner) + "\n\n:::")
                ebs_done = True
            continue
        if n.kind == "para" and not (n.text or "").strip():
            blocks.append(P("", n.ident))
    if ebs_lines and not ebs_done:
        warn("양식에 EBS 연계를 넣을 자리가 없어 넣지 않았습니다.")

    # ── 지문 해설
    gist = clean(fx, d["요지"]) if d["요지"] else ""
    summ = [clean(fx, x) for x in d["요약"]]
    point = clean(fx, d["읽기"]) if d["읽기"] else ""
    cont = ps.get("container")
    if cont and cont["id"] in T.index:
        n = T.nodes[cont["id"]]
        cells = [c for c in n.children if c.kind == "div" and c.label.startswith("칸")]

        def body_paras():
            out = []
            sp = cont.get("summary") or cont.get("gist") or body_any
            if gist and cont.get("gist") and not cont.get("single"):
                out.append(P(gist, cont["gist"]))
                lines_ = summ
            else:
                lines_ = ([gist] if gist else []) + summ
            ld = lead(sp)
            for k, t in enumerate(lines_):
                out.append(P(ld + t, sp) if k == 0 else C(ld + t, sp))
            if point:
                if cont.get("blank"):
                    out.append(P("", cont["blank"]))
                out.append(P(point, cont["point"]) if cont.get("point") else C(point, sp))
            return out

        if cells:
            parts = []
            for c in cells:
                if c.label == cont.get("body_cell"):
                    inner = body_paras()
                else:
                    inner = [P(x.text, x.ident) if fx_visible(x.text) or x.ident else "" for x in c.children if x.kind == "para"]
                parts.append(f":::: {c.label}\n\n" + "\n\n".join(x for x in inner if x) + "\n\n::::")
            blocks.append(f"::: {n.label} {{#{n.ident}}}\n\n" + "\n\n".join(parts) + "\n\n:::")
        else:
            head = [P(x.text, x.ident) for x in n.children if x.kind == "para" and fx_visible(x.text)][:1]
            blocks.append(f"::: {n.label} {{#{n.ident}}}\n\n" + "\n\n".join(head + body_paras()) + "\n\n:::")
    elif ps.get("label"):
        L = ps["label"]
        bp = nonempty(ps.get("body")) or body_any
        ld = lead(bp)
        groups = []
        for t in summ:
            m = re.match(r"^\(([가-하])\)", fx_visible(t))
            if L.get("group") and m and (not groups or groups[-1][0] != m.group(1)):
                groups.append([m.group(1), [t]])
            elif groups:
                groups[-1][1].append(t)
            else:
                groups.append([None, [t]])
        if not L.get("group") or len(groups) < 2:
            groups = [[None, summ]]
        theme = ps.get("theme")
        first_lines = [] if (theme or not gist) else [gist]
        for gi, (g, lines_) in enumerate(groups):
            if g and L.get("group"):
                text = re.sub(r"\(\s*[가-하]\s*\)", f"({g})", L["text"], count=1)
            else:
                text = re.sub(r"\(\s*[가-하]\s*\)\s*", "", L["text"], count=1) if L.get("group") else L["text"]
            if L["inline"]:
                text = L["prefix"] if not g else re.sub(r"\(\s*[가-하]\s*\)", f"({g})", L["prefix"], count=1)
            body = (first_lines if gi == 0 else []) + lines_ + ([point] if point and gi == len(groups) - 1 else [])
            if L["inline"] and body:
                blocks.append(P(text + body[0], L["id"]))
                body = body[1:]
            else:
                blocks.append(P(text, L["id"]))
            for k, t in enumerate(body):
                blocks.append(P(ld + t, bp))
        if theme and gist:
            blocks.append(P(theme["prefix"] + gist, theme["id"]))
    elif ps.get("table") in T.index:
        n = T.nodes[ps["table"]]
        head_cell = n.rows[0][0].get("text", "") if n.rows and n.rows[0] else ""
        lines_ = ([gist] if gist else []) + summ + ([point] if point else [])
        blocks.append("{#%s}\n| %s |\n| --- |\n| %s |" % (n.ident, head_cell, "<br>".join(lines_)))
    else:
        for t in ([gist] if gist else []) + summ + ([point] if point else []):
            blocks.append(C(t, body_any))
        warn("양식에 지문 해설 자리가 없어 문항 해설 본문 모양으로 넣었습니다.")

    # ── 문단별 핵심
    core = cfg.get("core")
    if d["핵심"]:
        if core:
            blocks.append(P(core["label"]["text"], core["label"]["id"]))
            cbody = core.get("body") or core.get("list") or nonempty(ps.get("body")) or body_any
            protos = {"group": core.get("group") or cbody, "head": core.get("head") or cbody,
                      "arrow": core.get("arrow") or cbody, "list": core.get("list") or cbody, "body": cbody}
        else:
            base = ps.get("label") if (ps.get("label") and not ps["label"]["inline"]) else \
                next((v for v in lab.values() if not v["inline"]), ps.get("label") or next(iter(lab.values()), None))
            if base:
                blocks.append(C(relabel(base, "문단별 핵심") if not base["inline"] else relabel(base, "문단별 핵심").rstrip(), base["id"]))
            cbody = nonempty(ps.get("body")) or body_any
            protos = {k: cbody for k in ("group", "head", "arrow", "list", "body")}
            warn("양식에 '문단별 핵심' 자리가 없어 같은 모양의 소제목을 만들어 넣었습니다.")
        sep = "　"
        if core and core.get("head") and core["head"] in T.nodes:
            mm = re.search(r"문단([ \t　]+)", T.nodes[core["head"]].text or "")
            sep = mm.group(1) if mm else " "
        for kind, v in blocks_of(d["핵심"]):
            if kind == "table":
                cols = max(len([c for c in t.strip().strip("|").split("|")]) for t in v)
                for k2, x in g_table(fx, v, table_proto(cfg, "core", cols), warn):
                    blocks.append(x if k2 == "raw" else C(clean(fx, x), protos["body"]))
                continue
            m = PARA_HEAD.match(v)
            g = GROUP.match(v)
            if m:
                blocks.append(C(f"{clean(fx, m.group(1))}{sep}{clean(fx, m.group(2))}", protos["head"]))
            elif g:
                blocks.append(C(f"({g.group(1)}) {clean(fx, g.group(2))}", protos["group"]))
            elif v[0] in "→⇒":
                blocks.append(C(clean(fx, v), protos["arrow"]))
            elif v.startswith("-"):
                blocks.append(C("- " + clean(fx, v.lstrip("-").strip()), protos["list"]))
            else:
                blocks.append(C(clean(fx, v), protos["body"]))

    # ── 문항
    head = it["head"]
    gap_proto = (it.get("gap") or [None])[0] or body_any
    opt = it.get("option") or {}
    box = it.get("box")
    names = {"intent": "출제 의도", "correct": "정답 해설", "wrong": "오답 해설"}

    def label_for(role, words):
        if role in lab:
            L = lab[role]
            if role == "explain" and words and re.sub(r"\s", "", L["word"]) != re.sub(r"\s", "", words):
                L = dict(L, text=relabel(L, words, True) if not L["inline"] else L["text"],
                         prefix=relabel(L, words, True) if L["inline"] else L["prefix"])
            return L, False
        base = lab.get("correct") or lab.get("intent") or lab.get("wrong") or next(iter(lab.values()), None)
        if not base:
            return None, True
        new = dict(base)
        if base["inline"]:
            new["prefix"] = relabel(base, words, True)
        else:
            new["text"] = relabel(base, words, True)
        new["word"] = words
        return new, True

    def body_for(role, L):
        return (nonempty(it.get("bodies", {}).get(role)) or nonempty(it.get("body"))
                or (L["id"] if L and L["inline"] else body_any))

    def section(role, words, items):
        """items: [('line', 글) | ('raw', 원고 조각) | ('box', [글…])]"""
        if not items:
            return []
        L, made = label_for(role, words)
        out = []
        bp = body_for(role, L)
        if L is None:
            pass
        elif L["inline"]:
            if items[0][0] == "line":
                out.append(C(L["prefix"] + items[0][1], L["id"]))
                items = items[1:]
            else:
                out.append(C(L["prefix"].rstrip(), L["id"]))
        else:
            out.append(C(L["text"], L["id"]))
        for kind, v in items:
            if kind == "line":
                o = re.match(r"^([①-⑩])\s*(.*)$", v)
                if o and opt and not opt.get("inline") and role in ("correct", "wrong"):
                    out.append(C(f"{o.group(1)}{opt.get('sep', chr(9))}{o.group(2)}", opt["id"]))
                else:
                    out.append(C(lead(bp) + v if bp != (L or {}).get("id") else v, bp))
            elif kind == "raw":
                out.append(v)
            elif kind == "box":
                if box:
                    inner = [C(t, box.get("para") or bp) for t in v]
                    out.append(f"::: {box['label']} {{+{box['id']}}}\n\n" + "\n\n".join(inner) + "\n\n:::")
                else:
                    out += [C(t, bp) for t in v]
        if made:
            warn(f"양식에 '{words}' 소제목이 없어 같은 모양으로 만들어 넣었습니다.")
        return out

    for i, q in enumerate(qs):
        number = start + i
        if i > 0:
            for _ in range(max(0, int(it.get("gap_default", 1)))):
                blocks.append(C("", gap_proto))
        ans = q["정답"] or "?"
        mark = HEAD_MARK if i == 0 and it.get("break") else ""
        if head["node"] == "para":
            t = re.sub(r"[①-⑩]+", ans, head["raw"], count=1)
            if not head.get("auto"):
                parts = re.split(r"(\{[^}]*\}|⟦[^⟧]*⟧)", t)
                done = False
                for k in range(0, len(parts), 2):
                    if not done and re.search(r"\d+", parts[k]):
                        parts[k] = re.sub(r"\d+", str(number), parts[k], count=1)
                        done = True
                t = "".join(parts)
            pre = (head.get("prefix") + " ") if head.get("auto") and head.get("prefix") else ""
            blocks.append(pre + C(mark + t, head["id"]))
        else:
            s = T.slice(T.index[head["id"]]) if head["id"] in T.index else ""
            lines_ = s.split("\n")
            body_l = "\n".join(lines_[1:])
            body_l = re.sub(r"(?<![\d~\[])\b\d{1,2}\b(?![\d~\]])", str(number), body_l, count=1)
            body_l = re.sub(r"[①-⑩]+", ans, body_l, count=1)
            if mark:
                body_l = re.sub(r"\|\s*", "| " + mark, body_l, count=1)
            blocks.append("{+%s}\n%s" % (head["id"], body_l))
        if q["의도"]:
            blocks += section("intent", "출제 의도", [("line", clean(fx, t)) for t in q["의도"]])
        if q["해설"]:
            items, box_lines = [], None
            for kind, v in blocks_of(q["해설"]):
                if kind == "table":
                    cols = max(len([c for c in t.strip().strip("|").split("|")]) for t in v)
                    for k2, x in g_table(fx, v, table_proto(cfg, "item", cols), warn):
                        items.append(("raw", x) if k2 == "raw" else ("line", clean(fx, x)))
                    box_lines = None
                elif v.startswith(">"):
                    t = clean(fx, v.lstrip(">").strip())
                    if box_lines is None:
                        box_lines = []
                        items.append(("box", box_lines))
                    box_lines.append(t)
                else:
                    items.append(("line", clean(fx, v)))
                    box_lines = None
            blocks += section("explain", q["해설제목"] or "문항 해설", items)
        if q["정답해설"]:
            blocks += section("correct", "정답 해설", [("line", clean(fx, t)) for t in q["정답해설"]])
        if q["오답해설"]:
            if opt.get("inline"):
                L, made = label_for("wrong", "오답 해설")
                joined = " ".join(re.sub(r"^([①-⑩])\s*", r"\1 ", clean(fx, t)) for t in q["오답해설"])
                pid = opt["id"] if L is None else L["id"]
                blocks.append(C(((L or {}).get("prefix") or "") + joined, pid))
            else:
                blocks += section("wrong", "오답 해설", [("line", clean(fx, t)) for t in q["오답해설"]])
    blocks = [b for b in blocks if b]
    return head_t + "\n\n" + "\n\n".join(blocks) + "\n\n" + tail_break + tail_t


def esc_start(text):
    """원고에서 줄 맨 앞이 표(|)·제목(#)·상자(:::) 등으로 읽히지 않게(양식 글 '|　출제　의도　|' 등)."""
    return tr_md_mod().escape_line_start(text)


def fx_visible(text):
    t = re.sub(r"\{\.[^}]*\}|<[^>]+>|\\|⟦[^⟧]*⟧|\*\*", "", text or "")
    return t.strip()


def mark_head_break(root, kind):
    """HEAD_MARK가 든 문단(표 안이면 표를 담은 본문 문단)에 단(쪽) 나눔을 넣고 표시를 지운다."""
    parent = {c: p for p in root.iter() for c in p}
    for ch in root.iter("CHAR"):
        for el, attr in [(ch, "text")] + [(sub, "tail") for sub in ch]:
            s = getattr(el, attr)
            if s and HEAD_MARK in s:
                setattr(el, attr, s.replace(HEAD_MARK, ""))
                p = parent.get(ch)
                while p is not None and p.tag != "P":
                    p = parent.get(p)
                host = p
                node = p
                while node is not None:
                    node = parent.get(node)
                    if node is not None and node.tag == "P":
                        host = node
                if host is not None and kind:
                    host.set("ColumnBreak" if kind == "column" else "PageBreak", "true")
                return host is not None
    return False


def run_generic(a, fx, job, out_dir, d, src, warn, tdir, cfg):
    fx.status("running", "양식 원고 만드는 중")
    mtext = (tdir / "원고.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    text = build_hs_generic(fx, d, mtext, cfg, a.start, a.cover or cfg.get("cover", {}).get("text", ""), warn)
    (out_dir / "원고_해설지.md").write_text(text, encoding="utf-8", newline="\n")

    fx.status("running", "TR 편집 명령 만드는 중")
    request, report = compile_for_project(tdir, text, allow_large_delete=True)
    if not report.complete:
        raise RuntimeError("양식 원고의 끝 표시가 없습니다. 한글 파일을 다시 등록해 주세요.")
    for w in getattr(report, "warnings", []) or []:
        if "합친 칸" not in str(w):
            warn(f"TR: {w}")
    operations, _, _ = tr_core.normalize_request(request)
    xml = tdir / ".tr" / "source.xml"
    document, failures = tr_core.apply_edits(tr_core.Document.read(xml, tdir), operations, strict=False,
                                             rebuild=lambda: tr_core.Document.read(xml, tdir))
    for number, _, error in failures:
        warn(f"적용 안 된 편집 {number}번째: {error}")

    fx.status("running", "번호·단 나눔·글자 스타일 맞추는 중")
    source = tr_core.Document.read(xml, tdir)
    it = cfg["item"]
    if it.get("break") and not mark_head_break(document.root, it["break"]):
        warn("첫 문항 해설 앞에 단 나눔을 넣지 못했습니다.")
    if it["head"].get("auto"):
        fx.set_number_start(document.root, a.start)
    fit_columns(document.root, warn)
    fx.apply_char_styles(document.root, fx.learn_char_styles(source.root))
    fx.clean_markup(document.root, source)

    target = fx.unique(out_dir / f"{fx.job_title(job)}_해설지.hwp")
    with tempfile.TemporaryDirectory(prefix="dokseo-hs-") as tmp:
        tmp = Path(tmp)
        fx.status("running", "한글로 저장하는 중 (한글이 잠시 실행됩니다)")
        root, (staged, pdf, verify) = fx.hangul_build(document.root, tmp, "")
        expected = tr_core.Document(root, tdir)
        tr_core.check_native(expected, tr_core.Document.read(verify, tdir))
        tr_core.check_file_format(staged)
        shutil.copyfile(staged, target)
        if pdf.is_file():
            shutil.copyfile(pdf, target.with_suffix(".pdf"))
    return target


# ---------------------------------------------------------------- 실행
def run(a, fx):
    job = Path(a.job).resolve()
    out_dir = job / "파일추출"
    out_dir.mkdir(exist_ok=True)
    fx.STATE["path"] = out_dir / "상태.json"
    fx.STATE["data"] = {"started": fx.time.strftime("%Y-%m-%dT%H:%M:%S"), "warnings": [], "kind": "hs"}
    fx.status("running", "해설 원고 읽는 중")
    warn = fx.WARN.append

    src = job / "최종_해설.md"
    if src.is_file():
        raw = src.read_text(encoding="utf-8-sig")
    else:
        vers = sorted(job.glob("해설v*-작성.md"))
        if not vers:
            raise RuntimeError("아직 해설이 없습니다. 최종 검토 뒤 해설 작성(5단계)이 끝나면 추출할 수 있습니다.")
        src = vers[-1]
        raw = section2(src.read_text(encoding="utf-8-sig"))
        warn(f"승인 전 해설({src.name})로 만들었습니다.")
    final = job / "최종_지문과문항.md"
    base = job / "해설_기준.txt"
    if final.is_file() and base.is_file() and text_hash(final.read_text(encoding="utf-8-sig")) != base.read_text(encoding="utf-8-sig").strip():
        warn("해설을 쓴 뒤 최종본이 바뀌었습니다. [이어서 하기]로 해설을 고친 뒤 다시 추출하는 것이 좋습니다.")

    EMITTED.clear()
    d = parse_hs(raw, warn)
    if not d["문항"]:
        raise RuntimeError("해설 원고에서 【문항 n】을 찾지 못했습니다.")
    for q in d["문항"]:
        if len(q["정답해설"]) != 1 or len(q["오답해설"]) != 4:
            warn(f"{a.start + q['n'] - 1}번: 정답 해설 {len(q['정답해설'])}개 · 오답 해설 {len(q['오답해설'])}개")
    if any(q["참고"] for q in d["문항"]):
        warn("【참고 의견】은 해설지에 넣지 않았습니다(화면의 해설 작성 탭에서 확인).")

    tname = (getattr(a, "template", "") or "").strip()
    tag = ""
    if tname and tname != HS_BUILTIN_NAME:
        tplmod = fx.load_tpl_module()
        tdir = tplmod.template_path(tname, "hs")
        if tdir is None:
            raise RuntimeError(f"해설지 양식 '{tname}'을 찾지 못했습니다. 화면에서 양식을 다시 골라 주세요.")
        fx.status("running", "양식 읽는 중")
        cfg = tplmod.load_config(tdir, "hs")
        target = run_generic(a, fx, job, out_dir, d, src, warn, tdir, cfg)
        tag = f"양식 {tname} · "
    else:
        if not (TEMPLATE_DIR / ".tr" / "source.xml").is_file():
            raise RuntimeError("해설지 양식이 없습니다. [＋ 한글 파일로 양식 추가]로 한글 해설지를 넣어 주세요.")
        target = run_builtin(a, fx, job, out_dir, d, warn)
    pages = fx.pdf_pages(target.with_suffix(".pdf"))
    n = len(d["문항"])
    summary = (f"{tag}해설지 · 문항 {n}개({a.start}~{a.start + n - 1}번) · 문단별 핵심 {len(d['핵심'])}줄"
               + (f" · {pages}쪽" if pages else ""))
    fx.status("done", "완료", hwp=str(target), pdf=str(target.with_suffix(".pdf")), pages=pages,
              summary=summary, warnings=list(dict.fromkeys(fx.WARN)), source=src.name)
    fx.log(job, f"한글 해설지 추출 완료: 파일추출\\{target.name} — {summary}")
    print(summary)


def run_builtin(a, fx, job, out_dir, d, warn):
    """기본 OMEGA 국어 해설지 양식(양식\\해설지) — 자리 표지가 코드에 정해져 있다."""
    fx.status("running", "양식 원고 만드는 중")
    template = (TEMPLATE_DIR / "원고.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    text = build(fx, d, template, a.start, a.cover or DEFAULT_COVER)
    (out_dir / "원고_해설지.md").write_text(text, encoding="utf-8", newline="\n")

    fx.status("running", "TR 편집 명령 만드는 중")
    request, report = compile_for_project(TEMPLATE_DIR, text, allow_large_delete=True)
    for w in getattr(report, "warnings", []) or []:
        if "합친 칸" not in str(w):
            warn(f"TR: {w}")
    operations, _, _ = tr_core.normalize_request(request)
    xml = TEMPLATE_DIR / ".tr" / "source.xml"
    document, failures = tr_core.apply_edits(tr_core.Document.read(xml, TEMPLATE_DIR), operations, strict=False,
                                             rebuild=lambda: tr_core.Document.read(xml, TEMPLATE_DIR))
    for number, _, error in failures:
        warn(f"적용 안 된 편집 {number}번째: {error}")

    fx.status("running", "단 나눔·글자 스타일 맞추는 중")
    source = tr_core.Document.read(xml, TEMPLATE_DIR)
    if not column_break_before(document, "T0008"):
        warn("첫 문항 머리 표 앞에 단 나눔을 넣지 못했습니다.")
    fit_columns(document.root, warn)
    fx.apply_char_styles(document.root, fx.learn_char_styles(source.root))
    fx.clean_markup(document.root, source)

    target = fx.unique(out_dir / f"{fx.job_title(job)}_해설지.hwp")
    with tempfile.TemporaryDirectory(prefix="dokseo-hs-") as tmp:
        tmp = Path(tmp)
        fx.status("running", "한글로 저장하는 중 (한글이 잠시 실행됩니다)")
        root, (staged, pdf, verify) = fx.hangul_build(document.root, tmp, "")
        expected = tr_core.Document(root, TEMPLATE_DIR)
        tr_core.check_native(expected, tr_core.Document.read(verify, TEMPLATE_DIR))
        tr_core.check_file_format(staged)
        shutil.copyfile(staged, target)
        if pdf.is_file():
            shutil.copyfile(pdf, target.with_suffix(".pdf"))
    return target
