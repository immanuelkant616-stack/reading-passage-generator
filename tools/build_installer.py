"""설치 ZIP 만들기: 허용한 파일만 담고, 회사 해설지 문장이 든 지침은 배포용 견본으로 바꿔 넣는다.

--personal은 만든 사람이 자기 PC에서만 쓰는 전용 판: 한글 양식과 원래 해설 견본을 그대로 담는다(남에게 주지 않는다)."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
AREAS = ('인문', '사회', '과학')
AREA_ROLES = ['자료조사자.md', '구조설계자.md', '집필자_구조검토.md', '집필자.md', '검토자.md',
              '문항제작자.md', '문항풀이자.md', '문항검토자.md', '최종검토자.md',
              '해설작성자.md', '해설검토자.md']
ROLES = AREA_ROLES + ['문장검토자.md', '자료요약자.md'] + [
    f'영역지침/{area}/{name}' for area in AREAS for name in AREA_ROLES]
RULES = '맞춤법/내규칙.txt'
HISTORY = ROOT / 'setup' / '지침이력.json'      # 전에 나눠 준 판의 지침 해시: 고치지 않은 지침인지 알아본다
STYLE = ROOT / 'setup' / '일반판' / '해설_문체기준.md'
# 배포판에 들어가면 안 되는 말(회사 해설지 견본의 소재, 이 PC의 경로·이름)
PRIVATE = r'새이솔|10\.8\.0\.\d|[A-Z]:\\\\?Users\\\\?[가-힣A-Za-z]|@gmail'
FORBIDDEN = re.compile(r'크립키|에브나인|밀리칸|채프먼|' + PRIVATE)
PERSONAL_NOTE = ('  • 한글 양식: 회사 서식·OMEGA 문제지·해설지 양식이 들어 있어 바로 추출할 수 있습니다.\n'
                 '    다른 양식을 쓰려면 [파일 추출]의 [＋ 한글 파일로 양식 추가]에서 넣습니다.\n')


def once(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f'{name}: 배포용으로 바꿀 문장을 찾지 못했습니다(지침이 바뀜): {old[:40]}')
    return text.replace(old, new)


def public_text(name, text):
    """배포판에 맞게 바꾼 지침"""
    leaf = name.rsplit('/', 1)[-1]
    if leaf == '해설작성자.md':
        style = STYLE.read_text(encoding='utf-8-sig').strip() + '\n\n'
        text, n = re.subn(r'(?ms)^## 2\. .*?(?=^## 3\. )', lambda m: style, text)
        if n != 1:
            raise ValueError(f'{name}: 2절을 찾지 못했습니다.')
        for a, b in [
            ('원고는 스크립트가 회사 해설지 한글 양식(OMEGA 국어 영역 해설)에 그대로 옮긴다.', '원고는 스크립트가 사용자가 고른 한글 해설지 양식에 그대로 옮긴다.'),
            ('**회사 해설지의 문체와 구성을 그대로 따른다.** 2절의 견본이 기준이다.', '**2절 견본의 문체와 구성을 그대로 따른다.**'),
            ('예: `기원 본질주의와 인공물의 본질`, `오존층의 자외선 흡수 원리와 오존층 파괴 방지 협약`', '예: `기억의 본질과 사회적 형성`, `교량의 진동 원리와 단면 설계`'),
            ('예: `(가)의 논의를 (나)가 하나로 묶어 반박하는 구조`', '예: `(가)가 나눈 두 기억을 (나)가 하나의 과정으로 다시 잇는 구조`'),
            ('`수능특강 96쪽 「크립키의 기원 본질주의」`처럼 교재·쪽·글 제목', '`교재 이름 00쪽 「글 제목」`처럼 교재·쪽·글 제목'),
            ('(2~8자: `오존`, `생성 과정`, `결과`)', '(2~8자: `원인`, `생성 과정`, `결과`)'),
        ]:
            if a in text:
                text = once(text, a, b, name)
            elif b not in text:
                raise ValueError(f'{name}: 배포용 문장을 찾지 못했습니다: {a[:40]}')
    elif leaf == '해설검토자.md':
        original = '해설 작성자 지침 2절의 회사 해설지 견본이다'
        replacement = '해설 작성자 지침 2절의 견본이다'
        if original in text:
            text = once(text, original, replacement, name)
        elif replacement not in text:
            raise ValueError(f'{name}: 배포용 검토 지침 문장을 찾지 못했습니다.')
    return text


def version():
    found = re.search(r'(?m)^## (20\d\d-\d\d-\d\d)', (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8-sig'))
    return found.group(1) if found else 'unknown'


def form_files():
    """{설치 경로: (원본 파일, 양식 폴더)} — 전용 판에만 넣는 한글 양식"""
    found = {}
    for source in sorted((ROOT / '양식').rglob('.tr/source.xml')):
        folder = source.parent.parent
        name = folder.relative_to(ROOT).as_posix()
        for p in sorted(folder.rglob('*')):
            if p.is_file() and p.suffix not in {'.log', '.tmp'}:
                found[p.relative_to(ROOT).as_posix()] = (p, name)
    if not found:
        raise ValueError('전용 판에 넣을 한글 양식이 없습니다.')
    return found


def personal_text(name, text):
    """전용 판에 맞게 바꾼 설치 파일·안내문"""
    if name == 'Install.cmd':      # ZIP 창에서 바로 누를 때 일반판 ZIP을 집지 않게
        return once(text, 'DokseoSetup-Windows*.zip', 'DokseoSetup-Personal*.zip', name)
    if name == 'INSTALL.txt':
        text = once(text, '독서 지문 제작기 | 설치·업데이트', '독서 지문 제작기 | 설치·업데이트 (전용 판 — 회사 양식이 들어 있으니 다른 사람에게 주지 마세요)', name)
        text = text.replace('DokseoSetup-Windows.zip', 'DokseoSetup-Personal.zip')
        text, n = re.subn(r'(?m)^  • 한글 양식: .*\n(?:    .*\n)+', lambda m: PERSONAL_NOTE, text)
        if n != 1:
            raise ValueError(f'{name}: 한글 양식 안내를 찾지 못했습니다.')
    return text


def package_files():
    """{설치 경로: 원본 파일}"""
    names = ['Install.cmd', 'INSTALL.txt', 'README.md', 'CHANGELOG.md',
             '열기.ps1', 'server.ps1', 'loop.ps1', 'rewind.ps1', 'area.ps1', 'ui.ps1', '기출색인.py', '첨부읽기.py',
             '파일추출.py', '해설지추출.py', '양식분석.py', '맞춤법점검.py', '로컬검토.py', '맞춤법/규칙.tsv', RULES,
             'setup/install.ps1', 'setup/runtime.ps1', 'setup/claude-login.ps1', 'setup/gemini-login.ps1', '대화상대.md'] + ROLES
    for folder, extensions in [('TR엔진', {'.py', '.ps1'}), ('화면', {'.html', '.css', '.js', '.ico', '.png', '.svg'})]:
        names += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / folder).iterdir())
                  if p.is_file() and p.suffix in extensions]
    # 프로그램에 내장한 기출 세트(예: 2028 예시문항 독서·작문) — 기출 폴더가 없는 PC에서도 '기출에서 고르기'에 보인다
    names += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / '기출' / '내장').rglob('*.md'))]
    files = {name: ROOT / name for name in names}
    # 되돌리기용 기본 지침도 지금 쓰는 지침과 같은 판으로 넣는다
    files.update({'지침백업/기본/' + name: ROOT / name for name in ROLES + [RULES]})
    return dict(sorted(files.items()))


def build(output, personal=False):
    try:
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = 'unknown'
    history = json.loads(HISTORY.read_text(encoding='utf-8-sig')) if HISTORY.is_file() else {}
    contents, files = {}, []
    forms = form_files() if personal else {}
    for name, path in {**package_files(), **{k: v[0] for k, v in forms.items()}}.items():
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Missing or linked package file: {name}')
        data = path.read_bytes()
        if name in forms:
            if b'@gmail' in data or '@gmail'.encode('utf-16-le') in data:
                raise ValueError(f'양식에 전자우편 주소가 있습니다: {name}')
            contents[name] = data
            files.append({'path': name, 'sha256': hashlib.sha256(data).hexdigest(), 'form': forms[name][1]})
            continue
        if personal and name in ('Install.cmd', 'INSTALL.txt'):
            data = personal_text(name, data.decode('utf-8-sig').replace('\r\n', '\n')).encode('utf-8-sig' if name.endswith('.txt') else 'ascii')
        if not personal and path.suffix == '.md' and path.name.startswith('해설'):
            data = public_text(name, data.decode('utf-8-sig').replace('\r\n', '\n')).encode('utf-8')
        # Windows PowerShell 5.1 needs a BOM to decode Korean source reliably.
        if path.suffix == '.ps1':
            data = b'\xef\xbb\xbf' + data.decode('utf-8-sig').encode('utf-8')
        if path.suffix == '.cmd':
            data = data.decode('ascii').replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii')
        if path.suffix in {'.md', '.txt', '.ps1', '.py', '.js', '.html', '.css', '.tsv'} and not name.startswith('기출/내장/'):
            bad = (re.compile(PRIVATE) if personal else FORBIDDEN).search(data.decode('utf-8-sig'))
            if bad:
                raise ValueError(f'배포판에 넣을 수 없는 말이 있습니다: {name} — {bad.group(0)}')
        contents[name] = data
        item = {'path': name, 'sha256': hashlib.sha256(data).hexdigest()}
        if name in ROLES or name == RULES:
            item['guide'] = 'rules' if name == RULES else 'role'
            item['known'] = history.get(name, [])
            if name != RULES:      # 프로그램이 읽는 제목: 고친 지침에 이것이 빠져 있으면 업데이트가 새 지침을 쓴다
                heads = re.findall(r'(?m)^#{2,4} [^(—\n]+', data.decode('utf-8-sig'))
                item['need'] = sorted({h.strip() for h in heads})
        files.append(item)
    ver = version()
    manifest = {'format': 1, 'package': 'dokseo-windows-setup', 'version': ver, 'sourceRevision': revision, 'files': files}
    if personal:
        manifest['edition'] = 'personal'
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(f'Output already exists: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = 'DokseoSetup/'
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED) as z:
        for name, data in contents.items():
            z.writestr(prefix + name, data)
        z.writestr(prefix + 'setup/manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(output.suffix + '.sha256').write_text(digest + '  ' + output.name + '\n', encoding='ascii')
    print(json.dumps({'zip': str(output), 'version': ver, 'files': len(files), 'sha256': digest}, ensure_ascii=False))
    return {f['path']: f['sha256'] for f in files if f.get('guide')}


def remember(hashes):
    """나눠 준 판으로 적어 둔다(다음 업데이트가 고치지 않은 지침을 알아보게)."""
    history = json.loads(HISTORY.read_text(encoding='utf-8-sig')) if HISTORY.is_file() else {}
    for name, value in hashes.items():
        if value not in history.setdefault(name, []):
            history[name].append(value)
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--release', action='store_true', help='실제로 나눠 줄 판: 지침 해시를 setup/지침이력.json에 적음')
    parser.add_argument('--personal', action='store_true', help='만든 사람 전용 판: 한글 양식과 원래 해설 견본까지 담음(남에게 주지 않음)')
    args = parser.parse_args()
    made = build(args.output, args.personal)
    if args.release:
        remember(made)
