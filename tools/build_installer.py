"""Build a self-contained Windows installation ZIP from an explicit file allowlist."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROLES = ['구조설계자.md', '집필자_구조검토.md', '집필자.md', '검토자.md',
         '문항제작자.md', '문항풀이자.md', '문항검토자.md', '최종검토자.md',
         '해설작성자.md', '해설검토자.md']


def build(output):
    names = ['Install.cmd', 'INSTALL.txt', 'README.md', 'CHANGELOG.md',
             '열기.ps1', 'server.ps1', 'loop.ps1', 'ui.ps1', '기출색인.py',
             '파일추출.py', '해설지추출.py', 'setup/install.ps1', 'setup/claude-login.ps1'] + ROLES
    names += ['지침백업/기본/' + name for name in ROLES]
    for folder, extensions in [('TR엔진', {'.py', '.ps1'}), ('화면', {'.html', '.css', '.js', '.ico', '.png'})]:
        names += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / folder).iterdir())
                  if p.is_file() and p.suffix in extensions]
    for folder in ['양식/OMEGA_독서', '양식/해설지']:
        names += [folder + '/' + name for name in ['원고.md', '양식프로필.json', '원본보기.pdf',
                  '.tr/project.json', '.tr/source.xml', '.tr/manuscript.md', '.tr/original.hwp']]
    names = sorted(set(names))
    try:
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = 'unknown'
    contents, files = {}, []
    for name in names:
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Missing or linked package file: {name}')
        data = path.read_bytes()
        # Windows PowerShell 5.1 needs a BOM to decode Korean source reliably.
        if path.suffix == '.ps1':
            data = b'\xef\xbb\xbf' + data.decode('utf-8-sig').encode('utf-8')
        if path.suffix == '.cmd':
            data = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8')
        contents[name] = data
        files.append({'path': name, 'sha256': hashlib.sha256(data).hexdigest(),
                      'preserve': name in ROLES or name.startswith('지침백업/기본/')})
    manifest = {'format': 1, 'package': 'dokseo-windows-setup', 'sourceRevision': revision,
                'files': files}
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
    print(json.dumps({'zip': str(output), 'files': len(files), 'sha256': digest}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    build(parser.parse_args().output)
