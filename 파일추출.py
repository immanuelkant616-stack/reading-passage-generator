# -*- coding: utf-8 -*-
"""독서 지문 제작기 → 한글 파일 추출 (내장 TR 엔진 + OMEGA 독서 문제지 양식).

작업 폴더의 최종_지문과문항.md(없으면 지문과문항.md)를 양식\\OMEGA_독서의 원고.md 자리에 끼워
TR 편집 명령으로 바꾸고, 원본 한글 서식 그대로 새 한글 파일을 만든다.

TR만으로는 안 되던 것을 여기서 마저 한다.
  1. 둘째 <보기>부터도 첫 <보기>와 같은 양식 표로 넣는다(합친 칸이 있는 표를 통째로 복제).
  2. 문항 번호가 시작 번호부터 매겨지게 한다(한글 자동 번호의 시작 값).
  3. 밑줄·<보기>·[3점]·[A] 같은 글자에 양식의 글자 스타일('밑줄', '기호')을 다시 입힌다.
  4. 지문의 [A]…[/A] 구간에 견본(바탕화면 [A]_TR)과 같은 대괄호 표를 넣는다. 한글이 찍은 PDF로
     그 구간의 줄 위치를 재서 괄호 높이·위치를 맞추므로 한글이 서너 번 실행된다.
  ' "는 ‘ ’ “ ”로 바꾼다.

사용:
  py -3 파일추출.py --job <작업 폴더> [--start 1] [--cover "2028학년도 OMEGA 모의고사 문제지 1회"] [--gap 2]
  py -3 파일추출.py --job <작업 폴더> --kind hs [--start 1] [--cover "국어 영역 1회 해설"]   → 해설지 (해설지추출.py)
결과: <작업 폴더>\\파일추출\\<이름>_문제지.hwp (+ 같은 이름 .pdf, 원고.md, 상태.json)
원본 양식·기존 파일은 덮어쓰지 않는다.
"""
import argparse
import json
import math
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from collections import Counter
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "TR엔진"
TEMPLATE_DIR = HERE / "양식" / "OMEGA_독서"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import tr_core  # noqa: E402  (내장 TR 엔진)
from tr_lines import line_of, normalized, paragraph_lines  # noqa: E402
from tr_manuscript import compile_for_project  # noqa: E402

# ---------------------------------------------------------------- 양식 자리표 (OMEGA 독서 문제지)
# 원고.md 속 원래 문단 표지. 내용이 들어갈 자리를 순서대로 다시 쓰고(#),
# 모자라면 같은 모양의 견본(+)으로 늘리며, 남는 자리는 지운다.
SLOT = {
    "표지": "P0018",
    "세트머리": "P0027",
    "세트머리_뒤": "P0028",
    "제목": ["P0029", "P0035"],          # (가), (나)
    "묶음사이": "P0034",
    "본문": [["P0030", "P0031", "P0032", "P0033"],
             ["P0036", "P0037", "P0038", "P0040", "P0041"]],
    "문항앞": "P0042",
    "문항": [
        {"발문": "P0043", "선지": ["P0044", "P0045", "P0046", "P0047", "P0048"], "여백": ["P0049", "P0050"]},
        {"발문": "P0051", "선지": ["P0052", "P0053", "P0054", "P0055", "P0056"],
         "여백": ["P0057", "P0058", "P0059", "P0060", "P0061", "P0062"]},
        {"발문": "P0063", "선지": ["P0064", "P0065", "P0066", "P0067", "P0068"],
         "여백": ["P0069", "P0070", "P0071", "P0072"]},
        {"발문": "P0075", "선지": ["P0076", "P0077", "P0078", "P0079", "P0080"], "여백": []},
        {"발문": "P0081", "선지": ["P0089", "P0090", "P0091", "P0092", "P0093"],
         "여백": ["P0094", "P0095", "P0096", "P0097", "P0098"]},
        {"발문": "P0099", "선지": ["P0100", "P0101", "P0102", "P0103", "P0104"],
         "여백": ["P0105", "P0106", "P0107"]},
    ],
    "보기표": "T0005",
    "보기글": "P0088",
}
PROTO = {"제목": "P0029", "본문": "P0030", "묶음사이": "P0034", "발문": "P0043", "선지": "P0044", "여백": "P0049"}
# 견본 지문·발문 위에 떠 있던 표시 상자. TR은 그 문단 글을 먼저 바꾸면 이 상자를 못 지우는 때가 있어 저장 전에 직접 지운다
STRAY = ["O0012", "O0013"]
BODY_START = "{#P0027}"
BODY_END = "<!-- ===== 쪽마다"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
DEFAULT_COVER = "2028학년도 OMEGA 모의고사 문제지 1회"
STEM_PREFIX = "⟦번호⟧ 　　　"
BOGI_HOLDER = "＠보기표＠"            # 둘째 <보기> 표가 들어갈 자리(후처리에서 표로 바뀜)
WARN = []

# ---------------------------------------------------------------- 상태 파일 (화면이 읽음)
STATE = {"path": None, "data": {}}


def status(state, step="", **kw):
    d = STATE["data"]
    d.update({"state": state, "step": step, "pid": os.getpid(), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, **kw)
    if STATE["path"]:
        tmp = str(STATE["path"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE["path"])


# ---------------------------------------------------------------- 글 다듬기
MARK_RE = re.compile(r"([ⓐ-ⓩ㉠-㉭㉮-㉻Ⓐ-Ⓩ])(?:<([^<>\n]+)>|\[([^\[\]\n]+)\])")


def esc(s):
    """원고.md 꾸밈 기호로 읽히지 않게 글자 그대로 처리."""
    s = s.replace("\\", "\\\\")
    for ch in "*[]":
        s = s.replace(ch, "\\" + ch)
    return s.replace("~~", "\\~\\~").replace("==", "\\=\\=")


QUOTE_OPENERS = set("([{<「『“‘—–/·…]") | {chr(c) for c in range(0x24D0, 0x24EA)} | {chr(c) for c in range(0x3260, 0x327C)}


def smart_quotes(text):
    """' " → ‘ ’ “ ” (양식 지문은 둥근 따옴표를 쓴다). 앞이 줄 처음·빈칸·여는 괄호·ⓐ류면 여는 따옴표."""
    out = []
    for i, ch in enumerate(text):
        if ch in "'\"":
            prev = text[i - 1] if i else ""
            opening = not prev or prev.isspace() or prev in QUOTE_OPENERS
            out.append(("‘" if opening else "’") if ch == "'" else ("“" if opening else "”"))
        else:
            out.append(ch)
    return "".join(out)


SYMBOL = "{.c15}"   # 양식의 '기호' 글자 모양(CharShape 15). 글자 스타일은 저장 전에 apply_char_styles가 입힌다


def inline(text, refs=False):
    """ⓐ<구절>·ⓐ[구절]·㉠<…> → ⓐ　<u>구절</u>. <u>…</u>는 그대로. 나머지는 글자 그대로.
    refs=True(발문·선지·<보기>)면 [A]·<보기> 같은 지문 표지를 '기호' 글자로 쓴다."""
    text = smart_quotes(re.sub(r"\s+", " ", text.strip()))
    out, pos = [], 0
    extra = r"|\[([A-Z])\]|<(보\s*기)>" if refs else ""
    pattern = re.compile(MARK_RE.pattern + r"|<u>(.+?)</u>" + extra)
    for m in pattern.finditer(text):
        out.append(esc(text[pos:m.start()]))
        if m.group(1):
            out.append(f"{m.group(1)}　<u>{esc(m.group(2) or m.group(3))}</u>")
        elif m.group(4) is not None:
            out.append(f"<u>{esc(m.group(4))}</u>")
        elif refs and m.group(5):
            out.append(f"[\\[{m.group(5)}\\]]{SYMBOL}")
        elif refs and m.group(6):
            out.append(f"[<]{SYMBOL}{m.group(6)}[>]{SYMBOL}")
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


NEG_RE = re.compile(r"(적절하지|맞지|옳지|타당하지|알 수|볼 수|할 수) (않은|없는)(?= 것)")


def stem_text(q):
    s = q["발문"].strip()
    points = q.get("배점")
    m = re.search(r"\s*\[(\d)점\]\s*$", s)
    if m:
        points = points or int(m.group(1))
        s = s[:m.start()]
    body = inline(s, refs=True)
    body = NEG_RE.sub(lambda m: f"{m.group(1)} <u>{m.group(2)}</u>", body)
    body = re.sub(r"(?<![<\w])아닌(?= 것)", "<u>아닌</u>", body)
    body = body.replace("<보기>", "[<]{.c15}보기[>]{.c15}")
    if points and int(points) != 2:
        body += f" [\\[{int(points)}점\\]]{{.c15}}"
    return body


# ---------------------------------------------------------------- 입력 읽기 (지문과문항.md)
def parse_md(raw):
    """독서 지문 제작기 형식: [지문] … [문항] 1. 발문 / <보기> … / ①… / [정답] …"""
    lines = raw.replace("\r\n", "\n").split("\n")
    sec, passage_lines, q_lines = None, [], []
    for ln in lines:
        t = ln.strip()
        if t.startswith("■"):
            continue
        if t in ("[지문]", "[문항]"):
            sec = t
            continue
        if t.startswith("[정답]"):
            sec = "end"
            continue
        if sec == "[지문]":
            passage_lines.append(ln)
        elif sec == "[문항]":
            q_lines.append(ln)
    if sec is None:
        for i, ln in enumerate(lines):
            if re.match(r"^\s*\d+\.\s", ln):
                passage_lines, q_lines = lines[:i], lines[i:]
                break
        else:
            passage_lines = lines

    groups, cur, buf = [], {"제목": "", "문단": []}, []

    def flush():
        if buf:
            cur["문단"].append(" ".join(x.strip() for x in buf))
            buf.clear()

    for ln in passage_lines + [""]:
        t = ln.strip()
        if re.fullmatch(r"[\(\[]\s*[가-힣]\s*[\)\]]", t):
            flush()
            if cur["문단"] or cur["제목"]:
                groups.append(cur)
            cur = {"제목": t.replace("[", "(").replace("]", ")"), "문단": []}
        elif not t:
            flush()
        else:
            buf.append(t)
    flush()
    if cur["문단"] or cur["제목"]:
        groups.append(cur)

    questions, q, mode = [], None, None
    for ln in q_lines:
        t = ln.strip()
        m = re.match(r"^(\d+)\.\s*(.*)$", t)
        if m and (q is None or q["선지"] or mode == "발문" and not q["발문"]):
            q = {"번호": int(m.group(1)), "발문": m.group(2), "보기": [], "선지": []}
            questions.append(q)
            mode = "발문"
            continue
        if q is None or not t:
            continue
        if re.fullmatch(r"<\s*보\s*기\s*>", t) and not q["선지"]:
            mode = "보기"
            continue
        if t[0] in CIRCLED:
            q["선지"].append(re.sub(r"^[①-⑩]\s*", "", t))
            mode = "선지"
            continue
        if mode == "발문":
            q["발문"] += " " + t
        elif mode == "보기":
            q["보기"].append(t)
        elif mode == "선지":
            q["선지"][-1] += " " + t
    return {"지문": groups, "문항": questions}


# ---------------------------------------------------------------- 원고 만들기
def para(text, pid, new=False):
    tag = ("{+%s}" if new else "{#%s}") % pid
    return f"{text} {tag}" if text else tag


def bogi_block(template_block, lines):
    """원고의 <보기> 표 블록에서 칸 3,1 내용만 바꾼다."""
    paras = [para("  " + inline(ln, refs=True), SLOT["보기글"], new=(i > 0)) for i, ln in enumerate(lines)]
    return re.sub(r"(:::: 칸 3,1\n\n)(.*?)(\n\n::::)",
                  lambda m: m.group(1) + "\n\n".join(paras) + m.group(3), template_block, flags=re.S)


def build(data, template, start, cover, gap):
    """(원고 글, 둘째 이후 <보기>의 문단 수 목록)"""
    head_i = template.index(BODY_START)
    head_i = template.rfind("\n\n", 0, head_i) + 2
    tail_i = template.index(BODY_END)
    head, old_body, tail = template[:head_i], template[head_i:tail_i], template[tail_i:]
    m = re.search(r"::: 표 \{#%s\}.*?\n:::\n" % SLOT["보기표"], old_body, re.S)
    bogi_tpl = m.group(0).rstrip("\n")
    head = re.sub(r"^.*\{#%s\}$" % SLOT["표지"], esc(cover) + " {#%s}" % SLOT["표지"], head, flags=re.M)

    qs = data["문항"]
    e = start + len(qs) - 1
    blocks = [f"[\\[{start}]{{.c18}}[~{e}]{{.c9}}[\\]]{{.c18}} 다음 글을 읽고 물음에 답하시오. {{#{SLOT['세트머리']}}}",
              para("", SLOT["세트머리_뒤"])]

    groups = data["지문"]
    many = len(groups) > 1
    body_slots = SLOT["본문"] if many else [SLOT["본문"][0] + SLOT["본문"][1]]
    for gi, g in enumerate(groups):
        if gi > 0:
            blocks.append(para("", SLOT["묶음사이"]) if gi == 1 else para("", PROTO["묶음사이"], True))
        if g["제목"] and many:
            if gi < len(SLOT["제목"]):
                blocks.append(para(esc(g["제목"]), SLOT["제목"][gi]))
            else:
                blocks.append(para(esc(g["제목"]), PROTO["제목"], True))
        slots = list(body_slots[gi]) if gi < len(body_slots) else []
        for t in g["문단"]:
            # [A]·[/A]는 글자로 넘기고, 저장 전에 extract_brackets가 지운 뒤 그 자리에 대괄호 표를 넣는다
            blocks.append(para(inline(t), slots.pop(0)) if slots else para(inline(t), PROTO["본문"], True))
    blocks.append(para("", SLOT["문항앞"]))

    extra_bogi = []
    bogi_used = False
    for qi, q in enumerate(qs):
        slot = SLOT["문항"][qi] if qi < len(SLOT["문항"]) else None
        stem = STEM_PREFIX + stem_text(q)
        blocks.append(para(stem, slot["발문"]) if slot else para(stem, PROTO["발문"], True))
        if q["보기"]:
            if not bogi_used:
                blocks.append(bogi_block(bogi_tpl, q["보기"]))
                bogi_used = True
            else:
                # 표 자리 표시 + 보기 문단(보기 글 모양). 저장 직전에 첫 <보기> 표를 복제해 이 문단들을 칸 안으로 옮긴다.
                blocks.append(para(BOGI_HOLDER, PROTO["본문"], True))
                for ln in q["보기"]:
                    blocks.append(para("  " + inline(ln, refs=True), SLOT["보기글"], True))
                extra_bogi.append(len(q["보기"]))
        for oi, o in enumerate(q["선지"]):
            text = f"{CIRCLED[oi]}\t{inline(o, refs=True)}"
            if slot and oi < len(slot["선지"]):
                blocks.append(para(text, slot["선지"][oi]))
            else:
                blocks.append(para(text, PROTO["선지"], True))
        gap_slots = list(slot["여백"]) if slot else []
        for k in range(gap if qi < len(qs) - 1 else 0):
            blocks.append(para("", gap_slots[k]) if k < len(gap_slots) else para("", PROTO["여백"], True))
    return head + "\n\n".join(blocks) + "\n\n" + tail, extra_bogi


# ---------------------------------------------------------------- 후처리 (TR 편집 뒤, 한글 저장 전)
def plain(p):
    return "".join(t for t in p.itertext()).strip()


def find_bogi_host(body):
    """<보 기> 머리 칸이 있는 표를 담은 본문 문단 (첫 <보기> 표)."""
    for section in body.findall("SECTION"):
        for p in section.iter("P"):
            for text in p.findall("TEXT"):
                table = text.find("TABLE")
                if table is not None and any("보 기" in plain(c) for c in table.iter("CELL")):
                    return p
    return None


def parent_map(root):
    return {child: parent for parent in root.iter() for child in parent}


def clone_bogi_tables(root, counts):
    """＠보기표＠ 문단마다 첫 <보기> 표를 복제해 넣고, 바로 뒤 보기 문단들을 복제한 표의 본문 칸으로 옮긴다."""
    if not counts:
        return 0
    body = root.find("BODY")
    host = find_bogi_host(body)
    if host is None:
        WARN.append("첫 <보기> 표를 찾지 못해 둘째 <보기>를 표로 바꾸지 못했습니다.")
        return 0
    parents = parent_map(root)
    holders = [p for p in body.iter("P") if plain(p) == BOGI_HOLDER]
    shapes = [so for so in root.iter("SHAPEOBJECT")]
    max_z = max([int(so.get("ZOrder", "0")) for so in shapes] or [0])
    max_id = max([int(so.get("InstId", "0")) for so in shapes if so.get("InstId", "0").isdigit()] or [0])
    done = 0
    for holder, n in zip(holders, counts):
        parent = parents.get(holder)
        if parent is None:
            continue
        siblings = list(parent)
        i = siblings.index(holder)
        moved = [s for s in siblings[i + 1:i + 1 + n] if s.tag == "P"]
        if len(moved) != n:
            WARN.append("둘째 <보기> 문단을 찾지 못해 표로 바꾸지 못했습니다.")
            continue
        new_host = deepcopy(host)
        table = new_host.find("TEXT/TABLE")
        so = table.find("SHAPEOBJECT")
        if so is not None:
            max_z += 1
            max_id += 1
            so.set("ZOrder", str(max_z))
            so.set("InstId", str(max_id))
        cell = next((c for c in table.iter("CELL") if c.get("RowAddr") == "2"), None)
        plist = cell.find("PARALIST") if cell is not None else None
        if plist is None:
            WARN.append("<보기> 표의 본문 칸을 찾지 못했습니다.")
            continue
        old = list(plist)
        # 칸 첫 문단 앞머리의 단 설정(COLDEF)은 살린다
        coldef = None
        if old:
            t0 = old[0].find("TEXT")
            if t0 is not None and t0.find("COLDEF") is not None:
                coldef = deepcopy(t0.find("COLDEF"))
        for p in old:
            plist.remove(p)
        for p in moved:
            parent.remove(p)
            plist.append(p)
        if coldef is not None:
            t0 = moved[0].find("TEXT")
            if t0 is not None and t0.find("COLDEF") is None:
                t0.insert(0, coldef)
        parent.insert(list(parent).index(holder), new_host)
        parent.remove(holder)
        done += 1
    return done


def remove_stray(root, inst_ids):
    """견본에만 있던 떠 있는 상자(InstId로 찾음)를 지운다."""
    if not inst_ids:
        return 0
    parents = parent_map(root)
    n = 0
    for el in list(root.find("BODY").iter()):
        so = el.find("SHAPEOBJECT")
        if so is not None and el.tag != "TABLE" and so.get("InstId") in inst_ids and el in parents:
            parents[el].remove(el)
            n += 1
    return n


def set_number_start(root, start):
    """문항 발문(자동 번호 문단)의 번호가 start부터 시작하게 한다."""
    if start == 1:
        return True
    body = root.find("BODY")
    used = {p.get("ParaShape") for p in body.iter("P")}
    head = root.find("HEAD")
    numbering_ids = set()
    for ps in head.iter("PARASHAPE"):
        if ps.get("Id") in used and ps.get("HeadingType") == "Number":
            numbering_ids.add(ps.get("Heading"))
    changed = False
    for nb in head.iter("NUMBERING"):
        if nb.get("Id") in numbering_ids:
            nb.set("Start", str(start))
            for ph in nb.findall("PARAHEAD"):
                if ph.get("Level") == "1":
                    ph.set("Start", str(start))
            changed = True
    if not changed:
        WARN.append(f"문항 번호 시작 값을 바꾸지 못했습니다(1번부터 매겨짐). 한글에서 첫 발문의 번호를 {start}로 바꿔 주세요.")
    return changed


def learn_char_styles(source_root):
    """양식 본문에서 글자 모양 → 글자 스타일 짝을 배운다(밑줄 10→'밑줄', 기호 15→'기호' 등).
    TR은 글을 다시 쓰면 글자 모양만 남기고 글자 스타일 표시(CHAR Style)를 잃기 때문이다."""
    pairs = Counter()
    for t in source_root.find("BODY").iter("TEXT"):
        for ch in t.findall("CHAR"):
            if ch.text or len(ch):
                pairs[(t.get("CharShape"), ch.get("Style"))] += 1
    mapping = {}
    for cs in {c for c, _ in pairs}:
        styled = [(n, st) for (c, st), n in pairs.items() if c == cs and st]
        if styled:
            n, st = max(styled)
            if n >= pairs[(cs, None)]:
                mapping[cs] = st
    for st in source_root.find("HEAD").iter("STYLE"):
        if st.get("Type") == "Char" and st.get("Name") in ("밑줄", "기호") and st.get("CharShape"):
            mapping.setdefault(st.get("CharShape"), st.get("Id"))
    return mapping


def apply_char_styles(root, mapping):
    n = 0
    for t in root.find("BODY").iter("TEXT"):
        st = mapping.get(t.get("CharShape"))
        if not st:
            continue
        for ch in t.findall("CHAR"):
            if ch.get("Style") is None and (ch.text or len(ch)):
                ch.set("Style", st)
                n += 1
    return n


# ---------------------------------------------------------------- [A] 구간 대괄호 (견본: 바탕화면 [A]_TR)
# 견본처럼 2열 3행 표를 단 왼쪽에 띄우고(글이 오른쪽으로 비켜 감), 가운데 줄에 [A]를 쓴다.
# 위 가로선은 구간 첫 줄 글자 윗선 + 4.72pt, 아래 가로선은 끝 줄 글자 윗선 + 8.61pt (견본 실측).
SPAN_RE = re.compile(r"\[(/?)([A-Z])\]")
BR_W, BR_LABEL_H, BR_TOP, BR_BOTTOM = 2264, 1353, 4.72, 8.61
_BF = ('<BORDERFILL BackSlash="0" BreakCellSeparateLine="{sep}" CenterLine="0" CounterBackSlash="0" CounterSlash="0" '
       'CrookedSlash="0" Id="0" Shadow="false" Slash="0" ThreeD="false"><LEFTBORDER Type="{l}" Width="0.12mm"/>'
       '<RIGHTBORDER Type="{r}" Width="0.12mm"/><TOPBORDER Type="{t}" Width="0.12mm"/>'
       '<BOTTOMBORDER Type="{b}" Width="0.12mm"/>{diag}</BORDERFILL>')
_DIAG = '<DIAGONAL Type="Solid" Width="0.1mm"/>'
BR_FILLS = {   # 견본 원본의 테두리 10·12·13·14·15번
    "none": _BF.format(sep=0, l="None", r="None", t="None", b="None", diag=_DIAG),
    "all": _BF.format(sep=1, l="Solid", r="Solid", t="Solid", b="Solid", diag=""),
    "right": _BF.format(sep=0, l="None", r="Solid", t="None", b="None", diag=_DIAG),
    "top": _BF.format(sep=0, l="Solid", r="None", t="Solid", b="None", diag=_DIAG),
    "bottom": _BF.format(sep=0, l="Solid", r="None", t="None", b="Solid", diag=_DIAG),
}
BR_PARA = ('<PARASHAPE Align="Center" AutoSpaceEAsianEng="false" AutoSpaceEAsianNum="false" BreakLatinWord="KeepWord" '
           'BreakNonLatinWord="true" Condense="0" FontLineHeight="false" HeadingType="None" Id="0" KeepLines="false" '
           'KeepWithNext="false" Level="0" LineWrap="Break" PageBreakBefore="false" SnapToGrid="false" TabDef="0" '
           'VerAlign="Baseline" WidowOrphan="false"><PARAMARGIN Indent="0" Left="0" LineSpacing="165" '
           'LineSpacingType="Percent" Next="0" Prev="0" Right="0"/><PARABORDER BorderFill="3" Connect="false" '
           'IgnoreMargin="false"/></PARASHAPE>')


def _canon(el):
    el = deepcopy(el)
    el.attrib.pop("Id", None)
    return ET.tostring(el, encoding="unicode").replace(" />", "/>")


def _head_add(lst, el):
    """같은 정의가 있으면 그 번호를, 없으면 새 번호로 붙여 넣은 번호를 돌려준다."""
    key = _canon(el)
    for old in lst:
        if _canon(old) == key:
            return old.get("Id")
    new_id = str(max([int(e.get("Id")) for e in lst] or [0]) + 1)
    el.set("Id", new_id)
    lst.append(el)
    lst.set("Count", str(len(list(lst))))
    return new_id


def ensure_bracket_head(root):
    head = root.find("HEAD")
    bfl, csl, psl = (head.find(".//" + n) for n in ("BORDERFILLLIST", "CHARSHAPELIST", "PARASHAPELIST"))
    ids = {k: _head_add(bfl, ET.fromstring(v)) for k, v in BR_FILLS.items()}
    ids["ps"] = _head_add(psl, ET.fromstring(BR_PARA))
    base = next(c for c in csl if c.get("Id") == "4")         # 지문 글자(신명 중명조) → 1pt 빈 칸용
    tiny = deepcopy(base)
    tiny.set("Height", "100")
    ids["tiny"] = _head_add(csl, tiny)
    # [A] 글자는 견본처럼 문단 스타일 '기호 볼드_대괄호'(양식 63번, 글자 모양 52 한양신명조 굵게)
    sym = next((s for s in head.iter("STYLE") if s.get("Name") == "기호 볼드_대괄호"), None)
    ids["label_cs"], ids["label_st"] = (sym.get("CharShape"), sym.get("Id")) if sym is not None else ("52", "63")
    return ids


def body_paras(root):
    return [p for s in root.find("BODY").findall("SECTION") for p in s.findall("P")]


def _remove_marker(p, marker):
    """문단 글에서 표지를 처음 한 번 지운다(앞뒤가 모두 빈칸이면 빈칸 하나도)."""
    def cut(s):
        k = s.index(marker)
        end = k + len(marker)
        if end < len(s) and s[end] == " " and (k == 0 or s[k - 1] == " "):
            end += 1
        return s[:k] + s[end:]
    for ch in p.findall("TEXT/CHAR"):
        if ch.text and marker in ch.text:
            ch.text = cut(ch.text)
            return True
        for sub in ch:
            if sub.tail and marker in sub.tail:
                sub.tail = cut(sub.tail)
                return True
    return False


def extract_brackets(root):
    """지문 문단(스타일 '지문')의 [A]…[/A] 표지를 지우고 구간 목록을 돌려준다.
    구간 = {label, ps: 시작 문단 순번, os: 시작 글자 위치, pe, oe: 끝 문단·위치(그 글자 앞까지)}"""
    paras = body_paras(root)
    spans, opened = [], {}
    for i, p in enumerate(paras):
        if p.get("Style") != "1":
            continue
        for _ in range(20):
            m = SPAN_RE.search(tr_core.Document.plain_text(p))
            if not m:
                break
            if not _remove_marker(p, m.group(0)):
                WARN.append(f"지문의 {m.group(0)} 표시를 지우지 못했습니다. 한글에서 지워 주세요.")
                break
            label = m.group(2)
            if not m.group(1):
                if label in opened:
                    WARN.append(f"[{label}] 시작 표시가 두 번 있어 앞의 것만 썼습니다.")
                    continue
                opened[label] = (i, m.start())
            elif label in opened:
                ps, os_ = opened.pop(label)
                spans.append(dict(label=label, ps=ps, os=os_, pe=i, oe=m.start()))
            else:
                WARN.append(f"[/{label}] 앞에 [{label}] 시작 표시가 없어 괄호를 넣지 않았습니다.")
    for label, (ps, os_) in opened.items():
        WARN.append(f"[{label}] 끝 표시([/{label}])가 없어 그 문단 끝까지를 구간으로 잡았습니다.")
        spans.append(dict(label=label, ps=ps, os=os_, pe=ps, oe=len(tr_core.Document.plain_text(paras[ps]))))
    return spans


def bracket_table(label, v, h, wrap, ids, inst, z):
    h = max(int(h), BR_LABEL_H + 400)
    h1 = (h - BR_LABEL_H) // 2
    h3 = h - BR_LABEL_H - h1
    plist = '<PARALIST LineWrap="Break" LinkListID="0" LinkListIDNext="0" TextDirection="0" VertAlign="Center">'

    def cell(row, col, fill, height):
        return (f'<CELL BorderFill="{ids[fill]}" ColAddr="{col}" ColSpan="1" Dirty="false" Editable="false" '
                f'HasMargin="false" Header="false" Height="{height}" Protect="false" RowAddr="{row}" RowSpan="1" '
                f'Width="1132"><CELLMARGIN Bottom="141" Left="510" Right="510" Top="141"/>{plist}'
                f'<P ParaShape="{ids["ps"]}" Style="0"><TEXT CharShape="{ids["tiny"]}"/></P></PARALIST></CELL>')
    xml = (f'<TABLE BorderFill="{ids["all"]}" CellSpacing="0" ColCount="2" PageBreak="Cell" RepeatHeader="true" RowCount="3">'
           f'<SHAPEOBJECT InstId="{inst}" Lock="false" NumberingType="Table" TextFlow="BothSides" TextWrap="{wrap}" ZOrder="{z}">'
           f'<SIZE Height="{h}" HeightRelTo="Absolute" Protect="false" Width="{BR_W}" WidthRelTo="Absolute"/>'
           '<POSITION AffectLSpacing="false" AllowOverlap="false" FlowWithText="true" HoldAnchorAndSO="false" '
           f'HorzAlign="Left" HorzOffset="68" HorzRelTo="Column" TreatAsChar="false" VertAlign="Top" VertOffset="{int(v)}" VertRelTo="Para"/>'
           '<OUTSIDEMARGIN Bottom="283" Left="283" Right="283" Top="283"/></SHAPEOBJECT>'
           '<INSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/>'
           f'<ROW>{cell(0, 0, "right", h1)}{cell(0, 1, "top", h1)}</ROW>'
           f'<ROW><CELL BorderFill="{ids["none"]}" ColAddr="0" ColSpan="2" Dirty="false" Editable="false" HasMargin="true" '
           f'Header="false" Height="{BR_LABEL_H}" Protect="false" RowAddr="1" RowSpan="1" Width="{BR_W}">'
           f'<CELLMARGIN Bottom="0" Left="0" Right="0" Top="0"/>{plist}'
           f'<P ParaShape="{ids["ps"]}" Style="{ids["label_st"]}"><TEXT CharShape="{ids["label_cs"]}"><CHAR>[{label}]</CHAR>'
           '</TEXT></P></PARALIST></CELL></ROW>'
           f'<ROW>{cell(2, 0, "right", h3)}{cell(2, 1, "bottom", h3)}</ROW></TABLE>')
    return ET.fromstring(xml)


def with_brackets(base, spans, params, ids):
    """base를 복사해 구간마다 괄호 표를 시작 문단 맨 앞에 붙인다. params[i]가 None이면 그 구간은 건너뜀."""
    root = deepcopy(base)
    paras = body_paras(root)
    shapes = list(root.iter("SHAPEOBJECT"))
    z = max([int(so.get("ZOrder", "0")) for so in shapes] or [0])
    inst = max([int(so.get("InstId", "0")) for so in shapes if so.get("InstId", "0").isdigit()] or [0])
    for s, prm in zip(spans, params):
        if prm is None:
            continue
        z += 1
        inst += 1
        text = paras[s["ps"]].find("TEXT")
        if text is None:
            text = ET.SubElement(paras[s["ps"]], "TEXT", {"CharShape": "4"})
        text.insert(0, bracket_table(s["label"], prm["v"], prm["h"], prm["wrap"], ids, inst, z))
    return root


def load_pymupdf():
    """PDF 줄 위치를 재는 PyMuPDF. TR이 쓰는 tr_lib(업무용\\tr_lib)에서 찾는다."""
    for folder in (ENGINE / "tr_lib", HERE.parent / "tr_lib"):
        if folder.is_dir() and str(folder) not in sys.path:
            sys.path.append(str(folder))
    for name in ("pymupdf", "fitz"):
        try:
            return __import__(name)
        except ImportError:
            pass
    return None


def pdf_lines(pm, pdf):
    """한글이 찍은 PDF의 줄(쪽 → 왼/오른 단 → 위에서 아래). tr_lines.pdf_lines와 같은 방식."""
    lines = []
    with pm.open(str(pdf)) as document:
        for number, page in enumerate(document, 1):
            middle = page.rect.width / 2
            pieces = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"])
                    if not normalized(text)[0]:
                        continue
                    x0, y0, x1, y1 = line["bbox"]
                    size = max((span["size"] for span in line["spans"] if span["text"].strip()), default=0)
                    pieces.append(dict(page=number, side=int(x0 >= middle), x0=x0, y0=y0, x1=x1, y1=y1, size=size, text=text))
            pieces.sort(key=lambda item: (item["side"], (item["y0"] + item["y1"]) / 2, item["x0"]))
            merged = []
            for piece in pieces:
                last = merged[-1] if merged else None
                centre = (piece["y0"] + piece["y1"]) / 2
                if (last is not None and last["side"] == piece["side"]
                        and abs(centre - (last["y0"] + last["y1"]) / 2) < 0.35 * max(last["size"], piece["size"], 1)):
                    text = last["text"] + piece["text"] if piece["x0"] >= last["x0"] else piece["text"] + last["text"]
                    last.update(text=text, x0=min(last["x0"], piece["x0"]), x1=max(last["x1"], piece["x1"]),
                                y0=min(last["y0"], piece["y0"]), y1=max(last["y1"], piece["y1"]),
                                size=max(last["size"], piece["size"]))
                else:
                    merged.append(dict(piece))
            for item in merged:
                item["key"] = normalized(item["text"])[0]
                lines.append(item)
    return lines


def locate_spans(pm, pdf, root, spans):
    """구간마다 PDF 속 첫 줄(a)·끝 줄(b)·시작 문단 첫 줄(first)·줄 간격·그 단의 맨 아래 글줄을 잰다."""
    lines = pdf_lines(pm, pdf)
    need = {s["ps"] for s in spans} | {s["pe"] for s in spans}
    found, cursor = {}, 0
    for i, p in enumerate(body_paras(root)):
        text = tr_core.Document.plain_text(p)
        hit = paragraph_lines(text, lines, cursor)
        if hit is None and i in need:
            hit = paragraph_lines(text, lines, 0, search=len(lines))
        if hit is None:
            continue
        found[i] = hit
        cursor = hit[1][-1] + 1
    out = []
    for s in spans:
        if s["ps"] not in found or s["pe"] not in found:
            out.append(None)
            continue
        st, us = found[s["ps"]]
        et, ue = found[s["pe"]]
        a = lines[us[line_of(st, s["os"]) - 1]]
        b = lines[ue[line_of(et, max(s["oe"] - 1, 0)) - 1]]
        ys = [lines[k]["y0"] for k in us]
        steps = [y2 - y1 for y1, y2 in zip(ys, ys[1:]) if 5 < y2 - y1 < 40]
        bottom = max([lines[k]["y1"] for hit in found.values() for k in hit[1]
                      if lines[k]["page"] == a["page"] and lines[k]["side"] == a["side"]] or [a["y1"]])
        out.append(dict(a=a, b=b, first=lines[us[0]], pitch=statistics.median(steps) if steps else 18.36, bottom=bottom))
    return out


def bracket_top(pm, pdf, page_no, side, near):
    """그려진 괄호의 위 가로선 y (가로 9~14pt 선 + 같은 점에서 내려가는 세로선)."""
    with pm.open(str(pdf)) as document:
        page = document[page_no - 1]
        middle = page.rect.width / 2
        hs, vs = [], []
        for drawing in page.get_drawings():
            for item in drawing["items"]:
                if item[0] != "l":
                    continue
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) < 0.2 and 9 <= abs(p1.x - p2.x) <= 14:
                    hs.append((min(p1.x, p2.x), p1.y))
                elif abs(p1.x - p2.x) < 0.2 and abs(p1.y - p2.y) > 5:
                    vs.append((p1.x, min(p1.y, p2.y)))
    cands = [(abs(y - near), y) for x, y in hs
             if int(x >= middle) == side and abs(y - near) < 40
             and any(abs(vx - x) < 0.6 and abs(vy - y) < 0.6 for vx, vy in vs)]
    return min(cands)[1] if cands else None


def hangul_build(root, tmp, tag):
    hml, staged = tmp / f"edited{tag}.xml", tmp / f"result{tag}.hwp"
    pdf, verify = tmp / f"preview{tag}.pdf", tmp / f"verify{tag}.xml"
    ET.ElementTree(root).write(hml, encoding="utf-8", xml_declaration=True)
    tr_core.hancom("build", hml, staged, pdf, verify)
    return root, (staged, pdf, verify)


def fit_brackets(base, spans, ids, tmp, pm):
    """괄호 높이·위치를 한글 조판 결과에 맞춘다. (최종 root, 최종 빌드 파일, 넣은 괄호 수)

    1차: 괄호를 글 앞에 띄워(조판 영향 없음) 구간 줄 위치와 문단 기준점(VertOffset 0의 자리)을 잰다.
    2차: 글이 비켜 가게(Square) 넉넉한 높이로 넣어, 좁아진 줄로 다시 짜인 끝 줄 위치를 잰다.
    3차: 끝 줄에 맞춘 높이로 넣고 확인한다(어긋나면 한 번 더)."""
    n = len(spans)
    status("running", "[A] 구간 줄 위치 재는 중 (한글 1/3)")
    probe = [dict(v=0, h=BR_LABEL_H + 400, wrap="InFrontOfText")] * n
    root, files = hangul_build(with_brackets(base, spans, probe, ids), tmp, "_1")
    loc = locate_spans(pm, files[1], root, spans)
    params = []
    for s, m in zip(spans, loc):
        if m is None:
            WARN.append(f"[{s['label']}] 구간의 줄 위치를 찾지 못해 괄호를 넣지 못했습니다. 한글에서 넣어 주세요.")
            params.append(None)
            continue
        a, b = m["a"], m["b"]
        ref = bracket_top(pm, files[1], a["page"], a["side"], m["first"]["y0"])
        ref = m["first"]["y0"] - 1.0 if ref is None else ref        # VertOffset 0일 때 괄호 위선의 y
        want_top = a["y0"] + BR_TOP
        lines_now = round((b["y0"] - a["y0"]) / m["pitch"]) + 1 if (b["page"], b["side"]) == (a["page"], a["side"]) else 30
        big = (math.ceil(lines_now * 1.1) + 1 - 1) * m["pitch"] + (BR_BOTTOM - BR_TOP)
        big = max(min(big, m["bottom"] + 1 - want_top), BR_LABEL_H / 100 + 4)
        params.append(dict(v=(want_top - ref) * 100, h=big * 100, wrap="Square", ref=ref, want=want_top))

    final = None
    for k in (2, 3, 4):
        status("running", f"[A] 괄호 높이 맞추는 중 (한글 {k}번째)")
        root, files = hangul_build(with_brackets(base, spans, params, ids), tmp, f"_{k}")
        loc = locate_spans(pm, files[1], root, spans)
        settled = True
        for i, (s, m) in enumerate(zip(spans, loc)):
            prm = params[i]
            if prm is None:
                continue
            if m is None or (m["b"]["page"], m["b"]["side"]) != (m["a"]["page"], m["a"]["side"]):
                why = "줄 위치를 찾지 못해" if m is None else "단(쪽)을 넘어가서"
                WARN.append(f"[{s['label']}] 구간이 {why} 괄호를 넣지 못했습니다. 한글에서 넣어 주세요.")
                params[i] = None
                settled = False
                continue
            h = (m["b"]["y0"] - m["a"]["y0"] + BR_BOTTOM - BR_TOP) * 100
            top = bracket_top(pm, files[1], m["a"]["page"], m["a"]["side"], m["a"]["y0"] + BR_TOP)
            want = m["a"]["y0"] + BR_TOP
            v = prm["v"] - ((top - want) * 100 if top is not None else 0)
            if abs(h - prm["h"]) > 30 or abs(v - prm["v"]) > 30:
                settled = False
            params[i] = dict(prm, h=h, v=v)
        if settled:
            final = (root, files)
            break
    if final is None:     # 4차까지 맞춘 값으로 마지막 저장
        status("running", "한글로 저장하는 중")
        final = hangul_build(with_brackets(base, spans, params, ids), tmp, "_final")
    return final[0], final[1], sum(1 for p in params if p is not None)


def pdf_pages(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return 0
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


# ---------------------------------------------------------------- 실행
def unique(path):
    path = Path(path)
    if not path.exists() and not path.with_suffix(".pdf").exists():
        return path
    for k in range(2, 200):
        cand = path.with_name(f"{path.stem} ({k}){path.suffix}")
        if not cand.exists() and not cand.with_suffix(".pdf").exists():
            return cand
    raise RuntimeError("결과 파일 이름을 정하지 못했습니다.")


def job_title(job):
    name = Path(job).name
    name = re.sub(r"^\d{8}-\d{6}_", "", name)
    name = re.sub(r'[\\/:*?"<>|\'\s]+', "_", name).strip("_")
    return name[:30] or "독서"


def run(a):
    job = Path(a.job).resolve()
    out_dir = job / "파일추출"
    out_dir.mkdir(exist_ok=True)
    STATE["path"] = out_dir / "상태.json"
    STATE["data"] = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "warnings": []}
    status("running", "지문·문항 읽는 중")

    src = job / "최종_지문과문항.md"
    final = src.is_file()
    if not final:
        src = job / "지문과문항.md"
    if not src.is_file():
        raise RuntimeError("아직 지문·문항이 없습니다. 문항 제작까지 끝난 뒤 추출해 주세요.")
    data = parse_md(src.read_text(encoding="utf-8-sig"))
    if not data["지문"]:
        raise RuntimeError("지문을 읽지 못했습니다.")
    if not data["문항"]:
        raise RuntimeError("문항이 아직 없습니다. 문항 제작까지 끝난 뒤 추출해 주세요.")
    if not final:
        WARN.append("최종 승인 전의 지문·문항(지문과문항.md)으로 만들었습니다.")
    for i, q in enumerate(data["문항"]):
        if len(q["선지"]) != 5:
            WARN.append(f"{a.start + i}번 선지가 {len(q['선지'])}개입니다.")

    status("running", "양식 원고 만드는 중")
    template = (TEMPLATE_DIR / "원고.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    text, extra = build(data, template, a.start, a.cover or DEFAULT_COVER, a.gap)
    (out_dir / "원고.md").write_text(text, encoding="utf-8", newline="\n")

    status("running", "TR 편집 명령 만드는 중")
    request, report = compile_for_project(TEMPLATE_DIR, text, allow_large_delete=True)
    operations, _, _ = tr_core.normalize_request(request)
    xml = TEMPLATE_DIR / ".tr" / "source.xml"
    document, failures = tr_core.apply_edits(tr_core.Document.read(xml, TEMPLATE_DIR), operations, strict=False,
                                             rebuild=lambda: tr_core.Document.read(xml, TEMPLATE_DIR))
    for number, _, error in failures:
        WARN.append(f"적용 안 된 편집 {number}번째: {error}")

    status("running", "<보기> 표·문항 번호 맞추는 중")
    source = tr_core.Document.read(xml, TEMPLATE_DIR)
    stray_ids = set()
    for label in STRAY:
        el = source.ids.get(label)
        so = el.find("SHAPEOBJECT") if el is not None else None
        if so is not None and so.get("InstId"):
            stray_ids.add(so.get("InstId"))
    remove_stray(document.root, stray_ids)
    cloned = clone_bogi_tables(document.root, extra)
    set_number_start(document.root, a.start)
    apply_char_styles(document.root, learn_char_styles(source.root))
    spans = extract_brackets(document.root)
    pm = load_pymupdf() if spans else None
    if spans and pm is None:
        WARN.append("PDF 줄 위치를 잴 PyMuPDF(업무용\\tr_lib)를 찾지 못해 [A] 괄호를 넣지 못했습니다.")
        spans = []
    ids = ensure_bracket_head(document.root) if spans else None

    target = unique(out_dir / f"{job_title(job)}_문제지.hwp")
    placed = 0
    with tempfile.TemporaryDirectory(prefix="dokseo-hwp-") as tmp:
        tmp = Path(tmp)
        if spans:
            root, (staged, pdf, verify), placed = fit_brackets(document.root, spans, ids, tmp, pm)
        else:
            status("running", "한글로 저장하는 중 (한글이 잠시 실행됩니다)")
            root, (staged, pdf, verify) = hangul_build(document.root, tmp, "")
        expected = tr_core.Document(root, TEMPLATE_DIR)
        tr_core.check_native(expected, tr_core.Document.read(verify, TEMPLATE_DIR))
        tr_core.check_file_format(staged)
        shutil.copyfile(staged, target)
        if pdf.is_file():
            shutil.copyfile(pdf, target.with_suffix(".pdf"))
    pages = pdf_pages(target.with_suffix(".pdf"))
    groups = data["지문"]
    summary = (f"지문 {len(groups)}묶음 {sum(len(g['문단']) for g in groups)}문단 · 문항 {len(data['문항'])}개"
               f"({a.start}~{a.start + len(data['문항']) - 1}번)" + (f" · <보기> 표 {1 + cloned}개" if any(q['보기'] for q in data['문항']) else "")
               + (f" · [A] 괄호 {placed}개" if placed else "") + (f" · {pages}쪽" if pages else ""))
    status("done", "완료", hwp=str(target), pdf=str(target.with_suffix(".pdf")), pages=pages,
           summary=summary, warnings=list(dict.fromkeys(WARN)), source=src.name)
    log(job, f"한글 파일 추출 완료: 파일추출\\{target.name} — {summary}")
    print(summary)


def log(job, msg):
    try:
        with open(Path(job) / "진행기록.log", "a", encoding="utf-8", newline="") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\r\n")
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser(description="독서 지문 제작기 → OMEGA 독서 문제지 한글 파일")
    ap.add_argument("--job", required=True, help="작업 폴더(결과\\…)")
    ap.add_argument("--start", type=int, default=1, help="첫 문항 번호")
    ap.add_argument("--cover", default="", help="표지 문구")
    ap.add_argument("--gap", type=int, default=2, help="문항 사이 빈 줄 수")
    ap.add_argument("--kind", choices=["q", "hs"], default="q", help="q = 문제지, hs = 해설지(해설지추출.py)")
    a = ap.parse_args()
    a.start = max(1, min(99, a.start))
    a.gap = max(0, min(12, a.gap))
    try:
        if a.kind == "hs":
            # 서버는 py -I로 부르므로(스크립트 폴더가 sys.path에 없음) 파일 경로로 읽는다
            import importlib.util
            spec = importlib.util.spec_from_file_location("해설지추출", HERE / "해설지추출.py")
            hs = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(hs)
            hs.run(a, sys.modules[__name__])
        else:
            run(a)
    except Exception as e:  # 화면에 이유를 보여 준다
        msg = str(e) or e.__class__.__name__
        if STATE["path"]:
            status("error", "실패", error=msg, trace=traceback.format_exc()[-2000:], warnings=list(dict.fromkeys(WARN)))
            log(a.job, f"한글 파일 추출 실패: {msg}")
        print("실패: " + msg, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
