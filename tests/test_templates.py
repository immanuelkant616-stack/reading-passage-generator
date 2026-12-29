"""사용자 양식 등록과 원고 교체 검사. 한글 COM 대신 최소 HWPML 문서를 사용한다."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import 파일추출 as fx
import 양식분석 as templates
import 해설지추출 as hs
import tr_core
import tr_md

Q = ["[1~2] 다음 글을 읽고 물음에 답하시오.", "견본 지문을 읽고 내용과 일치하는 선지를 고른다."]
for n in (1, 2):
    Q += [f"{n}. 적절한 것은?"] + [f"{c} 견본 선지" for c in "①②③④⑤"]
HS = ["[1~2] 과학", "[지문 해설]", "견본 본문", "[문단별 핵심]", "1문단 | 견본 요약"]
for n in (1, 2):
    HS += [f"{n}. [정답] ②", "[출제 의도]", "견본 의도", "[정답 해설]", "② 견본 정답",
           "[오답 해설]", "① 견본 오답"]


def convert(lines):
    def export(mode, source, xml, pdf):
        root = ET.fromstring("<HWPML><HEAD><MAPPINGTABLE/></HEAD><BODY><SECTION/></BODY></HWPML>")
        section = root.find("BODY/SECTION")
        for line in lines:
            p = ET.SubElement(section, "P", ParaShape="0", Style="0")
            ET.SubElement(ET.SubElement(p, "TEXT", CharShape="0"), "CHAR").text = line
        ET.ElementTree(root).write(xml, encoding="utf-8")
        pdf.touch()
    return export


class TemplateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "등록.hwp"
        self.src.write_bytes(b'test')
        users = patch.multiple(templates, USER_TEMPLATES=self.root / 'q', USER_HS=self.root / 'hs', TEMPLATES=self.root / '기본 없음')
        users.start()
        self.addCleanup(users.stop)
        same = patch.object(fx, 'load_tpl_module', lambda: templates)
        same.start()
        self.addCleanup(same.stop)

    def register(self, kind, lines):
        with patch.object(tr_core, 'hancom', side_effect=convert(lines)):
            name, cfg = templates.add_template(self.src, '공통', kind=kind)
        return templates.template_path(name, kind), cfg

    def test_update_numbered_diagonal_footer_total(self):
        root = ET.fromstring('''
            <HWPML>
              <HEAD><MAPPINGTABLE><BORDERFILLLIST>
                <BORDERFILL Id="7" Slash="2"/>
              </BORDERFILLLIST></MAPPINGTABLE></HEAD>
              <BODY><SECTION>
                <P><TEXT><CHAR>16</CHAR></TEXT></P>
                <FOOTER><TABLE><ROW><CELL BorderFill="7"><PARALIST>
                  <P><TEXT><AUTONUM NumberType="Page"/><CHAR/></TEXT></P>
                  <P><TEXT><CHAR>16</CHAR></TEXT></P>
                </PARALIST></CELL></ROW></TABLE></FOOTER>
              </SECTION></BODY>
            </HWPML>
        ''')
        self.assertTrue(fx.update_footer_totals(root, 2))
        self.assertEqual(root.find('.//FOOTER//P[2]/TEXT/CHAR').text, '2')
        self.assertEqual(root.find('./BODY/SECTION/P/TEXT/CHAR').text, '16')
        self.assertFalse(fx.update_footer_totals(root, 2))

    def test_user_only(self):
        legacy = self.root / '해설지' / '.tr'
        legacy.mkdir(parents=True)
        for file in ['source.xml', 'manuscript.md']:
            (legacy / file).touch()
        for kind in ('q', 'hs'):
            self.assertEqual(templates.list_templates(kind), [])
            for name in ('', '해설지', '../해설지', '_올림', '..'):
                self.assertIsNone(templates.template_path(name, kind))
            with self.assertRaisesRegex(RuntimeError, '양식이 없습니다'):
                fx.template_dir('', kind)

    def test_failed_replacement_preserves_existing_template(self):
        project, cfg = self.register('q', Q)
        with self.assertRaises(ValueError):
            self.register('q', ['본문만 있는 파일'])
        self.assertEqual(templates.load_config(project)['xml'], cfg['xml'])

    def test_no_sample_text_after_replacing_two_items_with_one(self):
        for kind, lines in [('q', Q), ('hs', HS)]:
            with self.subTest(kind=kind):
                project, cfg = self.register(kind, lines)
                self.assertEqual(project.parent, self.root / kind)
                self.assertEqual([t['name'] for t in templates.list_templates(kind)], ['공통'])
                original = (project / '원고.md').read_text(encoding='utf-8')
                self.assertNotIn(tr_md.FURNITURE_MARK, original)
                if kind == 'q':
                    data = fx.parse_md('[지문]\n새 원고\n[문항]\n1. 새 발문은?\n① 가\n② 나\n③ 다\n④ 라\n⑤ 마')
                    with patch.dict(fx.TPL, cfg=cfg, src=tr_core.Document.read(project / '.tr/source.xml', project)):
                        edited, *_ = fx.build_generic(data, original, cfg, 7, '', 1, self.root)
                else:
                    data = hs.parse_hs('【분야】 과학\n【지문 해설】\n새 원고\n【문항 1】 정답 ①\n【정답 해설】\n① 새 답', self.fail)
                    edited = hs.build_hs_generic(fx, data, original, cfg, 7, '', lambda _: None)
                request, report = fx.compile_for_project(project, edited, allow_large_delete=True)
                self.assertTrue(report.complete)
                ops, _, _ = tr_core.normalize_request(request)
                doc = tr_core.Document.read(project / '.tr/source.xml', project)
                doc, errors = tr_core.apply_edits(doc, ops, strict=True)
                self.assertFalse(errors)
                body = ''.join(doc.root.find('BODY').itertext())
                self.assertIn('새 원고', body)
                self.assertIn('7.', body)
                self.assertNotIn('견본', body)
