# -*- coding: utf-8 -*-
"""평가원 기출 폴더(인문·사회·과학)를 읽어 독서 지문 제작기의 '기출에서 고르기' 목록을 만든다.

사용:
  py -3 기출색인.py --src "C:\\...\\2024-2028 영역별 평가원 기출 md 파일" --out 기출\\목록.json

- 하위 폴더 이름(인문·사회·과학)이 분야가 된다. 폴더가 없으면 파일 이름의 '_인문_'·'_사회_'·'_과학_'으로 정한다.
- 파일: Word(.docx, 이름이 .md.docx여도 됨) 또는 Markdown(.md). 한 파일 = 한 세트(지문 + 문항).
- 파일 구조: '지문' 제목 아래 (가)·(나) 소제목과 문단, '문항' 제목 아래 'N번' 소제목 또는 'N. 발문' 줄,
  <보기>, ①~⑤ 선지(한 문단에 이어 써도 나눔), 선지 표(선택지 | ⓐ | ⓑ).
- 원본 파일은 읽기만 한다.
- 프로그램에 내장한 세트(기출\\내장, 예: 2028 예시문항 독서·작문 (가)(나)(다))는 기출 폴더와 상관없이 늘 함께 넣는다.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
AREAS = ("인문", "사회", "과학", "독서·작문")
BUILTIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "기출", "내장")
CIRCLED = "①②③④⑤"
EXAM_ORDER = {"06": 1, "09": 2, "11": 3, "예시": 4}


# ---------------------------------------------------------------- 파일 → 블록
def docx_blocks(path):
    """[('p', style, text) | ('tbl', rows)] in body order."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    out = []

    def para_text(p):
        parts = []
        for node in p.iter():
            if node.tag == W + "t":
                parts.append(node.text or "")
            elif node.tag == W + "tab":
                parts.append("\t")
            elif node.tag in (W + "br", W + "cr"):
                parts.append("\n")
            elif node.tag == W + "drawing" or node.tag.endswith("}pict"):
                parts.append("[그림]")
        return "".join(parts)

    for el in body:
        if el.tag == W + "p":
            st = el.find(f"{W}pPr/{W}pStyle")
            style = st.get(W + "val") if st is not None else ""
            out.append(("p", style or "", para_text(el)))
        elif el.tag == W + "tbl":
            rows = []
            for tr in el.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    cells.append(" / ".join(t for t in (para_text(p).strip() for p in tc.findall(".//" + W + "p")) if t))
                rows.append(cells)
            out.append(("tbl", "", rows))
    return out


def md_blocks(path):
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read().replace("\r\n", "\n")
    out, rows = [], []
    for line in raw.split("\n") + [""]:
        t = line.strip()
        if t.startswith("|"):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                rows.append(cells)
            continue
        if rows:
            out.append(("tbl", "", rows))
            rows = []
        m = re.match(r"^(#{1,6})\s+(.*)$", t)
        if m:
            out.append(("p", "Heading%d" % len(m.group(1)), m.group(2).strip()))
        else:
            out.append(("p", "", t))
    return out


# ---------------------------------------------------------------- 블록 → 세트
def split_options(text):
    """'① 가 ② 나 …' → ['가', '나', …] (번호가 차례대로 나올 때만 나눔)."""
    text = text.strip()
    if not text or text[0] not in CIRCLED:
        return None
    start = CIRCLED.index(text[0])
    cuts, pos = [], 0
    for k in range(start, len(CIRCLED)):
        i = text.find(CIRCLED[k], pos)
        if i < 0:
            break
        cuts.append(i)
        pos = i + 1
    parts = []
    for j, i in enumerate(cuts):
        end = cuts[j + 1] if j + 1 < len(cuts) else len(text)
        parts.append(text[i + 1:end].strip())
    return parts


def table_lines(rows):
    """선지 표(첫 칸이 ①~⑤)는 선지로, 나머지 표는 ' | '로 이은 줄로."""
    if not rows:
        return [], []
    head = rows[0]
    body = rows[1:] if head and not (head[0][:1] in CIRCLED) else rows
    if body and all(r and r[0][:1] in CIRCLED for r in body):
        labels = head[1:] if body is not rows else []
        opts = []
        for r in body:
            cells = r[1:]
            if labels and len(labels) == len(cells):
                opts.append(", ".join(f"{lab}: {c}" if lab else c for lab, c in zip(labels, cells)))
            else:
                opts.append(" / ".join(cells))
        return [], opts
    return [" | ".join(r) for r in rows], []


def parse_set(blocks, fname):
    info = {"title": "", "exam": "", "numbers": "", "topic": "", "groups": [], "items": [], "warnings": []}
    sec = None
    group = None
    item = None
    mode = None  # stem | lines | opts

    def new_item(no, stem=""):
        nonlocal item, mode
        item = {"no": no, "stem": stem.strip(), "lines": [], "options": []}
        info["items"].append(item)
        mode = "stem" if not stem.strip() else "lines"

    for kind, style, val in blocks:
        if kind == "p":
            t = val.strip()
            if style == "Heading1" and not info["title"]:
                info["title"] = t
                continue
            if style.startswith("Heading") and t in ("지문", "제시문"):
                sec = "passage"
                continue
            if style.startswith("Heading") and t in ("문항", "문제"):
                sec = "items"
                continue
            if sec is None:
                m = re.match(r"^(출제 시험|영역|문항 번호|주제)\s*[:：]\s*(.*)$", t)
                if m:
                    key = {"출제 시험": "exam", "문항 번호": "numbers", "주제": "topic"}.get(m.group(1))
                    if key:
                        info[key] = m.group(2).strip()
                continue
            if sec == "passage":
                if not t or re.match(r"^\[\s*\d{1,2}\s*[~∼～\-–]\s*\d{1,2}\s*\]", t):
                    continue   # 빈 줄, '[4~9] 다음 글을 읽고 물음에 답하시오.' 머리
                if re.fullmatch(r"[\(\[]\s*[가-힣]\s*[\)\]]", t):
                    group = {"title": t.replace("[", "(").replace("]", ")"), "paras": []}
                    info["groups"].append(group)
                    continue
                if group is None:
                    group = {"title": "", "paras": []}
                    info["groups"].append(group)
                group["paras"].append(re.sub(r"[ \t]*\n[ \t]*", " ", t))
                continue
            # 문항
            if not t:
                continue
            m = re.fullmatch(r"(\d{1,2})\s*번", t)
            if style.startswith("Heading") and m:
                new_item(int(m.group(1)))
                continue
            m = re.match(r"^(\d{1,2})\s*[.．]\s*(.+)$", t)
            # 선지가 ①~⑤ 표지로 글(질문 목록·표) 속에 있는 문항 다음에 오는 다음 번호도 새 문항
            boxed = item is not None and not item["options"] and m and int(m.group(1)) == item["no"] + 1 \
                and all(any(c in ln for ln in item["lines"]) for c in CIRCLED)
            if m and (item is None or item["options"] or boxed or mode == "stem" and not item["stem"]):
                if item is not None and mode == "stem" and not item["stem"]:
                    item["no"], item["stem"], mode = int(m.group(1)), m.group(2).strip(), "lines"
                else:
                    new_item(int(m.group(1)), m.group(2))
                continue
            if item is None:
                info["warnings"].append(f"문항 앞 글: {t[:30]}")
                continue
            if mode == "stem" and not item["stem"]:
                item["stem"] = t          # '<보기>를 참고할 때 …'처럼 <보기>로 시작하는 발문도 발문
                mode = "lines"
                continue
            opts = split_options(t)
            if opts is not None:
                item["options"].extend(opts)
                mode = "opts"
                continue
            mb = re.match(r"^<\s*보\s*기\s*>(?:\s+(.*))?$", t, re.S)
            if mb and mode != "opts":
                item["lines"].append("<보기>")
                rest = (mb.group(1) or "").strip()
                if rest:
                    # '<보기> 내용 … ① 선지 ② …'가 한 문단이면 선지를 떼어 낸다
                    k = rest.find("①")
                    if k > 0 and split_options(rest[k:]) and len(split_options(rest[k:])) >= 3:
                        item["lines"].append(rest[:k].strip())
                        item["options"].extend(split_options(rest[k:]))
                        mode = "opts"
                    else:
                        item["lines"].append(rest)
                mode = mode if mode == "opts" else "lines"
                continue
            if mode == "stem" and not item["stem"]:
                item["stem"] = t
                mode = "lines"
            elif mode == "opts" and item["options"] and len(item["options"]) < 5:
                item["options"][-1] += " " + t
            elif mode == "opts":
                item["lines"].append(t)   # 선지 뒤의 글(드묾)
            else:
                item["lines"].append(t)
        else:  # 표
            if sec == "items" and item is not None:
                lines, opts = table_lines(val)
                if opts and len(item["options"]) == 0:
                    item["options"].extend(opts)
                    mode = "opts"
                else:
                    item["lines"].extend(lines or [" | ".join(r) for r in val])
            elif sec == "passage":
                if group is None:
                    group = {"title": "", "paras": []}
                    info["groups"].append(group)
                group["paras"].append("\n".join(" | ".join(r) for r in val))
    for it in info["items"]:
        marked = sum(1 for c in CIRCLED if any(c in ln for ln in it["lines"]))
        if len(it["options"]) != 5 and not (not it["options"] and marked == 5):
            info["warnings"].append(f"{it['no']}번 선지 {len(it['options'])}개")   # 학습지 표처럼 ①~⑤가 글 속에 있으면 정상
        if not it["stem"]:
            info["warnings"].append(f"{it['no']}번 발문 없음")
    if not info["groups"]:
        info["warnings"].append("지문 없음")
    return info


# ---------------------------------------------------------------- 이름·정렬
def file_meta(fname, folder_area):
    stem = re.sub(r"(\.md)?\.(docx|md)$", "", fname, flags=re.I)
    m = re.match(r"^(\d{4})\.(\d{2}|예시)_(인문|사회|과학|독서·작문)_(.+)$", stem)
    year, mon, area, topic = (m.group(1), m.group(2), m.group(3), m.group(4)) if m else ("", "", "", stem)
    area = folder_area or area
    if not area:
        area = next((a for a in AREAS if f"_{a}_" in stem), "기타")
    exam = {"06": "6월 모평", "09": "9월 모평", "11": "수능", "예시": "예시문항"}.get(mon, mon)
    return stem, year, mon, area, topic, exam


def set_text(s):
    """지문만·문항만 글(미리보기·검색용)."""
    p = []
    for g in s["groups"]:
        if g["title"]:
            p.append(g["title"])
        p.extend(g["paras"])
    return "\n".join(p)


def roots(src):
    """읽을 폴더: 기출 폴더(있으면) + 내장 세트 폴더(있으면)."""
    return [r for r in (src, BUILTIN) if r and os.path.isdir(r)]


def build(src):
    files = []
    for base in roots(src):
        for dirpath, _, names in os.walk(base):
            rel = os.path.relpath(dirpath, base)
            top = rel.split(os.sep)[0] if rel != "." else ""
            for n in names:
                if n.startswith("~$") or not re.search(r"\.(docx|md)$", n, re.I):
                    continue
                files.append((os.path.join(dirpath, n), n, top if top in AREAS else "", base))
    sets, problems = [], []
    for path, name, folder_area, base in files:
        try:
            blocks = docx_blocks(path) if name.lower().endswith(".docx") else md_blocks(path)
            info = parse_set(blocks, name)
        except Exception as e:  # 한 파일이 깨져도 나머지는 읽는다
            problems.append(f"{name}: 읽지 못함 ({e})")
            continue
        stem, year, mon, area, topic, exam = file_meta(name, folder_area)
        nums = re.sub(r"번$", "", info["numbers"]) if info["numbers"] else ""
        if not nums and info["items"]:
            nums = f"{info['items'][0]['no']}~{info['items'][-1]['no']}"
        chars = sum(len(p) for g in info["groups"] for p in g["paras"])
        sid = hashlib.md5(stem.encode("utf-8")).hexdigest()[:10]
        label = f"{year}학년도 {exam}" if year else stem
        sets.append({
            "id": sid, "file": ("내장\\" if base == BUILTIN else "") + os.path.relpath(path, base), "area": area, "year": year, "mon": mon,
            "exam": exam, "label": label, "numbers": nums, "topic": info["topic"] or topic,
            "title": info["title"], "chars": chars,
            "groups": info["groups"], "items": info["items"], "warnings": info["warnings"],
        })
        for w in info["warnings"]:
            problems.append(f"{name}: {w}")
    sets.sort(key=lambda s: (AREAS.index(s["area"]) if s["area"] in AREAS else 9, s["year"], EXAM_ORDER.get(s["mon"], 9)))
    return sets, problems


def signature(src):
    """폴더가 바뀌었는지 볼 값: 파일 수 + 가장 늦은 수정 시각 (server.ps1도 같은 방식으로 셈)."""
    n, latest = 0, 0
    for base in roots(src):
        for dirpath, _, names in os.walk(base):
            for name in names:
                if name.startswith("~$") or not re.search(r"\.(docx|md)$", name, re.I):
                    continue
                n += 1
                latest = max(latest, int(os.path.getmtime(os.path.join(dirpath, name))))
    return f"{n}|{latest}"


def main():
    ap = argparse.ArgumentParser(description="평가원 기출 폴더 → 기출 목록 JSON")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if not roots(a.src):
        print(json.dumps({"ok": False, "error": f"기출 폴더가 없습니다: {a.src}"}, ensure_ascii=False))
        sys.exit(1)
    sets, problems = build(a.src)
    data = {"version": 1, "src": a.src, "signature": signature(a.src),
            "built": time.strftime("%Y-%m-%d %H:%M"), "count": len(sets), "problems": problems, "sets": sets}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, a.out)
    by = {}
    for s in sets:
        by[s["area"]] = by.get(s["area"], 0) + 1
    print(json.dumps({"ok": True, "count": len(sets), "areas": by, "problems": problems}, ensure_ascii=False))


if __name__ == "__main__":
    main()
