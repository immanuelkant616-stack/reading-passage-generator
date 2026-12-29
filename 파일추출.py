# -*- coding: utf-8 -*-
"""독서 지문 제작기 → 한글 파일 추출 (내장 TR 엔진 + 문제지 양식).

작업 폴더의 최종_지문과문항.md(없으면 지문과문항.md)를 고른 양식(기본 양식\\OMEGA_독서, 또는 사용자가 넣은
한글 파일 = 양식\\사용자\\<이름>)의 원고 자리에 끼워 TR 편집 명령으로 바꾸고, 원본 한글 서식 그대로 새 한글 파일을 만든다.
양식의 어느 문단이 세트머리·지문·지문 아래 반줄·발문·<보기>·선지·문항 사이 빈 줄·그림·[A] 괄호인지는
양식분석.py가 찾아 양식설정.json에 남긴다(견본 글이 없는 역할은 한글 스타일 이름으로).

TR만으로는 안 되던 것을 여기서 마저 한다.
  1. <보기>마다 양식의 <보기> 표·상자를 통째로 복제해 넣는다(합친 칸·문단 테두리 모양 그대로).
  2. 문항 번호가 시작 번호부터 매겨지게 한다(한글 자동 번호의 시작 값).
  3. 밑줄·<보기>·[3점]·[A] 같은 글자에 양식의 글자 스타일('밑줄', '기호')을 다시 입힌다.
  4. 지문의 [A]…[/A] 구간에 견본(바탕화면 [A]_TR)과 같은 대괄호 표를 넣는다. 한글이 찍은 PDF로
     그 구간의 줄 위치를 재서 괄호 높이·위치를 맞추므로 한글이 서너 번 실행된다.
  ' "는 ‘ ’ “ ”로 바꾼다.

사용:
  py -3 파일추출.py --job <작업 폴더> [--template 양식이름] [--start 1] [--cover "표지 문구"] [--gap 2]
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
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import tr_core  # noqa: E402  (내장 TR 엔진)
import tr_md  # noqa: E402
from tr_lines import line_of, normalized, paragraph_lines  # noqa: E402
from tr_manuscript import compile_for_project  # noqa: E402

# ---------------------------------------------------------------- 양식 (기본 OMEGA 독서 문제지 · 사용자가 넣은 한글 파일)
# 양식분석.py가 양식 원고에서 문단마다 역할(세트머리·지문·지문 아래 반줄·발문·<보기>·선지·문항 사이 빈 줄·그림·[A] 괄호)을
# 찾아 양식설정.json으로 남긴다. 여기서는 그 역할대로 원래 문단을 차례로 다시 쓰고(#), 모자라면 같은 모양(+)으로 늘린다.
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
BOGI_HOLDER = "＠보기표＠"            # <보기> 표가 들어갈 자리(후처리에서 양식의 <보기> 표·상자로 바뀜)
TEXT_HOLDER = "＠지문표＠"            # 지문이 표·상자 안에 든 양식에서 그 상자가 들어갈 자리
DATA_HOLDER = "＠자료상자＠"          # <보기> 머리 없는 자료 상자(ㄱ~ㄹ·활동지 …)가 들어갈 자리
GRID_HOLDER = "＠표{}＠"              # 표·활동지 칸이 들어갈 자리
PIC_HOLDER = "＠그림{}＠"              # 그림이 들어갈 자리(후처리에서 그림으로 바뀜)
# 원고 문단 맨 앞에 붙여 두는 역할 표시(사용자 영역 글자). 한글 저장 전에 지우고, 그 문단에 역할별 스타일을 입힌다
TAG = {"passage": "\ue000", "title": "\ue001", "bogi": "\ue004", "bogi_label": "\ue005", "after_passage": "\ue006",
       "group_gap": "\ue007", "caption": "\ue00a", "option": "\ue00b", "stem": "\ue00c", "sheet": "\ue00d"}
TAG_ROLE = {v: k for k, v in TAG.items()}
WARN = []
TPL = {"cfg": None, "sym": "", "alpha": "", "tilde": "", "fixed": set()}          # 지금 쓰는 양식 설정, 기호 글자 class(예: c15)


def load_tpl_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("양식분석", HERE / "양식분석.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- 상태 파일 (화면이 읽음)
STATE = {"path": None, "data": {}}


def status(state, step="", **kw):
    d = STATE["data"]
    d.update({"state": state, "step": step, "pid": os.getpid(), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, **kw)
    if STATE["path"]:
        text, tmp = json.dumps(d, ensure_ascii=False, indent=1), str(STATE["path"]) + ".tmp"
        for i in range(8):      # 백신·색인이 잠깐 잡고 있으면 다시 한다
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, STATE["path"])
                return
            except OSError:
                time.sleep(0.15 * (i + 1))
        try:
            with open(STATE["path"], "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass


# ---------------------------------------------------------------- 글 다듬기
MARK_RE = re.compile(r"([ⓐ-ⓩ㉠-㉭㉮-㉻Ⓐ-Ⓩ])(?:<([^<>\n]+)>|\[([^\[\]\n]+)\])")


BOX_RE = re.compile(r"▣<([^<>\n]+)>")      # 네모 표지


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


def sym_wrap(s):
    """양식의 '기호' 글자 모양(예: [<]{.c15})으로 감싼다. 양식에 기호 글자가 없으면 글자 그대로."""
    return f"[{s}]{{.{TPL['sym']}}}" if TPL["sym"] else s


RANGE_RE = re.compile(r"(?<=[\dⓐ-ⓩ㉠-㉭㉮-㉻①-⑩A-Z\])])\s*[~～]\s*(?=[\dⓐ-ⓩ㉠-㉭㉮-㉻①-⑩A-Z\[(])")


def piece(text, refs):
    """꾸밈 없는 글 조각. 서식 파일의 규칙이 있으면 발문·선지·<보기>의 알파벳을 '기호' 글자로."""
    t = esc(text)
    return re.sub(r"[A-Za-z]+", lambda m: f"[{m.group(0)}]{{.{TPL['alpha']}}}", t) if refs and TPL["alpha"] else t


def inline(text, refs=False):
    """ⓐ<구절>·ⓐ[구절]·㉠<…> → ⓐ　<u>구절</u>. <u>…</u>는 그대로. 나머지는 글자 그대로.
    ▣<구절>(네모)은 ⦃구절⦄로 넘기고, 저장 전에 apply_boxes가 글자 테두리로 바꾼다.
    refs=True(발문·선지·<보기>)면 [A]·<보기> 같은 지문 표지를 '기호' 글자로 쓴다."""
    text = smart_quotes(re.sub(r"\s+", " ", text.strip()))
    text = BOX_RE.sub(r"⦃\1⦄", text)
    if TPL["tilde"]:        # 양식이 쓰는 물결표(∼ 또는 ～)
        text = re.sub("[~～∼]", TPL["tilde"], RANGE_RE.sub("∼", text))
    out, pos = [], 0
    extra = r"|\[([A-Z])\]|<(보\s*기)>" if refs else ""
    pattern = re.compile(MARK_RE.pattern + r"|<u>(.+?)</u>" + extra)
    for m in pattern.finditer(text):
        out.append(piece(text[pos:m.start()], refs))
        if m.group(1):
            out.append(f"{m.group(1)}　<u>{esc(m.group(2) or m.group(3))}</u>")
        elif m.group(4) is not None:
            out.append(f"<u>{esc(m.group(4))}</u>")
        elif refs and m.group(5):
            out.append(sym_wrap(f"\\[{m.group(5)}\\]"))
        elif refs and m.group(6):
            out.append(f"<{m.group(6)}>" if TPL["alpha"] else f"{sym_wrap('<')}{m.group(6)}{sym_wrap('>')}")
        pos = m.end()
    out.append(piece(text[pos:], refs))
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
    if points and int(points) != 2:
        tpl = (TPL["cfg"] or {}).get("stem_style", {}).get("points") or "\\[{p}점\\]"
        body += " " + tpl.replace("{p}", str(int(points)))
    return body


# ---------------------------------------------------------------- 입력 읽기 (지문과문항.md)
IMG_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$|^\[그림\s*[:：]\s*([^\]]+)\]$")


def img_item(t):
    """'![설명](파일.png)' 또는 '[그림: 파일.png]' 한 줄 → {'img': 파일, 'alt': 설명}"""
    m = IMG_RE.match(t.strip())
    if not m:
        return None
    if m.group(2):
        return {"img": m.group(2).strip().strip("<>"), "alt": m.group(1).strip()}
    return {"img": m.group(3).strip(), "alt": ""}


STEM_END_RE = re.compile(r"(?:[?？]|시오\.|[하쓰]라\.|고르라\.)\s*(?:\(단\s*,.*\))?\s*(?:\[\d점\])?\s*$")
STEM_MORE_RE = re.compile(r"^(?:\(단\s*,.*\)\s*(?:\[\d점\])?|\[\d점\])$")      # 발문 다음 줄로 떨어진 '(단, …)'·'[3점]'
BOGI_WORD_RE = re.compile(r"[<〈《\[【]?\s*보\s*기\s*[>〉》\]】]")


def inner_marks(lines):
    """줄 첫머리가 아니라 글 속(대개 줄 끝 '······ ①')에 있는 선지 번호 ①~⑤."""
    return {c for t in lines if isinstance(t, str) for c in t[1:] if c in CIRCLED[:5]}


def asks(lines, i):
    """i째 줄에서 시작한 글(빈 줄·<보기>·①·다른 번호 앞까지)에 물음표가 있는지."""
    for k in range(i, len(lines)):
        t = lines[k].strip()
        if k > i and (not t or t[0] in CIRCLED or re.match(r"<\s*보\s*기\s*>|\d+\.\s", t)):
            return False
        if "?" in t or "？" in t:
            return True
    return False


def starts_next(q, lines, i, no):
    """선지를 아직 만나지 못한 문항 q 뒤의 'no. …' 줄이 다음 문항의 발문인지(<보기>·활동지 안의 번호 목록이 아닌지)."""
    if no != q["번호"] + 1:
        return False
    blank = i > 0 and not lines[i - 1].strip()
    if len(inner_marks(q["줄"] + q["보기"])) == 5:      # 활동지 글 속에서 ①~⑤가 다 나왔다
        return blank or asks(lines, i)
    if not (blank and asks(lines, i)):
        return False
    # 선지가 빠진 문항: 뒤에 같은 번호의 물음이 또 있으면 지금 것은 목록이다
    return not any(re.match(r"^\s*%d\.\s" % no, lines[k]) and asks(lines, k) for k in range(i + 1, len(lines)))


def pipe_cells(t):
    """'| 가 | 나 |' 한 줄 → ['가', '나'], 표 줄이 아니면 None."""
    t = t.strip() if isinstance(t, str) else ""
    if len(t) < 3 or t[0] != "|" or t[-1] != "|":
        return None
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", t[1:-1])]


def with_tables(lines):
    """이어진 '| … |' 줄들을 표 하나({'표': [[칸…]…], '머리': 첫 줄이 제목인지})로 묶는다."""
    out, rows = [], []

    def close():
        if rows:
            head = len(rows) > 1 and all(re.fullmatch(r":?-{2,}:?", c) for c in rows[1])
            body = [r for i, r in enumerate(rows) if not (i == 1 and head)]
            width = max(len(r) for r in body)
            out.append({"표": [r + [""] * (width - len(r)) for r in body], "머리": head})
            rows.clear()

    for t in lines:
        cells = pipe_cells(t)
        if cells:
            rows.append(cells)
            continue
        close()
        out.append(t)
    close()
    return out


def settle_item(q):
    """문항 하나를 다 읽은 뒤: 발문에 이어 붙였던 줄 가운데 자료(ㄱ~ㄹ, 활동지, 인터뷰, 표 …)를 '자료' 줄로 되돌린다.
    평가원 문제지처럼 '다음은 …'·'다음의 ㄱ~ㄹ …'로 묻는 자료는 <보기> 머리 없는 상자에 넣는다."""
    lines = q.pop("줄")
    marks = inner_marks(lines + q["보기"])
    if marks and not q["선지"]:
        q["글속선지"] = "".join(sorted(marks))
    end = next((k for k, t in enumerate(lines) if STEM_END_RE.search(t)), None)
    if end is None and inner_marks(lines) and not q["선지"]:
        end = 0
    if end is not None:
        while end + 1 < len(lines) and STEM_MORE_RE.match(lines[end + 1]):
            end += 1
        if lines[end + 1:]:
            q["발문"] = " ".join(lines[:end + 1])
            q["자료"] = with_tables([img_item(t) or t for t in lines[end + 1:]])
    q["보기"] = with_tables(q["보기"])
    if q["보기"] and not q.get("자료") and "다음" in q["발문"] and not BOGI_WORD_RE.search(q["발문"]):
        q["자료"], q["보기"] = q["보기"], []


def count_problem(raw, data):
    """원고에 적힌 문항 번호와 읽은 문항이 다르면 알릴 말, 같으면 ''. 읽는 규칙(parse_md)과 따로 센다."""
    text = raw.replace("\r\n", "\n")
    read = [q["번호"] for q in data["문항"]]
    m = re.search(r"^\s*\[정답\](.*)", text, re.M | re.S)
    keyed = list(dict.fromkeys(int(x) for x in re.findall(r"(?<!\d)(\d{1,2})\s*번\s*[(（:：]", m.group(1)))) if m else []
    body = text[:m.start()] if m else text
    at = re.search(r"^\s*\[문항\]\s*$", body, re.M)
    lines, listed = (body[at.end():] if at else body).split("\n"), []
    if at:
        for i, ln in enumerate(lines):      # 앞 번호 +1로 이어지는 물음만
            n = re.match(r"^\s*(\d+)\.\s", ln)
            if n and (not listed or int(n.group(1)) == listed[-1] + 1) and asks(lines, i):
                listed.append(int(n.group(1)))
    show = lambda ns: ", ".join(map(str, ns)) + "번" if ns else "없음"
    # 정답 줄이 있으면 그것으로 센다(발문 번호는 <보기> 안의 물음 목록까지 셀 수 있다)
    for name, want in ((("정답 줄", keyed),) if keyed else (("발문 번호", listed),)):
        if want and want != read:
            return (f"자체 검사: 원고의 문항은 {len(want)}개({name} {show(want)})인데 읽은 문항은 {len(read)}개({show(read)})입니다. "
                    "빠지거나 합쳐진 문항이 없는지 살펴봐 주세요.")
    return ""


def parse_md(raw):
    """독서 지문 제작기 형식: [지문] … [문항] 1. 발문 / <보기> … / ①… / [정답] …
    지문·<보기> 안의 '![설명](파일.png)' 줄은 그림으로 넣는다.
    발문과 선지 사이의 자료(ㄱ~ㄹ·활동지 …)는 '자료'(줄 목록), 선지가 따로 없고 글 속에 ①~⑤가 있으면 '글속선지'(찾은 번호)가 더 붙는다."""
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
        elif img_item(t):
            flush()
            cur["문단"].append(img_item(t))
        elif pipe_cells(t):
            flush()
            cur["문단"].append(t)
        else:
            buf.append(t)
    flush()
    if cur["문단"] or cur["제목"]:
        groups.append(cur)

    for g in groups:
        g["문단"] = with_tables(g["문단"])

    questions, q, mode = [], None, None
    for i, ln in enumerate(q_lines):
        t = ln.strip()
        m = re.match(r"^(\d+)\.\s*(.*)$", t)
        if m and (q is None or q["선지"] or mode == "발문" and not q["발문"] or starts_next(q, q_lines, i, int(m.group(1)))):
            q = {"번호": int(m.group(1)), "발문": m.group(2), "보기": [], "선지": [], "줄": [m.group(2)]}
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
            q["줄"].append(t)
        elif mode == "보기":
            q["보기"].append(img_item(t) or t)
        elif mode == "선지":
            q["선지"][-1] += " " + t
    for q in questions:
        settle_item(q)
    return {"지문": groups, "문항": questions}


# ---------------------------------------------------------------- 원고 만들기 (양식설정.json의 역할대로)
def para(text, pid, new=False):
    tag = ("{+%s}" if new else "{#%s}") % pid
    return f"{text} {tag}" if text else tag


def fixed_paras(source, cfg):
    """다시 쓰면 안 되는 견본 문단: 쪽·단 나눔이 걸렸거나 단 설정·머리말·표·그림이 매여 있는 것.
    그대로 다시 쓰면 견본의 나눔이 엉뚱한 문항 앞에서 되살아난다(모양만 본떠 새 문단으로 쓴다)."""
    tied = {"COLDEF", "SECDEF", "SHAPEOBJECT", "HEADER", "FOOTER", "NEWNUM", "PAGEHIDE", "PAGENUMCTRL"}
    # 세트머리와 다른 구역(선택 과목 등)의 문단을 다시 쓰면 그 구역이 통째로 딸려 온다
    secs = {id(p): k for k, s in enumerate(source.root.findall("BODY/SECTION")) for p in s.iter("P")}
    first = source.ids.get((cfg.get("set_head") or {}).get("id") or (cfg["passage"] or [""])[0])
    base = secs.get(id(first))
    return {i for i, p in source.ids.items() if p.tag == "P" and (
        (base is not None and secs.get(id(p)) != base) or "true" in (p.get("PageBreak"), p.get("ColumnBreak")) or any(x.tag in tied for x in p.iter()))}


class Slots:
    """역할 하나의 원래 문단들. 차례로 다시 쓰고(#), 다 쓰면 첫 문단 모양으로 새로 만든다(+)."""

    def __init__(self, ids, proto=None, tag=""):
        ids = [x for x in (ids or []) if x]
        self.proto = proto or (ids[0] if ids else None)
        self.ids = [x for x in ids if x not in TPL["fixed"]]
        self.tag = tag

    def take(self, text=""):
        text = self.tag + text if (self.tag and text is not None) else text
        if self.ids:
            return para(text, self.ids.pop(0))
        return para(text, self.proto, True)

    def new(self, text=""):
        text = self.tag + text if self.tag else text
        return para(text, self.proto, True)


def set_head_text(raw, start, end, groups):
    """양식 세트머리 글([1~6] 다음 글을 읽고…)의 번호만 바꾼다. 꾸밈({.c18})·개체(⟦도형⟧)는 그대로."""
    parts = re.split(r"(\{[^}]*\}|⟦[^⟧]*⟧)", raw)
    nums, k = [start, end], 0
    for i in range(0, len(parts), 2):
        def sub(m):
            nonlocal k
            if k >= 2:
                return m.group(0)
            k += 1
            return str(nums[k - 1])
        parts[i] = re.sub(r"\d+", sub, parts[i])
    t = "".join(parts)
    if TPL["tilde"]:
        t = RANGE_RE.sub(TPL["tilde"], t)
    if (TPL["cfg"] or {}).get("guide"):      # 서식 파일은 (가)·(나) 세트도 '다음 글을 읽고'로 쓴다
        return t
    words = re.sub(r"\]?\{[^}]*\}|[\[\]\\]", "", t)
    m = re.search(r"다음", t)
    if m and not re.search(r"글을\s*읽고|\)\s*[를을]\s*읽고", words):      # '다음은 … 학생의 연설이다' 같은 세트머리는 지문용 글로 바꾼다
        rest = t[m.start():]
        close = re.search(r"\]\{\.c\d+\}\s*$", rest)
        keep = close.group(0) if close and len(re.findall(r"\]\{", rest)) > len(re.findall(r"(?<!\\)\[", rest)) else ""
        t = t[:m.start()] + "다음 글을 읽고 물음에 답하시오." + keep
    titled = [g for g in groups if g["제목"]]
    if len(groups) > 1 and len(titled) == len(groups):
        last = re.sub(r"[()]", "", titled[-1]["제목"])
        who = "(가)와 (나)를" if len(groups) == 2 else f"(가)~({last})를"
        t = t.replace("다음 글을", who)
    elif len(groups) == 1:
        t = re.sub(r"\(가\)(와|~)\s*\([나-하]\)\s*를", "다음 글을", t)
    return t


def lead_of(project, ident):
    """양식 문단 글 앞의 빈칸(예: <보기> 본문 '  갑은…')."""
    if not ident:
        return ""
    try:
        el = TPL["src"].ids.get(ident)
        t = tr_core.Document.plain_text(el) if el is not None else ""
    except Exception:
        t = ""
    return re.match(r"^[ \t　]*", t or "").group(0)


SHEET_HEAD_RE = re.compile(r"^\s*(?:\[\s*[가-힣][가-힣 ]{0,9}\s*\d{1,2}\s*\]|(?:질문|진술|핵심 개념|개념|활동|물음|쟁점|주제|과제)\s*\d{1,2}\s*[:：.])")
LEADER_RE = re.compile(r"(?<![.])(\.?)\s*(?:[·.…‥⋯・ㆍ∙]\s*){3,}\s*(\(?[①-⑤]\)?)\s*$")


def sheet_head(t):
    """활동지 제목 '[핵심 개념 1]' — 굵게, 대괄호는 양식의 기호 글자로."""
    m = re.fullmatch(r"\[\s*(.*?)\s*\]", t)
    return f"{sym_wrap(esc('['))}**{inline(m.group(1))}**{sym_wrap(esc(']'))}" if m else f"**{inline(t)}**"


def data_line(t):
    """자료 한 줄. 줄 끝 '······ ①'은 점선 탭으로 바꿔 번호를 오른쪽 끝에 맞추고, 앞머리 가운뎃점은 '•'로 쓴다."""
    m = LEADER_RE.search(t)
    tail = ""
    if m:
        t, tail = t[:m.start()] + m.group(1), " \t" + m.group(2)
    t = re.sub(r"^\s*[·ㆍ∙・•]\s*", "• ", t)
    t = re.sub(r"^(\s*□)\s*", r"\1 ", t)
    lead = "" if HANG_RE.match(t) or tail else "  "
    return lead + inline(t, refs=True) + tail


def build_generic(data, mtext, cfg, start, cover, gap, job):
    """(원고 글, <보기> 문단 수 목록, 그림 목록, 표 목록, 자료 상자의 문단 수 목록)"""
    lines = mtext.replace("\r\n", "\n").split("\n")
    root, info = tr_md.parse_manuscript(mtext)
    top = list(root.children)
    starts = []
    for n in top:
        s = n.line - 1
        if n.kind == "table" and s > 0 and re.fullmatch(r"\{#[A-Z]\d{4}\}", lines[s - 1].strip()):
            s -= 1
        starts.append(s)
    furn = (info.get("furniture_at") or info.get("end_at") or len(lines) + 1) - 1

    def slice_of(i):
        a, b = starts[i], (starts[i + 1] if i + 1 < len(top) else furn)
        chunk = lines[a:min(b, furn)]
        while chunk and (not chunk[-1].strip() or re.fullmatch(r"⟦(쪽|단) 나눔⟧", chunk[-1].strip())):
            chunk.pop()
        return "\n".join(chunk)

    r0, r1 = cfg["region"]
    i0 = next(i for i, n in enumerate(top) if n.line == r0)
    i1 = next((i for i, n in enumerate(top) if n.line == r1), None)
    head = lines[:starts[i0]]
    if i1 is None:
        tail_start, tail_break = furn, ""
    else:
        tail_start = starts[i1]
        tail_break = "⟦쪽 나눔⟧\n\n" if top[i1].page_break else ("⟦단 나눔⟧\n\n" if top[i1].column_break else "")
    tail = lines[tail_start:]
    head_t, tail_t = "\n".join(head), "\n".join(tail)
    for pid in cfg.get("draft") or []:      # 세트 앞에 적어 둔 초안 글은 지우고 그 줄에 매인 개체만 남긴다
        head_t = re.sub(r"^(.*)(\{#%s\})$" % pid, lambda m: " ".join(re.findall(r"⟦[^⟧]*⟧", m.group(1)) + [m.group(2)]) if "⟦" in m.group(1) else "",
                        head_t, flags=re.M)
    frame_ids = {f["id"] for f in cfg["frames"]}
    frames = [slice_of(i) for i in range(i0, i1 if i1 is not None else len(top)) if top[i].ident in frame_ids]

    # 표지 문구 (양식 문구를 그대로 두려면 비워 둔다)
    if cover and cfg["cover"]["text"] and cover.strip() != cfg["cover"]["text"]:
        for pid in cfg["cover"]["ids"]:
            pat = re.compile(r"^(.*)\{#%s\}$" % pid, re.M)
            head_t = pat.sub(lambda m: esc(cover) + " {#%s}" % pid, head_t)
            tail_t = pat.sub(lambda m: esc(cover) + " {#%s}" % pid, tail_t)
            frames = [pat.sub(lambda m: esc(cover) + " {#%s}" % pid, f) for f in frames]

    fb = cfg.get("style_fallback") or {}
    rs = cfg.get("role_style") or {}
    pbox = cfg.get("passage_box")
    passage = Slots([] if pbox else cfg["passage"], cfg["passage"][0], TAG["passage"])
    pproto = passage.proto
    title = Slots([] if pbox else cfg["title"], cfg["title"][0] if cfg["title"] else pproto, TAG["title"])
    ggap = Slots(cfg["group_gap"], (cfg["group_gap"] or [pproto])[0],      # 견본이 없으면 지문 문단 모양(지문 테두리가 이어지게)
                 TAG["group_gap"] if "group_gap" in fb else "")
    stems = Slots(cfg["stem"])
    opts = Slots(cfg["option"], tag=TAG["option"])
    igap = Slots(cfg["item_gap"], (cfg["item_gap"] or [opts.proto])[0])
    st = cfg.get("stem_style") or {}
    sep = cfg.get("option_sep") or " "
    pic_proto = (cfg.get("picture") or {}).get("para") or pproto
    cap_proto = cfg.get("caption") or pproto

    qs = data["문항"]
    e = start + len(qs) - 1
    groups = data["지문"]
    many = len(groups) > 1
    blocks, images, grids, data_counts = [], [], [], []
    bogi = cfg.get("bogi")
    holder_ident = (bogi or {}).get("host") or (cfg["item_gap"] or cfg["after_passage"] or [pproto])[0]

    def picture(item, proto_ident, warn_where):
        k = len(images) + 1
        images.append(dict(item, k=k, where=warn_where))
        out = [para(PIC_HOLDER.format(k), proto_ident or pproto, True)]
        if item.get("alt") and cap_proto:
            cap_tag = "" if cfg.get("caption") else TAG["caption"]
            out.append(para(cap_tag + inline(item["alt"]), cap_proto, True))
        return out

    def grid(rows, proto_ident, tag, kind, head=False, where="자료"):
        """표 자리 하나와 그 뒤에 칸마다 한 문단. 후처리(place_grids)가 표로 바꾼다."""
        grids.append({"k": len(grids) + 1, "kind": kind, "where": where, "rows": [[len(c) for c in r] for r in rows], "head": head,
                      "size": [[max([len(re.sub(r"</?u>", "", x)) for x in c] or [0]) for c in r] for r in rows]})
        out = [para(GRID_HOLDER.format(len(grids)), proto_ident, True)]
        for r in rows:
            for c in r:
                out += [para(tag + x, proto_ident, True) for x in c]
        return out

    def table(item, proto_ident, tag, where="자료"):
        return grid([[[inline(c, refs=where != "지문")] for c in r] for r in item["표"]], proto_ident, tag, "표", item["머리"], where)

    def data_box(items, proto_ident):
        """자료 줄 → 상자 자리 + 문단들. 활동지의 '[핵심 개념 1] …' 제목이 있으면 제목 칸·내용 칸으로 나눈다."""
        heads = [i for i, t in enumerate(items) if isinstance(t, str) and SHEET_HEAD_RE.match(t)]
        out, n = [], 0

        first = heads[0] if heads else len(items)
        for t in items[:first]:
            if isinstance(t, dict) and "표" in t:
                out += table(t, proto_ident, TAG["sheet"])
                n += 1
            elif isinstance(t, dict):
                got = picture(t, proto_ident, "자료")
                out += got
                n += len(got)
            else:
                out.append(para(TAG["sheet"] + data_line(t), proto_ident, True))
                n += 1
        if heads:
            rows = []
            for a, b in zip(heads, heads[1:] + [len(items)]):
                m = SHEET_HEAD_RE.match(items[a])
                rest = items[a][m.end():].strip()
                rows.append([[sheet_head(m.group(0).strip()) + (" " + inline(rest, refs=True) if rest else "")]])
                body = []
                for t in items[a + 1:b]:
                    if isinstance(t, dict) and "표" in t:
                        body += [data_line(" / ".join(c for c in r if c)) for r in t["표"]]
                    elif isinstance(t, dict):
                        WARN.append(f"활동지 칸 안의 그림 '{t['img']}'은 넣지 못했습니다. 한글에서 넣어 주세요.")
                    else:
                        body.append(data_line(t))
                rows.append([body or [""]])
            out += grid(rows, proto_ident, TAG["sheet"], "활동지")
            n += 1
        data_counts.append(n)
        return [para(DATA_HOLDER, holder_ident, True)] + out

    if cfg.get("set_head"):
        sh = cfg["set_head"]
        blocks.append(para(set_head_text(sh["raw"], start, e, groups), sh["id"]))
    blocks.extend(frames)
    for pid in cfg["gap_after_head"]:
        blocks.append(para("", pid))
    if pbox:
        blocks.append(para(TEXT_HOLDER, pbox.get("host") or (cfg["after_passage"] or cfg["item_gap"] or [cfg["stem"][0]])[0], True))
    box_from, skip = len(blocks), 0
    for gi, g in enumerate(groups):
        if gi > 0:
            for k in range(max(1, len(cfg["group_gap"]))):
                blocks.append(para("", pproto, True) if pbox else ggap.take(""))
        if g["제목"] and many:
            blocks.append(title.take(esc(g["제목"])))
        for t in g["문단"]:
            if isinstance(t, dict) and "표" in t:
                blocks.extend(table(t, pproto, TAG["sheet"], "지문"))
                skip += sum(map(sum, grids[-1]["rows"]))
            elif isinstance(t, dict):
                blocks.extend(picture(t, pic_proto, "지문"))
            else:
                # [A]·[/A]는 글자로 넘기고, 저장 전에 extract_brackets가 지운 뒤 그 자리에 대괄호를 넣는다
                blocks.append(passage.take(cfg.get("passage_lead", "") + inline(t)))
    TPL["passage_count"] = len(blocks) - box_from - skip      # 표의 칸 문단은 먼저 표 안으로 옮겨진다
    if not cfg["after_passage"] and not cfg.get("guide"):      # 지문과 첫 발문이 붙지 않게
        blocks.append(para("", (cfg["item_gap"] or cfg["option"])[0], True))
    for pid in cfg["after_passage"]:
        blocks.append(para(TAG["after_passage"] if "after_passage" in rs else "", pid))

    make = not bogi        # 양식에 <보기> 견본이 없으면 기본 <보기> 상자를 만들어 넣는다
    blead = lead_of(None, bogi.get("body_proto")) if bogi else "  "
    extra_bogi = []
    sheet_proto = bogi["body_proto"] if bogi else pproto
    for qi, q in enumerate(qs):
        body = stem_text(q)
        stag = TAG["stem"]
        stem = ("⟦번호⟧ " + stag + st.get("lead", "") + body) if st.get("auto") else (
            stag + st.get("num", "{n}. ").replace("{n}", str(start + qi).zfill(st.get("width", 1))) + body)
        blocks.append(stems.take(stem))
        if q.get("자료"):
            blocks.extend(data_box(q["자료"], sheet_proto))
        if q["보기"]:
            lines_b = q["보기"]
            if make or bogi["kind"] == "container":
                if (bogi or {}).get("label_para"):
                    blocks.append(para(bogi["label_para"]["raw"], bogi["label_para"]["id"], True))
                bproto = bogi["body_proto"] if bogi else pproto
                blocks.append(para(BOGI_HOLDER, holder_ident, True))
                n = 0
                for ln in lines_b:
                    if isinstance(ln, dict) and "표" in ln:
                        blocks.extend(table(ln, bproto, TAG["sheet"]))
                        n += 1
                    elif isinstance(ln, dict):
                        blocks.extend(picture(ln, bproto, "<보기>"))
                        n += 1 + (1 if ln.get("alt") and cap_proto else 0)
                    else:
                        blocks.append(para(TAG["bogi"] + blead + inline(ln, refs=True), bproto, True))
                        n += 1
                extra_bogi.append(n)
            else:
                blocks.append(para(bogi["label_raw"], bogi["label_proto"], True))
                bproto, btag = bogi["body_proto"], TAG["bogi"]
                for ln in lines_b:
                    if isinstance(ln, dict) and "표" in ln:
                        blocks.extend(table(ln, bproto, TAG["sheet"], "문단"))
                    elif isinstance(ln, dict):
                        blocks.extend(picture(ln, bproto, "<보기>"))
                    else:
                        blocks.append(para(btag + blead + inline(ln, refs=True), bproto, True))
        for oi, o in enumerate(q["선지"]):
            ot = inline(o, refs=True)
            if cfg.get("mark_colon"):       # 낱말 풀이 선지 'ⓐ: 뜻' → 양식의 'ⓐ　:　　뜻'
                ot = re.sub(r"^([ⓐ-ⓩ㉠-㉭㉮-㉻])\s*[:：]\s*", lambda m: m.group(1) + cfg["mark_colon"], ot)
            mark = cfg.get("option_mark") or ""
            if mark == "auto":
                blocks.append(para("⟦번호⟧ " + TAG["option"] + ot, cfg["option"][0], True))
            else:
                blocks.append(opts.take(cfg.get("option_lead", "") + f"{mark.replace('{n}', str(oi + 1)) if mark else CIRCLED[oi]}{sep}{ot}"))
        for k in range(gap if qi < len(qs) - 1 else 0):
            blocks.append(igap.take(""))
    text = head_t + ("\n\n" if head_t else "") + "\n\n".join(blocks) + "\n\n" + tail_break + tail_t
    return text, extra_bogi, images, grids, data_counts


# ---------------------------------------------------------------- 후처리 (TR 편집 뒤, 한글 저장 전)
def plain(p):
    return "".join(t for t in p.itertext()).strip()


def parent_map(root):
    return {child: parent for parent in root.iter() for child in parent}


def own_text(p):
    """문단 자신의 글(안에 든 표·글상자 글은 빼고)."""
    out = []
    for ch in p.findall("TEXT/CHAR"):
        out.append(ch.text or "")
        for sub in ch:
            out.append(sub.tail or "")
    return "".join(out)


def renumber_shapes(root, element):
    """복제한 개체의 InstId·ZOrder를 문서에서 겹치지 않게 새로 매긴다."""
    shapes = [so for so in root.iter("SHAPEOBJECT")]
    z = max([int(so.get("ZOrder", "0")) for so in shapes if so.get("ZOrder", "0").lstrip("-").isdigit()] or [0])
    inst = max([int(v) for e in root.iter() for k in ("InstId", "InstID") if (v := e.get(k, "")).isdigit()] or [0])
    for so in element.iter("SHAPEOBJECT"):
        z += 1
        inst += 1
        so.set("ZOrder", str(z))
        so.set("InstId", str(inst))
    for sc in element.iter("SHAPECOMPONENT"):
        inst += 1
        sc.set("InstID", str(inst))


def pop_lead_tag(p):
    """문단 맨 앞의 역할 표시 글자를 지우고 역할 이름을 돌려준다."""
    for ch in p.findall("TEXT/CHAR"):
        pieces = [(ch, "text")] + [(sub, "tail") for sub in ch]
        for el, attr in pieces:
            s = getattr(el, attr)
            if not s:
                continue
            if s[0] in TAG_ROLE:
                setattr(el, attr, s[1:])
                if ch.text == "" and not len(ch):
                    for t in p.findall("TEXT"):
                        if ch in list(t):
                            t.remove(ch)
                return TAG_ROLE[s[0]]
            return None
    return None


def charshape_variant(head, style_cs, run_cs):
    """스타일 글자 모양에 원래 글자의 밑줄·굵게·기울임만 옮긴 모양."""
    csl = head.find(".//CHARSHAPELIST")
    base = next((c for c in csl if c.get("Id") == style_cs), None)
    run = next((c for c in csl if c.get("Id") == run_cs), None)
    if base is None or run is None:
        return style_cs
    marks = [c for c in run if c.tag in ("UNDERLINE", "BOLD", "ITALIC", "STRIKEOUT", "SUPERSCRIPT", "SUBSCRIPT")]
    if not marks:
        return style_cs
    new = deepcopy(base)
    for m in marks:
        old = new.find(m.tag)
        if old is not None:
            new.remove(old)
        new.append(deepcopy(m))
    return _head_add(csl, new)


def flush_parashape(head, ps_id):
    """첫 줄 들여쓰기만 뺀 문단 모양."""
    psl = head.find(".//PARASHAPELIST")
    base = next((x for x in psl if x.get("Id") == ps_id), None)
    if base is None or base.find("PARAMARGIN") is None:
        return ps_id
    new = deepcopy(base)
    new.find("PARAMARGIN").set("Indent", "0")
    return _head_add(psl, new)


def centered_parashape(head, ps_id):
    """문단 모양을 가운데 정렬·들여쓰기 없음으로 바꾼 모양(그림·그림 설명용)."""
    psl = head.find(".//PARASHAPELIST")
    base = next((x for x in psl if x.get("Id") == ps_id), None)
    if base is None:
        return ps_id
    new = deepcopy(base)
    new.set("Align", "Center")
    new.set("HeadingType", "None")
    m = new.find("PARAMARGIN")
    if m is not None:
        m.set("Indent", "0")
    return _head_add(psl, new)


def apply_role_style(head, p, st, keep):
    """문단에 한글 스타일의 정의된 모양을 그대로 입힌다. 밑줄·굵게와 keep(기호 글자)은 남긴다."""
    p.set("Style", st["id"])
    if st.get("parashape"):
        p.set("ParaShape", st["parashape"])
    size = Counter()
    for t in p.findall("TEXT"):
        if t.get("CharShape") not in keep:
            size[t.get("CharShape")] += len(plain(t)) + 1
    csl = {c.get("Id"): c for c in head.find(".//CHARSHAPELIST")}
    unmarked = [c for c, _ in size.most_common() if c in csl and csl[c].find("UNDERLINE") is None]
    base = unmarked[0] if unmarked else None
    for t in p.findall("TEXT"):
        cs = t.get("CharShape")
        if cs not in keep:
            t.set("CharShape", st["charshape"] if cs == base else charshape_variant(head, st["charshape"], cs))


def strip_memos(root):
    """메모를 모두 지운다(메모가 달린 본문 글은 남는다)."""
    n = 0
    for parent in list(root.find("BODY").iter()):
        kids = list(parent)
        for i, c in enumerate(kids):
            if c.tag not in ("FIELDBEGIN", "FIELDEND") or c.get("Type") != "Memo":
                continue
            if c.tail and c.tail.strip() and parent.tag == "CHAR":
                left = list(parent)
                k = left.index(c)
                if k:
                    left[k - 1].tail = (left[k - 1].tail or "") + c.tail
                else:
                    parent.text = (parent.text or "") + c.tail
            parent.remove(c)
            n += c.tag == "FIELDBEGIN"
    return n


def top_p(parents, el):
    """본문 바로 아래 문단까지 올라간다."""
    while el is not None and not (el.tag == "P" and parents.get(el) is not None and parents[el].tag == "SECTION"):
        el = parents.get(el)
    return el


def purge_samples(document, source, cfg, template, text):
    """견본 구역(첫 세트머리~마지막 문항)의 문단 가운데 결과 원고에 쓰지 않은 것을 안에 든 표·그림째 지운다."""
    root, info = tr_md.parse_manuscript(template)
    r0, r1 = cfg["region"]
    nodes = list(root.children)
    furn = info.get("furniture_at") or 10 ** 9
    sp = parent_map(source.root)
    order = body_paras(source.root)
    at = {id(p): i for i, p in enumerate(order)}

    def where(n):
        p = top_p(sp, source.ids.get(n.ident)) if n.ident else None
        return at.get(id(p)) if p is not None else None

    inside = [w for n in nodes if r0 <= n.line < min(r1, furn) and (w := where(n)) is not None]
    outside = {w for n in nodes if (n.line < r0 or r1 <= n.line < furn) and (w := where(n)) is not None}
    if not inside:
        return 0
    used, furniture = set(), tr_md.parse_manuscript(text)[1].get("furniture_at")
    main = "\n".join(text.split("\n")[:furniture - 1]) if furniture else text      # 머리말·바탕쪽 글이 매인 문단은 '쓴 문단'으로 치지 않는다
    for ident in re.findall(r"\{#([A-Z]\d{4})\}", main):
        p = top_p(sp, source.ids.get(ident))
        if p is not None and id(p) in at:
            used.add(at[id(p)])
    label = {id(e): k for k, e in source.ids.items()}
    parents, n = parent_map(document.root), 0
    keeper = next((document.ids.get(label.get(id(order[i]))) for i in sorted(used) if i >= min(inside)), None)
    furn_key = lambda e: (e.tag, e.get("ApplyPageType") or e.get("Type"))
    kept = {furn_key(e) for i, p in enumerate(order) if i in used or not min(inside) <= i <= max(inside) or p.find("TEXT/SECDEF") is not None
            for e in p.iter() if e.tag in ("HEADER", "FOOTER")}
    for i in range(min(inside), max(inside) + 1):
        if i in used or i in outside or order[i].find("TEXT/SECDEF") is not None:
            continue
        el = document.ids.get(label.get(id(order[i])))
        if el is not None and el in parents and el in list(parents[el]):
            # 양식의 머리말·꼬리말이 지울 문단에만 매여 있으면 첫 문단으로 옮겨 살린다
            for t in el.findall("TEXT"):
                for f in [x for x in t if x.tag in ("HEADER", "FOOTER") and furn_key(x) not in kept]:
                    if keeper is not None and keeper.find("TEXT") is not None:
                        t.remove(f)
                        keeper.find("TEXT").insert(0, f)
                        kept.add(furn_key(f))
            parents[el].remove(el)
            n += 1
    return n


def drop_page_pictures(root):
    """PDF를 한글로 바꾼 파일은 옛 쪽의 사진이 머리말에 통째로 깔려 있기도 하다. 새 글과 겹치므로 뺀다. 뺀 수를 돌려준다."""
    page = root.find(".//PAGEDEF")
    if page is None:
        return 0
    area, parents, n = int(page.get("Width", "59528")) * int(page.get("Height", "84188")), parent_map(root), 0
    for h in [x for x in root.find("BODY").iter() if x.tag in ("HEADER", "FOOTER")]:
        sizes = [so.find("SIZE") for so in h.iter("SHAPEOBJECT")]
        if any(z is not None and int(z.get("Width", "0")) * int(z.get("Height", "0")) > 0.12 * area for z in sizes):
            parents[h].remove(h)
            n += 1
    heads = [h for h in root.find("BODY").iter("HEADER")]
    if n:
        pass
    elif len(heads) == 1 and TPL.get("page_heads", 0) > 3 and heads[0].find(".//PICTURE") is not None and not "".join(heads[0].itertext()).strip():
        WARN.append("이 양식은 쪽마다 머리말이 그림 한 장으로 되어 있어(쪽 번호도 그림) 모든 쪽에 첫 쪽 머리말이 찍힙니다. 쪽 번호는 한글에서 고치세요.")
    if n:
        WARN.append("이 양식은 PDF를 한글로 바꾼 파일로 보입니다. 머리말에 깔린 옛 쪽 사진은 빼고 만들었습니다. 원래 한글 파일을 양식으로 넣으면 더 정확합니다.")
    return n


def merge_lead(document, cfg):
    """첫 쪽 맨 위 구역 제목('<… 서식>')을 지우고 그 줄에 세트머리를 앉힌다(시험명·단 선 등은 그 문단에 매여 있어 문단은 남긴다)."""
    lead = document.ids.get((cfg.get("guide") or {}).get("lead"))
    head = document.ids.get((cfg.get("set_head") or {}).get("id"))
    parents = parent_map(document.root)
    if lead is None or lead not in parents:
        return
    for t in lead.findall("TEXT"):
        for ch in list(t.findall("CHAR")):
            t.remove(ch)
    if head is None or head not in parents or parents[head] is not parents[lead]:
        return
    sec = list(parents[lead])
    if sec.index(head) != sec.index(lead) + 1:
        return
    for k in ("Style", "ParaShape"):
        lead.set(k, head.get(k))
    for t in head.findall("TEXT"):
        lead.append(t)
    parents[head].remove(head)


def has_object(p):
    return p.find(".//SHAPEOBJECT") is not None


def keep_items_together(root, stems, options):
    """문항 하나(발문·<보기>·선지)가 단·쪽에서 갈라지지 않게 '다음 문단과 함께'를 켠다."""
    head = root.find("HEAD")
    psl = head.find(".//PARASHAPELIST")
    stem_ids, opt_ids, cache = {id(p) for p in stems}, {id(p) for p in options}, {}

    def variant(ps_id, with_next):
        if (ps_id, with_next) not in cache:
            base = next((x for x in psl if x.get("Id") == ps_id), None)
            if base is None:
                return ps_id
            new = deepcopy(base)
            new.set("KeepLines", "true")
            new.set("KeepWithNext", "true" if with_next else "false")
            cache[(ps_id, with_next)] = _head_add(psl, new)
        return cache[(ps_id, with_next)]

    paras, i = body_paras(root), 0
    while i < len(paras):
        if id(paras[i]) not in stem_ids:
            i += 1
            continue
        j = i + 1
        while j < len(paras) and id(paras[j]) not in stem_ids:
            j += 1
        last = max([k for k in range(i, j) if id(paras[k]) in opt_ids or has_object(paras[k])] or [i])
        for k in range(i, last + 1):
            paras[k].set("ParaShape", variant(paras[k].get("ParaShape"), k < last))
        i = j


def clean_colors(root, source, cfg, roles):
    """견본에 칠해 둔 교정용 색·형광·취소선이 새 글에 따라오지 않게 한다. 그 역할의 견본 전체가 그 색이면 디자인으로 보고 둔다."""
    head = root.find("HEAD")
    csl = head.find(".//CHARSHAPELIST")
    shapes = {c.get("Id"): c for c in source.root.find("HEAD").iter("CHARSHAPE")}
    bogi = cfg.get("bogi") or {}
    samples = {"passage": cfg["passage"], "title": cfg["title"], "stem": cfg["stem"], "option": cfg["option"],
               "bogi": [bogi["body_proto"]] if bogi.get("body_proto") else cfg["passage"]}
    cache = {}
    for role, ids in samples.items():
        keep = {}
        for key, none in (("TextColor", "0"), ("ShadeColor", "4294967295")):
            size = Counter()
            for x in ids:
                for t in (source.ids[x].findall("TEXT") if x in source.ids else []):
                    if t.get("CharShape") in shapes and plain(t):
                        size[shapes[t.get("CharShape")].get(key, none)] += len(plain(t))
            top = size.most_common(1)
            keep[key] = top[0][0] if top and top[0][1] >= 0.95 * sum(size.values()) and len(ids) > 1 else none
        for p in roles.get(role, []):
            for t in p.findall("TEXT"):
                cs = t.get("CharShape")
                if (role, cs) not in cache:
                    c = next((x for x in csl if x.get("Id") == cs), None)
                    cache[(role, cs)] = cs
                    if c is not None and (any(c.get(k, v) != v for k, v in keep.items()) or c.find("STRIKEOUT") is not None):
                        new = deepcopy(c)
                        new.attrib.update(keep)
                        for s in new.findall("STRIKEOUT"):
                            new.remove(s)
                        cache[(role, cs)] = _head_add(csl, new)
                t.set("CharShape", cache[(role, cs)])


def clean_markup(root, source):
    """해설지: 새로 쓴 문단에 따라온 교정용 빨강·파랑 글자를 그 문단 스타일의 색으로 되돌린다(스타일이 정한 색은 그대로)."""
    head = root.find("HEAD")
    csl = head.find(".//CHARSHAPELIST")
    shapes = {c.get("Id"): c for c in csl}
    styles = {s.get("Id"): shapes.get(s.get("CharShape")) for s in head.iter("STYLE") if s.get("Type", "Para") == "Para"}
    old = {own_text(p).strip() for p in source.root.find("BODY").iter("P")}
    for p in root.find("BODY").iter("P"):
        if own_text(p).strip() in old:
            continue
        st = styles.get(p.get("Style"))
        base = st.get("TextColor", "0") if st is not None else "0"
        for t in p.findall("TEXT"):
            c = shapes.get(t.get("CharShape"))
            if c is not None and c.get("TextColor") in ("255", "16711680") and c.get("TextColor") != base:
                new = deepcopy(c)
                new.set("TextColor", base)
                t.set("CharShape", _head_add(csl, new))


HANG_RE = re.compile(r"^\s*(?:[ㄱ-ㅎ가-하]\s*[.)]|[가-힣A-Za-z ]{1,8}\s*[:：]|[•·◦○◎□■※▪\-–]|[㉠-㉻ⓐ-ⓩ]\s*[:：]|\d+[.)])")


def tidy_bogi(root, paras):
    """<보기> 견본이 'ㄱ. …' 목록이어서 둘째 줄부터 들여 쓰는 모양이면, 줄글 <보기>는 첫 줄을 들여 쓰는 보통 모양으로 바꾼다."""
    psl = root.find("HEAD").find(".//PARASHAPELIST")
    for p in paras:
        base = next((x for x in psl if x.get("Id") == p.get("ParaShape")), None)
        margin = base.find("PARAMARGIN") if base is not None else None
        if margin is None or int(margin.get("Indent", "0")) >= 0 or HANG_RE.match(own_text(p)):
            continue
        new = deepcopy(base)
        new.find("PARAMARGIN").set("Indent", "0")
        p.set("ParaShape", _head_add(psl, new))
        ch = next((c for c in p.findall("TEXT/CHAR") if c.text), None)
        if ch is not None and not ch.text[0].isspace():
            ch.text = "  " + ch.text


def drop_sections(root):
    """전체 모의고사 양식에서 새 글이 하나도 들어가지 않은 뒤쪽 구역(선택 과목 등)을 통째로 지운다. 역할 표시를 지우기 전에 부른다."""
    body = root.find("BODY")
    secs = body.findall("SECTION")
    used = [i for i, s in enumerate(secs) if any(own_text(p)[:1] in TAG_ROLE for p in s.iter("P"))]
    if not used:
        return 0
    for s in secs[max(used) + 1:]:
        body.remove(s)
    root.find("HEAD").set("SecCnt", str(max(used) + 1))
    return len(secs) - max(used) - 1


def bare(s):
    return re.sub(r"[^0-9A-Za-z가-힣一-龥]", "", re.sub(r"</?u>|\[/?[A-Z]\]", "", s))


def mark_column(cells):
    """표의 마지막 칸들이 선지 번호뿐인가(첫 줄은 제목일 수 있다)."""
    cells = [c.strip() for c in cells]
    return any(c and c in CIRCLED for c in cells) and all(c == "" or c in CIRCLED or i == 0 for i, c in enumerate(cells))


def flat_text(items):
    """줄·표 칸의 글만 차례로."""
    out = []
    for t in items:
        if isinstance(t, str):
            out.append(t)
        elif "표" in t:      # 번호만 든 마지막 칸은 제목 글을 쓰지 않는다(mark_column)
            out += [c for r in t["표"] for c in (r[:-1] if mark_column([x[-1] for x in t["표"]]) else r)]
    return out


def self_check(root, source, cfg, data, start, pdf):
    """저장한 결과를 입력과 맞대 본다: 빠진 글, 남은 견본 글·메모, 쪽 밖으로 넘친 글, 가운데 빈 쪽. 확인한 글 수를 돌려준다."""
    want = []
    for g in data["지문"]:
        want += [(f"지문 {i + 1}문단", t) for i, t in enumerate(flat_text(g["문단"]))]
    for i, q in enumerate(data["문항"]):
        name = f"{start + i}번"
        want.append((name + " 발문", re.sub(r"\[\d점\]\s*$", "", q["발문"])))
        want += [(name + " 자료", LEADER_RE.sub(r"\1", t)) for t in flat_text(q.get("자료", []))]
        want += [(name + " <보기>", t) for t in flat_text(q["보기"])]
        want += [(f"{name} {CIRCLED[k]}", t) for k, t in enumerate(q["선지"])]
    want = [(n, bare(t)) for n, t in want if bare(t)]
    body = root.find("BODY")
    whole = "\n".join(bare(own_text(p)) for p in body.iter("P"))
    lost = [n for n, t in want if t not in whole]
    if lost:
        WARN.append(f"자체 검사: 결과에서 찾지 못한 글이 있습니다 — {', '.join(lost[:6])}" + (" 등" if len(lost) > 6 else ""))
    mine = "".join(t for _, t in want)
    left = 0
    for x in set(cfg["passage"] + cfg["stem"] + cfg["option"]):
        t = re.sub(r"^\d+", "", bare(own_text(source.ids[x]))) if x in source.ids else ""      # '3. …' 번호는 빼고 견준다
        if len(t) >= 20 and t[:24] not in mine and t in whole:
            left += 1
    if left:
        WARN.append(f"자체 검사: 양식의 견본 글이 {left}곳 남아 있습니다. 결과 파일을 살펴봐 주세요.")
    pm = load_pymupdf()
    if pm is not None and Path(pdf).is_file():
        with pm.open(str(pdf)) as doc:
            pages = [bare(p.get_text()) for p in doc]
        printed = "".join(pages)
        hidden = []
        for n, t in want:
            if len(t) < 12:      # 짧은 낱말 선지는 한자·기호가 PDF에서 다른 글자로 읽히기도 한다
                continue
            bits = [t[i:i + 8] for i in range(0, max(1, len(t) - 7), 40)]
            if sum(b not in printed for b in bits) * 2 > len(bits):
                hidden.append(n)
        hidden = [n for n in hidden if n not in lost]
        if hidden:
            WARN.append(f"자체 검사: 쪽 밖으로 넘쳐 보이지 않는 글이 있습니다 — {', '.join(hidden[:6])}" + (" 등" if len(hidden) > 6 else ""))
        wrong = []
        for i, q in enumerate(data["문항"]):      # 찍힌 문항 번호가 맞는지
            t = bare(q["발문"])[:14]
            m = re.search(r"(\d+)" + re.escape(t), printed) if len(t) == 14 and not t[0].isdigit() and printed.count(t) == 1 else None
            if m and not m.group(1).endswith(str(start + i)):
                wrong.append(f"{start + i}번이 {m.group(1)[-2:]}번으로")
        if wrong:
            WARN.append(f"자체 검사: 문항 번호가 다르게 찍혔습니다 — {', '.join(wrong[:4])}" + (" 등" if len(wrong) > 4 else "") + ". 한글에서 번호를 고쳐 주세요.")
        has = [any(t[:10] in pg or t[-10:] in pg for _, t in want if len(t) >= 10) for pg in pages]
        if True in has:
            empty = [i + 1 for i in range(has.index(True), len(has)) if not has[i]]
            if empty:
                WARN.append(f"자체 검사: {', '.join(map(str, empty))}쪽에 새로 넣은 글이 없습니다. 필요 없는 쪽이면 한글에서 지워 주세요.")
    return len(want) - len(lost)


def strip_tags(root, cfg):
    """역할 표시를 지우고 {역할: [문단]}을 돌려준다. 견본 글이 없던 역할은 이름이 맞는 한글 스타일을 입힌다."""
    roles = {}
    fb = (cfg or {}).get("style_fallback") or {}
    rs = (cfg or {}).get("role_style") or {}
    keep = {TPL["alpha"][1:]} if TPL["alpha"] else set()
    keep |= set(re.findall(r"\{\.c(\d+)\}", ((cfg or {}).get("stem_style") or {}).get("points", "")))
    head = root.find("HEAD")
    for p in root.find("BODY").iter("P"):
        role = pop_lead_tag(p)
        if not role:
            continue
        roles.setdefault(role, []).append(p)
        role = "bogi" if role == "sheet" else role      # 활동지 줄은 <보기> 본문과 같은 모양
        if role in rs:
            apply_role_style(head, p, rs[role], keep)
            continue
        st = fb.get(role)
        if role == "title" and not st and not cfg.get("title"):      # 제목 견본도 스타일도 없으면 지문 모양에서 들여쓰기만 뺀다
            p.set("ParaShape", flush_parashape(head, p.get("ParaShape")))
            continue
        if role == "caption" and not st:
            p.set("ParaShape", centered_parashape(head, p.get("ParaShape")))
            continue
        if not st or role in ("passage", "stem", "option"):
            continue
        shapes = Counter(t.get("CharShape") for t in p.findall("TEXT"))
        base = shapes.most_common(1)[0][0] if shapes else None
        p.set("Style", st["id"])
        if st.get("parashape"):
            p.set("ParaShape", st["parashape"])
        if st.get("charshape"):
            for t in p.findall("TEXT"):
                cs = t.get("CharShape")
                t.set("CharShape", st["charshape"] if cs == base else charshape_variant(head, st["charshape"], cs))
    for role in fb:
        if role in roles:
            WARN.append(f"양식에 {ROLE_NAME.get(role, role)} 견본이 없어 한글 스타일 '{fb[role]['name']}'을 입혔습니다.")
    return roles


ROLE_NAME = {"title": "지문 제목((가)·(나))", "bogi": "<보기> 본문", "bogi_label": "<보기> 머리", "caption": "그림 설명",
             "group_gap": "(가)·(나) 사이 빈 줄", "after_passage": "지문 아래 빈 줄"}


def plain_parashape(root, ps_id):
    """문단 모양에서 테두리·안쪽 여백을 뺀 모양(지문 테두리가 <보기> 상자 안팎에 또 그려지지 않게)."""
    head = root.find("HEAD")
    psl = head.find(".//PARASHAPELIST")
    base = next((x for x in psl if x.get("Id") == ps_id), None)
    if base is None:
        return ps_id
    new = deepcopy(base)
    border, margin = new.find("PARABORDER"), new.find("PARAMARGIN")
    if border is None:
        return ps_id
    border.set("BorderFill", _head_add(head.find(".//BORDERFILLLIST"), ET.fromstring(BR_FILLS["none"])))
    border.set("Connect", "false")
    for k in ("Left", "Right", "Prev", "Next"):
        if margin is not None:
            margin.set(k, "0")
    return _head_add(psl, new)


def default_bogi(document, holder, cs):
    """<보기> 견본이 없는 양식에 넣을 기본 상자: 위 가운데에 '<보 기>'가 걸친 3×3 표(평가원 문제지 모양)."""
    import tr_objects
    root = document.root
    head = root.find("HEAD")
    bfl = head.find(".//BORDERFILLLIST")
    side = dict(l="None", r="None", t="None", b="None", sep=0, diag=_DIAG)
    fill = lambda **k: _head_add(bfl, ET.fromstring(_BF.format(**{**side, **k})))
    none, under = fill(), fill(b="Solid")
    left, right, main = fill(l="Solid", t="Solid"), fill(r="Solid", t="Solid"), fill(l="Solid", r="Solid", b="Solid")
    ps = _head_add(head.find(".//PARASHAPELIST"), ET.fromstring(BR_PARA.replace('BorderFill="3"', f'BorderFill="{none}"').replace(
        'LineSpacing="165"', 'LineSpacing="100"')))
    csl = head.find(".//CHARSHAPELIST")
    tiny = deepcopy(next((c for c in csl if c.get("Id") == cs), list(csl)[0]))
    tiny.set("Height", "300")
    tiny = _head_add(csl, tiny)
    width = max(int(tr_objects._available_width(document, holder) or 30000), 8000)
    label = min(5200, width // 3)
    a = (width - label) // 2
    plist = '<PARALIST LineWrap="Break" LinkListID="0" LinkListIDNext="0" TextDirection="0" VertAlign="{}">'

    def cell(row, col, bf, w, h, rs=1, text="", span=1, margin="141"):
        run = f'<TEXT CharShape="{cs}"><CHAR>{text}</CHAR></TEXT>' if text else f'<TEXT CharShape="{tiny}"/>'
        side_m = "850" if span == 3 else ("0" if text else "141")
        return (f'<CELL BorderFill="{bf}" ColAddr="{col}" ColSpan="{span}" Dirty="false" Editable="false" HasMargin="true" Header="false" '
                f'Height="{h}" Protect="false" RowAddr="{row}" RowSpan="{rs}" Width="{w}">'
                f'<CELLMARGIN Bottom="{side_m}" Left="{side_m}" Right="{side_m}" Top="{side_m}"/>{plist.format("Center")}'
                f'<P ParaShape="{ps}" Style="0">{run}</P></PARALIST></CELL>')
    xml = (f'<TABLE BorderFill="{none}" CellSpacing="0" ColCount="3" PageBreak="None" RepeatHeader="false" RowCount="3">'
           '<SHAPEOBJECT InstId="1" Lock="false" NumberingType="Table" ZOrder="1">'
           f'<SIZE Height="3000" HeightRelTo="Absolute" Protect="false" Width="{width}" WidthRelTo="Absolute"/>'
           '<POSITION AffectLSpacing="false" AllowOverlap="false" FlowWithText="true" HoldAnchorAndSO="false" HorzAlign="Left" '
           'HorzOffset="0" HorzRelTo="Para" TreatAsChar="true" VertAlign="Top" VertOffset="0" VertRelTo="Para"/>'
           '<OUTSIDEMARGIN Bottom="566" Left="0" Right="0" Top="0"/></SHAPEOBJECT><INSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/>'
           f'<ROW>{cell(0, 0, under, a, 574)}{cell(0, 1, none, label, 1148, 2, "&lt;보 기&gt;")}{cell(0, 2, under, width - label - a, 574)}</ROW>'
           f'<ROW>{cell(1, 0, left, a, 574)}{cell(1, 2, right, width - label - a, 574)}</ROW>'
           f'<ROW>{cell(2, 0, main, width, 1500, span=3)}</ROW></TABLE>')
    text = ET.Element("TEXT", {"CharShape": cs})
    text.append(ET.fromstring(xml))
    return text


def place_bogi(document, source, cfg, counts):
    """＠보기표＠ 문단마다 양식의 <보기> 표·상자(없으면 기본 상자)를 넣고, 바로 뒤 <보기> 문단들을 그 본문 칸으로 옮긴다."""
    if cfg.get("bogi"):
        return place_box(document.root, source, cfg["bogi"], BOGI_HOLDER, counts, "<보기>")
    made = {"cell": [2, 0], "keep": 0}
    root = document.root
    for p in [p for p in root.find("BODY").iter("P") if own_text(p).strip() == BOGI_HOLDER]:
        p.set("ParaShape", plain_parashape(root, p.get("ParaShape")))
    if not (cfg.get("style_fallback") or {}).get("bogi"):
        parents = parent_map(root)
        for p, n in zip([p for p in root.find("BODY").iter("P") if own_text(p).strip() == BOGI_HOLDER], counts):
            sib = list(parents[p])
            for x in sib[sib.index(p) + 1:sib.index(p) + 1 + n]:
                x.set("ParaShape", plain_parashape(root, x.get("ParaShape")))
    cs = Counter(t.get("CharShape") for x in cfg["passage"][:1] for t in source.ids[x].findall("TEXT")).most_common(1)
    cs = cs[0][0] if cs else "0"
    return place_box(root, source, made, BOGI_HOLDER, counts, "<보기>", lambda holder: default_bogi(document, holder, cs))


# ---------------------------------------------------------------- 자료 상자·표 (평가원 문제지 모양)
# 평가원 문제지 실측: 자료 상자는 1×1 표(실선 0.12mm, 안쪽 여백 좌우 850·위 850·아래 708), ㄱ~ㄹ은 둘째 줄부터 들여 쓰기,
# 활동지는 상자 안에 '제목 칸(회색 바탕, 고딕) / 내용 칸 / 띄움 칸' 표, 줄 끝 번호는 점선 오른쪽 탭.
GRAY = "15724527"
CELL_X, CELL_T, CELL_Y = 510, 340, 200      # 안쪽 표 칸 여백(좌우, 글 칸의 위, 그 밖의 위아래)
BOX_L, BOX_T, BOX_B = 850, 850, 708


def border_fill(root, sides="lrtb", like=None, gray=False):
    """테두리 번호. sides = 선이 있는 변, like = 선 모양(종류·굵기·색)을 따를 BORDERFILL."""
    el = ET.fromstring(_BF.format(sep=0, diag=_DIAG, **{k: "Solid" if k in sides else "None" for k in "lrtb"}))
    model = None
    for k in ("LEFTBORDER", "BOTTOMBORDER", "RIGHTBORDER", "TOPBORDER"):
        b = like.find(k) if like is not None else None
        if b is not None and b.get("Type") not in (None, "None"):
            model = b
            break
    if model is not None:
        for k, tag in zip("lrtb", ("LEFTBORDER", "RIGHTBORDER", "TOPBORDER", "BOTTOMBORDER")):
            if k in sides:
                el.find(tag).attrib.clear()
                el.find(tag).attrib.update(model.attrib)
    if gray:
        el.append(ET.fromstring(f'<FILLBRUSH><WINDOWBRUSH Alpha="0" FaceColor="{GRAY}" HatchColor="0"/></FILLBRUSH>'))
    return _head_add(root.find("HEAD").find(".//BORDERFILLLIST"), el)


def make_table(cols, rows, fill):
    """글자처럼 놓이는 표. cols = 칸 너비, rows = [[(테두리 번호, 문단들, 여백)]]. 줄 높이는 한글이 글에 맞춰 늘린다."""
    t = ET.fromstring(
        f'<TABLE BorderFill="{fill}" CellSpacing="0" ColCount="{len(cols)}" PageBreak="Cell" RepeatHeader="false" RowCount="{len(rows)}">'
        '<SHAPEOBJECT InstId="1" Lock="false" NumberingType="Table" ZOrder="1">'
        f'<SIZE Height="{1000 * len(rows)}" HeightRelTo="Absolute" Protect="false" Width="{sum(cols)}" WidthRelTo="Absolute"/>'
        '<POSITION AffectLSpacing="false" AllowOverlap="false" FlowWithText="true" HoldAnchorAndSO="false" HorzAlign="Left" '
        'HorzOffset="0" HorzRelTo="Para" TreatAsChar="true" VertAlign="Top" VertOffset="0" VertRelTo="Para"/>'
        '<OUTSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/></SHAPEOBJECT><INSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/></TABLE>')
    for r, row in enumerate(rows):
        tr = ET.SubElement(t, "ROW")
        for c, (bf, paras, (mx, mt, mb)) in enumerate(row):
            cell = ET.SubElement(tr, "CELL", {
                "BorderFill": bf, "ColAddr": str(c), "ColSpan": "1", "Dirty": "false", "Editable": "false", "HasMargin": "true",
                "Header": "false", "Height": "282", "Protect": "false", "RowAddr": str(r), "RowSpan": "1", "Width": str(cols[c])})
            ET.SubElement(cell, "CELLMARGIN", {"Bottom": str(mb), "Left": str(mx), "Right": str(mx), "Top": str(mt)})
            pl = ET.SubElement(cell, "PARALIST", {"LineWrap": "Break", "LinkListID": "0", "LinkListIDNext": "0",
                                                  "TextDirection": "0", "VertAlign": "Center"})
            pl.extend(paras)
    return t


def put_object(root, holder, obj, shape=None):
    """자리 문단의 글을 지우고 개체를 앉힌다."""
    cs = next((t.get("CharShape") for t in holder.findall("TEXT")), "0")
    renumber_shapes(root, obj)
    for t in holder.findall("TEXT"):
        holder.remove(t)
    text = ET.SubElement(holder, "TEXT", {"CharShape": cs})
    text.append(obj)
    if shape:
        holder.set("ParaShape", shape)


def em_width(s, cs):
    """글의 어림 너비(HWPUNIT). 앞머리 'ㄱ. '·'갑: ' 만큼 둘째 줄을 들여 쓰는 데 쓴다."""
    h = int(cs.get("Height", "1000"))
    ratio = int(cs.find("RATIO").get("Hangul", "100")) if cs.find("RATIO") is not None else 100
    gap = int(cs.find("CHARSPACING").get("Hangul", "0")) if cs.find("CHARSPACING") is not None else 0
    total = 0
    for ch in s:
        full = 1.0 if ord(ch) > 0x2E80 or ch in "□■○●◦※◈" else (0.33 if ch in ".,:;'·" else 0.5)
        total += h * (full * ratio + gap * min(1, full)) / 100
    return int(total)


LEAD_RE = re.compile(r"^\s*(?:[ㄱ-ㅎ가-하]\s*[.)]|\(\s*[ㄱ-ㅎ가-하\d]\s*\)|\d{1,2}\s*[.)]|[•·◦○◎□■※▪◈￮∙\-–]|[㉠-㉻ⓐ-ⓩ①-⑤]\s*[:：]?|\[[^\]]{1,12}\]|[가-힣A-Za-z][가-힣A-Za-z ]{0,5}\s*[:：])[\s\u3000]*")


def data_shape(root, p, inner, align=None, plain_first=False):
    """자료 문단의 모양: 테두리·여백을 걷고, 앞머리가 있으면 내어 쓰기, 줄 끝 번호가 있으면 점선 오른쪽 탭."""
    head = root.find("HEAD")
    psl = head.find(".//PARASHAPELIST")
    base = next((x for x in psl if x.get("Id") == plain_parashape(root, p.get("ParaShape"))), None)
    if base is None:
        return
    text = own_text(p)
    new = deepcopy(base)
    new.set("HeadingType", "None")
    new.set("Align", align or "Justify")
    for k in ("KeepWithNext", "PageBreakBefore"):
        new.set(k, "false")
    m = new.find("PARAMARGIN")
    for k in ("Left", "Right", "Prev", "Next", "Indent"):
        m.set(k, "0")
    lead = LEAD_RE.match(text)
    if lead and not align and not plain_first:
        run = max(p.findall("TEXT"), key=lambda t: len(plain(t)), default=None)
        cs = next((c for c in head.find(".//CHARSHAPELIST") if run is not None and c.get("Id") == run.get("CharShape")), None)
        if cs is not None:
            m.set("Indent", str(-2 * em_width(lead.group(0).strip() + " ", cs)))      # HWPML 문단 여백은 2배 값
    if any(t.find("CHAR/TAB") is not None or any("\t" in s for c in t.findall("CHAR") for s in c.itertext()) for t in p.findall("TEXT")):
        tabs = head.find(".//TABDEFLIST")
        if tabs is not None:
            new.set("TabDef", _head_add(tabs, ET.fromstring(
                f'<TABDEF AutoTabLeft="false" AutoTabRight="false" Id="0"><TABITEM Leader="Dot" Pos="{2 * inner}" Type="Right"/></TABDEF>')))
    p.set("ParaShape", _head_add(psl, new))


def gothic(root, p):
    """활동지 제목 칸의 글을 고딕으로. 양식에 고딕 글꼴이 있으면 그것을, 없으면 원래 글꼴 그대로(굵게만) 둔다."""
    head = root.find("HEAD")
    csl = head.find(".//CHARSHAPELIST")
    pick = {}
    for face in head.iter("FONTFACE"):
        names = [(f.get("Name", ""), f.get("Id")) for f in face.findall("FONT")]
        for want in ("신명 중고딕", "중고딕", "KoPub돋움", "함초롬돋움", "맑은 고딕", "돋움", "고딕"):
            got = next((i for n, i in names if want in n and "태고딕" not in n and "견고딕" not in n), None)
            if got is not None:
                pick[face.get("Lang")] = got
                break
    if "Hangul" not in pick:
        return
    for t in p.findall("TEXT"):
        base = next((c for c in csl if c.get("Id") == t.get("CharShape")), None)
        if base is None or base.find("FONTID") is None or f"c{t.get('CharShape')}" == TPL["sym"]:
            continue
        new = deepcopy(base)
        for lang, i in pick.items():
            if new.find("FONTID").get(lang) is not None:
                new.find("FONTID").set(lang, i)
        t.set("CharShape", _head_add(csl, new))


def box_cell(source, cfg):
    """상자 모양의 본보기: 양식에 <보기> 머리 없는 자료 상자가 있으면 그것, 없으면 <보기> 표의 본문 칸. (표, 칸)"""
    for info in (cfg.get("data_box"), cfg.get("bogi")):
        el = source.ids.get(info["id"]) if info and info.get("id") else None
        if el is None or el.tag != "TABLE" or info.get("cell") is None:
            continue
        r, c = map(str, info["cell"])
        cell = next((x for x in el.findall("ROW/CELL") if x.get("RowAddr") == r and x.get("ColAddr") == c), None)
        if cell is not None:
            return el, cell
    return None, None


def room(document, holder):
    """그 문단에 놓을 수 있는 개체 너비. HWPML 문단 여백은 2배 값이라 반으로 셈한다."""
    import tr_objects
    area = int(tr_objects._area_width(document, holder) or 30000)
    ps = next((x for x in document.root.find("HEAD").iter("PARASHAPE") if x.get("Id") == holder.get("ParaShape")), None)
    m = ps.find("PARAMARGIN") if ps is not None else None
    side = sum(max(0, int(m.get(k, "0"))) for k in ("Left", "Right")) // 2 if m is not None else 0
    return max(area - side, 4000)


def box_width(document, source, cfg, holder):
    """자료 상자의 너비: 양식 <보기> 표와 같게, 자리보다 넓지 않게."""
    avail = room(document, holder)
    el, _ = box_cell(source, cfg)
    size = el.find("SHAPEOBJECT/SIZE") if el is not None else None
    w = int(size.get("Width", "0")) if size is not None else 0
    return min(w, avail) if w >= avail // 2 else avail


def next_paras(root, holder, n):
    parent = parent_map(root)[holder]
    sib = list(parent)
    i = sib.index(holder)
    got = sib[i + 1:i + 1 + n]
    if len(got) != n or any(x.tag != "P" for x in got):
        raise RuntimeError("자료 문단을 찾지 못했습니다.")
    for x in got:
        parent.remove(x)
    return got


def spread(sizes, total):
    """칸 너비를 글 길이에 맞춰 나눈다. 짧은 칸(8자까지)은 한 줄에 들어갈 만큼을 먼저 준다."""
    least = [min(x, 8) * 1150 + 2 * CELL_X + 200 for x in sizes]
    if sum(least) >= total:
        least = [total * x // sum(least) for x in least]
    rest = total - sum(least)
    weight = [min(max(0, x - 8), 60) for x in sizes]
    weight = weight if sum(weight) else [1] * len(sizes)
    cols = [w + rest * k // sum(weight) for w, k in zip(least, weight)]
    cols[cols.index(max(cols))] += total - sum(cols)
    return cols


def place_grids(document, source, cfg, grids):
    """＠표n＠ 자리마다 표를 만든다. g['where'] = 지문 안이면 단 너비, <보기>·자료 안이면 상자 안쪽 너비에 맞춘다."""
    root, holders = document.root, {}
    for p in root.find("BODY").iter("P"):
        m = re.fullmatch(GRID_HOLDER.replace("{}", r"(\d+)"), own_text(p).strip())
        if m:
            holders[int(m.group(1))] = p
    _, model = box_cell(source, cfg)
    like = next((b for b in root.find("HEAD").iter("BORDERFILL") if model is not None and b.get("Id") == model.get("BorderFill")), None)
    for g in grids:
        holder = holders.get(g["k"])
        if holder is None:
            WARN.append(f"표 {g['k']}의 자리를 찾지 못했습니다.")
            continue
        cells = next_paras(root, holder, sum(n for r in g["rows"] for n in r))
        if g["where"] == "지문":
            shape_holder(root, holder)
            width = room(document, holder) - 60
        elif g["where"] == "문단":      # <보기>가 문단 테두리인 양식: 표를 든 문단에도 테두리를 남긴다
            holder.set("ParaShape", flush_parashape(root.find("HEAD"), holder.get("ParaShape")))
            width = room(document, holder) - 60
        else:      # 이 표가 들어갈 상자(바로 앞의 자료·<보기> 자리)의 안쪽 너비
            sib = list(parent_map(root)[holder])
            owner = next((x for x in reversed(sib[:sib.index(holder)]) if own_text(x).strip() in (DATA_HOLDER, BOGI_HOLDER)), holder)
            width = box_width(document, source, cfg, owner) - 2 * BOX_L - 60
        take = iter(cells)
        if g["kind"] == "활동지":
            head_bf, body_bf = border_fill(root, like=like, gray=True), border_fill(root, like=like)
            gap_bf, rows = border_fill(root, "tb", like), []
            for i, r in enumerate(g["rows"]):
                paras = [next(take) for _ in range(r[0])]
                for p in paras:
                    data_shape(root, p, width - 2 * CELL_X)
                    if i % 2 == 0:
                        gothic(root, p)
                rows.append([(head_bf if i % 2 == 0 else body_bf, paras, (CELL_X, CELL_T if i % 2 else CELL_Y, CELL_Y))])
                if i % 2 and i + 1 < len(g["rows"]):
                    rows.append([(gap_bf, [thin_para(root, paras[0])], (CELL_X, CELL_Y, CELL_Y))])
            obj = make_table([width], rows, body_bf)
        else:
            ncol = len(g["rows"][0])
            # 마지막 칸이 선지 번호뿐이면(판단 결과표) 줄 바깥에 번호만 놓는다
            texts = [[next(take) for _ in range(ncol)] for _ in g["rows"]]
            marks = [own_text(r[-1]).strip() for r in texts]
            outside = ncol > 1 and mark_column(marks)
            sizes = [max(r[c] for r in g["size"]) for c in range(ncol)]
            last = [2400] if outside else []
            cols = spread(sizes[:-1] if outside else sizes, width - sum(last)) + last
            line, top, none = border_fill(root, like=like), border_fill(root, like=like, gray=True), border_fill(root, "")
            rows = []
            for i, r in enumerate(texts):
                row = []
                for c, p in enumerate(r):
                    if outside and c == ncol - 1:
                        bf = none
                        if marks[i] not in CIRCLED:
                            for t in p.findall("TEXT"):
                                p.remove(t)
                            ET.SubElement(p, "TEXT", {"CharShape": "0"})
                    else:
                        bf = top if g["head"] and i == 0 else line
                    short = max(x[c] for x in g["size"][1 if g["head"] else 0:] or g["size"]) <= 8 or (g["head"] and i == 0)
                    data_shape(root, p, cols[c] - 2 * CELL_X, "Center" if short else "Justify")
                    row.append((bf, [p], (CELL_X, CELL_T, CELL_Y)))
                rows.append(row)
            obj = make_table(cols, rows, line)
        if g["where"] != "문단":
            shape_holder(root, holder)
        put_object(root, holder, obj)


def shape_holder(root, holder):
    """표만 든 문단: 들여쓰기·테두리 없이, 줄 간격은 글자 높이만큼."""
    psl = root.find("HEAD").find(".//PARASHAPELIST")
    base = next((x for x in psl if x.get("Id") == plain_parashape(root, holder.get("ParaShape"))), None)
    if base is None:
        return
    new = deepcopy(base)
    new.set("HeadingType", "None")
    m = new.find("PARAMARGIN")
    for k in ("Left", "Right", "Indent"):
        m.set(k, "0")
    holder.set("ParaShape", _head_add(psl, new))


def thin_para(root, like):
    """활동지 제목 칸 사이를 띄우는 아주 낮은 빈 문단."""
    csl = root.find("HEAD").find(".//CHARSHAPELIST")
    cs = next((t.get("CharShape") for t in like.findall("TEXT")), "0")
    tiny = deepcopy(next((c for c in csl if c.get("Id") == cs), list(csl)[0]))
    tiny.set("Height", "300")
    p = ET.Element("P", {"ParaShape": like.get("ParaShape"), "Style": like.get("Style", "0")})
    ET.SubElement(p, "TEXT", {"CharShape": _head_add(csl, tiny)})
    data_shape(root, p, 1000, "Justify")
    return p


def place_data(document, source, cfg, counts):
    """＠자료상자＠ 자리마다 <보기> 머리 없는 상자를 만들고 뒤따르는 자료 문단을 넣는다."""
    root = document.root
    holders = [p for p in root.find("BODY").iter("P") if own_text(p).strip() == DATA_HOLDER]
    el, model = box_cell(source, cfg)
    like = next((b for b in root.find("HEAD").iter("BORDERFILL") if model is not None and b.get("Id") == model.get("BorderFill")), None)
    bf = border_fill(root, like=like)
    for holder, n in zip(holders, counts):
        paras = next_paras(root, holder, n)
        width = box_width(document, source, cfg, holder)
        for p in paras:
            if p.find(".//SHAPEOBJECT") is None and "＠그림" not in own_text(p):
                data_shape(root, p, width - 2 * BOX_L)
        obj = make_table([width], [[(bf, paras, (BOX_L, BOX_T, BOX_B))]], bf)
        out = el.find("SHAPEOBJECT/OUTSIDEMARGIN") if el is not None else None
        obj.find("SHAPEOBJECT/OUTSIDEMARGIN").set("Bottom", out.get("Bottom", "566") if out is not None else "566")
        put_object(root, holder, obj)
    if len(holders) != len(counts):
        WARN.append("자료 상자의 자리를 모두 찾지 못했습니다.")
    return len(holders)


def place_passage(document, source, cfg):
    """지문이 표·상자 안에 든 양식: ＠지문표＠ 자리에 그 상자를 넣고 지문을 옮긴다. 표는 단·쪽을 넘어 이어지게 한다."""
    n = place_box(document.root, source, cfg["passage_box"], TEXT_HOLDER, [TPL.get("passage_count", 0)], "지문")
    for table in document.root.find("BODY").iter("TABLE"):
        so = table.find("SHAPEOBJECT")
        if table.get("_passage"):
            del table.attrib["_passage"]
            table.set("PageBreak", "Cell")
            so.set("TextWrap", "TopAndBottom")
            so.set("TextFlow", "BothSides")
            so.find("POSITION").set("TreatAsChar", "false")
    return n


def place_box(root, source, bogi, holder_text, counts, name, make=None):
    if not counts:
        return 0
    body = root.find("BODY")
    parents = parent_map(root)
    holders = [p for p in body.iter("P") if own_text(p).strip() == holder_text]
    idx = 0
    if make is None:
        src = source.ids.get(bogi["id"])
        sparents = parent_map(source.root)
        src_text = sparents.get(src) if src is not None else None
        if src is None or src_text is None or src_text.tag != "TEXT":
            WARN.append(f"양식의 {name} 상자를 찾지 못해 {name}를 문단으로 넣었습니다.")
            for p in holders:
                parents[p].remove(p)
            return 0
        idx = list(src_text).index(src)
    done = 0
    for holder, n in zip(holders, counts):
        parent = parents.get(holder)
        if parent is None:
            continue
        siblings = list(parent)
        i = siblings.index(holder)
        moved = [s for s in siblings[i + 1:i + 1 + n] if s.tag == "P"]
        if len(moved) != n:
            WARN.append(f"{name} 문단을 찾지 못해 상자에 넣지 못했습니다.")
            continue
        text = make(holder) if make else deepcopy(src_text)
        box = list(text)[idx]
        if name == "지문" and box.tag == "TABLE":
            box.set("_passage", "1")
        for c in list(text):
            if c is not box:
                text.remove(c)
        renumber_shapes(root, box)
        if bogi.get("cell") is not None:
            r, c = bogi["cell"]
            cell = next((x for x in box.findall("ROW/CELL") if x.get("RowAddr") == str(r) and x.get("ColAddr") == str(c)), None)
            plist = cell.find("PARALIST") if cell is not None else None
            if cell is not None and cell.get("RowSpan", "1") == "1":
                cell.set("Height", str(min(int(cell.get("Height", "0")), 2139)))      # 견본 글 길이만큼 늘여 둔 높이를 물려받지 않게
        else:
            lists = [(len(plain(pl)), pl) for pl in box.iter("PARALIST")]
            plist = max(lists, key=lambda x: x[0])[1] if lists else None
        if plist is None:
            WARN.append(f"{name} 상자의 본문 칸을 찾지 못했습니다.")
            continue
        old = list(plist)
        keep = old[:bogi.get("keep", 0)]
        coldef = None
        if old and not keep:
            t0 = old[0].find("TEXT")
            if t0 is not None and t0.find("COLDEF") is not None:
                coldef = deepcopy(t0.find("COLDEF"))
        for p in old[len(keep):]:
            plist.remove(p)
        for p in moved:
            parent.remove(p)
            plist.append(p)
        if coldef is not None:
            t0 = moved[0].find("TEXT")
            if t0 is not None and t0.find("COLDEF") is None:
                t0.insert(0, coldef)
        for t in holder.findall("TEXT"):
            holder.remove(t)
        holder.append(text)
        done += 1
    return done


def remove_by_inst(root, inst_ids):
    """양식에만 있던 개체(InstId로 찾음: 견본 지문의 글상자·원래 <보기> 표 등)를 지운다."""
    inst_ids = {x for x in inst_ids if x}
    if not inst_ids:
        return 0
    parents = parent_map(root)
    n = 0
    for el in list(root.find("BODY").iter()):
        so = el.find("SHAPEOBJECT")
        if so is not None and so.get("InstId") in inst_ids and el in parents:
            parents[el].remove(el)
            n += 1
    return n


def image_path(job, name):
    p = Path(name)
    for cand in ([p] if p.is_absolute() else []) + [Path(job) / name, Path(job) / "그림" / name, Path(job) / "파일추출" / name]:
        if cand.is_file():
            return cand
    return None


def insert_pictures(document, images, cfg, source, job, project):
    """＠그림k＠ 문단에 그림을 넣는다. 양식 지문에 그림이 있으면 그 그림의 놓임(글자처럼·정렬·여백)과 너비를 따른다."""
    if not images:
        return 0
    import tr_objects
    proto = None
    if cfg.get("picture"):
        proto = source.ids.get(cfg["picture"]["pic"])
    body = document.root.find("BODY")
    holders = {own_text(p).strip(): p for p in body.iter("P") if own_text(p).strip().startswith("＠그림")}
    n, parents, order = 0, parent_map(document.root), list(body.iter("P"))
    for im in images:
        p = holders.get(PIC_HOLDER.format(im["k"]))
        if p is not None and im["where"] != "지문":      # 상자 안의 그림·그림 설명은 지문 테두리를 물려받지 않는다
            box = parents.get(p)
            while box is not None and box.tag not in ("CELL", "DRAWTEXT", "SECTION"):
                box = parents.get(box)
            if box is not None and box.tag != "SECTION":
                for q in [p] + (order[order.index(p) + 1:][:1] if im.get("alt") else []):
                    q.set("ParaShape", plain_parashape(document.root, q.get("ParaShape")))
        if p is None:
            continue
        path = image_path(job, im["img"])
        if path is None or path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            WARN.append(f"{im['where']}의 그림 파일 '{im['img']}'을 찾지 못했습니다(작업 폴더나 그 안 '그림' 폴더에 PNG·JPG로 두세요). 자리 글만 남겼습니다.")
            for ch in p.findall("TEXT/CHAR"):
                if ch.text and "＠그림" in ch.text:
                    ch.text = f"[그림: {im['img']}]"
            continue
        name = f"그림{im['k']}{path.suffix.lower()}"
        (Path(project) / "assets").mkdir(exist_ok=True)
        shutil.copyfile(path, Path(project) / "assets" / name)
        for t in p.findall("TEXT"):
            for ch in list(t.findall("CHAR")):
                if ch.text and "＠그림" in ch.text:
                    t.remove(ch)
        label = f"N_pic{im['k']}"
        document.register(label, p, "paragraph")
        op = {"target": label, "asset": name, "position": "end"}
        avail = tr_objects._available_width(document, p)
        if proto is not None and proto.find("SHAPEOBJECT/SIZE") is not None:
            w = int(proto.find("SHAPEOBJECT/SIZE").get("Width", "0"))
            if avail:
                w = min(w, avail)
            op["width_mm"] = max(w, 720) * 25.4 / 7200
        else:
            if avail:
                op["width_mm"] = avail * 0.8 * 25.4 / 7200
            p.set("ParaShape", centered_parashape(document.root.find("HEAD"), p.get("ParaShape")))
        try:
            tr_objects._insert_image(document, op)
        except Exception as e:  # 그림 하나가 실패해도 나머지는 만든다
            WARN.append(f"그림 '{im['img']}'을 넣지 못했습니다: {e}")
            continue
        pic = [x for x in p.iter("PICTURE")][-1]
        if proto is not None:
            pso, so = proto.find("SHAPEOBJECT"), pic.find("SHAPEOBJECT")
            for k in ("TextWrap", "TextFlow"):
                if pso.get(k):
                    so.set(k, pso.get(k))
            for tag in ("POSITION", "OUTSIDEMARGIN"):
                src_el, dst_el = pso.find(tag), so.find(tag)
                if src_el is not None and dst_el is not None:
                    dst_el.attrib.update(src_el.attrib)
            ls = proto.find("SHAPECOMPONENT/LINESHAPE") if proto.find("SHAPECOMPONENT/LINESHAPE") is not None else proto.find("LINESHAPE")
            comp = pic.find("SHAPECOMPONENT")
            if ls is not None and pic.find("LINESHAPE") is None and comp is not None:
                pic.insert(list(pic).index(comp) + 1, deepcopy(ls))
        n += 1
    return n


def set_number_start(root, start, stems=()):
    """문항 발문(자동 번호 문단)의 번호가 start부터 시작해 끝까지 이어지게 한다.
    양식의 견본 세트가 4번부터 시작하거나 세트마다 번호 목록이 다르면 그대로 두었을 때 번호가 어긋난다."""
    body, head = root.find("BODY"), root.find("HEAD")
    shapes = {x.get("Id"): x for x in head.iter("PARASHAPE")}
    auto = [p for p in stems if shapes.get(p.get("ParaShape")) is not None and shapes[p.get("ParaShape")].get("HeadingType") == "Number"]
    if auto:      # 발문은 모두 첫 발문과 같은 번호 목록·단계로
        first = shapes[auto[0].get("ParaShape")]
        want = (first.get("Heading"), first.get("Level"))
        for p in auto[1:]:
            ps = shapes[p.get("ParaShape")]
            if (ps.get("Heading"), ps.get("Level")) != want:
                new = deepcopy(ps)
                new.set("Heading", want[0])
                new.set("Level", want[1])
                p.set("ParaShape", _head_add(head.find(".//PARASHAPELIST"), new))
        numbering_ids = {want[0]}
    else:
        used = {p.get("ParaShape") for p in body.iter("P")}
        numbering_ids = {x.get("Heading") for i, x in shapes.items() if i in used and x.get("HeadingType") == "Number"}
    level = str(int(want[1] or 0) + 1) if auto else "1"
    changed = False
    for nb in head.iter("NUMBERING"):
        if nb.get("Id") in numbering_ids:
            nb.set("Start", str(start))
            for ph in nb.findall("PARAHEAD"):
                if ph.get("Level") == level:
                    ph.set("Start", str(start))
            changed = True
    if not changed and start != 1:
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


# ---------------------------------------------------------------- 네모 표지 ▣<구절>
def apply_boxes(root):
    """⦃구절⦄ → 구절에 글자 테두리(평가원 시험지처럼 검은 실선 0.1mm). 글꼴·밑줄 등 나머지 글자 모양은 그대로. 넣은 곳 수를 돌려준다."""
    head, count, made = root.find("HEAD"), 0, {}
    csl = head.find(".//CHARSHAPELIST")

    def boxed(cs):
        if cs not in made:
            base = next((c for c in csl if c.get("Id") == cs), None)
            if base is None:
                return cs
            fill = _BF.format(sep=0, l="Solid", r="Solid", t="Solid", b="Solid", diag="").replace("0.12mm", "0.1mm")
            new = deepcopy(base)
            new.set("BorderFillId", _head_add(head.find(".//BORDERFILLLIST"), ET.fromstring(fill)))
            sp = new.find("CHARSPACING")
            for k, v in (sp.attrib.items() if sp is not None else ()):      # 좁은 자간이면 끝 글자가 오른쪽 선에 닿는다
                if v.lstrip("-").isdigit() and int(v) < 0:
                    sp.set(k, "0")
            made[cs] = _head_add(csl, new)
        return made[cs]

    for p in root.find("BODY").iter("P"):
        if not any("⦃" in s for t in p.findall("TEXT") for c in t.findall("CHAR") for s in c.itertext()):
            continue
        on = False
        for text in list(p.findall("TEXT")):
            if not on and not any("⦃" in s for c in text.findall("CHAR") for s in c.itertext()):
                continue
            out = []

            def run():      # 지금 상태(네모 안/밖)의 새 글자 묶음
                t = ET.Element("TEXT", dict(text.attrib))
                if on:
                    t.set("CharShape", boxed(text.get("CharShape")))
                out.append(t)
                return t

            cur = run()
            for child in list(text):
                if child.tag != "CHAR":
                    cur.append(child)
                    continue
                pieces = [child.text or ""]
                for sub in list(child):
                    tail, sub.tail = sub.tail or "", None
                    pieces += [sub, tail]
                ch = None
                for x in pieces:
                    for bit in (re.split("([⦃⦄])", x) if isinstance(x, str) else [x]):
                        if isinstance(bit, str) and bit in ("⦃", "⦄"):
                            on = bit == "⦃"
                            count += on
                            cur, ch = run(), None
                            continue
                        if isinstance(bit, str) and not bit:
                            continue
                        if ch is None:
                            ch = ET.SubElement(cur, "CHAR", dict(child.attrib))
                        if not isinstance(bit, str):
                            ch.append(bit)
                        elif len(ch):
                            ch[-1].tail = (ch[-1].tail or "") + bit
                        else:
                            ch.text = (ch.text or "") + bit
            at = list(p).index(text)
            p.remove(text)
            for k, t in enumerate([t for t in out if len(t)]):
                p.insert(at + k, t)
    return count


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


def _same_def(a, b, top=True):
    """번호(Id)만 빼고 같은 정의인가."""
    if a.tag != b.tag or len(a) != len(b) or (a.text or "").strip() != (b.text or "").strip():
        return False
    x, y = a.attrib, b.attrib
    if top:
        x, y = ({k: v for k, v in e.items() if k != "Id"} for e in (x, y))
    return x == y and all(_same_def(p, q, False) for p, q in zip(a, b))


def _head_add(lst, el):
    """같은 정의가 있으면 그 번호를, 없으면 새 번호로 붙여 넣은 번호를 돌려준다."""
    for old in lst:
        if _same_def(old, el):
            return old.get("Id")
    new_id = str(max([int(e.get("Id")) for e in lst] or [0]) + 1)
    el.set("Id", new_id)
    lst.append(el)
    lst.set("Count", str(len(list(lst))))
    return new_id


def ensure_bracket_head(root, passage_p=None):
    head = root.find("HEAD")
    bfl, csl, psl = (head.find(".//" + n) for n in ("BORDERFILLLIST", "CHARSHAPELIST", "PARASHAPELIST"))
    ids = {k: _head_add(bfl, ET.fromstring(v)) for k, v in BR_FILLS.items()}
    ids["ps"] = _head_add(psl, ET.fromstring(BR_PARA.replace('BorderFill="3"', f'BorderFill="{ids["none"]}"')))      # 3번이 '선 없음'이 아닌 양식도 있다
    # 지문 글자 모양 → 1pt 빈 칸용
    base_id = None
    if passage_p is not None:
        shapes = Counter(t.get("CharShape") for t in passage_p.findall("TEXT"))
        base_id = shapes.most_common(1)[0][0] if shapes else None
    base = next((c for c in csl if c.get("Id") == base_id), None)
    if base is None:
        base = next((c for c in csl if c.get("Id") == "4"), list(csl)[0])
    tiny = deepcopy(base)
    tiny.set("Height", "100")
    ids["tiny"] = _head_add(csl, tiny)
    # [A] 글자: 양식에 '…대괄호' 스타일이 있으면 그 스타일(OMEGA: '기호 볼드_대괄호'), 없으면 지문 글자를 굵게
    sym = next((s for s in head.iter("STYLE") if "대괄호" in s.get("Name", "") and s.get("CharShape")), None)
    if sym is not None:
        ids["label_cs"], ids["label_st"] = sym.get("CharShape"), sym.get("Id")
    else:
        bold = deepcopy(base)
        if bold.find("BOLD") is None:
            bold.append(ET.Element("BOLD"))
        ids["label_cs"], ids["label_st"] = _head_add(csl, bold), "0"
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


def extract_brackets(root, passage_ps):
    """지문 문단의 [A]…[/A] 표지를 지우고 구간 목록을 돌려준다.
    구간 = {label, ps: 시작 문단 순번, os: 시작 글자 위치, pe, oe: 끝 문단·위치(그 글자 앞까지)}"""
    paras = body_paras(root)
    wanted = set(id(p) for p in passage_ps)
    spans, opened = [], {}
    for i, p in enumerate(paras):
        if id(p) not in wanted:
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


SPEAKER_RE = re.compile(r"^\s*[가-힣A-Za-z][가-힣A-Za-z ]{0,9}\s*\d{0,2}\s*[:：]\s")


def bracket_side(table, fills):
    """양식의 [A] 표가 왼쪽용('[' 모양)인지 오른쪽용(']' 모양)인지: 가로선이 있는 칸이 글 쪽이다."""
    n = int(table.get("ColCount") or 0)
    for row in table.findall("ROW"):
        for c in row.findall("CELL"):
            bf = fills.get(c.get("BorderFill"))
            lines = [bf.find(k) for k in ("TOPBORDER", "BOTTOMBORDER")] if bf is not None else []
            on = [e for e in lines if e is not None and e.get("Type", "None") != "None"]
            col = int(c.get("ColAddr", "0"))
            if n > 1 and on and int(c.get("ColSpan", "1")) == 1 and col in (0, n - 1):
                return "right" if col == 0 else "left"
    return None


def bracket_protos(source, cfg):
    """양식에 있는 [A] 표 가운데 왼쪽용·오른쪽용 견본 하나씩. 견본 세트의 것을 먼저 쓴다."""
    fills = {b.get("Id"): b for b in source.root.iter("BORDERFILL")}
    own = source.ids.get((cfg.get("bracket") or {}).get("id"))
    out = {}
    for t in ([own] if own is not None else []) + list(source.root.iter("TABLE")):
        if t.tag != "TABLE" or t.find("SHAPEOBJECT") is None or t.find(".//CELL//TABLE") is not None:
            continue
        if not any(re.fullmatch(r"\s*\[\s*[A-Z]\s*\]\s*", "".join(x.text or "" for x in c.iter("CHAR"))) for c in t.iter("CELL")):
            if t is not own:
                continue
        side = bracket_side(t, fills)
        if side:
            out.setdefault(side, t)
    return out


def span_side(paras, s):
    """평가원 시험지처럼 줄글은 왼쪽, 대화('학생 1 : …')는 오른쪽."""
    texts = [t for t in (tr_core.Document.plain_text(p) for p in paras[s["ps"]:s["pe"] + 1]) if t.strip()]
    return "right" if texts and all(SPEAKER_RE.match(t) for t in texts) else "left"


def bracket_from_template(proto, label, v, h, wrap, inst, z):
    """양식에 있던 [A] 괄호 표를 복제해 높이·위치·글자만 바꾼다(가운데 글자 줄 높이는 그대로, 나머지 줄이 나눠 가짐)."""
    t = deepcopy(proto)
    so = t.find("SHAPEOBJECT")
    so.set("InstId", str(inst))
    so.set("ZOrder", str(z))
    so.set("TextWrap", wrap)
    size, pos = so.find("SIZE"), so.find("POSITION")
    h = int(h)
    if size is not None:
        size.set("Height", str(h))
    if pos is not None:
        pos.set("VertOffset", str(int(v)))
        pos.set("VertRelTo", "Para")
        pos.set("TreatAsChar", "false")
    rows = t.findall("ROW")
    lab = [r for r in rows if any(re.fullmatch(r"\s*\[?\s*[A-Z]\s*\]?\s*", plain(c) or "-") for c in r.findall("CELL"))]
    others = [r for r in rows if r not in lab]
    height = lambda r: max([int(c.get("Height", "0")) for c in r.findall("CELL")] or [0])
    fixed = sum(height(r) for r in lab)
    oh = [height(r) or 1 for r in others]
    rest, tot = max(h - fixed, 100 * max(1, len(others))), sum(oh) or 1
    for r, hh in zip(others, oh):
        for c in r.findall("CELL"):
            c.set("Height", str(int(rest * hh / tot)))
    for c in t.iter("CHAR"):
        if c.text and re.fullmatch(r"\s*\[?\s*[A-Z]\s*\]?\s*", c.text):
            c.text = re.sub(r"[A-Z]", label, c.text)
    return t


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
            text = ET.SubElement(paras[s["ps"]], "TEXT", {"CharShape": ids["tiny"]})
        proto = (ids.get("protos") or {}).get(s.get("side", "left"))
        if proto is not None:
            text.insert(0, bracket_from_template(proto, s["label"], prm["v"], prm["h"], prm["wrap"], inst, z))
        else:
            text.insert(0, bracket_table(s["label"], prm["v"], prm["h"], prm["wrap"], ids, inst, z))
    return root


def load_pymupdf():
    """PDF 줄 위치를 재는 PyMuPDF. TR이 쓰는 tr_lib(업무용\\tr_lib)에서 찾는다."""
    for folder in (ENGINE / "tr_lib", HERE.parent / "tr_lib"):
        if folder.is_dir() and str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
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
    strip_memos(root)      # 양식의 메모는 결과에 남기지 않는다(복제한 <보기>·[A] 표에 딸려 온 것까지)
    hml, staged = tmp / f"edited{tag}.xml", tmp / f"result{tag}.hwp"
    pdf, verify = tmp / f"preview{tag}.pdf", tmp / f"verify{tag}.xml"
    ET.ElementTree(root).write(hml, encoding="utf-8", xml_declaration=True)
    tr_core.hancom("build", hml, staged, pdf, verify)
    return root, (staged, pdf, verify)


def update_footer_totals(root, pages):
    """쪽번호와 전체 쪽수가 든 대각선 1칸 꼬리말 표의 숫자를 갱신한다."""
    diagonals = {fill.get("Id") for fill in root.findall("./HEAD/MAPPINGTABLE/BORDERFILLLIST/BORDERFILL")
                 if fill.get("Slash", "0") != "0" or fill.get("BackSlash", "0") != "0"}
    changed = False
    for footer in root.iter("FOOTER"):
        for table in footer.iter("TABLE"):
            cells = list(table.iter("CELL"))
            if len(cells) != 1 or cells[0].get("BorderFill") not in diagonals:
                continue
            paras = cells[0].findall("./PARALIST/P")
            if len(paras) != 2 or paras[0].find(".//AUTONUM[@NumberType='Page']") is None:
                continue
            digits = [c for c in paras[1].findall("./TEXT/CHAR") if c.text and c.text.strip()]
            if len(digits) != 1 or not re.fullmatch(r"[0-9]+", digits[0].text.strip()):
                continue
            value = digits[0].text
            if value.strip() != str(pages):
                digits[0].text = value.replace(value.strip(), str(pages))
                changed = True
    return changed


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


def template_dir(name, kind="q"):
    """기본 양식(원본 폴더에만 있음) 또는 넣은 양식의 폴더"""
    tpl = load_tpl_module()
    builtin = tpl.HS_BUILTIN if kind == "hs" else tpl.BUILTIN
    name = (name or "").strip() or builtin
    d = tpl.template_path(name, kind)
    if d is None:
        raise RuntimeError(("해설지" if kind == "hs" else "문제지") + " 양식이 없습니다. [＋ 한글 파일로 양식 추가]로 한글 파일을 넣어 주세요." if name == builtin
                           else f"양식 '{name}'을 찾지 못했습니다. 화면에서 양식을 다시 골라 주세요.")
    return tpl, d


def is_builtin(tpl, folder):
    return getattr(tpl, "BUILTIN", None) == folder.name and folder.parent == tpl.TEMPLATES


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
    raw = src.read_text(encoding="utf-8-sig")
    data = parse_md(raw)
    if not data["지문"]:
        raise RuntimeError("지문을 읽지 못했습니다.")
    if not data["문항"]:
        raise RuntimeError("문항이 아직 없습니다. 문항 제작까지 끝난 뒤 추출해 주세요.")
    if not final:
        WARN.append("최종 승인 전의 지문·문항(지문과문항.md)으로 만들었습니다.")
    problem = count_problem(raw, data)
    if problem:
        WARN.append(problem)
    for i, q in enumerate(data["문항"]):
        if q.get("글속선지"):
            if len(q["글속선지"]) != 5:
                WARN.append(f"{a.start + i}번은 자료 글 속의 선지 번호가 {q['글속선지']}뿐입니다.")
        elif len(q["선지"]) != 5:
            WARN.append(f"{a.start + i}번 선지가 {len(q['선지'])}개입니다.")

    status("running", "양식 읽는 중")
    tplmod, tdir = template_dir(getattr(a, "template", ""))
    cfg = tplmod.load_config(tdir)
    variants = cfg.get("variants") or {}
    if variants:        # 영역별 견본 모음: 지문 형태(한 지문 / (가)·(나))에 맞는 견본 세트를 쓴다
        cfg = {**cfg, **(variants.get("multi" if len(data["지문"]) > 1 else "single") or {})}
    guide = cfg.get("guide") or {}
    TPL["cfg"] = cfg
    wave = re.search(r"\d(?:\]?\{[^}]*\}|[\s\[\]\\])*([∼～])", (cfg.get("set_head") or {}).get("raw", ""))      # 세트머리 '[1∼4]'가 쓰는 물결표
    TPL["alpha"], TPL["tilde"] = guide.get("alpha", ""), "∼" if guide.get("tilde") else (wave.group(1) if wave else "")
    TPL["sym"] = (cfg.get("stem_style") or {}).get("symbol", "") or TPL["alpha"]
    gap = a.gap if a.gap is not None and a.gap >= 0 else cfg.get("item_gap_default", 2)

    with tempfile.TemporaryDirectory(prefix="dokseo-hwp-") as tmp:
        tmp = Path(tmp)
        project = tmp / "양식"
        shutil.copytree(tdir, project, ignore=shutil.ignore_patterns("원본보기.pdf", "*.log"))
        xml = project / ".tr" / "source.xml"
        source = tr_core.Document.read(xml, project)
        TPL["src"] = source
        TPL["fixed"] = fixed_paras(source, cfg)
        TPL["page_heads"] = sum(1 for _ in source.root.iter("HEADER"))

        status("running", "양식 원고 만드는 중")
        template = (project / ".tr" / "manuscript.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        text, extra, images, grids, boxes = build_generic(data, template, cfg, a.start, a.cover, gap, job)
        (out_dir / "원고.md").write_text(text, encoding="utf-8", newline="\n")

        status("running", "TR 편집 명령 만드는 중")
        request, report = compile_for_project(project, text, allow_large_delete=True)
        if not report.complete:
            raise RuntimeError("양식 원고의 끝 표시가 없습니다. 한글 파일을 다시 등록해 주세요.")
        operations, _, _ = tr_core.normalize_request(request)
        for op in operations:      # 쪽 나눔을 거는 문단에 원래 단 나눔이 있으면둘을 함께 걸 수 없으므로 쪽 나눔을 남긴다
            if op.get("page_break") is True:
                op["column_break"] = False
            elif op.get("column_break") is True:
                op["page_break"] = False
        document, failures = tr_core.apply_edits(tr_core.Document.read(xml, project), operations, strict=False,
                                                 rebuild=lambda: tr_core.Document.read(xml, project))
        written = set(re.findall(r"\{#([A-Z]\d{4})\}", text))
        for number, _, error in failures:
            m = re.match(r"([A-Z]\d{4})은 앞선 편집에서 삭제", error)
            if m and m.group(1) not in written:      # 이미 지운 상자 안의 견본 문단을 또 지우려던 것 — 문제 아님
                continue
            WARN.append(f"적용 안 된 편집 {number}번째: {error}")

        status("running", "<보기>·그림·스타일·문항 번호 맞추는 중")
        purge_samples(document, source, cfg, template, text)
        drop_page_pictures(document.root)
        drop_sections(document.root)
        for pid in cfg.get("draft") or []:
            if document.ids.get(pid) is not None:
                document.ids[pid].set("ParaShape", plain_parashape(document.root, document.ids[pid].get("ParaShape")))
        strip_memos(document.root)
        roles = strip_tags(document.root, cfg)
        gone = [r.get("inst") for r in cfg.get("removed", [])] + [(cfg.get("passage_box") or {}).get("inst")]
        if cfg.get("bogi") and cfg["bogi"].get("kind") == "container":
            gone.append(cfg["bogi"].get("inst"))
        if cfg.get("bracket"):
            gone.append(cfg["bracket"].get("inst"))
        remove_by_inst(document.root, gone)
        if not guide:
            clean_colors(document.root, source, cfg, {**roles, "bogi": roles.get("bogi", []) + roles.get("sheet", [])})
            tidy_bogi(document.root, roles.get("bogi", []))
        if grids:
            place_grids(document, source, cfg, grids)
        if cfg.get("passage_box"):
            place_passage(document, source, cfg)
        placed_bogi = place_bogi(document, source, cfg, extra) if extra else 0
        placed_data = place_data(document, source, cfg, boxes) if boxes else 0
        pics = insert_pictures(document, images, cfg, source, job, project)
        if guide:
            merge_lead(document, cfg)
        keep_items_together(document.root, roles.get("stem", []), roles.get("option", []))
        set_number_start(document.root, a.start, roles.get("stem", []))
        apply_char_styles(document.root, learn_char_styles(source.root))
        boxed = apply_boxes(document.root)
        passage_ps = roles.get("passage", [])
        spans = extract_brackets(document.root, passage_ps)
        pm = load_pymupdf() if spans else None
        if spans and pm is None:
            WARN.append("PDF 줄 위치를 잴 PyMuPDF(업무용\\tr_lib)를 찾지 못해 [A] 괄호를 넣지 못했습니다.")
            spans = []
        ids = ensure_bracket_head(document.root, passage_ps[0] if passage_ps else None) if spans else None
        if ids is not None:
            ids["protos"] = bracket_protos(source, cfg)
            for s in spans:
                s["side"] = span_side(body_paras(document.root), s)

        target = unique(out_dir / f"{job_title(job)}_문제지.hwp")
        placed = 0
        if spans:
            root, (staged, pdf, verify), placed = fit_brackets(document.root, spans, ids, tmp, pm)
        else:
            status("running", "한글로 저장하는 중 (한글이 잠시 실행됩니다)")
            root, (staged, pdf, verify) = hangul_build(document.root, tmp, "")
        pages = pdf_pages(pdf)
        if pages and update_footer_totals(root, pages):
            root, (staged, pdf, verify) = hangul_build(root, tmp, "-footer")
            if pdf_pages(pdf) != pages:
                WARN.append("전체 쪽수를 고친 뒤 조판 쪽수가 달라졌습니다. 꼬리말을 확인해 주세요.")
        expected = tr_core.Document(root, project)
        tr_core.check_native(expected, tr_core.Document.read(verify, project))
        tr_core.check_file_format(staged)
        checked = self_check(root, source, cfg, data, a.start, pdf)
        shutil.copyfile(staged, target)
        if pdf.is_file():
            shutil.copyfile(pdf, target.with_suffix(".pdf"))
    pages = pdf_pages(target.with_suffix(".pdf"))
    groups = data["지문"]
    ndata = sum(1 for q in data["문항"] if q.get("자료"))
    nbogi = sum(1 for q in data["문항"] if q["보기"])
    summary = (f"양식 {cfg.get('name') or tdir.name} · 지문 {len(groups)}묶음 {sum(len(g['문단']) for g in groups)}문단 · 문항 {len(data['문항'])}개"
               f"({a.start}~{a.start + len(data['문항']) - 1}번)" + (f" · <보기> {placed_bogi if (cfg.get('bogi') or {}).get('kind') != 'para' else nbogi}개" if nbogi else "")
               + (f" · 자료 상자 {placed_data}개" if ndata else "") + (f" · 그림 {pics}개" if images else "") + (f" · [A] 괄호 {placed}개" if placed else "") + (f" · 네모 {boxed}곳" if boxed else "") + (f" · {pages}쪽" if pages else "")
               + ("" if any(w.startswith("자체 검사") for w in WARN) else f" · 자체 검사 통과(글 {checked}개 모두 확인)"))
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
    ap = argparse.ArgumentParser(description="독서 지문 제작기 → 문제지 양식(OMEGA 또는 넣은 한글 파일) 한글 파일")
    ap.add_argument("--job", required=True, help="작업 폴더(결과\\…)")
    ap.add_argument("--start", type=int, default=1, help="첫 문항 번호")
    ap.add_argument("--cover", default="", help="표지 문구")
    ap.add_argument("--gap", type=int, default=-1, help="문항 사이 빈 줄 수(-1이면 양식대로)")
    ap.add_argument("--template", default="", help="문제지 양식 이름(기본 OMEGA_독서, 사용자 양식은 양식\\사용자\\<이름>)")
    ap.add_argument("--kind", choices=["q", "hs"], default="q", help="q = 문제지, hs = 해설지(해설지추출.py)")
    a = ap.parse_args()
    a.start = max(1, min(99, a.start))
    a.gap = -1 if a.gap < 0 else min(12, a.gap)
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

