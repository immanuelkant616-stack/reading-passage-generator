# -*- coding: utf-8 -*-
"""독서 지문 제작기 → 한글 파일 추출 (내장 TR 엔진 + 문제지 양식).

작업 폴더의 최종_지문과문항.md(없으면 지문과문항.md)를 사용자가 등록한 한글 양식에 채운다.
양식의 어느 문단이 세트머리·지문·지문 아래 반줄·발문·<보기>·선지·문항 사이 빈 줄·그림·[A] 괄호인지는
양식분석.py가 찾아 양식설정.json에 남긴다(견본 글이 없는 역할은 한글 스타일 이름으로).

TR만으로는 안 되던 것을 여기서 마저 한다.
  1. <보기>마다 양식의 <보기> 표·상자를 통째로 복제해 넣는다(합친 칸·문단 테두리 모양 그대로).
  2. 문항 번호가 시작 번호부터 매겨지게 한다(한글 자동 번호의 시작 값).
  3. 밑줄·<보기>·[3점]·[A] 같은 글자에 양식의 글자 스타일('밑줄', '기호')을 다시 입힌다.
  4. 지문의 [A]…[/A] 구간에 대괄호 표를 넣는다. 한글이 찍은 PDF로
     그 구간의 줄 위치를 재서 괄호 높이·위치를 맞추므로 한글이 서너 번 실행된다.
  ' "는 ‘ ’ “ ”로 바꾼다.

사용:
  py -3 파일추출.py --job <작업 폴더> --template 양식이름 [--start 1] [--cover "표지 문구"] [--gap 2]
  py -3 파일추출.py --job <작업 폴더> --kind hs --template 해설지양식이름 [--start 1] [--cover "국어 영역 1회 해설"]   → 해설지 (해설지추출.py)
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

# ---------------------------------------------------------------- 사용자 문제지 양식
# 양식분석.py가 양식 원고에서 문단마다 역할(세트머리·지문·지문 아래 반줄·발문·<보기>·선지·문항 사이 빈 줄·그림·[A] 괄호)을
# 찾아 양식설정.json으로 남긴다. 여기서는 그 역할대로 원래 문단을 차례로 다시 쓰고(#), 모자라면 같은 모양(+)으로 늘린다.
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
BOGI_HOLDER = "＠보기표＠"            # <보기> 표가 들어갈 자리(후처리에서 양식의 <보기> 표·상자로 바뀜)
PIC_HOLDER = "＠그림{}＠"              # 그림이 들어갈 자리(후처리에서 그림으로 바뀜)
# 원고 문단 맨 앞에 붙여 두는 역할 표시(사용자 영역 글자). 한글 저장 전에 지우고, 그 문단에 역할별 스타일을 입힌다
TAG = {"passage": "\ue000", "title": "\ue001", "bogi": "\ue004", "bogi_label": "\ue005", "after_passage": "\ue006",
       "group_gap": "\ue007", "caption": "\ue00a"}
TAG_ROLE = {v: k for k, v in TAG.items()}
WARN = []
TPL = {"cfg": None, "sym": ""}          # 지금 쓰는 양식 설정, 기호 글자 class(예: c15)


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
            out.append(sym_wrap(f"\\[{m.group(5)}\\]"))
        elif refs and m.group(6):
            out.append(f"{sym_wrap('<')}{m.group(6)}{sym_wrap('>')}")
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


def parse_md(raw):
    """독서 지문 제작기 형식: [지문] … [문항] 1. 발문 / <보기> … / ①… / [정답] …
    지문·<보기> 안의 '![설명](파일.png)' 줄은 그림으로 넣는다."""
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
            q["보기"].append(img_item(t) or t)
        elif mode == "선지":
            q["선지"][-1] += " " + t
    return {"지문": groups, "문항": questions}


# ---------------------------------------------------------------- 원고 만들기 (양식설정.json의 역할대로)
def para(text, pid, new=False):
    tag = ("{+%s}" if new else "{#%s}") % pid
    return f"{text} {tag}" if text else tag


class Slots:
    """역할 하나의 원래 문단들. 차례로 다시 쓰고(#), 다 쓰면 첫 문단 모양으로 새로 만든다(+)."""

    def __init__(self, ids, proto=None, tag=""):
        self.ids = [x for x in (ids or []) if x]
        self.proto = proto or (self.ids[0] if self.ids else None)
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


def build_generic(data, mtext, cfg, start, cover, gap, job):
    """(원고 글, <보기> 문단 수 목록, 그림 목록)"""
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
    passage = Slots(cfg["passage"], tag=TAG["passage"])
    pproto = passage.proto
    title = Slots(cfg["title"], cfg["title"][0] if cfg["title"] else pproto, TAG["title"] if "title" in fb else "")
    ggap = Slots(cfg["group_gap"], (cfg["group_gap"] or cfg["after_passage"] or cfg["gap_after_head"] or [pproto])[0],
                 TAG["group_gap"] if "group_gap" in fb else "")
    stems = Slots(cfg["stem"])
    opts = Slots(cfg["option"])
    igap = Slots(cfg["item_gap"], (cfg["item_gap"] or [opts.proto])[0])
    st = cfg.get("stem_style") or {}
    sep = cfg.get("option_sep") or " "
    pic_proto = (cfg.get("picture") or {}).get("para") or pproto
    cap_proto = cfg.get("caption") or pproto

    qs = data["문항"]
    e = start + len(qs) - 1
    groups = data["지문"]
    many = len(groups) > 1
    blocks, images = [], []

    def picture(item, proto_ident, warn_where):
        k = len(images) + 1
        images.append(dict(item, k=k, where=warn_where))
        out = [para(PIC_HOLDER.format(k), proto_ident or pproto, True)]
        if item.get("alt") and cap_proto:
            cap_tag = "" if cfg.get("caption") else TAG["caption"]
            out.append(para(cap_tag + inline(item["alt"]), cap_proto, True))
        return out

    if cfg.get("set_head"):
        sh = cfg["set_head"]
        blocks.append(para(set_head_text(sh["raw"], start, e, groups), sh["id"]))
    blocks.extend(frames)
    for pid in cfg["gap_after_head"]:
        blocks.append(para("", pid))
    for gi, g in enumerate(groups):
        if gi > 0:
            for k in range(max(1, len(cfg["group_gap"]))):
                blocks.append(ggap.take(""))
        if g["제목"] and many:
            blocks.append(title.take(esc(g["제목"])))
        for t in g["문단"]:
            if isinstance(t, dict):
                blocks.extend(picture(t, pic_proto, "지문"))
            else:
                # [A]·[/A]는 글자로 넘기고, 저장 전에 extract_brackets가 지운 뒤 그 자리에 대괄호를 넣는다
                blocks.append(passage.take(inline(t)))
    for pid in cfg["after_passage"]:
        blocks.append(para("", pid))

    bogi = cfg.get("bogi")
    if any(q["보기"] for q in qs) and not bogi:
        WARN.append("양식에 <보기>가 없어 <보기>를 지문 모양 문단으로 넣었습니다. 한글에서 상자를 그려 주세요.")
    blead = lead_of(None, bogi.get("body_proto")) if bogi else ""
    extra_bogi = []
    for qi, q in enumerate(qs):
        body = stem_text(q)
        stem = ("⟦번호⟧ " + st.get("lead", "") + body) if st.get("auto") else (
            st.get("num", "{n}. ").replace("{n}", str(start + qi)) + body)
        blocks.append(stems.take(stem))
        if q["보기"]:
            lines_b = q["보기"]
            if bogi and bogi["kind"] == "container":
                holder_proto = bogi.get("host") or (cfg["item_gap"] or cfg["after_passage"] or [pproto])[0]
                blocks.append(para(BOGI_HOLDER, holder_proto, True))
                n = 0
                for ln in lines_b:
                    if isinstance(ln, dict):
                        blocks.extend(picture(ln, bogi["body_proto"], "<보기>"))
                        n += 1 + (1 if ln.get("alt") and cap_proto else 0)
                    else:
                        blocks.append(para(blead + inline(ln, refs=True), bogi["body_proto"], True))
                        n += 1
                extra_bogi.append(n)
            else:
                if bogi and bogi["kind"] == "para":
                    blocks.append(para(bogi["label_raw"], bogi["label_proto"], True))
                    bproto, btag = bogi["body_proto"], ""
                else:
                    lab_tag = TAG["bogi_label"] if "bogi_label" in fb else ""
                    blocks.append(para(lab_tag + f"{sym_wrap('<')}보　기{sym_wrap('>')}", pproto, True))
                    bproto, btag = pproto, (TAG["bogi"] if "bogi" in fb else "")
                for ln in lines_b:
                    if isinstance(ln, dict):
                        blocks.extend(picture(ln, bproto, "<보기>"))
                    else:
                        blocks.append(para(btag + blead + inline(ln, refs=True), bproto, True))
        for oi, o in enumerate(q["선지"]):
            blocks.append(opts.take(f"{CIRCLED[oi]}{sep}{inline(o, refs=True)}"))
        for k in range(gap if qi < len(qs) - 1 else 0):
            blocks.append(igap.take(""))
    text = head_t + ("\n\n" if head_t else "") + "\n\n".join(blocks) + "\n\n" + tail_break + tail_t
    return text, extra_bogi, images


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


def strip_tags(root, cfg):
    """역할 표시를 지우고 {역할: [문단]}을 돌려준다. 견본 글이 없던 역할은 이름이 맞는 한글 스타일을 입힌다."""
    roles = {}
    fb = (cfg or {}).get("style_fallback") or {}
    head = root.find("HEAD")
    for p in root.find("BODY").iter("P"):
        role = pop_lead_tag(p)
        if not role:
            continue
        roles.setdefault(role, []).append(p)
        st = fb.get(role)
        if role == "caption" and not st:
            p.set("ParaShape", centered_parashape(head, p.get("ParaShape")))
            continue
        if not st or role == "passage":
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


def place_bogi(root, source, cfg, counts):
    """＠보기표＠ 문단마다 양식의 <보기> 표·상자를 복제해 넣고, 바로 뒤 <보기> 문단들을 그 본문 칸으로 옮긴다."""
    if not counts:
        return 0
    bogi = cfg["bogi"]
    src = source.ids.get(bogi["id"])
    sparents = parent_map(source.root)
    src_text = sparents.get(src) if src is not None else None
    if src is None or src_text is None or src_text.tag != "TEXT":
        WARN.append("양식의 <보기> 상자를 찾지 못해 <보기>를 문단으로 넣었습니다.")
        return 0
    body = root.find("BODY")
    parents = parent_map(root)
    holders = [p for p in body.iter("P") if own_text(p).strip() == BOGI_HOLDER]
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
            WARN.append("<보기> 문단을 찾지 못해 상자에 넣지 못했습니다.")
            continue
        text = deepcopy(src_text)
        box = list(text)[idx]
        for c in list(text):
            if c is not box:
                text.remove(c)
        renumber_shapes(root, box)
        if bogi.get("cell") is not None:
            r, c = bogi["cell"]
            cell = next((x for x in box.iter("CELL") if x.get("RowAddr") == str(r) and x.get("ColAddr") == str(c)), None)
            plist = cell.find("PARALIST") if cell is not None else None
        else:
            lists = [(len(plain(pl)), pl) for pl in box.iter("PARALIST")]
            plist = max(lists, key=lambda x: x[0])[1] if lists else None
        if plist is None:
            WARN.append("<보기> 상자의 본문 칸을 찾지 못했습니다.")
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
    n = 0
    for im in images:
        p = holders.get(PIC_HOLDER.format(im["k"]))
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


# ---------------------------------------------------------------- [A] 구간 대괄호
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


def ensure_bracket_head(root, passage_p=None):
    head = root.find("HEAD")
    bfl, csl, psl = (head.find(".//" + n) for n in ("BORDERFILLLIST", "CHARSHAPELIST", "PARASHAPELIST"))
    ids = {k: _head_add(bfl, ET.fromstring(v)) for k, v in BR_FILLS.items()}
    ids["ps"] = _head_add(psl, ET.fromstring(BR_PARA))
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
    # [A] 글자: 양식에 '…대괄호' 스타일이 있으면 그 스타일, 없으면 지문 글자를 굵게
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
        if ids.get("proto") is not None:
            text.insert(0, bracket_from_template(ids["proto"], s["label"], prm["v"], prm["h"], prm["wrap"], inst, z))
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


def template_dir(name, kind="q"):
    tpl = load_tpl_module()
    name = (name or "").strip()
    if not name:
        label = "해설지" if kind == "hs" else "문제지"
        raise RuntimeError(f"{label} 양식을 등록한 뒤 --template 옵션으로 이름을 지정해 주세요.")
    d = tpl.template_path(name, kind)
    if d is None:
        raise RuntimeError(f"양식 '{name}'을 찾지 못했습니다. 화면에서 양식을 다시 골라 주세요.")
    return tpl, d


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

    status("running", "양식 읽는 중")
    tplmod, tdir = template_dir(getattr(a, "template", ""))
    cfg = tplmod.load_config(tdir)
    TPL["cfg"] = cfg
    TPL["sym"] = (cfg.get("stem_style") or {}).get("symbol", "")
    gap = a.gap if a.gap is not None and a.gap >= 0 else cfg.get("item_gap_default", 2)

    with tempfile.TemporaryDirectory(prefix="dokseo-hwp-") as tmp:
        tmp = Path(tmp)
        project = tmp / "양식"
        shutil.copytree(tdir, project, ignore=shutil.ignore_patterns("원본보기.pdf", "*.log"))
        xml = project / ".tr" / "source.xml"
        source = tr_core.Document.read(xml, project)
        TPL["src"] = source

        status("running", "양식 원고 만드는 중")
        template = (project / ".tr" / "manuscript.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        text, extra, images = build_generic(data, template, cfg, a.start, a.cover, gap, job)
        (out_dir / "원고.md").write_text(text, encoding="utf-8", newline="\n")

        status("running", "TR 편집 명령 만드는 중")
        request, report = compile_for_project(project, text, allow_large_delete=True)
        if not report.complete:
            raise RuntimeError("양식 원고의 끝 표시가 없습니다. 한글 파일을 다시 등록해 주세요.")
        operations, _, _ = tr_core.normalize_request(request)
        document, failures = tr_core.apply_edits(tr_core.Document.read(xml, project), operations, strict=False,
                                                 rebuild=lambda: tr_core.Document.read(xml, project))
        for number, _, error in failures:
            WARN.append(f"적용 안 된 편집 {number}번째: {error}")

        status("running", "<보기>·그림·스타일·문항 번호 맞추는 중")
        roles = strip_tags(document.root, cfg)
        gone = [r.get("inst") for r in cfg.get("removed", [])]
        if cfg.get("bogi") and cfg["bogi"].get("kind") == "container":
            gone.append(cfg["bogi"].get("inst"))
        if cfg.get("bracket"):
            gone.append(cfg["bracket"].get("inst"))
        remove_by_inst(document.root, gone)
        placed_bogi = place_bogi(document.root, source, cfg, extra) if extra else 0
        pics = insert_pictures(document, images, cfg, source, job, project)
        set_number_start(document.root, a.start)
        apply_char_styles(document.root, learn_char_styles(source.root))
        passage_ps = roles.get("passage", [])
        spans = extract_brackets(document.root, passage_ps)
        pm = load_pymupdf() if spans else None
        if spans and pm is None:
            WARN.append("PDF 줄 위치를 잴 PyMuPDF(업무용\\tr_lib)를 찾지 못해 [A] 괄호를 넣지 못했습니다.")
            spans = []
        ids = ensure_bracket_head(document.root, passage_ps[0] if passage_ps else None) if spans else None
        if ids is not None and cfg.get("bracket") and cfg["bracket"].get("tag") == "TABLE":
            proto = source.ids.get(cfg["bracket"]["id"])
            ids["proto"] = proto if proto is not None and proto.find("SHAPEOBJECT") is not None else None

        target = unique(out_dir / f"{job_title(job)}_문제지.hwp")
        placed = 0
        if spans:
            root, (staged, pdf, verify), placed = fit_brackets(document.root, spans, ids, tmp, pm)
        else:
            status("running", "한글로 저장하는 중 (한글이 잠시 실행됩니다)")
            root, (staged, pdf, verify) = hangul_build(document.root, tmp, "")
        expected = tr_core.Document(root, project)
        tr_core.check_native(expected, tr_core.Document.read(verify, project))
        tr_core.check_file_format(staged)
        shutil.copyfile(staged, target)
        if pdf.is_file():
            shutil.copyfile(pdf, target.with_suffix(".pdf"))
    pages = pdf_pages(target.with_suffix(".pdf"))
    groups = data["지문"]
    nbogi = sum(1 for q in data["문항"] if q["보기"])
    summary = (f"양식 {cfg.get('name') or tdir.name} · 지문 {len(groups)}묶음 {sum(len(g['문단']) for g in groups)}문단 · 문항 {len(data['문항'])}개"
               f"({a.start}~{a.start + len(data['문항']) - 1}번)" + (f" · <보기> {placed_bogi if cfg.get('bogi') and cfg['bogi'].get('kind') == 'container' else nbogi}개" if nbogi else "")
               + (f" · 그림 {pics}개" if images else "") + (f" · [A] 괄호 {placed}개" if placed else "") + (f" · {pages}쪽" if pages else ""))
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
    ap = argparse.ArgumentParser(description="등록한 양식으로 한글 문제지·해설지 만들기")
    ap.add_argument("--job", required=True, help="작업 폴더(결과\\…)")
    ap.add_argument("--start", type=int, default=1, help="첫 문항 번호")
    ap.add_argument("--cover", default="", help="표지 문구")
    ap.add_argument("--gap", type=int, default=-1, help="문항 사이 빈 줄 수(-1이면 양식대로)")
    ap.add_argument("--template", default="", help="등록한 문제지 또는 해설지 양식 이름(필수)")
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
