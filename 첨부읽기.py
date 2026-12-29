"""입력 칸에 첨부한 파일(pdf·hwp·hwpx·txt·md)에서 글만 뽑는다 (토큰 0, 한글 프로그램을 켜지 않음).

사용: py -3 -I -X utf8 첨부읽기.py <파일>            → {"text","chars","cut"}   ① 소재 칸
      py -3 -I -X utf8 첨부읽기.py --sample <파일>   → {"sets":[{"title","passage","items","count","two"}]}   ③ 샘플 칸
못 읽으면 종료 코드 1과 함께 표준 오류에 이유 한 줄.
"""
import io
import json
import re
import struct
import sys
import zipfile
import zlib
from collections import Counter
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT = 60000      # 에이전트에게 넘기는 글자 수 상한


class Unreadable(Exception):
    pass


class Cfb:
    """HWP 5.x 겉틀(OLE 복합 파일)에서 스트림을 꺼내는 최소 구현 — 따로 설치할 것이 없게."""

    def __init__(self, data):
        if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise Unreadable("한글 파일 형식이 아닙니다.")
        self.d = data
        self.ss = 1 << struct.unpack_from("<H", data, 30)[0]
        self.ms = 1 << struct.unpack_from("<H", data, 32)[0]
        dirstart, = struct.unpack_from("<I", data, 48)
        self.cutoff, ministart, _, difstart, ndif = struct.unpack_from("<IIIII", data, 56)
        fats = list(struct.unpack_from("<109I", data, 76))
        while ndif and difstart < 0xFFFFFFFA:
            s = struct.unpack(f"<{self.ss // 4}I", self.sector(difstart))
            fats += s[:-1]
            difstart, ndif = s[-1], ndif - 1
        self.fat = []
        for f in fats:
            if f < 0xFFFFFFFA:
                s = self.sector(f)
                self.fat += struct.unpack(f"<{len(s) // 4}I", s)
        raw = self.chain(dirstart)
        self.ent = []
        for i in range(0, len(raw) - 127, 128):
            e = raw[i:i + 128]
            n, = struct.unpack_from("<H", e, 64)
            name = e[:max(0, n - 2)].decode("utf-16-le", "replace")
            left, right, child = struct.unpack_from("<III", e, 68)
            start, size = struct.unpack_from("<IQ", e, 116)
            self.ent.append((name, e[66], left, right, child, start, size & 0xFFFFFFFF))
        mf = self.chain(ministart) if ministart < 0xFFFFFFFA else b""
        self.minifat = struct.unpack(f"<{len(mf) // 4}I", mf[: len(mf) // 4 * 4])
        self.mini = self.chain(self.ent[0][5]) if self.ent[0][5] < 0xFFFFFFFA else b""
        self.paths = {}
        self.walk(self.ent[0][4], "", set())

    def sector(self, n):
        return self.d[(n + 1) * self.ss:(n + 2) * self.ss]

    def chain(self, n):
        out, seen = [], set()
        while n < 0xFFFFFFFA and n < len(self.fat) and n not in seen:
            seen.add(n)
            out.append(self.sector(n))
            n = self.fat[n]
        return b"".join(out)

    def walk(self, i, base, seen):
        stack = [(i, base)]
        while stack:
            i, base = stack.pop()
            if i >= len(self.ent) or i in seen:
                continue
            seen.add(i)
            name, kind, left, right, child, start, size = self.ent[i]
            stack += [(left, base), (right, base)]
            if kind == 1:
                stack.append((child, base + name + "/"))
            elif kind == 2:
                self.paths[base + name] = (start, size)

    def read(self, path):
        start, size = self.paths[path]
        if size >= self.cutoff:
            return self.chain(start)[:size]
        out, seen = [], set()
        while start < len(self.minifat) and start not in seen:
            seen.add(start)
            out.append(self.mini[start * self.ms:(start + 1) * self.ms])
            start = self.minifat[start]
        return b"".join(out)[:size]


def para_text(b):
    out, i = [], 0
    while i + 1 < len(b):
        c = b[i] | b[i + 1] << 8
        if c >= 32:
            j = i
            while j + 1 < len(b) and (b[j] | b[j + 1] << 8) >= 32:
                j += 2
            out.append(b[i:j].decode("utf-16-le", "ignore"))
            i = j
            continue
        if c in (10, 13):
            out.append("\n")
        elif c == 9:
            out.append("\t")
        elif c in (24, 30, 31):
            out.append("-" if c == 24 else " ")
        i += 16 if c in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23) else 2
    return "".join(out)


def read_hwp(data):
    f = Cfb(data)
    if "FileHeader" not in f.paths:
        raise Unreadable("한글 파일 형식이 아닙니다.")
    flags, = struct.unpack_from("<I", f.read("FileHeader"), 36)
    if flags & 2:
        raise Unreadable("암호가 걸린 한글 파일입니다. 암호를 풀어 저장한 뒤 첨부해 주세요.")
    if flags & 4:
        raise Unreadable("배포용(복사 방지) 한글 파일이라 글을 꺼낼 수 없습니다.")
    secs = sorted((p for p in f.paths if re.fullmatch(r"BodyText/Section\d+", p)), key=lambda p: int(re.search(r"\d+$", p)[0]))
    out = []
    for p in secs:
        b = f.read(p)
        if flags & 1:
            b = zlib.decompressobj(-15).decompress(b)
        i, skip = 0, None
        while i + 4 <= len(b):
            h, = struct.unpack_from("<I", b, i)
            i += 4
            tag, level, size = h & 0x3FF, h >> 10 & 0x3FF, h >> 20
            if size == 0xFFF:
                size, = struct.unpack_from("<I", b, i)
                i += 4
            if tag == 93:          # 여기부터는 메모 내용
                break
            if skip is not None and level <= skip:
                skip = None
            if skip is None:
                if tag == 71 and b[i:i + 4] in (b"daeh", b"toof"):   # 머리말·꼬리말
                    skip = level
                elif tag == 67:
                    out.append(para_text(b[i:i + size]).rstrip("\n"))
            i += size
    return "\n".join(out)


def read_hwpx(data):
    out = []

    def walk(e):
        tag = e.tag.rsplit("}", 1)[-1]
        if tag == "t":
            out.append(e.text or "")
            for c in e:
                k = c.tag.rsplit("}", 1)[-1]
                out.append("\n" if k == "lineBreak" else "\t" if k == "tab" else " " if k in ("nbSpace", "fwSpace") else "")
                out.append(c.tail or "")
            return
        if tag in ("header", "footer", "hiddenComment") or (tag == "fieldBegin" and e.get("type") == "MEMO"):
            return
        for c in e:
            walk(c)
        if tag == "p":
            out.append("\n")

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        secs = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
        if not secs:
            raise Unreadable("글을 꺼낼 수 없는 한글 파일입니다.")
        for n in secs:
            walk(ET.fromstring(z.read(n)))
    return "".join(out)


MARK = re.compile(r"\s*(?:[①-⑤]|\d{1,2}\s*[.．]\s*\D|\[\s*\d{1,2}\s*[~∼～\-–]|\((?:가|나|다|라)\)|<\s*보\s*기\s*>|[ㄱ-ㅎ]\s*[.．]|[■○●※▶•])")


def page_lines(page):
    """한 쪽의 줄: (x0, y0, x1, y1, 크기, 글). 띄어쓰기가 글자로 없는 PDF(한글 저장본)는 글자 사이 틈으로 되살린다."""
    rows = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", ()):
            if abs(ln["dir"][1]) > 0.2:
                continue
            t, prev, size = [], None, 0
            for sp in ln["spans"]:
                size = max(size, sp["size"])
                for ch in sp["chars"]:
                    x0, _, x1, _ = ch["bbox"]
                    if prev is not None and x0 - prev > 0.17 * sp["size"] and ch["c"] != " " and t[-1] != " ":
                        t.append(" ")
                    t.append(ch["c"])
                    prev = x1
            text = "".join(t)
            if text.strip():
                x0, y0, x1, y1 = ln["bbox"]
                rows.append([x0, y0, x1, y1, size, text])
    return rows


def order_lines(rows, width):
    """2단이면 왼쪽 단 → 오른쪽 단 순서로, 같은 높이로 쪼개진 조각은 한 줄로."""
    mid, tol = width / 2, width * 0.02
    left = [r for r in rows if r[2] <= mid + tol]
    right = [r for r in rows if r[0] >= mid - tol]
    span = [r for r in rows if r[2] > mid + tol and r[0] < mid - tol]
    if len(left) >= 5 and len(right) >= 5 and len(span) <= 0.25 * len(rows):
        cols, y = [], -1e9
        for s in sorted(span, key=lambda r: r[1]) + [None]:
            end = s[1] if s else 1e9
            for side in (left, right):
                cols.append([r for r in side if y <= r[1] < end])
            if s:
                cols.append([s])
                y = end
    else:
        cols = [rows]
    out = []
    for col in cols:
        col.sort(key=lambda r: (r[1], r[0]))
        lines = []
        for r in col:
            q = lines[-1] if lines else None
            if q and min(q[3], r[3]) - max(q[1], r[1]) > 0.5 * min(q[3] - q[1], r[3] - r[1]):
                a, b = (q, r) if q[0] <= r[0] else (r, q)
                gap = b[0] - a[2]
                q[:] = [a[0], min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), max(a[4], b[4]),
                        a[5] + ("" if gap < 0.17 * a[4] or a[5].endswith(" ") else " ") + b[5]]
            else:
                lines.append(list(r))
        if lines:
            out.append(lines)
    return out


def column_paras(lines):
    """줄 → 문단(줄 글의 목록). 들여쓰기·짧은 끝줄·넓은 간격·번호 표시에서 나눈다."""
    right = sorted(r[2] for r in lines)[int(len(lines) * 0.9)]
    steps = sorted(b[1] - a[1] for a, b in zip(lines, lines[1:]) if b[1] > a[1])
    pitch = steps[len(steps) // 2] if steps else 0
    paras, prev, head = [], None, False
    for r in lines:
        new = prev is None or bool(MARK.match(r[5]))
        if not new:
            new = (prev[2] < right - 2 * r[4] or (pitch and r[1] - prev[1] > 1.7 * pitch)
                   or (not head and 0.6 * r[4] < r[0] - prev[0] < 5 * r[4]))
        if new:
            paras.append([r[5]])
            head = bool(MARK.match(r[5]))
        else:
            paras[-1].append(r[5])
            head = False
        prev = r
    return paras


def ended(t):
    return bool(re.search(r"[.?!…。:]\s*[\"'”’」』\])>]*\s*$", t))


class Joiner:
    """줄바꿈에서 끊긴 말을 잇는다. 줄 끝 빈칸이 남아 있으면 그대로, 없으면 형태소 분석(Kiwi)이 띄울지 정한다."""

    def __init__(self, paras):
        ends = [t for p in paras for t in p[:-1]]
        self.keep = bool(ends) and sum(t[-1:].isspace() for t in ends) >= 0.25 * len(ends)
        self.kiwi = None
        if ends and not self.keep and any(re.search("[가-힣]", t) for t in ends[:50]):
            lib = HERE / "맞춤법" / "lib"
            if lib.is_dir():
                sys.path.insert(0, str(lib))
            try:
                from kiwipiepy import Kiwi
                self.kiwi = Kiwi()
            except Exception:  # noqa: BLE001
                pass

    def __call__(self, parts):
        if len(parts) == 1:
            return parts[0].strip()
        if self.keep:
            t = "".join(parts)
        elif self.kiwi:
            t = parts[0].strip()
            ask, plain = [], [p.strip() for p in parts]
            for a, b in zip(plain, plain[1:]):
                hang = re.search(r"[가-힣]$", a) and re.match(r"[가-힣]", b)
                ask.append((a[-24:], b[:24]) if hang else None)
            spaces = iter([])
            if any(ask):
                spaces = iter([self.kiwi.glue(list(q), return_space_insertions=True)[1][0] for q in ask if q])
            for q, b in zip(ask, plain[1:]):
                t += (" " if (next(spaces) if q else True) else "") + b
        else:
            t = " ".join(p.strip() for p in parts)
        return re.sub(r"[ \t]{2,}", " ", t).strip()


def read_pdf(data, limit):
    for folder in (HERE / "TR엔진" / "tr_lib", HERE.parent / "tr_lib"):
        if folder.is_dir():
            sys.path.insert(0, str(folder))
    try:
        import pymupdf as pm
    except ImportError:
        try:
            import fitz as pm
        except ImportError:
            raise Unreadable("PDF를 읽는 구성 요소(PyMuPDF)가 없습니다. 설치 파일(Install.cmd)을 다시 실행해 주세요.")
    pm.TOOLS.mupdf_display_errors(False)
    with pm.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise Unreadable("암호가 걸린 PDF입니다. 암호를 푼 뒤 첨부해 주세요.")
        pages, n = [], 0
        for page in doc:
            rows = page_lines(page)
            pages.append((page.rect.width, page.rect.height, rows))
            n += sum(len(r[5]) for r in rows)
            if n > limit * 1.3:
                break
    # 쪽마다 되풀이되는 머리·꼬리 글과 쪽 번호를 뺀다
    key = lambda r: re.sub(r"[\d\s]", "", r[5])
    edge = lambda r, h: r[3] < h * 0.12 or r[1] > h * 0.9
    seen = Counter(k for _, h, rows in pages for k in {key(r) for r in rows if edge(r, h)})
    paras, last = [], None
    for w, h, rows in pages:
        rows = [r for r in rows if not re.match(r"^\s*(?:(?:홀수|짝수)형)?\s*(?:(?:국어|독서)\s*영역)?\s*(?:(?:홀수|짝수)형)?\s*$", r[5]) and not (edge(r, h) and (not key(r) or seen[key(r)] >= 3))]
        for col in order_lines(rows, w):
            for p in column_paras(col):
                # 단·쪽이 바뀌며 끊긴 문단은 잇는다
                if paras and not ended(paras[-1][-1]) and len(paras[-1][-1]) > 12 and not MARK.match(p[0]) and id(col) != last:
                    paras[-1] += p
                else:
                    paras.append(p)
                last = id(col)
    join = Joiner(paras)
    return "\n".join(join(p) for p in paras)


def read_text(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", "replace")


def clean(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = text.replace("\U000f0854", "『").replace("\U000f0855", "』")      # 한글 글꼴의 전용 낫표
    text = re.sub(r"[ \t\u00a0]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(re.sub(r"[\W_]", "", text)) < 20:
        raise Unreadable("이 파일에서 글을 찾지 못했습니다. 그림으로만 된 파일일 수 있습니다.")
    return text


# ---------------------------------------------------------------- 샘플: 지문·문항 세트로 나누기
HEAD = re.compile(r"^\s*\[\s*(\d{1,2})\s*[~∼～\-–]\s*(\d{1,2})\s*\]")
NUM = re.compile(r"^\s*(\d{1,2})\s*[.．]\s*(?=\S)")
STRONG = re.compile(r"(?:것은|것만을.*|고르면|인가|는가|시오)\s*[?？.]\s*(?:\[\s*\d(?:\.\d)?\s*점\s*\])?\s*$")
JUNK = re.compile(r"저작권은|^\s*(?:홀수|짝수)\s*형\s*$|^\s*제\s*\d\s*교시|^\s*\d{1,3}(?:\s*/?\s*\d{1,3})?\s*$|^\s*(?:국어|독서)\s*영역(?:\s*(?:홀수|짝수)형)?\s*$"
                  r"|^.{0,12}\d{4}\s*학년도.{0,40}(?:문제지|시험지|모의고사|평가)[^.?]{0,24}$|^\s*\*?\s*확인\s*사항|^\s*(?:이어서|답안지의).{0,60}(?:하시오|확인)")
ANSWER = re.compile(r"^\W*(?:빠른\s*)?정답\s*(?:및|과|·|표|\]|:|：|$)|^\W*(?:정답과?\s*)?해설\s*(?:\]|:|：|$)")


def split_sets(text):
    lines = [t.replace("\t", " ").strip() for t in text.split("\n")]
    lines = [t for t in lines if t and not JUNK.search(t)]
    n = len(lines)

    def is_stem(i):
        """문항 발문인가: 번호로 시작하거나 '…것은?' 꼴이고, 다음 발문이 나오기 전에 ①이 온다."""
        t = lines[i]
        num, strong = NUM.match(t), STRONG.search(t) and re.search(r"[?？]", t)
        if re.match(r"^[①-⑤]", t) or not (strong or (num and re.search(r"[?？]", t)) or num):
            return False
        for k in range(i + 1, min(n, i + 40)):
            if "①" in lines[k][:3]:
                return True
            if HEAD.match(lines[k]) or (STRONG.search(lines[k]) and re.search(r"것은\s*[?？]", lines[k])):
                return False
        return False

    sets, cur = [], None
    new = lambda no: {"no": no, "passage": [], "items": []}
    i, tail = 0, []
    while i < n:
        t = lines[i]
        m = HEAD.match(t)
        if m:
            cur = new(int(m[1])); sets.append(cur); tail = []; i += 1
            continue
        if cur is None:
            cur = new(None); sets.append(cur)
        if is_stem(i):
            # 문항 뒤에 긴 글이 나오고 다시 문항이면 다음 세트의 지문
            if cur["items"] and sum(map(len, tail)) > 400:
                cur = new(None); cur["passage"] = tail; sets.append(cur)
            tail = []
            item, five = [t], False
            i += 1
            while i < n and not HEAD.match(lines[i]) and not ANSWER.match(lines[i]):
                L = lines[i]
                if five and not re.match(r"^[①-⑤]", L):
                    if not ended(item[-1]) and len(item[-1]) > 12 and not NUM.match(L) and not is_stem(i):
                        item[-1] += " " + L; i += 1
                        continue
                    break
                if not five and NUM.match(L) and is_stem(i) and any("①" in x for x in item):
                    break
                item.append(L)
                five = five or "⑤" in L
                i += 1
            cur["items"].append(item)
            continue
        if cur["items"]:
            tail.append(t)
        else:
            cur["passage"].append(t)
        i += 1
    return sets


def build_set(s):
    # 단·쪽이 바뀌며 끊긴 지문 문단은 잇고, 제출본의 문단 번호([1] …)는 뗀다
    paras = []
    for t in s["passage"]:
        t = re.sub(r"^\[\s*\d{1,2}\s*(?:문단)?\s*\]\s*", "", t)
        if not t or re.match(r"^\[[A-E]\]$", t):      # 글상자로 따로 놓인 [A] 표시는 자리를 알 수 없어 뺀다
            continue
        if paras and len(paras[-1]) > 60 and not ended(paras[-1]) and not re.match(r"^(?:\(?[가-다]\)|[<\[■*])", t):
            paras[-1] += " " + t
        else:
            paras.append(t)
    body = [p for p in paras if len(p) > 40]
    two = any(re.match(r"^\(가\)", p) for p in paras) and any(re.match(r"^\(나\)", p) for p in paras)
    # 첫 문단 앞의 짧은 줄(표지·제목 조각)은 (가)·(나) 표시가 아니면 지문이 아니다
    while paras and body and len(paras[0]) <= 40 and not re.match(r"^\([가-라]\)", paras[0]):
        paras.pop(0)
    items, no = [], (s["no"] or 1) - 1
    for it in s["items"]:
        m = NUM.match(it[0])
        no = int(m[1]) if m else no + 1
        items.append("\n".join([f"{no}. {it[0][m.end():] if m else it[0]}"] + it[1:]))
    first = re.sub(r"\s+", " ", body[0] if body else (items[0].split(". ", 1)[-1] if items else ""))
    nums = [int(x.split(".")[0]) for x in items]
    rng = f"{nums[0]}~{nums[-1]}번" if len(nums) > 1 else f"{nums[0]}번" if nums else "지문"
    return {"title": rng, "first": first[:28], "passage": "\n\n".join(paras) if body else "",
            "items": "\n\n".join(items), "count": len(items), "two": two}


def gichul_set(path):
    """기출 md(‘## 지문’·‘## 문항’ 머리가 있는 형식)는 기출 목록과 같은 규칙으로 읽는다."""
    sys.path.append(str(HERE))
    import importlib
    g = importlib.import_module("기출색인")
    info = g.parse_set(g.md_blocks(str(path)), path.name)
    if not info["groups"]:
        return None
    ps = []
    for x in info["groups"]:
        ps += [x["title"]] * bool(x["title"]) + x["paras"]
    items = []
    for it in info["items"]:
        items.append("\n".join([f"{it['no']}. {it['stem']}", *it["lines"], *(f"{'①②③④⑤'[k]} {o}" for k, o in enumerate(it["options"][:5]))]))
    return {"title": info["numbers"] or "지문", "first": info["topic"], "passage": "\n\n".join(ps), "items": "\n\n".join(items),
            "count": len(items), "two": sum(bool(x["title"]) for x in info["groups"]) > 1}


def samples(path, text):
    if re.search(r"(?m)^#{1,3}\s*(?:지문|제시문)\s*$", text):
        try:
            one = gichul_set(path)
            if one:
                return [one]
        except Exception:  # noqa: BLE001
            pass
    if path.suffix.lower() == ".md":
        text = re.sub(r"(?m)^#{1,6}\s+|\*\*|^-{3,}\s*$", "", text)
    sets = [build_set(s) for s in split_sets(text)]
    # 머리말 조각처럼 지문도 문항도 아닌 것은 뺀다
    sets = [s for s in sets if s["count"] or len(s["passage"]) >= 200] or [s for s in sets if s["passage"]]
    if not sets:
        raise Unreadable("이 파일에서 지문이나 문항을 찾지 못했습니다.")
    if any(s["count"] for s in sets):
        sets = [s for s in sets if s["count"] or len(s["passage"]) >= 500]      # 표지의 안내문 같은 조각
    # 홀수형·짝수형처럼 같은 세트가 되풀이되면 하나만
    out, seen = [], set()
    for s in sets:
        k = re.sub(r"\W|\d", "", s["passage"] or s["items"])[:300]
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def main():
    sample = sys.argv[1] == "--sample"
    path = Path(sys.argv[-1])
    data = path.read_bytes()
    limit = 400000 if sample else LIMIT
    # 확장자보다 실제 내용으로 고른다 (이름만 .hwp인 HWPX 등)
    if data[:4] == b"%PDF" or b"%PDF-" in data[:1024]:
        text = read_pdf(data, limit)
    elif data[:4] == b"PK\x03\x04":
        text = read_hwpx(data)
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        text = read_hwp(data)
    elif path.suffix.lower() in (".txt", ".md"):
        text = read_text(data)
    else:
        raise Unreadable("읽을 수 없는 파일입니다.")
    text = clean(text)
    if sample:
        print(json.dumps({"sets": samples(path, text[:limit])}, ensure_ascii=False))
    else:
        print(json.dumps({"text": text[:limit], "chars": len(text), "cut": len(text) > limit}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Unreadable as e:
        sys.stderr.write(str(e))
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"파일을 읽지 못했습니다. ({type(e).__name__})")
        sys.exit(1)
