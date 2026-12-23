"""Integration checks use temporary targets; never install packages or touch desktop shortcuts."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
        for module in ['양식분석.py', '파일추출.py', '해설지추출.py']:
            self.assertTrue((self.source / module).is_file())

    def test_one_click_launcher(self):
        command = (self.source / 'Install.cmd').read_text(encoding='utf-8')
        self.assertIn('setup\\install.ps1" -OneClick', command)
        self.assertNotIn('-Interactive', command)
        self.assertTrue((self.source / 'setup/runtime.ps1').is_file())

    def test_one_click_clean_pc_and_repeat(self):
        """Run the actual CMD with a temporary Desktop and simulated package installers."""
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
        (base / 'Desktop').mkdir()
        for _ in range(2):
            result = subprocess.run([os.environ['ComSpec'], '/d', '/c', 'Install.cmd'], cwd=source,
                                    input=b'\r\n', capture_output=True, timeout=60,
                                    env=dict(os.environ, DOKSEO_TEST=str(base)))
            self.assert_ok(result)
        self.assertEqual((base / 'calls.txt').read_text().splitlines(), [
            'Python.Python.3.13', 'Anthropic.ClaudeCode', 'Google.AntigravityCLI',
            'PyMuPDF>=1.24', 'kiwipiepy>=0.25'])
        link = base / 'Desktop/독서 지문 제작기.lnk'
        self.assertTrue(link.is_file())
        self.check_shortcut(link, base / 'app')
        for name in ['독서 지문 제작기', 'Claude 로그인', 'Gemini 로그인']:
            self.assertTrue((base / 'Programs/독서 지문 제작기' / (name + '.lnk')).is_file())
        report = json.loads((base / 'app/설치점검.json').read_text(encoding='utf-8'))
        self.assertTrue(report['pdfLayout'] and report['spellKiwi'])

    def check_shortcut(self, link, app):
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
        self.assertTrue(info['target'].lower().endswith('powershell.exe'))

    def test_install_and_preserving_update(self):
        self.assert_ok(self.install())
        role = self.target / '집필자.md'
        role.write_text('사용자 고유 지침', encoding='utf-8')
        data = self.target / '결과/개인 작업.md'
        data.parent.mkdir(); data.write_text('preserve', encoding='utf-8')
        template = self.target / '양식/사용자/예시/.tr/source.xml'
        template.parent.mkdir(parents=True)
        template.write_bytes(b'local')
        server = self.target / 'server.ps1'
        server.write_bytes(b'old customized server')
        self.assert_ok(self.install())
        self.assertEqual(role.read_text(encoding='utf-8'), '사용자 고유 지침')
        self.assertEqual(data.read_text(encoding='utf-8'), 'preserve')
        self.assertEqual(template.read_bytes(), b'local')
        self.assertEqual(server.read_bytes(), (self.source / 'server.ps1').read_bytes())
        backups = list((self.target / '.setup-backups').glob('*/server.ps1'))
        self.assertTrue(any(p.read_bytes() == b'old customized server' for p in backups))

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
