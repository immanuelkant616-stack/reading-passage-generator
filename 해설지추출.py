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
"""
import hashlib
import re
import shutil
import tempfile
from pathlib import Path

import tr_core  # noqa: E402  (파일추출.py가 TR엔진을 sys.path에 넣은 뒤 부른다)
from tr_manuscript import compile_for_project  # noqa: E402

TEMPLATE_DIR = Path(__file__).resolve().parent / "양식" / "해설지"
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
    return fx.esc(fx.smart_quotes(s))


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
    pages = fx.pdf_pages(target.with_suffix(".pdf"))
    n = len(d["문항"])
    summary = (f"해설지 · 문항 {n}개({a.start}~{a.start + n - 1}번) · 문단별 핵심 {len(d['핵심'])}줄"
               + (f" · {pages}쪽" if pages else ""))
    fx.status("done", "완료", hwp=str(target), pdf=str(target.with_suffix(".pdf")), pages=pages,
              summary=summary, warnings=list(dict.fromkeys(fx.WARN)), source=src.name)
    fx.log(job, f"한글 해설지 추출 완료: 파일추출\\{target.name} — {summary}")
    print(summary)
