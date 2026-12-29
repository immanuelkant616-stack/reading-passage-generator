# -*- coding: utf-8 -*-
"""한글 문제지·해설지 양식 등록·분석 — 어떤 한글 파일이든 '⇩ 파일 추출'의 양식으로 쓰게 한다.

  1. 등록: 한글 파일(.hwp/.hwpx)을 내장 TR 엔진으로 TR 프로젝트(양식\\사용자\\<이름>)로 바꾼다.
  2. 분석: 그 원고에서 문단마다 역할을 찾는다.
       세트머리([1~3] 다음 글을 읽고…) · 지문 제목((가)·(나)) · 지문 문단 · 그림·그림 설명 ·
       지문 아래 빈 줄(반줄) · 발문(자동 번호/글자 번호) · <보기>(표·상자·문단 테두리) · 선지 · 문항 사이 빈 줄 ·
       [A] 괄호 개체.
       영역별 견본을 모아 둔 서식 파일(<화법과 작문 서식> … <독서 서식> …)이면 독서 구역의 견본만 쓰고, 한 지문 세트와
       (가)·(나) 세트를 따로 읽어 둔다. 메모는 규칙으로만 참고한다(결과 파일에서는 파일추출.py가 지운다).
     견본 글이 없는 역할은 한글 '스타일' 이름(지문, 발문, 선지, 보기, 반줄 …)으로 찾는다.
     해설지(--kind hs)는 세트 머리·EBS 연계·지문 해설(틀 표 또는 소제목+본문)·문단별 핵심·문항 머리([정답] ③ 등)·
     출제 의도/문항(보기) 해설/정답 해설/오답 해설 소제목(따로 줄 또는 한 줄에 이어 씀)·선지 해설·상자·내용 표·
     정답표를 찾는다 → 양식\\사용자_해설지\\<이름>.
  3. 결과는 양식설정.json(파일추출.py·해설지추출.py가 읽음)과 화면에 보여 줄 요약.

사용:
  py -3 양식분석.py --add <한글 파일> [--name 이름]   → 양식\\사용자\\<이름>\\ (+ 상태.json)
  py -3 양식분석.py --analyze <양식 폴더>             → 양식설정.json 다시 만들기
  py -3 양식분석.py --list [--kind hs]                → 쓸 수 있는 양식 목록(JSON)
  py -3 양식분석.py --add <한글 파일> --kind hs        → 해설지 양식
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
import time
import traceback
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "TR엔진"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import tr_core  # noqa: E402
import tr_md  # noqa: E402

TEMPLATES = HERE / "양식"
USER_TEMPLATES = TEMPLATES / "사용자"
BUILTIN = "OMEGA_독서"
CONFIG = "양식설정.json"
CONFIG_VERSION = 8
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"

# ---------------------------------------------------------------- 등록 (한글 → TR 프로젝트)
STATE = {"path": None}


def status(state, step="", **kw):
    if not STATE["path"]:
        return
    d = {"state": state, "step": step, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    d.update(kw)
    write_state(STATE["path"], json.dumps(d, ensure_ascii=False, indent=1))


def write_state(path, text):
    """진행 상태 파일 쓰기. 백신·색인이 잠깐 잡고 있으면 몇 번 다시 하고, 끝내 안 되면 직접 덮어쓴다(작업은 멈추지 않음)."""
    tmp = Path(str(path) + ".tmp")
    for i in range(8):
        try:
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            return
        except OSError:
            time.sleep(0.15 * (i + 1))
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError:
        pass


def check_source(path):
    """한글이 읽게 해 주지 않는 파일(배포용·암호)은 까닭을 알려 주고 멈춘다. 보호를 풀지는 않는다."""
    if Path(path).suffix.lower() != ".hwp":
        return
    data = Path(path).read_bytes()
    at = data.find(b"HWP Document File")
    if at < 0 or len(data) < at + 40:
        return
    flags = int.from_bytes(data[at + 36:at + 40], "little")
    if flags & 4:
        raise ValueError("배포용(편집 제한) 문서라 양식으로 쓸 수 없습니다. 편집할 수 있는 원본 한글 파일을 넣어 주세요.")
    if flags & 2:
        raise ValueError("암호가 걸린 문서라 양식으로 쓸 수 없습니다. 암호를 없애고 저장한 파일을 넣어 주세요.")


def export_template(source, project, source_name="", kind="q"):
    """tr_core.export_project와 같되, 양식에 필요 없는 AI용.md·텍스트.md는 만들지 않는다."""
    from tr_manuscript import write_manuscript
    source, project = Path(source).resolve(strict=True), Path(project).resolve()
    if source.suffix.lower() not in (".hwp", ".hwpx"):
        raise ValueError(".hwp 또는 .hwpx 파일만 양식으로 쓸 수 있습니다.")
    check_source(source)
    project.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dokseo-tpl-", dir=project.parent) as temporary:
        staged = Path(temporary) / "project"
        local = staged / tr_core.LOCAL
        local.mkdir(parents=True)
        (staged / "assets").mkdir()
        snapshot = local / f"original{source.suffix.lower()}"
        shutil.copyfile(source, snapshot)
        xml = local / "source.xml"
        with tempfile.TemporaryDirectory(prefix="dokseo-hancom-") as native_path:
            native = Path(native_path)
            engine_input = native / snapshot.name
            shutil.copyfile(snapshot, engine_input)
            tr_core.hancom("export", engine_input, native / "source.xml", native / "preview.pdf")
            shutil.copyfile(native / "source.xml", xml)
            shutil.copyfile(native / "preview.pdf", staged / tr_core.PREVIEW)
        project_id = str(uuid.uuid4())
        tr_core.write_json(local / "project.json", {
            "version": 1, "project_id": project_id, "format": source.suffix.lower(), "source_name": source_name or source.name,
            "snapshot_sha256": tr_core.file_hash(snapshot), "xml_sha256": tr_core.file_hash(xml)})
        write_manuscript(staged, tr_core.Document.read(xml, staged), project_id, source.name)
        # 분석에 실패해도 같은 이름으로 등록한 기존 양식을 보존한다.
        cfg = load_config(staged, kind)
        cfg["name"] = project.name
        (staged / CONFIG).write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        backup = Path(temporary) / "previous"
        if project.exists():
            project.rename(backup)
        try:
            staged.rename(project)
        except OSError:
            if backup.exists():
                backup.rename(project)
            raise
        return cfg


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name).strip(" .")
    return re.sub(r"\s+", " ", name)[:40].rstrip(" .") or "내 양식"


# ---------------------------------------------------------------- 분석 (원고 → 역할)
SET_HEAD_RE = re.compile(r"^\s*\[\s*\d{1,2}\s*[~～∼\-–]\s*\d{1,2}\s*\]")
SET_HEAD_WORDS = re.compile(r"다음 글을 읽고|읽고 물음에 답하시오|물음에 답하시오")
TITLE_RE = re.compile(r"^\s*[\(\[]\s*[가-하]\s*[\)\]]\s*$")
OPTION_RE = re.compile(r"^\s*[①-⑤]")
WS = r"[ \t\xa0\u2000-\u200b\u3000]"
NUM_STEM_RE = re.compile(r"^\s*(?:(?:문제|문항|문|Q)\s*)?\d{1,3}\s*(?:[.．)\]:]|번[.)]?)\s*\S")
ASK_RE = re.compile(r"[?？]|것은|시오|고르|[쓰하]라\b")
ALT_OPTION_RE = re.compile(r"^\s*(?:\(\s*([1-5])\s*\)|([1-5])\s*\))")      # (1) 또는 1) 꼴 선지
BOGI_LABEL_RE = re.compile(r"^\s*(?:[<〈《\[【(]\s*보\s*기\s*\d?\s*[>〉》\]】)]|보\s*기)\s*$")
BOGI_IN_RE = re.compile(r"[<〈《\[【]\s*보\s*기\s*\d?\s*[>〉》\]】]")
BRACKET_LABEL_RE = re.compile(r"^\s*\[?\s*[A-Z]\s*\]?\s*$")
OBJ_TOKEN = re.compile(r"⟦[^⟧]*⟧")
PIC_TOKEN = re.compile(r"⟦(?:그림|사진)\s+([A-Z]\d{4})⟧")
COVER_RE = re.compile(r"\d{4}\s*학년도|모의\s*고사|모의\s*평가|문제지|학력\s*평가")
FRAME_WORDS = re.compile(r"⟦쪽번호⟧|교시|영역|홀수형|짝수형|저작권|문제지|학년도|성명|수험")
FURNITURE = ("머리말", "꼬리말", "바탕쪽", "각주", "미주")

# 스타일 이름으로 역할 찾기 (견본 글이 없는 역할에 쓴다)
STYLE_HINTS = [
    ("set_head", re.compile(r"세트|안내문|다음\s*글|지시문|문두")),
    ("title", re.compile(r"소제목|\(가|가\s*,\s*나|지문\s*제목")),
    ("after_passage", re.compile(r"반\s*줄|지문\s*아래|지문\s*뒤|문항\s*사이|지문\s*끝")),
    ("bogi_label", re.compile(r"보기\s*(제목|머리|표제)|<\s*보")),
    ("bogi", re.compile(r"^\s*보기")),
    ("stem", re.compile(r"발문|문제|문항(?!\s*사이)")),
    ("option", re.compile(r"선지|답지|^①|선택지")),
    ("caption", re.compile(r"그림\s*(설명|제목|캡션)|캡션")),
    ("passage", re.compile(r"^\s*(지문|본문)")),
]


def plain(text):
    try:
        t = tr_md.plain_text(tr_md.parse_inline(text or ""))
    except Exception:
        t = re.sub(r"\{\.[^}]*\}|<[^>]+>|\\", "", text or "")
    return t


def visible(text):
    """개체 표시(⟦그림 …⟧ 등)를 뺀 글."""
    return OBJ_TOKEN.sub("", plain(text)).strip()


def node_plain(node):
    if node.kind == "para":
        return visible(node.text)
    if node.kind == "table":
        return " ".join(visible(c.get("text", "")) for row in (node.rows or []) for c in row if isinstance(c, dict))
    return " ".join(visible(n.text) for n in tr_md.walk_nodes(node) if n.kind == "para")


class Source:
    """양식의 source.xml — 문단 스타일 이름·문단 모양·개체 InstId를 본다."""

    def __init__(self, project):
        self.doc = tr_core.Document.read(Path(project) / tr_core.LOCAL / "source.xml", Path(project))
        self.root = self.doc.root
        head = self.root.find("HEAD")
        self.styles = {s.get("Id"): s for s in head.iter("STYLE")}
        self.parashapes = {p.get("Id"): p for p in head.iter("PARASHAPE")}
        self.charshapes = {c.get("Id"): c for c in head.iter("CHARSHAPE")}
        self.parent = {c: p for p in self.root.iter() for c in p}

    def el(self, ident):
        return self.doc.ids.get(ident) if ident else None

    def label(self, element):
        return self.doc.labels.get(element)

    def style_name(self, ident):
        e = self.el(ident)
        if e is None or e.tag != "P":
            return ""
        s = self.styles.get(e.get("Style"))
        return s.get("Name", "") if s is not None else ""

    def align(self, ident):
        e = self.el(ident)
        ps = self.parashapes.get(e.get("ParaShape")) if e is not None else None
        return ps.get("Align", "") if ps is not None else ""

    def inst(self, ident):
        e = self.el(ident)
        if e is None:
            return None
        so = e.find("SHAPEOBJECT")
        return so.get("InstId") if so is not None else None

    def host_p(self, element):
        """개체를 담은 본문 문단(가장 가까운 P)."""
        e = self.parent.get(element)
        while e is not None and e.tag != "P":
            e = self.parent.get(e)
        return e

    def p_text(self, p):
        return "".join(tr_core.Document.plain_text(p) or "").strip()

    def p_raw(self, ident):
        return "".join(tr_core.Document.plain_text(self.el(ident)) or "")

    def memos(self):
        """메모 글 목록."""
        return [" ".join(self.p_text(p) for p in f.iter("P")).strip()
                for f in self.root.find("BODY").iter("FIELDBEGIN") if f.get("Type") == "Memo"]

    def char_style(self, name):
        """글자 스타일 이름 → 글자 모양 번호."""
        return next((s.get("CharShape") for s in self.styles.values()
                     if s.get("Type") == "Char" and s.get("Name", "").strip() == name and s.get("CharShape")), None)

    def look(self, ident):
        """문단의 (문단 모양, 글자 모양)."""
        e = self.el(ident)
        t = e.find("TEXT") if e is not None else None
        return (e.get("ParaShape") if e is not None else None, t.get("CharShape") if t is not None else None)

    def para_style_ids(self):
        return [(s.get("Id"), s.get("Name", ""), s.get("ParaShape"), s.get("CharShape"))
                for s in self.styles.values() if s.get("Type", "Para") == "Para"]


def container_lists(element):
    """개체 안의 글 목록(PARALIST)들: (PARALIST, 칸 주소 또는 None)."""
    out = []
    if element.tag == "TABLE":      # 칸 안에 또 든 표의 칸은 세지 않는다
        for cell in element.findall("ROW/CELL"):
            pl = cell.find("PARALIST")
            if pl is not None:
                out.append((pl, (int(cell.get("RowAddr", "0")), int(cell.get("ColAddr", "0")))))
    else:
        for pl in element.iter("PARALIST"):
            out.append((pl, None))
    return out


# ── 영역별 견본 모음(서식 파일) ──
SECTION_RE = re.compile(r"^\s*[<〈《【\[]\s*([^<>〈〉《》【】\[\]]{1,24}?)\s*(?:서식|양식|견본)\s*[>〉》】\]]\s*$")
VARIANT_KEYS = ("set_head", "gap_after_head", "title", "passage", "group_gap", "after_passage", "stem", "option",
                "item_gap", "item_gap_default", "picture", "caption", "bogi", "data_box", "stem_style", "option_sep", "styles",
                "style_fallback", "role_style", "mark_colon")


def guide_windows(nodes, kinds):
    """'<독서 서식>' 같은 구역 제목이 있는 서식 파일이면 {제목, 처음 제목 문단, 세트들}. 아니면 None."""
    labels = []
    for i, n in enumerate(nodes):
        m = SECTION_RE.match(visible(n.text)) if n.kind == "para" else None
        if m and not SET_HEAD_RE.match(visible(n.text)):
            labels.append((i, m.group(1).strip()))
    reading = sorted((x for x in labels if "독서" in x[1] or "비문학" in x[1]), key=lambda x: len(x[1]))
    if len(labels) < 2 or not reading:
        return None
    at, name = reading[0]          # '독서+작문'보다 '독서'
    end = next((i for i, _ in labels if i > at), len(nodes))
    heads = [i for i in range(at, end) if kinds[i] == "set_head"]
    sets = [(h, heads[k + 1] if k + 1 < len(heads) else end) for k, h in enumerate(heads)]
    sets = [(a, b) for a, b in sets if any(kinds[i] == "stem" for i in range(a, b))
            and any(kinds[i] == "option" for i in range(a, b))]
    if not sets:
        return None
    first_head = kinds.index("set_head")
    lead = next((nodes[i].ident for i, _ in labels if i < first_head), None)
    return {"section": name, "sets": sets, "lead": lead}


def guide_kinds(src, nodes, kinds):
    """서식 파일은 견본 글이 '지문은 ‘지문’ 스타일 적용.' 같은 안내 글이라, 글이 아니라 스타일 이름으로 역할을 본다."""
    out = list(kinds)
    for i, n in enumerate(nodes):
        if kinds[i] != "text":
            continue
        name = src.style_name(n.ident).strip()
        if re.search(r"^\(?\s*가\s*[,)]", name):
            out[i] = "title"
        elif re.search(r"반\s*줄|지문\s*아래", name):
            out[i] = "after"
        elif name not in ("지문", "본문") or visible(n.text).startswith("※"):
            out[i] = "note"
    return out


def analyze(project):
    """양식 하나의 역할 찾기. 영역별 견본 모음이면 독서 구역의 한 지문 세트·(가)(나) 세트를 variants에 나눠 담는다."""
    cfg = analyze_window(project)
    guide = cfg.pop("_guide", None)
    if not guide:
        return cfg
    variants = {}
    for window in guide["sets"]:
        try:
            v = analyze_window(project, window)
        except ValueError:
            continue
        v.pop("_guide", None)
        variants.setdefault("multi" if v["title"] else "single", v)
    if not variants:
        return cfg
    base = variants.get("multi") or variants["single"]
    base["variants"] = {k: {x: v[x] for x in VARIANT_KEYS if x in v} for k, v in variants.items()}
    colon = next((v["mark_colon"] for v in variants.values() if v.get("mark_colon")), "")
    for v in base["variants"].values():
        v["mark_colon"] = colon
    base["guide"] = dict(base["guide"], section=guide["section"], lead=guide["lead"])
    if not base["bracket"]:
        base["bracket"] = cfg["bracket"]
    return base


NOTE_STYLE_RE = re.compile(r"검토|의견|코멘트|교정")      # 검토본에 끼워 적은 의견 문단(문제지 글이 아님)


def analyze_window(project, window=None):
    """window = 견본으로 쓸 세트의 (처음, 끝) 순번. None이면 문제 영역 전체."""
    project = Path(project)
    src = Source(project)
    text = (project / tr_core.LOCAL / "manuscript.md").read_text(encoding="utf-8-sig")
    lines = text.replace("\r\n", "\n").split("\n")
    root, info = tr_md.parse_manuscript(text)
    furn_at = info.get("furniture_at") or info.get("end_at") or (len(lines) + 1)
    nodes = [n for n in root.children
             if n.line < furn_at and not any(n.label.startswith(f) for f in FURNITURE)]
    warn = []

    def kind(n):
        if n.kind == "para":
            p = visible(n.text)
            if p and NOTE_STYLE_RE.search(src.style_name(n.ident) or ""):
                return "note"
            if not p:
                return "pic" if PIC_TOKEN.search(n.text or "") else ("empty" if not OBJ_TOKEN.search(n.text or "") else "obj")
            if SET_HEAD_RE.match(p) or (SET_HEAD_WORDS.search(p) and len(p) < 90 and not n.prefix):
                return "set_head"
            if TITLE_RE.match(p):
                return "title"
            if OPTION_RE.match(p):
                return "option"
            if alt_options and ALT_OPTION_RE.match(p) and not ASK_RE.search(p):
                return "option"
            if n.prefix == "⟦번호⟧" and n.ident in auto_options:
                return "option"
            if (n.prefix == "⟦번호⟧" and len(p) > 3) or (NUM_STEM_RE.match(p) and ASK_RE.search(p)):
                return "stem"
            if BOGI_LABEL_RE.match(p):
                return "bogi_label"
            return "text"
        return "box"

    alt_options, auto_options = option_forms(src, nodes)
    kinds = [kind(n) for n in nodes]
    # 문제 영역: 첫 세트머리(없으면 첫 지문 글)부터
    first = next((i for i, k in enumerate(kinds) if k == "set_head"), None)
    if first is None:
        stem_i = next((i for i, k in enumerate(kinds) if k == "stem"), None)
        if stem_i is None:
            raise ValueError("양식에서 문항(발문)을 찾지 못했습니다. 발문(1. …?)과 선지(①~⑤)가 있는 문제지를 넣어 주세요.")
        first = stem_i
        while first > 0 and kinds[first - 1] in ("text", "title", "empty", "pic"):
            first -= 1
        while kinds[first] == "empty":
            first += 1
    stem_i = next((i for i, k in enumerate(kinds) if k == "stem"), None)
    if stem_i is not None and stem_i < first and "option" in kinds[stem_i:first]:      # 세트머리 없는 문항이 먼저 나오는 시험지
        first = stem_i
    items = [i for i, k in enumerate(kinds) if k in ("option", "stem")]
    if not items:
        raise ValueError("양식에서 문항(발문·선지)을 찾지 못했습니다. 발문(1. …?)과 선지(①~⑤)가 있는 문제지를 넣어 주세요.")
    last_item = max(items)
    end = last_item + 1
    while end < len(nodes) and (kinds[end] in ("empty", "pic") or (      # 마지막 문항에 딸린 그림·상자까지
            kinds[end] == "box" and not FRAME_WORDS.search(node_plain(nodes[end])) and "확인" not in node_plain(nodes[end]))):
        end += 1

    region_first, region_end = first, end
    guide = guide_windows(nodes, kinds)
    if window:
        kinds = guide_kinds(src, nodes, kinds)
        first, end = window

    cfg = {"version": CONFIG_VERSION, "region": [nodes[region_first].line, nodes[region_end].line if region_end < len(nodes) else furn_at],
           "set_head": None, "frames": [], "gap_after_head": [], "title": [], "passage": [], "group_gap": [],
           "after_passage": [], "stem": [], "option": [], "item_gap": [], "picture": None, "caption": None,
           "bogi": None, "bracket": None, "removed": [], "styles": {}, "warnings": warn}

    # 세트마다 상태 기계로 역할을 나눈다
    set_no, state, pending_empty, first_passage_seen = 0, "head", [], False
    data_nodes = []
    bogi_nodes, item_gaps_by_q, blanks, set_of, big_boxes = [], [], [], {}, []
    for i in range(first, end):
        n, k = nodes[i], kinds[i]
        if k == "set_head":
            set_no += 1
            if set_no == 1:
                cfg["set_head"] = {"id": n.ident, "raw": n.text, "prefix": n.prefix}
            state, pending_empty = "head", []
            continue
        if k == "empty":
            pending_empty.append(n.ident)
            continue
        if k == "note":
            continue
        if k == "after":
            if state == "passage" and not cfg["after_passage"]:
                cfg["after_passage"] = [n.ident]
            pending_empty = []
            continue
        set_of[n.ident] = set_no
        if k == "box" and state in ("head", "passage") and len(node_plain(n)) >= 200:
            big_boxes.append((i, set_no))      # 지문이 든 상자일 수 있다
            continue
        if state == "head" and k == "stem":      # 지문 자리가 빈 줄뿐인 서식
            blanks, pending_empty, state = blanks or list(pending_empty), [], "items"
        if state == "head":
            if k == "box":
                if set_no <= 1 and not first_passage_seen:
                    cfg["frames"].append(i)
                    continue
            if k in ("title", "text", "pic"):
                if set_no <= 1 and not cfg["gap_after_head"]:
                    cfg["gap_after_head"] = list(pending_empty)
                pending_empty, state = [], "passage"
        if state == "passage":
            if k in ("title", "text", "pic", "obj"):
                if pending_empty:
                    if k == "title" and not cfg["group_gap"]:
                        cfg["group_gap"] = list(pending_empty)
                    pending_empty = []
                if k == "title":
                    cfg["title"].append(n.ident)
                elif k == "text":
                    # 그림 바로 뒤 짧은 가운데 글 = 그림 설명
                    prev = nodes[i - 1] if i else None
                    vt = visible(n.text)
                    if prev is not None and kinds[i - 1] == "pic" and len(vt) < 40 and (
                            src.align(n.ident) == "Center" or re.match(r"^\s*[<\[(〈]", vt) or "그림" in vt):
                        cfg["caption"] = cfg["caption"] or n.ident
                    else:
                        cfg["passage"].append(n.ident)
                    first_passage_seen = True
                elif k == "pic":
                    m = PIC_TOKEN.search(n.text)
                    if not cfg["picture"] and m:
                        cfg["picture"] = {"para": n.ident, "pic": m.group(1)}
                    first_passage_seen = True
                continue
            if k == "box":
                t = node_plain(n)
                if BRACKET_LABEL_RE.match(t) and n.kind in ("div", "table") and not cfg["bracket"]:
                    cfg["bracket"] = {"id": n.ident}
                else:
                    cfg["removed"].append(i)
                continue
            if k == "stem":
                if set_no <= 1 and not cfg["after_passage"]:
                    cfg["after_passage"] = list(pending_empty)
                pending_empty, state = [], "items"
        if state == "items":
            if k == "stem":
                if pending_empty:
                    item_gaps_by_q.append(list(pending_empty))
                pending_empty = []
                cfg["stem"].append(n.ident)
            elif k == "option":
                cfg["option"].append(n.ident)
            elif k == "box":
                if n.kind in ("div", "table") and (has_bogi_label(n) or (bogi_nodes and bogi_nodes[-1] is prev_node(nodes, kinds, i)
                                                                         and kinds[nodes.index(bogi_nodes[-1])] == "bogi_label")):
                    bogi_nodes.append(n)
                else:
                    cfg["removed"].append(i)
                    data_nodes.append(n)
            elif k == "bogi_label":
                bogi_nodes.append(n)
            elif k == "text":
                # 발문 뒤 글: 문단 테두리로 만든 <보기> 본문이거나 발문이 두 문단인 경우
                bogi_nodes.append(n)
            elif k in ("pic", "obj"):
                cfg["removed"].append(i)
            continue
        if state == "head" and k in ("box", "obj"):
            cfg["removed"].append(i)
    item_gaps = [x for g in item_gaps_by_q for x in g] + pending_empty
    cfg["item_gap"] = item_gaps
    # 견본의 문항 사이 빈 줄은 단 끝을 채우느라 들쭉날쭉하므로, 가장 짧은 것(최대 2줄)을 기본으로
    cfg["item_gap_default"] = max(1, min([len(g) for g in item_gaps_by_q if g] + [2]))

    if not window:
        pick_samples(src, cfg, nodes, kinds, set_of, set_no, blanks, big_boxes)
        cfg["removed"] += [i for i, _ in big_boxes if nodes[i].ident != (cfg.get("passage_box") or {}).get("id")]

    # <보기>
    cfg["bogi"] = analyze_bogi(src, bogi_nodes, warn)
    cfg["data_box"] = analyze_data_box(src, data_nodes)
    # [A] 괄호 개체
    if cfg["bracket"]:
        e = src.el(cfg["bracket"]["id"])
        cfg["bracket"]["inst"] = src.inst(cfg["bracket"]["id"])
        cfg["bracket"]["tag"] = e.tag if e is not None else ""
    # 지운 개체 (InstId로 저장 직전에 한 번 더 지운다)
    removed = []
    for i in cfg["removed"]:
        n = nodes[i]
        removed.append({"id": n.ident, "kind": n.label or n.kind, "text": node_plain(n)[:30], "inst": src.inst(n.ident)})
    cfg["removed"] = removed
    cfg["frames"] = [{"id": nodes[i].ident, "kind": nodes[i].label or nodes[i].kind, "text": node_plain(nodes[i])[:30]}
                     for i in cfg["frames"]]

    # 표지 문구
    cover_ids, cover_text = [], ""
    for n in tr_md.walk_nodes(root):
        if n.kind == "para" and n.ident and COVER_RE.search(visible(n.text)) and len(visible(n.text)) < 70 \
                and not SET_HEAD_RE.match(visible(n.text)):
            t = visible(n.text)
            if not cover_text:
                cover_text = t
            if t == cover_text:
                cover_ids.append(n.ident)
    cfg["cover"] = {"text": cover_text, "ids": cover_ids}

    # 발문 번호·선지 구분·기호 글자
    cfg["stem_style"] = stem_style(nodes, kinds, first, end, None if window else set(cfg["stem"]))
    cfg["option_sep"] = option_sep(nodes, kinds, first, end, None if window else set(cfg["option"]))
    raws = {n.ident: n.text for n in nodes if n.kind == "para"}
    cfg["option_lead"] = common_lead(raws, cfg["option"])
    cfg["passage_lead"] = common_lead(raws, cfg["passage"]) if not cfg.get("passage_box") else common_lead(
        {x: src.p_raw(x) for x in cfg["passage"]}, cfg["passage"])
    if not window and not guide:
        same = {src.style_name(x) for x in cfg["passage"]}
        early = [i for i in range(region_first) if kinds[i] == "text" and len(visible(nodes[i].text)) >= 80 and src.style_name(nodes[i].ident) in same]
        cfg["draft"] = [nodes[i].ident for i in range(early[0], region_first) if kinds[i] in ("text", "empty")] if early else []
    cfg["option_mark"] = "auto" if set(cfg["option"]) & auto_options else (alt_options or "")

    if window:
        guide_rules(src, cfg, nodes, kinds, first, end)

    # 스타일 이름 (화면 보고용) + 견본이 없는 역할의 스타일
    roles = {"set_head": [cfg["set_head"]["id"]] if cfg["set_head"] else [], "title": cfg["title"],
             "passage": cfg["passage"], "after_passage": cfg["after_passage"], "stem": cfg["stem"],
             "option": cfg["option"], "item_gap": cfg["item_gap"], "group_gap": cfg["group_gap"],
             "caption": [cfg["caption"]] if cfg["caption"] else []}
    if cfg["bogi"]:
        roles["bogi"] = [cfg["bogi"]["body_proto"]] if cfg["bogi"].get("body_proto") else []
    for role, ids in roles.items():
        names = Counter(src.style_name(x) for x in ids if x)
        if names:
            cfg["styles"][role] = names.most_common(1)[0][0]
    cfg["style_fallback"] = style_fallback(src, cfg)
    cfg["memos"] = len(src.memos())
    if window:
        cfg["role_style"] = role_styles(src, cfg)
    elif guide:
        cfg["_guide"] = guide

    # 꼭 있어야 하는 것
    if not cfg["passage"]:
        raise ValueError("양식에서 지문 문단을 찾지 못했습니다. 지문이 들어 있는 문제지를 넣어 주세요.")
    if not cfg["option"]:
        raise ValueError("양식에서 선지(①~⑤)를 찾지 못했습니다.")
    return cfg


def most_common_look(src, ids, para_only=False):
    """같은 모양끼리만 남긴다(가장 흔한 모양, 같으면 먼저 나온 것)."""
    looks = [src.look(x)[:1] if para_only else src.look(x) for x in ids]
    if not looks:
        return []
    best = max(dict.fromkeys(looks), key=looks.count)
    return [x for x, lk in zip(ids, looks) if lk == best]


def guide_rules(src, cfg, nodes, kinds, first, end):
    """서식 파일의 견본 글·메모에 적힌 규칙을 설정으로 옮긴다."""
    cfg["stem"] = most_common_look(src, cfg["stem"], para_only=True)
    cfg["option"] = most_common_look(src, cfg["option"], para_only=True)
    cfg["passage"] = most_common_look(src, cfg["passage"], para_only=True)
    cfg["item_gap"] = most_common_look(src, cfg["item_gap"])
    cfg["removed"] = []
    told = src.memos() + [visible(x.text) for n in nodes[first:end] for x in ([n] if n.kind == "para" else tr_md.walk_nodes(n))
                          if x.kind == "para"]
    raw = " ".join(nodes[i].text for i in range(first, end) if kinds[i] in ("stem", "option", "set_head"))
    # 발문·선지·<보기>의 알파벳과 [A]는 '기호' 글자
    alpha = src.char_style("기호") if any("알파벳" in t and "기호" in t for t in told) else None
    # 번호 범위는 문자표의 물결표(∼)
    tilde = "∼" in raw or any("물결" in t for t in told)
    cfg["guide"] = {"alpha": f"c{alpha}" if alpha else "", "tilde": bool(tilde)}
    # 낱말 풀이 선지 'ⓐ　:　　내용'의 콜론 앞뒤 빈칸
    m = re.search(r"[①-⑤]\s*[ⓐ-ⓩ]([ 　]*:[ 　]*)", " ".join(nodes[i].text for i in range(first, end) if kinds[i] == "option"))
    cfg["mark_colon"] = m.group(1) if m else ""


def role_styles(src, cfg):
    """역할 → 그 문단 스타일의 정의된 모양(견본에서 줄 간격 등을 손댄 것은 따르지 않는다). 발문은 자동 번호 때문에 문단 모양은 견본대로."""
    by_name = {}
    for sid, name, ps, cs in src.para_style_ids():
        by_name.setdefault(name, {"id": sid, "name": name, "parashape": ps, "charshape": cs})
    out = {}
    for role in ("passage", "title", "after_passage", "stem", "option", "bogi"):
        st = by_name.get(cfg["styles"].get(role, ""))
        if st and st["name"] != "바탕글":
            out[role] = dict(st, parashape=None) if role == "stem" else st
    return out


def common_lead(raws, ids):
    """그 역할의 견본 문단들이 글 앞에 똑같이 두는 빈칸·탭."""
    leads = Counter(re.match(WS + "*", plain(raws[x])).group(0) for x in ids if raws.get(x))
    if not leads:
        return ""
    lead, n = leads.most_common(1)[0]
    return lead if n * 10 >= 6 * sum(leads.values()) else ""


def is_dark(src, ident):
    """바탕이 짙은 상자(표지 띠 등)인가. 본문 상자의 본보기로 쓰지 않는다."""
    e = src.el(ident)
    fills = {b.get("Id"): b for b in src.root.find("HEAD").iter("BORDERFILL")}
    for c in [e] + e.findall("ROW/CELL") if e is not None else []:
        b = fills.get(c.get("BorderFill"))
        w = b.find(".//WINDOWBRUSH") if b is not None else None
        v = int(w.get("FaceColor", "4294967295")) if w is not None else 4294967295
        if v <= 0xFFFFFF and (v & 255) + (v >> 8 & 255) + (v >> 16 & 255) < 300:
            return True
    return False


def prev_node(nodes, kinds, i):
    """i 바로 앞의 빈 줄 아닌 것."""
    j = i - 1
    while j >= 0 and kinds[j] == "empty":
        j -= 1
    return nodes[j] if j >= 0 else None


def has_bogi_label(n):
    """상자 안 어느 문단이 '<보기>' 머리이거나 '<보기>'라는 글을 담고 있는가."""
    if BOGI_IN_RE.search(node_plain(n)):
        return True
    if n.kind == "table":
        return any(BOGI_LABEL_RE.match(visible(c.get("text", ""))) for row in (n.rows or []) for c in row if isinstance(c, dict))
    return any(BOGI_LABEL_RE.match(visible(x.text)) for x in tr_md.walk_nodes(n) if x.kind == "para")


def option_forms(src, nodes):
    """①~⑤를 쓰지 않는 선지: ('({n})' 또는 '{n})' 꼴 글자, 자동 번호 선지 문단들)."""
    paras = [n for n in nodes if n.kind == "para" and visible(n.text)]
    if sum(1 for n in paras if OPTION_RE.match(visible(n.text))) >= 3:
        return "", set()
    marks = Counter()
    for n in paras:
        m = ALT_OPTION_RE.match(visible(n.text))
        if m and not ASK_RE.search(visible(n.text)):
            marks["({n})" if m.group(1) else "{n})"] += 1
    if marks and marks.most_common(1)[0][1] >= 4:
        return marks.most_common(1)[0][0], set()
    # 자동 번호: 발문 번호와 다른 번호(또는 수준)를 쓰는 문단이 다섯씩 이어지면 선지
    def head(n):
        ps = src.parashapes.get(src.el(n.ident).get("ParaShape"))
        return (ps.get("Heading"), ps.get("Level")) if ps is not None else None
    auto = [(n, head(n)) for n in paras if n.prefix == "⟦번호⟧"]
    asks = {h for n, h in auto if ASK_RE.search(visible(n.text))}
    rest = [n.ident for n, h in auto if h not in asks]
    return "", set(rest) if asks and len(rest) >= 4 else set()


CLEAN_COLOR, NO_SHADE = ("0", None), ("4294967295", None)


def text_looks(src, ident):
    """문단의 (문단 모양, 가장 많이 쓴 글자 모양, 첫 글자 모양, 글자 수)."""
    e = src.el(ident)
    size, first = Counter(), None
    for t in e.findall("TEXT") if e is not None else []:
        k = len("".join("".join(c.itertext()) for c in t.findall("CHAR")).strip())
        if k:
            size[t.get("CharShape")] += k
            first = first or t.get("CharShape")
    if not size:
        first = src.look(ident)[1]
    return (e.get("ParaShape") if e is not None else None, size.most_common(1)[0][0] if size else first, first, sum(size.values()))


def is_clean(src, cs):
    """견본에 덧칠한 흔적(글자 색·형광·밑줄·취소선)이 없는 글자 모양인가."""
    c = src.charshapes.get(cs)
    return c is not None and c.get("TextColor") in CLEAN_COLOR and c.get("ShadeColor") in NO_SHADE \
        and c.find("UNDERLINE") is None and c.find("STRIKEOUT") is None


def consistent(src, ids, by_length=False):
    """같은 역할의 견본 문단 가운데 대표 모양인 것만 남긴다(색칠한 교정 흔적·한 줄만 다르게 만진 것을 빼려고)."""
    looks = {x: text_looks(src, x) for x in ids if x}
    if len(looks) < 2:
        return list(looks)
    def top(keys, names):
        w = Counter()
        for x in names:
            w[keys(looks[x])] += (looks[x][3] or 1) if by_length else 1
        return max(dict.fromkeys(keys(looks[x]) for x in names), key=lambda k: w[k])
    names = list(looks)
    ps = top(lambda v: v[0], names)
    names = [x for x in names if looks[x][0] == ps]
    names = [x for x in names if is_clean(src, looks[x][1])] or names
    cs = top(lambda v: v[1], names)
    names = [x for x in names if looks[x][1] == cs]
    return [x for x in names if looks[x][2] == cs] or names


def pick_samples(src, cfg, nodes, kinds, set_of, sets, blanks, big_boxes):
    """역할마다 본보기로 쓸 문단을 고른다. 전체 모의고사처럼 세트가 여럿이면 독서 지문다운 세트만 본다."""
    text_len = {n.ident: len(visible(n.text)) for n in nodes if n.kind == "para"}
    long_p = [x for x in cfg["passage"] if text_len.get(x, 0) >= 80]
    # 지문이 표·상자 안에 든 양식
    if not long_p and big_boxes:
        i, _ = max(big_boxes, key=lambda x: len(node_plain(nodes[x[0]])))
        box = container_info(src, nodes[i])
        if box and box["body"]:
            cfg["passage_box"] = {k: v for k, v in box.items() if k != "body"}
            cfg["passage"] = box["body"]
            inner = [x for x in cfg["passage"] if TITLE_RE.match(src.p_text(src.el(x)))]
            cfg["title"] = inner or cfg["title"]
            cfg["passage"] = consistent(src, [x for x in cfg["passage"] if x not in inner], True)
            cfg["picture"] = cfg["caption"] = None
    elif not cfg["passage"] and blanks:      # 지문 자리가 빈 줄인 서식: 스타일 이름으로
        names = {x: src.style_name(x) for x in blanks}
        body = [x for x in blanks if re.search(r"^\s*(지문|본문)\s*$", names[x])] or [x for x in blanks if "반" not in names[x]] or blanks
        cfg["passage"] = body[-1:]
        cfg["after_passage"] = [x for x in blanks[blanks.index(body[-1]) + 1:]] or cfg["after_passage"]
        cfg["gap_after_head"] = blanks[:blanks.index(body[0])] + (body[:1] if len(body) > 1 else [])      # 지문 상자 맨 위의 빈 줄
    if sets > 1 and long_p:
        per = {}
        for x in cfg["passage"]:
            per.setdefault(set_of.get(x, 0), []).append(text_len.get(x, 0))
        good = {s for s, v in per.items() if sum(1 for k in v if k >= 100) >= 3 and sum(k for k in v if k >= 100) >= 0.8 * sum(v)}
        if good:
            for role in ("passage", "title", "stem", "option"):
                cfg[role] = [x for x in cfg[role] if set_of.get(x, 0) in good] or cfg[role]
    named = [x for x in cfg["passage"] if re.fullmatch(r"\s*(지문|본문)\s*", src.style_name(x) or "") and text_len.get(x, 0) >= 40]
    cfg["passage"] = consistent(src, named or [x for x in cfg["passage"] if text_len.get(x, 99) >= 40] or cfg["passage"], True)
    for role in ("title", "stem", "option"):
        cfg[role] = consistent(src, cfg[role], role != "title")
    if cfg["title"] and not all(kinds[i] == "title" for i, n in enumerate(nodes) if n.ident in cfg["title"]):
        cfg["title"] = [x for x in cfg["title"] if TITLE_RE.match(src.p_text(src.el(x)))]


def container_info(src, n):
    """본문이 든 표·상자: 어느 칸이 본문이고 그 안 문단은 무엇인가."""
    e = src.el(n.ident)
    if e is None:
        return None
    best = max(container_lists(e), key=lambda x: sum(len(src.p_text(p)) for p in x[0].findall("P")), default=None)
    if best is None:
        return None
    host = src.host_p(e)
    pure = host is not None and not src.p_text(host)
    return {"id": n.ident, "tag": e.tag, "inst": src.inst(n.ident), "cell": best[1], "keep": 0,
            "host": src.label(host) if pure else None,
            "body": [src.label(p) for p in best[0].findall("P") if src.p_text(p) and src.label(p)]}


def analyze_data_box(src, nodes):
    """<보기> 머리 없는 자료 상자('다음의 ㄱ~ㄹ …')의 견본: 안에 다른 표·그림이 없고 글이 한 칸에만 든 표."""
    found = []
    for n in nodes:
        e = src.el(n.ident)
        if n.kind != "table" or e is None or e.tag != "TABLE" or is_dark(src, n.ident):
            continue
        if any(x is not e and x.find("SHAPEOBJECT") is not None for x in e.iter()):
            continue
        lists = [(pl, addr) for pl, addr in container_lists(e) if any(src.p_text(p) for p in pl.findall("P"))]
        if len(lists) != 1 or sum(len(src.p_text(p)) for p in lists[0][0].findall("P")) < 20:
            continue
        listed = any(re.match(r"^\s*ㄱ\s*[.)]", src.p_text(p)) for p in lists[0][0].findall("P"))
        found.append((not listed, {"id": n.ident, "tag": e.tag, "cell": list(lists[0][1])}))
    return min(found, key=lambda x: x[0])[1] if found else None


def analyze_bogi(src, bogi_nodes, warn):
    """<보기> 모양: 표·상자·글상자(container) 또는 문단 테두리 문단(para)."""
    def nested(n):      # 안에 표·그림이 또 든 <보기>보다 글만 든 <보기>를 본보기로
        e = src.el(n.ident)
        return sum(1 for x in e.iter() if x is not e and x.find("SHAPEOBJECT") is not None) if e is not None else 99

    def rank(n):        # 표·그림이 또 든 것 < 색·밑줄이 덧칠된 것 < 글만 깔끔한 것
        box = container_info(src, n)
        body = [x for x in (box or {}).get("body", []) if not BOGI_LABEL_RE.match(src.p_text(src.el(x)))]
        return nested(n), not body, sum(1 for x in body if not is_clean(src, text_looks(src, x)[1])) * 2 > len(body)
    boxes = [n for n in bogi_nodes if n.kind in ("div", "table")]
    first = min(boxes, key=rank, default=None)
    for n in ([first] if first is not None else []) + bogi_nodes:
        if n.kind in ("div", "table"):
            e = src.el(n.ident)
            if e is None:
                continue
            lists = container_lists(e)
            best, best_len = None, -1
            for pl, addr in lists:
                t = " ".join(src.p_text(p) for p in pl.findall("P"))
                if BOGI_LABEL_RE.match(t) or not t.strip():
                    continue
                if len(t) > best_len:
                    best, best_len = (pl, addr), len(t)
            if best is None:
                continue
            pl, addr = best
            ps = pl.findall("P")
            keep = 0
            for p in ps:
                t = src.p_text(p)
                if BOGI_LABEL_RE.match(t) or not t:
                    keep += 1
                else:
                    break
            if keep >= len(ps):
                keep = 0
            host = src.host_p(e)
            pure = host is not None and not src.p_text(host)
            before = bogi_nodes[bogi_nodes.index(n) - 1] if bogi_nodes.index(n) else None      # 머리 글이 상자 바깥 위에 있는 꼴
            outside = before is not None and before.kind == "para" and BOGI_LABEL_RE.match(visible(before.text)) and not has_bogi_label(n)
            return {"kind": "container", "label_para": {"id": before.ident, "raw": before.text} if outside else None, "id": n.ident, "tag": e.tag, "inst": src.inst(n.ident), "cell": addr,
                    "keep": keep, "body_proto": src.label(next((p for p in ps[keep:] if src.p_text(p) and is_clean(src, text_looks(src, src.label(p))[1])), ps[keep])) if ps else None,
                    "host": src.label(host) if host is not None and pure else None,
                    "label_text": next((src.p_text(p) for p2, _ in lists for p in p2.findall("P")
                                        if BOGI_LABEL_RE.match(src.p_text(p))), "")}
    label = next((n for n in bogi_nodes if n.kind == "para" and BOGI_LABEL_RE.match(visible(n.text))), None)
    if label is not None:
        idx = bogi_nodes.index(label)
        body = next((n for n in bogi_nodes[idx + 1:] if n.kind == "para" and visible(n.text)), None)
        if body is not None:
            return {"kind": "para", "label_proto": label.ident, "label_raw": label.text, "body_proto": body.ident}
    return None


def stem_style(nodes, kinds, first, end, only=None):
    """발문 앞머리: 자동 번호(⟦번호⟧ + 앞 빈칸) 또는 글자 번호('1. ' 꼴), 기호 글자 class, [3점] 꼴."""
    stems = [nodes[i] for i in range(first, end) if kinds[i] == "stem"]
    stems = [n for n in stems if only and n.ident in only] or stems
    out = {"auto": False, "lead": "", "num": "{n}. ", "symbol": "", "points": ""}
    if not stems:
        return out
    s = stems[0]
    if s.prefix == "⟦번호⟧":
        out["auto"] = True
        out["lead"] = re.match(WS + "*", plain(s.text)).group(0)
    else:
        m = re.match(r"^((?:\[|\*\*|<b>)?\s*)(\d{1,2})(\s*[.．]\s*(?:\]\{\.c\d+\}|\*\*|</b>)?[ \t　]*)", s.text)
        if m:
            out["num"] = m.group(1) + "{n}" + m.group(3)
            rest = s.text[m.end():]
            out["num"] += re.match(WS + "*", plain(rest)).group(0)      # 번호 뒤 빈칸이 다른 글자 모양이어도 살린다
            digits = m.group(2)
        else:                                    # '문 1.', '01', '1)', '[1]', '1번' 꼴
            m = re.match(r"^(\s*(?:(?:문제|문항|문|Q)\s*)?)(\d{1,3})(\s*(?:[.．)\]:]|번[.)]?)" + WS + "*)", plain(s.text))
            digits = m.group(2) if m else ""
            if m:
                out["num"] = m.group(1) + "{n}" + m.group(3).replace("]", "\\]")
        if len(digits) > 1 and digits[0] == "0":
            out["width"] = len(digits)
    allraw = " ".join(nodes[i].text for i in range(first, end) if kinds[i] in ("stem", "option"))
    m = re.search(r"\[<\]\{\.(c\d+)\}", allraw)
    if m:
        out["symbol"] = m.group(1)
    m = re.search(r"(\[\\\[)(\d)(점\\\]\]\{\.c\d+\})", allraw)
    if m:
        out["points"] = m.group(1) + "{p}" + m.group(3)
    elif (m := re.search(r"(\[\\\[)\d(\]\{\.c\d+\}점\[\\\]\]\{\.c\d+\})", allraw)):      # '[3'·']'만 기호 글자, '점'은 발문 글자
        out["points"] = m.group(1) + "{p}" + m.group(2)
    elif out["symbol"]:
        out["points"] = "[\\[{p}점\\]]{." + out["symbol"] + "}"
    return out


def option_sep(nodes, kinds, first, end, only=None):
    seps = Counter()
    for i in range(first, end):
        if kinds[i] == "option" and (not only or nodes[i].ident in only):
            m = re.match(r"^\s*(?:[①-⑤]|\([1-5]\)|[1-5]\))(" + WS + "+)", plain(nodes[i].text))
            if m:
                seps[m.group(1)] += 1
    return seps.most_common(1)[0][0] if seps else " "


def style_fallback(src, cfg):
    """견본 글이 없는 역할 → 이름이 맞는 한글 스타일(Id)."""
    have = {"title": bool(cfg["title"]), "after_passage": bool(cfg["after_passage"]),
            "bogi": bool(cfg["bogi"]), "bogi_label": bool(cfg["bogi"]), "caption": bool(cfg["caption"]),
            "group_gap": bool(cfg["group_gap"])}
    out = {}
    styles = src.para_style_ids()
    for role, pat in STYLE_HINTS:
        if have.get(role, True):
            continue
        for sid, name, ps, cs in styles:
            if pat.search(name):
                out[role] = {"id": sid, "name": name, "parashape": ps, "charshape": cs}
                break
    return out


# ---------------------------------------------------------------- 해설지 양식 분석
# 해설지는 회사마다 모양이 크게 다르다: 표로 된 세트 머리·지문 해설 틀·문단별 핵심 표(OMEGA 독서 해설지),
# 문단으로만 된 '[지문 해설]·[정답] ③·[출제 의도] …·[정답 해설]·[오답 해설]·①…'(모의고사 전체 해설지),
# 한 문단에 '[정답풀이] …', '[오답풀이] ① … ② …'를 이어 쓰는 꼴 등. 견본 세트에서 역할마다 첫 문단(개체)을 찾아 둔다.
def flex(phrase):
    """'정답 해설' → 글자 사이 빈칸(전각 포함)을 허용하는 정규식."""
    return r"\s*".join(re.escape(ch) for ch in phrase.replace(" ", ""))


HS_LABELS = {
    "passage": ["지문 해설", "지문 분석", "지문 정리", "글의 구조", "작품 해설"],
    "core": ["문단별 핵심", "문단별 요지", "문단별 내용", "문단 요약", "문단 분석", "핵심 정리"],
    "ebs": ["EBS 연계", "연계 교재"],
    "intent": ["출제 의도", "출제 목적", "평가 요소", "문항 의도"],
    "explain": ["문항 해설", "보기 해설", "자료 해설", "보기 분석", "문항 분석"],
    "correct": ["정답 해설", "정답 풀이", "정답인 이유"],
    "wrong": ["오답 해설", "오답 풀이", "오답 피하기", "오답인 이유"],
}
HS_LABEL_RE = {role: re.compile(r"^[\s\[\|【<〔]*(?:\(\s*[가-하]\s*\)\s*)?(" + "|".join(flex(w) for w in words) + r")")
               for role, words in HS_LABELS.items()}
THEME_RE = re.compile(r"^\s*(?:[\[【<〔]\s*(주\s*제|요\s*지|중심\s*내용)\s*[\]】>〕]|(주\s*제|요\s*지)\s*[:：])")
ITEM_HEAD_RE = re.compile(r"정\s*답\s*[\]】)|:：]?\s*[①-⑩]")
PARA_HEAD_RE = re.compile(r"^\s*\d[\d·‧ㆍ,\s~∼\-–]*문단(?=\s|$|[|｜:：])")
GROUP_RE = re.compile(r"^\s*\(\s*[가-하]\s*\)\s+\S")
LIST_RE = re.compile(r"^\s*[-•·▪◦]\s")
CLOSERS = "]】|)>〕"
HS_BUILTIN = "해설지"
USER_HS = TEMPLATES / "사용자_해설지"


def hs_label(text):
    """(역할, 맞은 낱말) — 글 맨 앞이 해설 소제목이면."""
    p = visible(text)
    for role, rx in HS_LABEL_RE.items():
        m = rx.match(p)
        if m:
            return role, m.group(1)
    return None, None


def label_info(n):
    """소제목 문단: 원고 글에서 소제목 부분(꾸밈 포함)과 뒤 내용을 나눈다."""
    role, word = hs_label(n.text)
    raw = n.text or ""
    m = re.search(flex(re.sub(r"\s+", "", word)), raw)
    end = m.end() if m else 0
    # 닫는 괄호·꾸밈 닫기(**, </b>, ]{.c12})·뒤 빈칸까지 소제목으로 본다
    while True:
        m2 = re.match(r"[ \t\u00a0\u3000]*(?:\]\{[^}]*\}|\\?[\]】|)>〕]|\*\*|</[a-z]+>)", raw[end:])
        if not m2 or not m2.group(0).strip():
            break
        end += m2.end()
    m3 = re.match(r"[ \t\u00a0\u3000]*", raw[end:])
    end += m3.end()
    rest = visible(raw[end:])
    ws = re.search(r"\s+", word)
    return {"id": n.ident, "role": role, "word": re.sub(r"\s+", " ", word).strip(), "text": raw,
            "prefix": raw[:end], "inline": bool(rest), "sep": ws.group(0) if ws else "",
            "group": bool(re.search(r"\(\s*[가-하]\s*\)", visible(raw[:end])))}


def analyze_hs(project):
    project = Path(project)
    src = Source(project)
    text = (project / tr_core.LOCAL / "manuscript.md").read_text(encoding="utf-8-sig")
    lines = text.replace("\r\n", "\n").split("\n")
    root, info = tr_md.parse_manuscript(text)
    furn_at = info.get("furniture_at") or info.get("end_at") or (len(lines) + 1)
    nodes = [n for n in root.children
             if n.line < furn_at and not any(n.label.startswith(f) for f in FURNITURE)]
    warn = []

    def paras_in(n):
        return [x for x in tr_md.walk_nodes(n) if x.kind == "para"]

    def kind(n):
        if n.kind == "para":
            p = visible(n.text)
            if not p:
                return "pic" if PIC_TOKEN.search(n.text or "") else ("empty" if not OBJ_TOKEN.search(n.text or "") else "obj")
            if SET_HEAD_RE.match(p):
                return "set_head"
            if ITEM_HEAD_RE.search(p) and len(p) < 40:
                return "item_head"
            if THEME_RE.match(p):
                return "theme"
            role, _ = hs_label(n.text)
            if role:
                return "label"
            if OPTION_RE.match(p):
                return "option"
            if PARA_HEAD_RE.match(p):
                return "para_head"
            if GROUP_RE.match(p):
                return "group"
            if p[0] in "→⇒":
                return "arrow"
            if LIST_RE.match(p):
                return "list"
            return "text"
        if n.kind == "table":
            cells = [visible(c.get("text", "")) for row in (n.rows or []) for c in row if isinstance(c, dict)]
            t = " ".join(cells)
            if cells and SET_HEAD_RE.match(cells[0]):
                return "set_head"
            if ITEM_HEAD_RE.search(t) and len(t) < 40:
                return "item_head"
            if cells and hs_label(cells[0])[0] == "passage":
                return "container"
            return "table"
        ps = paras_in(n)
        if ps and hs_label(ps[0].text)[0] == "ebs":
            return "ebs"
        if any(hs_label(x.text)[0] == "passage" for x in ps):
            return "container"
        if ps and SET_HEAD_RE.match(visible(ps[0].text)):
            return "set_head"
        return "box"

    kinds = [kind(n) for n in nodes]
    heads = [i for i, k in enumerate(kinds) if k == "item_head"]
    if not heads:
        raise ValueError("양식에서 문항 해설 머리(예: [정답] ③, 정답 ⑤)를 찾지 못했습니다. 문항 해설이 들어 있는 해설지를 넣어 주세요.")
    first = next((i for i, k in enumerate(kinds) if k == "set_head" and i < heads[0]), None)
    if first is None:
        first = next((i for i, k in enumerate(kinds) if k in ("container", "label") and i < heads[0]), heads[0])
    last = max(i for i, k in enumerate(kinds) if k not in ("empty", "box", "obj", "pic"))
    end = last + 1
    while end < len(nodes) and kinds[end] == "empty":
        end += 1

    cfg = {"version": CONFIG_VERSION, "kind": "hs",
           "region": [nodes[first].line, nodes[end].line if end < len(nodes) else furn_at],
           "set_head": None, "ebs": None, "passage": {"container": None, "label": None, "body": None, "theme": None},
           "core": None, "tables": {"core": {}, "item": {}},
           "item": {"head": None, "labels": {}, "bodies": {}, "option": None, "box": None, "body": None,
                    "gap": [], "gap_default": 1, "break": None},
           "answer_tables": [], "styles": {}, "warnings": warn}

    def para_of(i):
        """소제목 i 다음의 본문 문단(글이 없으면 바로 뒤 빈 문단이라도)."""
        emp = None
        for j in range(i + 1, min(end, i + 4)):
            if kinds[j] in ("text", "list", "arrow"):
                return nodes[j].ident
            if kinds[j] == "empty":
                emp = emp or nodes[j].ident
                continue
            break
        return emp

    sect, item_no, set_no, pending = "set", 0, 0, []
    gaps, core_ids = [], {"group": None, "head": None, "arrow": None, "list": None, "body": None}
    body_votes = []
    for i in range(first, end):
        n, k = nodes[i], kinds[i]
        if k == "set_head":
            set_no += 1
            if not cfg["set_head"]:
                cfg["set_head"] = {"id": n.ident, "node": n.kind, "raw": n.text if n.kind == "para" else "",
                                   "prefix": n.prefix}
            sect, pending = "set", []
            continue
        if k == "empty":
            pending.append(n.ident)
            continue
        if k == "item_head":
            item_no += 1
            if sect == "item" and pending:
                gaps.append(list(pending))
            if not cfg["item"]["head"]:
                host = src.el(n.ident)
                hp = host if (host is not None and host.tag == "P") else (src.host_p(host) if host is not None else None)
                before = 0
                j = i - 1
                while j >= first and kinds[j] == "empty":
                    before, j = before + 1, j - 1
                brk = None
                if hp is not None and hp.get("ColumnBreak") == "true":
                    brk = "column"
                elif hp is not None and hp.get("PageBreak") == "true":
                    brk = "page"
                elif before >= 4 or n.column_break:
                    brk = "column"
                cfg["item"]["head"] = {"id": n.ident, "node": n.kind, "raw": n.text if n.kind == "para" else "",
                                       "auto": n.prefix == "⟦번호⟧" or (n.prefix or "").startswith("⟦번호"),
                                       "prefix": n.prefix}
                cfg["item"]["break"] = brk
            sect, pending = "item", []
            continue
        pending = []
        if k == "ebs" and not cfg["ebs"]:
            ps = paras_in(n)
            cfg["ebs"] = {"id": n.ident, "label": ps[0].ident, "body": [x.ident for x in ps[1:]]}
            continue
        if k == "container":
            if not cfg["passage"]["container"] and n.kind == "div":
                cells = [c for c in n.children if c.kind == "div" and c.label.startswith("칸")]
                head_cell, body_cell = None, None
                if cells:
                    for c in cells:
                        if any(hs_label(x.text)[0] == "passage" for x in paras_in(c)):
                            head_cell = head_cell or c
                    rest = [c for c in cells if c is not head_cell]
                    body_cell = max(rest, key=lambda c: sum(len(visible(x.text)) for x in paras_in(c))) if rest else None
                bps = paras_in(body_cell) if body_cell else [x for x in paras_in(n) if hs_label(x.text)[0] != "passage"]
                bt = [(x, visible(x.text)) for x in bps]
                point = next((x.ident for x, t in bt if t.startswith("→") or t.startswith("⇒")), None)
                filled = [x for x, t in bt if t and not (t.startswith("→") or t.startswith("⇒"))]
                blank = next((x.ident for x, t in bt if not t), None)
                gist = filled[0].ident if filled else None
                summary = (filled[1] if len(filled) > 1 else (filled[0] if filled else None))
                cfg["passage"]["container"] = {
                    "id": n.ident, "label": n.label, "head_cell": head_cell.label if head_cell else None,
                    "body_cell": body_cell.label if body_cell else None, "gist": gist,
                    "summary": summary.ident if summary is not None else None, "blank": blank, "point": point,
                    "single": len(filled) <= 1}
            elif not cfg["passage"]["container"] and not cfg["passage"]["label"]:
                cfg["passage"]["table"] = n.ident
            continue
        if k == "theme":
            if not cfg["passage"]["theme"] and set_no <= 1:
                m = THEME_RE.match(visible(n.text))
                raw = n.text or ""
                cut = 0
                if m:
                    word = (m.group(1) or m.group(2) or "").replace(" ", "")
                    mm = re.search(flex(word) + r"[^\S\n]*[\]】>〕:：]?(?:\]\{[^}]*\})?[ \t\u00a0\u3000]*", raw)
                    cut = mm.end() if mm else 0
                cfg["passage"]["theme"] = {"id": n.ident, "role": "theme", "text": raw, "prefix": raw[:cut],
                                                  "inline": True, "sep": " ", "group": False, "word": "주제"}
            continue
        if k == "label":
            inf = label_info(n)
            role = inf["role"]
            if role == "passage":
                if not cfg["passage"]["label"]:
                    cfg["passage"]["label"] = inf
                    cfg["passage"]["body"] = para_of(i)
                sect = "passage" if sect != "item" else sect
                continue
            if role == "core":
                if not cfg["core"]:
                    cfg["core"] = {"label": inf}
                sect = "core"
                continue
            if role == "ebs":
                continue
            if sect == "item" or role in ("intent", "explain", "correct", "wrong"):
                if role not in cfg["item"]["labels"]:
                    cfg["item"]["labels"][role] = inf
                if role == "wrong" and inf["inline"] and OPTION_RE.match(visible((n.text or "")[len(inf["prefix"]):])):
                    if not cfg["item"]["option"]:
                        cfg["item"]["option"] = {"id": n.ident, "sep": " ", "inline": True}
                elif role not in cfg["item"]["bodies"] and not inf["inline"]:
                    b = para_of(i)
                    if b:
                        cfg["item"]["bodies"][role] = b
            continue
        if sect == "core":
            if k in ("group", "para_head", "arrow", "list"):
                key = {"group": "group", "para_head": "head", "arrow": "arrow", "list": "list"}[k]
                core_ids[key] = core_ids[key] or n.ident
            elif k == "text":
                core_ids["body"] = core_ids["body"] or n.ident
            elif k == "table":
                cols = max((len(r) for r in (n.rows or [])), default=0)
                if cols >= 2:
                    cfg["tables"]["core"].setdefault(str(cols), n.ident)
            continue
        if sect == "item":
            if k == "option":
                if not cfg["item"]["option"]:
                    t = visible(n.text)
                    raw = n.text or ""
                    mm = re.search(r"[①-⑩](\t| +|　)?", raw)
                    cfg["item"]["option"] = {"id": n.ident, "sep": (mm.group(1) or " ") if mm else "\t", "inline": False}
            elif k == "table":
                cols = max((len(r) for r in (n.rows or [])), default=0)
                if cols >= 2:
                    cfg["tables"]["item"].setdefault(str(cols), n.ident)
            elif k == "box" and n.kind == "div" and n.label.startswith("상자"):
                if not cfg["item"]["box"] and not is_dark(src, n.ident):
                    ps = paras_in(n)
                    cfg["item"]["box"] = {"id": n.ident, "label": n.label, "para": ps[0].ident if ps else None}
            elif k in ("text", "list", "arrow"):
                body_votes.append(n.ident)
            continue
        if sect == "passage" and k in ("text", "list", "arrow") and not cfg["passage"]["body"]:
            cfg["passage"]["body"] = n.ident
    if cfg["core"]:
        cfg["core"].update(core_ids)
    cfg["item"]["gap"] = gaps[0] if gaps else []
    cfg["item"]["gap_default"] = max(1, min([len(g) for g in gaps if g] + [2])) if gaps else 1
    # 문항 해설 본문 기본 모양: 정답 해설 본문 > 가장 흔한 문항 글 모양
    if body_votes:
        cnt = Counter(src.style_name(x) for x in body_votes)
        top = cnt.most_common(1)[0][0]
        cfg["item"]["body"] = next(x for x in body_votes if src.style_name(x) == top)
    cfg["item"]["body"] = cfg["item"]["bodies"].get("correct") or cfg["item"]["body"] or cfg["item"]["bodies"].get("explain")

    # 정답표(문항 번호 칸 옆 빈 칸): 양식 앞부분의 표
    head_tables = [n for n in nodes[:first] if n.kind == "table"]
    for n in head_tables:
        cells = [visible(c.get("text", "")) for row in (n.rows or []) for c in row if isinstance(c, dict)]
        nums = [c for c in cells if re.fullmatch(r"\d{1,2}", c)]
        if len(nums) >= 5:
            cfg["answer_tables"].append(n.ident)

    # 표지 문구 (해설지는 '정답 및 해설'·'해설'이 든 머리 문구)
    cover_ids, cover_text = [], ""
    for n in tr_md.walk_nodes(root):
        if n.line >= nodes[first].line:
            break
        if n.kind == "para" and n.ident:
            t = visible(n.text)
            if t and len(t) < 70 and re.search(r"해\s*설|학년도|모의\s*고사", t) and not SET_HEAD_RE.match(t):
                if not cover_text:
                    cover_text = t
                if t == cover_text:
                    cover_ids.append(n.ident)
    if not cover_text:
        for n in nodes[:first]:
            if n.kind == "table" and n.rows and n.rows[0] and isinstance(n.rows[0][0], dict):
                t = n.rows[0][0].get("text", "")
                if re.search(r"해\s*설", visible(t)):
                    cover_text, cover_ids = re.split(r"<br\s*/?>", t)[-1].strip(), [n.ident]
                    break
    cfg["cover"] = {"text": visible(cover_text) if cover_text else "", "ids": cover_ids}

    # 스타일 이름 (화면 보고용)
    roles = {"set_head": [cfg["set_head"]["id"]] if cfg["set_head"] and cfg["set_head"]["node"] == "para" else [],
             "passage_label": [cfg["passage"]["label"]["id"]] if cfg["passage"]["label"] else [],
             "passage": [cfg["passage"]["body"]] if cfg["passage"]["body"] else [],
             "item_head": [cfg["item"]["head"]["id"]] if cfg["item"]["head"]["node"] == "para" else [],
             "label": [v["id"] for v in cfg["item"]["labels"].values()],
             "body": [cfg["item"]["body"]] if cfg["item"]["body"] else [],
             "option": [cfg["item"]["option"]["id"]] if cfg["item"]["option"] else []}
    for role, ids in roles.items():
        names = Counter(src.style_name(x) for x in ids if x)
        if names:
            cfg["styles"][role] = names.most_common(1)[0][0]

    if not cfg["item"]["labels"].get("correct") and not cfg["item"]["labels"].get("wrong") and not cfg["item"]["option"]:
        raise ValueError("양식에서 정답 해설·오답 해설(선지 ①~⑤ 해설) 자리를 찾지 못했습니다.")
    return cfg


def report_hs(cfg):
    st = cfg.get("styles", {})
    sn = lambda role: f" — 스타일 '{st[role]}'" if st.get(role) else ""
    out = []
    sh = cfg.get("set_head")
    if sh:
        out.append("세트 머리: " + ("양식의 표를 복제(번호·분야·제목을 바꿈)" if sh["node"] != "para" else f"'{visible(sh['raw'])[:40]}'{sn('set_head')}"))
    else:
        out.append("세트 머리: 없음 → 넣지 않음")
    if cfg.get("ebs"):
        out.append("EBS 연계: 양식의 상자에 넣음")
    elif sh and sh["node"] == "para" and re.search(r"연\s*계", visible(sh["raw"])):
        out.append("EBS 연계: 세트 머리의 (연계교재 : …) 안에 넣음")
    else:
        out.append("EBS 연계: 자리 없음 → 넣지 않음")
    p = cfg.get("passage", {})
    if p.get("container"):
        out.append("지문 해설: 양식의 지문 해설 틀(" + ("표" if p["container"]["label"] == "표" else "상자") + ")에 요지·요약·읽기 포인트를 넣음")
    elif p.get("label"):
        lab = p["label"]
        out.append(f"지문 해설: 제목 '{visible(lab['prefix'] or lab['text'])[:20].strip()}'{sn('passage_label')} + 본문{sn('passage')}"
                   + (" · (가)·(나) 따로" if lab.get("group") else ""))
    else:
        out.append("지문 해설: 자리 없음 → 문항 해설 본문 모양으로 넣음")
    if p.get("theme"):
        out.append(f"요지: '{visible(p['theme']['prefix']).strip() or '[주제]'}' 줄로")
    c = cfg.get("core")
    if c:
        parts = [n for n, k in (("(가) 제목", "group"), ("n문단 제목", "head"), ("→ 줄", "arrow"), ("- 줄", "list")) if c.get(k)]
        out.append("문단별 핵심: 양식 모양대로" + (f"({'·'.join(parts)})" if parts else ""))
    else:
        out.append("문단별 핵심: 양식에 없음 → 같은 모양의 소제목을 만들어 본문으로 넣음")
    tb = cfg.get("tables", {})
    cols = sorted({int(k) for d in tb.values() for k in d if k.isdigit()})
    out.append("내용 표: " + (f"양식의 {'·'.join(map(str, cols))}열 표를 복제(칸 너비는 글에 맞춤)" if cols else "양식에 없음 → 줄글로"))
    it = cfg.get("item", {})
    h = it.get("head") or {}
    out.append("문항 머리: " + ("양식의 표를 복제(번호·정답)" if h.get("node") != "para" else
                             f"'{visible(h.get('raw', ''))[:20]}'{sn('item_head')}" + (" · 번호 자동" if h.get("auto") else "")))
    names = {"intent": "출제 의도", "explain": "문항/보기 해설", "correct": "정답 해설", "wrong": "오답 해설"}
    labs = [f"{names[r]}({'한 줄에 이어 씀' if v['inline'] else '따로 줄'})" for r, v in it.get("labels", {}).items() if r in names]
    if labs:
        out.append("소제목: " + ", ".join(labs) + sn("label"))
    o = it.get("option")
    if o:
        out.append("선지 해설: " + ("한 문단에 ① … ② … 이어 씀" if o.get("inline") else f"문단마다 ①{'+탭' if o.get('sep') == chr(9) else ' '}") + sn("option"))
    if it.get("box"):
        out.append("<보기> 해설 상자: 양식의 상자를 복제")
    out.append(f"문항 사이 빈 줄: {it.get('gap_default', 1)}줄" + (" · 첫 문항 해설은 새 단에서" if it.get("break") == "column" else ""))
    if cfg.get("answer_tables"):
        out.append("정답표: 우리 문항 번호 칸 옆에 정답을 채움")
    if cfg.get("cover", {}).get("text"):
        out.append(f"표지 문구: '{cfg['cover']['text'][:40]}'")
    return out


# ---------------------------------------------------------------- 양식 목록·설정 읽기
def kind_dirs(kind):
    """(기본 양식 이름, 기본 양식 폴더, 넣은 양식 폴더)"""
    if kind == "hs":
        return HS_BUILTIN, TEMPLATES / HS_BUILTIN, USER_HS
    return BUILTIN, TEMPLATES / BUILTIN, USER_TEMPLATES


def kind_of(project):
    project = Path(project).resolve()
    if project.parent == USER_HS.resolve() or project == (TEMPLATES / HS_BUILTIN).resolve():
        return "hs"
    return "q"


def template_path(name, kind="q"):
    """양식 이름 → 폴더. 문제지: 양식\\OMEGA_독서·양식\\사용자\\<이름>, 해설지: 양식\\해설지·양식\\사용자_해설지\\<이름>."""
    if not name or re.search(r'[\\/:*?"<>|]', name) or name in (".", ".."):
        return None
    builtin, bdir, udir = kind_dirs(kind)
    for d in ([bdir] if name == builtin else []) + [udir / name]:
        if (d / tr_core.LOCAL / "source.xml").is_file() and (d / tr_core.LOCAL / "manuscript.md").is_file():
            return d
    return None


def load_config(project, kind=None):
    """양식설정.json(양식 원본이 그대로면 저장해 둔 것, 아니면 다시 분석)."""
    project = Path(project)
    kind = kind or kind_of(project)
    path = project / CONFIG
    sig = tr_core.file_hash(project / tr_core.LOCAL / "source.xml")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        if cfg.get("version") == CONFIG_VERSION and cfg.get("xml") == sig and cfg.get("kind", "q") == kind:
            return cfg
    except (OSError, ValueError):
        pass
    cfg = analyze_hs(project) if kind == "hs" else analyze(project)
    cfg["kind"] = kind
    cfg["xml"] = sig
    meta = tr_core.read_json(project / tr_core.LOCAL / "project.json") if (project / tr_core.LOCAL / "project.json").is_file() else {}
    cfg["name"] = project.name
    cfg["source"] = meta.get("source_name", "")
    cfg["report"] = report_hs(cfg) if kind == "hs" else report(cfg)
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
    return cfg


def report(cfg):
    """화면에 보여 줄 '양식에서 찾은 것' 목록."""
    st = cfg.get("styles", {})
    sn = lambda role: f" — 스타일 '{st[role]}'" if st.get(role) else ""
    out = []
    if cfg.get("guide"):
        kinds = [w for k, w in (("single", "한 지문"), ("multi", "(가)·(나) 지문")) if k in cfg.get("variants", {})]
        out.append(f"영역별 견본 모음: <{cfg['guide'].get('section', '독서')} 서식>의 {'·'.join(kinds)} 견본만 쓰고 다른 영역 견본은 지움")
    if cfg.get("memos"):
        out.append(f"메모 {cfg['memos']}개: " + ("표기 규칙으로 참고하고 " if cfg.get("guide") else "") + "결과 파일에서는 모두 지움")
    if cfg.get("set_head"):
        out.append(f"세트머리: '{visible(cfg['set_head']['raw'])[:40]}'{sn('set_head')}")
    else:
        out.append("세트머리: 없음 → 넣지 않음")
    if cfg.get("frames"):
        out.append(f"첫 쪽 머리 개체 {len(cfg['frames'])}개(시험명·쪽 번호 등) 그대로 둠")
    out.append(f"지문 문단{sn('passage')}" + (f" · 지문 제목 (가)·(나){sn('title')}" if cfg.get("title") else
                                          (" · (가)·(나) 제목: 스타일 '" + cfg['style_fallback']['title']['name'] + "'로" if "title" in cfg.get("style_fallback", {}) else " · (가)·(나) 제목: 견본 없음(지문 모양으로)")))
    if cfg.get("after_passage"):
        out.append(f"지문 아래 빈 줄 {len(cfg['after_passage'])}줄{sn('after_passage')}")
    if cfg.get("passage_box"):
        out.append("지문 상자: 양식처럼 지문을 " + ("표" if cfg["passage_box"].get("tag") == "TABLE" else "상자") + " 안에 넣음")
    st_ = cfg.get("stem_style", {})
    out.append(f"발문{sn('stem')} · 번호 {'자동' if st_.get('auto') else '글자로 ' + st_.get('num', '').replace('{n}', 'n')}")
    out.append(f"선지{sn('option')} · ① 뒤 {'탭' if cfg.get('option_sep') == chr(9) else '빈칸'}")
    b = cfg.get("bogi")
    if b and b["kind"] == "container":
        kind = {"TABLE": "표"}.get(b.get("tag"), "상자")
        out.append(f"<보기>: 양식의 <보기> {kind}를 복제(본문{sn('bogi')})")
    elif b:
        out.append(f"<보기>: 문단 테두리 모양(머리 '{visible(b.get('label_raw', ''))}'){sn('bogi')}")
    else:
        fb = cfg.get("style_fallback", {})
        out.append("<보기>: 견본 없음 → 기본 <보기> 상자를 만들어 넣음" + (f"(본문 스타일 '{fb['bogi']['name']}')" if "bogi" in fb else ""))
    out.append("자료(ㄱ~ㄹ·활동지 등): <보기> 머리 없는 상자에 넣음 — " + (
        "양식의 자료 상자 모양" if cfg.get("data_box") else ("양식 <보기> 표의 선·너비" if b and b["kind"] == "container" and b.get("tag") == "TABLE" else "평가원 문제지 모양")))
    out.append(f"문항 사이 빈 줄: 양식 {cfg.get('item_gap_default', 2)}줄{sn('item_gap')}")
    if cfg.get("picture"):
        out.append("그림: 양식 지문의 그림 놓임·너비를 따름" + (" · 그림 설명 문단 있음" if cfg.get("caption") else ""))
    else:
        out.append("그림: 견본 없음 → 단 너비의 80%로 가운데에")
    out.append("[A] 괄호: " + ("양식의 괄호 표를 따름(줄글은 왼쪽, 대화는 오른쪽)" if cfg.get("bracket") else "기본 괄호(2열 3행 표)로"))
    if cfg.get("cover", {}).get("text"):
        out.append(f"표지 문구: '{cfg['cover']['text'][:40]}'")
    if cfg.get("removed"):
        out.append(f"견본 지문·문항에 딸린 개체 {len(cfg['removed'])}개는 지움")
    return out


def list_templates(kind="q"):
    out = []
    builtin, bdir, udir = kind_dirs(kind)
    for d in [bdir] + sorted(p for p in udir.glob("*") if p.is_dir() and not p.name.startswith("_")):
        if not (d / tr_core.LOCAL / "source.xml").is_file():
            continue
        item = {"name": d.name, "builtin": d == bdir, "report": [], "source": "", "cover": "", "error": "", "kind": kind}
        try:
            cfg = load_config(d, kind)
            item.update(report=cfg.get("report") or [], source=cfg.get("source", ""),
                        cover=cfg.get("cover", {}).get("text", ""),
                        gap=cfg.get("item_gap_default", 2) if kind == "q" else cfg.get("item", {}).get("gap_default", 1))
        except Exception as e:
            item["error"] = str(e)
        out.append(item)
    return out


def add_template(source, name, state_path=None, source_name="", kind="q"):
    STATE["path"] = Path(state_path) if state_path else None
    source = Path(source)
    name = safe_name(name or source.stem)
    builtin, _, udir = kind_dirs(kind)
    if name == builtin or name.startswith("_"):
        name += " (사용자)"
    dest = udir / name
    status("running", "한글로 양식 파일을 읽는 중 (한글이 잠시 실행됩니다)", name=name)
    cfg = export_template(source, dest, source_name, kind)
    status("done", "완료", name=name, kind=kind, report=cfg["report"], cover=cfg.get("cover", {}).get("text", ""))
    if source.parent.name == "_올림":      # 화면에서 올린 임시 파일 (원본은 양식 폴더 .tr에 복사되어 있음)
        try:
            source.unlink()
        except OSError:
            pass
    return name, cfg


def main():
    ap = argparse.ArgumentParser(description="한글 문제지 양식 등록·분석")
    ap.add_argument("--add", help="양식으로 쓸 한글 파일")
    ap.add_argument("--name", default="", help="양식 이름")
    ap.add_argument("--state", default="", help="진행 상태를 쓸 json")
    ap.add_argument("--source-name", default="", help="화면에 보일 원래 파일 이름(올린 임시 파일일 때)")
    ap.add_argument("--analyze", help="양식 폴더를 다시 분석")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--kind", choices=["q", "hs"], default="q", help="q = 문제지 양식, hs = 해설지 양식")
    a = ap.parse_args()
    try:
        if a.add:
            name, cfg = add_template(a.add, a.name, a.state, a.source_name, a.kind)
            print(json.dumps({"name": name, "report": cfg["report"]}, ensure_ascii=False))
        elif a.analyze:
            cfg_path = Path(a.analyze) / CONFIG
            if cfg_path.exists():
                cfg_path.unlink()
            print(json.dumps(load_config(a.analyze), ensure_ascii=False, indent=1))
        else:
            print(json.dumps(list_templates(a.kind), ensure_ascii=False))
    except Exception as e:
        msg = str(e) or e.__class__.__name__
        if STATE["path"]:
            status("error", "실패", error=msg, trace=traceback.format_exc()[-1500:])
        print("실패: " + msg, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
