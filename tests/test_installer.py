"""Integration checks use temporary targets; never install packages or touch desktop shortcuts."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import re
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PS = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'


@unittest.skipUnless(os.name == 'nt', 'Windows installer')
class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='dokseo-installer-tests-')
        cls.base = Path(cls.temp.name)
        cls.archive = cls.base / 'package.zip'
        subprocess.run([sys.executable, str(ROOT / 'tools/build_installer.py'), '--output', str(cls.archive)], check=True, capture_output=True)
        with zipfile.ZipFile(cls.archive) as z:
            cls.names = z.namelist()
            z.extractall(cls.base / 'extracted')
        cls.source = cls.base / 'extracted/DokseoSetup'
        cls.manifest = json.loads((cls.source / 'setup/manifest.json').read_text(encoding='utf-8'))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(dir=self.base, prefix='case-')
        self.target = Path(self.case.name) / '설치 경로 with spaces'

    def tearDown(self):
        self.case.cleanup()

    def install(self, source=None, extra=()):
        return subprocess.run([str(PS), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                               str((source or self.source) / 'setup/install.ps1'), '-InstallDir',
                               str(self.target), '-FilesOnly', '-NoShortcuts', *extra], capture_output=True, timeout=60)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout.decode('utf-8', errors='replace'))

    def test_archive_allowlist_and_hashes(self):
        for forbidden in ['결과/', '기출/', '.git/', '__pycache__/', 'tr_lib/']:
            self.assertFalse(any(forbidden in p for p in self.names if '기출/내장/' not in p), forbidden)   # 내장 기출 세트는 일부러 넣는다
        for file in self.manifest['files']:
            path = self.source / file['path']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), file['sha256'])
            if path.suffix == '.ps1':
                self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
        self.assertFalse(any('/양식/' in p or '/.tr/' in p or p.lower().endswith(('.hwp', '.hwpx', '.pdf')) for p in self.names))
        self.assertTrue(any('/기출/내장/' in p for p in self.names))
        for area in ['인문', '사회', '과학']:
            self.assertIn(f'DokseoSetup/영역지침/{area}/문항검토자.md', self.names)
        for role in ['해설작성자.md', '영역지침/과학/해설작성자.md', '지침백업/기본/해설작성자.md']:
            text = (self.source / role).read_text(encoding='utf-8')
            self.assertNotRegex(text, '회사 해설지|크립키|OMEGA')      # 회사 해설지 문장은 나가지 않는다
            self.assertIn('### 2-7. 오답 해설', text)
        roles = [f for f in self.manifest['files'] if f.get('guide') == 'role']
        self.assertEqual(len(roles), 13 + 33)
        self.assertTrue(all(f['need'] for f in roles))
        for f in roles + [f for f in self.manifest['files'] if f.get('guide') == 'rules']:
            self.assertEqual((self.source / f['path']).read_bytes(), (self.source / '지침백업/기본' / f['path']).read_bytes())
        for module in ['양식분석.py', '파일추출.py', '해설지추출.py']:
            self.assertTrue((self.source / module).is_file())

    def test_one_click_launcher(self):
        command = (self.source / 'Install.cmd').read_text(encoding='utf-8')
        self.assertIn('setup\\install.ps1" -OneClick', command)
        self.assertNotIn('-Interactive', command)
        self.assertTrue((self.source / 'setup/runtime.ps1').is_file())

    def simulated(self):
        """바탕화면·설치 위치를 임시 폴더로 돌리고 내려받기를 흉내 내는 설치 묶음"""
        base = Path(self.case.name)
        source = base / 'DokseoSetup'
        shutil.copytree(self.source, source)
        setup = source / 'setup/install.ps1'
        text = setup.read_text(encoding='utf-8-sig')
        # Keep every destination inside the test. WinGet, pip, and tool probes are simulated.
        overrides = r"""
function Install-WinGetPackage($id) {
    Add-Content -LiteralPath "$env:DOKSEO_TEST\calls.txt" -Value $id
    New-Item -Path "$env:DOKSEO_TEST\$id" -ItemType File | Out-Null
}
function Find-Python {
    if (Test-Path "$env:DOKSEO_TEST\Python.Python.3.13") { return @{Version='3.13'; Exe='python.exe'} }
}
function Find-VerifiedCli($name) {
    $id = if ($name -eq 'claude') { 'Anthropic.ClaudeCode' } else { 'Google.AntigravityCLI' }
    if (Test-Path "$env:DOKSEO_TEST\$id") { return @{Version='1.0'} }
}
function Test-PythonFeature($python, $lib, $feature) { return (Test-Path -LiteralPath $lib) }
function Install-PythonFeature($python, $lib, $package) {
    Add-Content -LiteralPath "$env:DOKSEO_TEST\calls.txt" -Value $package
    New-Item -Path $lib -ItemType Directory -Force | Out-Null
}
"""
        for old, new in [
            ("(Join-Path $env:LOCALAPPDATA 'DokseoPassageGenerator')", "(Join-Path $env:DOKSEO_TEST 'app')"),
            ("[Environment]::GetFolderPath('Desktop')", "(Join-Path $env:DOKSEO_TEST 'Desktop')"),
            ("[Environment]::GetFolderPath('Programs')", "(Join-Path $env:DOKSEO_TEST 'Programs')"),
            ('Join-Path $env:ProgramData "DokseoAI', 'Join-Path $env:DOKSEO_TEST "DokseoAI'),
            ('Join-Path $env:USERPROFILE "Downloads', 'Join-Path $env:DOKSEO_TEST "Downloads'),
            ('    $python = Find-Python\n', overrides + '\n    $python = Find-Python\n'),
        ]:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        setup.write_text(text, encoding='utf-8-sig')
        manifest_path = source / 'setup/manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        item = next(f for f in manifest['files'] if f['path'] == 'setup/install.ps1')
        item['sha256'] = hashlib.sha256(setup.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        return base, source

    def run_cmd(self, base, folder, **env):
        return subprocess.run([os.environ['ComSpec'], '/d', '/c', 'Install.cmd'], cwd=folder, input=b'\r\n', capture_output=True, timeout=90,
                              env={**{k: v for k, v in os.environ.items() if k.upper() != 'NODEFAULTCURRENTDIRECTORYINEXEPATH'}, 'DOKSEO_TEST': str(base), **env})

    def test_one_click_clean_pc_and_repeat(self):
        """Run the actual CMD with a temporary Desktop and simulated package installers."""
        base, source = self.simulated()
        (base / 'Desktop').mkdir()
        for _ in range(2):
            self.assert_ok(self.run_cmd(base, source))
        self.assertEqual((base / 'calls.txt').read_text().splitlines(), [
            'Python.Python.3.13', 'Anthropic.ClaudeCode', 'Google.AntigravityCLI',
            'PyMuPDF==1.28.2', 'kiwipiepy==0.26.0', 'litert-lm-api==0.21.0'])
        link = base / 'Desktop/독서 지문 제작기.lnk'
        self.assertTrue(link.is_file())
        self.check_shortcut(link, base / 'app')
        for name in ['독서 지문 제작기', 'Claude 로그인', 'Gemini 로그인']:
            self.assertTrue((base / 'Programs/독서 지문 제작기' / (name + '.lnk')).is_file())
        report = json.loads((base / 'app/설치점검.json').read_text(encoding='utf-8'))
        self.assertTrue(report['pdfLayout'] and report['spellKiwi'] and report['localAI'])
        self.assertEqual(report['localAIModel'], '')

    def check_shortcut(self, link, app, whole=True):
        script = """
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:DOKSEO_LINK)
@{arguments=$s.Arguments; working=$s.WorkingDirectory; target=$s.TargetPath} | ConvertTo-Json -Compress
"""
        result = subprocess.run([str(PS), '-NoProfile', '-Command', script],
                                env=dict(os.environ, DOKSEO_LINK=str(link)), capture_output=True, timeout=30)
        self.assert_ok(result)
        info = json.loads(result.stdout.decode('utf-8-sig'))
        self.assertIn(str(app / '열기.ps1'), info['arguments'])
        self.assertEqual(info['working'], str(app))
        if whole:
            self.assertTrue(info['target'].lower().endswith('powershell.exe'))

    def test_one_click_from_zip_window(self):
        """ZIP 창에서 바로 누르면 Install.cmd 하나만 풀린다 → ZIP을 찾아 풀고 진행한다."""
        self.zip_window('DokseoSetup-Windows (1).zip')

    def zip_window(self, name, other=''):
        base, source = self.simulated()
        zips = base / '받은 파일'; zips.mkdir()
        with zipfile.ZipFile(zips / name, 'w') as z:
            for p in source.rglob('*'):
                if p.is_file():
                    z.write(p, 'DokseoSetup/' + p.relative_to(source).as_posix())
        if other:      # 더 나중에 받은 다른 ZIP이 있어도 헷갈리지 않아야 한다
            time.sleep(0.1); (zips / other).write_bytes(b'not a zip')
        alone = base / 'Temp1_DokseoSetup-Windows.zip'; alone.mkdir()
        cmd = (source / 'Install.cmd').read_text(encoding='ascii')      # 시험에서는 진짜 다운로드 폴더·바탕화면을 보지 않게
        cmd = cmd.replace("(New-Object -ComObject Shell.Application).Namespace('shell:Downloads').Self.Path,[Environment]::GetFolderPath('Desktop')", '$null')
        self.assertNotIn('shell:Downloads', cmd)
        (alone / 'Install.cmd').write_bytes(cmd.replace('\n', '\r\n').encode('ascii'))
        (base / 'Desktop').mkdir(); temp = base / 'temp'; temp.mkdir()
        self.assert_ok(self.run_cmd(base, alone, DOKSEO_ZIPDIR=str(zips), TEMP=str(temp)))
        self.assertTrue((base / 'app/server.ps1').is_file())
        self.assertEqual([p.name for p in temp.glob('DokseoSetup-*')], [])
        # ZIP을 못 찾으면 압축을 풀라고 알리고 아무것도 하지 않는다
        result = self.run_cmd(base, alone, DOKSEO_ZIPDIR='', TEMP=str(temp))
        self.assertEqual(result.returncode, 1)

    def test_other_program_shortcut_is_kept(self):
        base, source = self.simulated()
        other = base / '원본'; other.mkdir(); (other / '열기.ps1').write_text('#')
        (base / 'Desktop').mkdir()
        make = '$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);$s.TargetPath="powershell.exe";$s.Arguments=\'-File "\'+$env:APP+\'\\열기.ps1"\';$s.WorkingDirectory=$env:APP;$s.Save()'
        link = base / 'Desktop/독서 지문 제작기.lnk'
        subprocess.run([str(PS), '-NoProfile', '-Command', make], env=dict(os.environ, LNK=str(link), APP=str(other)), check=True, timeout=30)
        for _ in range(2):
            self.assert_ok(self.run_cmd(base, source))
        self.check_shortcut(link, other, False)
        self.check_shortcut(base / 'Desktop/독서 지문 제작기 (설치판).lnk', base / 'app')

    def test_update_follows_shortcut_to_custom_folder(self):
        base, source = self.simulated(); (base / 'Desktop').mkdir()
        custom = base / '다른 위치'
        result = subprocess.run([str(PS), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(source / 'setup/install.ps1'), '-OneClick', '-InstallDir', str(custom)],
                                capture_output=True, timeout=90, env=dict(os.environ, DOKSEO_TEST=str(base)))
        self.assert_ok(result)
        (custom / 'server.ps1').write_bytes(b'old')
        self.assert_ok(self.run_cmd(base, source))
        self.assertEqual((custom / 'server.ps1').read_bytes(), (source / 'server.ps1').read_bytes())
        self.assertFalse((base / 'app').exists())

    def package(self, change):
        """지침을 바꾼 '예전 판' 설치 묶음"""
        source = Path(self.case.name) / '예전 판'
        shutil.copytree(self.source, source)
        path = source / 'setup/manifest.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        for name, data in change.items():
            (source / name).write_bytes(data)
            next(f for f in manifest['files'] if f['path'] == name)['sha256'] = hashlib.sha256(data).hexdigest()
        path.write_text(json.dumps(manifest), encoding='utf-8')
        return source

    def test_update_guides(self):
        read = lambda name: (self.source / name).read_bytes()
        old = '# 옛 지침\n### 2. 옛 제목\n'.encode()
        area = '영역지침/인문/문항검토자.md'
        change = {name: old for name in ['집필자.md', '검토자.md', area]}
        change['맞춤법/내규칙.txt'] = '# 옛 규칙\n'.encode()
        self.assert_ok(self.install(self.package(change)))
        # 손대지 않은 것: 집필자.md / 제목은 다 있고 글만 고친 것: 최종검토자.md / 옛 지침을 고친 것: 검토자.md, 영역 지침
        mine = read('최종검토자.md') + '\n- 내가 더한 기준\n'.encode()
        (self.target / '최종검토자.md').write_bytes(mine)
        for name in ['검토자.md', area]:
            (self.target / name).write_bytes(old + '- 내가 더한 기준\n'.encode())
        (self.target / '맞춤법/내규칙.txt').write_text('# 옛 규칙\n! 준실재론\n내말 → 내 말\n', encoding='utf-8')
        result = self.install(); self.assert_ok(result)
        self.assertEqual((self.target / '집필자.md').read_bytes(), read('집필자.md'))
        self.assertEqual((self.target / '최종검토자.md').read_bytes(), mine)
        self.assertEqual((self.target / '지침백업/기본/최종검토자.md').read_bytes(), read('최종검토자.md'))
        for name, label in [('검토자.md', '검토자'), (area, '인문_문항검토자')]:
            self.assertEqual((self.target / name).read_bytes(), read(name))
            saved = list((self.target / '지침백업').glob(label + '_내가고친판_*.md'))
            self.assertEqual(len(saved), 1); self.assertIn('내가 더한 기준', saved[0].read_text(encoding='utf-8'))
        rules = (self.target / '맞춤법/내규칙.txt').read_text(encoding='utf-8')
        self.assertIn('디지탈 → 디지털', rules); self.assertIn('! 준실재론', rules); self.assertIn('내말 → 내 말', rules)
        # 한 번 더 해도 줄이 늘지 않는다
        self.assert_ok(self.install())
        again = (self.target / '맞춤법/내규칙.txt').read_text(encoding='utf-8')
        self.assertEqual(again.count('내말 → 내 말'), 1); self.assertEqual(again.count('! 준실재론'), rules.count('! 준실재론'))
        self.assertEqual((self.target / '최종검토자.md').read_bytes(), mine)

    def personal(self):
        """전용 판(한글 양식과 원래 해설 견본을 담은 묶음)을 풀어 둔 폴더"""
        if not list((ROOT / '양식').rglob('.tr/source.xml')):
            self.skipTest('이 폴더에는 한글 양식이 없습니다')
        archive = Path(self.case.name) / 'personal.zip'
        subprocess.run([sys.executable, str(ROOT / 'tools/build_installer.py'), '--personal', '--output', str(archive)], check=True, capture_output=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(Path(self.case.name) / 'personal')
        return Path(self.case.name) / 'personal/DokseoSetup'

    def test_personal_edition_over_general(self):
        source = self.personal()
        manifest = json.loads((source / 'setup/manifest.json').read_text(encoding='utf-8'))
        forms = [f for f in manifest['files'] if f.get('form')]
        xmls = [f for f in forms if f['path'].endswith('/.tr/source.xml')]
        self.assertEqual(manifest['edition'], 'personal'); self.assertTrue(xmls)
        self.assertEqual({f['form'] for f in forms}, {f['form'] for f in xmls})
        self.assertFalse(any('/결과/' in f['path'] or '_올림' in f['path'] for f in manifest['files']))
        for role in ['해설작성자.md', '해설검토자.md']:
            self.assertEqual((source / role).read_bytes(), (ROOT / role).read_bytes())
        # 일반판 위에 덮으면 양식이 생기고 해설 지침이 원래 견본으로 바뀐다
        self.assert_ok(self.install())
        self.assertNotEqual((self.target / '해설작성자.md').read_bytes(), (source / '해설작성자.md').read_bytes())
        self.assert_ok(self.install(source))
        for f in manifest['files']:
            self.assertEqual(hashlib.sha256((self.target / f['path']).read_bytes()).hexdigest(), f['sha256'], f['path'])
        # 프로그램이 다시 분석한 설정은 그대로 두고, 빠진 파일만 채운다
        folder = self.target / xmls[0]['form']
        (folder / '양식설정.json').write_text('{"다시": "분석"}', encoding='utf-8'); (folder / '원고.md').unlink()
        self.assert_ok(self.install(source))
        self.assertEqual((folder / '양식설정.json').read_text(encoding='utf-8'), '{"다시": "분석"}')
        self.assertTrue((folder / '원고.md').is_file())
        # 이 PC에서 새로 넣은 양식은 덮어쓰지 않는다
        (folder / '.tr/source.xml').write_bytes(b'mine')
        result = self.install(source); self.assert_ok(result)
        self.assertEqual((folder / '.tr/source.xml').read_bytes(), b'mine')
        self.assertEqual((folder / '양식설정.json').read_text(encoding='utf-8'), '{"다시": "분석"}')
        self.assertIn('이 PC에서 넣은 한글 양식은 그대로', result.stdout.decode('utf-8', errors='replace'))

    def test_personal_edition_updates_shipped_form(self):
        source = self.personal()
        path = source / 'setup/manifest.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        item = next(f for f in manifest['files'] if f['path'].endswith('/.tr/source.xml'))
        new = (source / item['path']).read_bytes()
        (source / item['path']).write_bytes(b'old form'); digest = item['sha256']
        item['sha256'] = hashlib.sha256(b'old form').hexdigest(); path.write_text(json.dumps(manifest), encoding='utf-8')
        self.assert_ok(self.install(source))
        config = self.target / item['form'] / '양식설정.json'
        config.write_text('{}', encoding='utf-8')
        (source / item['path']).write_bytes(new); item['sha256'] = digest; path.write_text(json.dumps(manifest), encoding='utf-8')
        self.assert_ok(self.install(source))
        self.assertEqual((self.target / item['path']).read_bytes(), new)
        self.assertEqual(config.read_bytes(), (source / item['form'] / '양식설정.json').read_bytes())
        # 그 뒤 일반판으로 업데이트해도 양식은 지워지지 않는다
        self.assert_ok(self.install())
        self.assertEqual((self.target / item['path']).read_bytes(), new)

    def test_personal_zip_window(self):
        """ZIP 창에서 눌러도 일반판 ZIP이 아니라 전용 ZIP을 찾아 설치한다."""
        self.source = self.personal()
        self.zip_window('DokseoSetup-Personal (1).zip', other='DokseoSetup-Windows.zip')
        self.assertTrue(list((Path(self.case.name) / 'app/양식').rglob('source.xml')))

    def test_update_keeps_user_files(self):
        self.assert_ok(self.install())
        data = self.target / '결과/개인 작업.md'
        data.parent.mkdir(); data.write_text('preserve', encoding='utf-8')
        template = self.target / '양식/사용자/예시/.tr/source.xml'
        template.parent.mkdir(parents=True)
        template.write_bytes(b'local')
        server = self.target / 'server.ps1'
        server.write_bytes(b'old customized server')
        self.assert_ok(self.install())
        self.assertEqual(data.read_text(encoding='utf-8'), 'preserve')
        self.assertEqual(template.read_bytes(), b'local')
        self.assertEqual(server.read_bytes(), (self.source / 'server.ps1').read_bytes())
        backups = list((self.target / '.setup-backups').glob('*/server.ps1'))
        self.assertTrue(any(p.read_bytes() == b'old customized server' for p in backups))
        state = json.loads((self.target / '.install-state.json').read_text(encoding='utf-8'))
        self.assertRegex(state['version'], r'^20\d\d-\d\d-\d\d$')

    def running(self, name):
        """설치 폴더의 스크립트가 도는 것처럼 보이는 프로세스"""
        script = self.target / name
        script.write_bytes(b'\xef\xbb\xbf' + 'Start-Sleep 60'.encode())
        p = subprocess.Popen([str(PS), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)], stdin=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        time.sleep(1.5)
        return p

    def test_idle_server_is_stopped(self):
        self.assert_ok(self.install())
        p = self.running('server.ps1')
        self.assert_ok(self.install())
        self.assertIsNotNone(p.wait(10))
        self.assertEqual((self.target / 'server.ps1').read_bytes(), (self.source / 'server.ps1').read_bytes())

    def test_running_job_blocks_update(self):
        self.assert_ok(self.install())
        server = self.running('server.ps1'); job = self.running('loop.ps1')
        self.assertEqual(self.install().returncode, 1)
        self.assertIsNone(job.poll()); self.assertIsNone(server.poll())
        self.assertIn(b'Start-Sleep', (self.target / 'loop.ps1').read_bytes())

    def test_empty_existing_target(self):
        self.target.mkdir()
        self.assert_ok(self.install())

    def test_unrelated_folder_refused(self):
        self.target.mkdir(); sentinel = self.target / 'keep.txt'; sentinel.write_text('keep')
        self.assertEqual(self.install().returncode, 1)
        self.assertEqual(sentinel.read_text(), 'keep')
        self.assertFalse((self.target / 'server.ps1').exists())

    def test_tampered_package_refused(self):
        source = Path(self.case.name) / 'tampered'
        shutil.copytree(self.source, source)
        (source / 'server.ps1').write_bytes(b'tampered')
        self.assertEqual(self.install(source).returncode, 1)
        self.assertFalse(self.target.exists())

    def test_traversal_refused(self):
        source = Path(self.case.name) / 'traversal'
        shutil.copytree(self.source, source)
        manifest = json.loads((source / 'setup/manifest.json').read_text(encoding='utf-8'))
        manifest['files'][0]['path'] = '../outside.txt'
        (source / 'setup/manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        self.assertEqual(self.install(source).returncode, 1)
        self.assertFalse(self.target.exists())

    def test_copy_failure_rolls_back(self):
        self.assert_ok(self.install())
        server = self.target / 'server.ps1'; server.write_bytes(b'old server for rollback')
        # A file blocks a late directory creation; earlier overwritten files must be restored.
        shutil.rmtree(self.target / '화면')
        (self.target / '화면').write_text('blocker')
        self.assertEqual(self.install().returncode, 1)
        self.assertEqual(server.read_bytes(), b'old server for rollback')

    def test_same_source_refused(self):
        self.target = self.source
        self.assertEqual(self.install().returncode, 1)

    def test_check_only_is_read_only(self):
        self.assert_ok(self.install())
        (self.target / '집필자.md').write_text('수정한 지침', encoding='utf-8')
        before = {p.relative_to(self.target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.target.rglob('*') if p.is_file()}
        result = subprocess.run([str(PS), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                                 str(self.target / 'setup/install.ps1'), '-CheckOnly'], capture_output=True, timeout=60)
        self.assertIn(result.returncode, [0, 2], result.stdout.decode('utf-8', errors='replace'))
        after = {p.relative_to(self.target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in self.target.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

if __name__ == '__main__':
    unittest.main(verbosity=2)
