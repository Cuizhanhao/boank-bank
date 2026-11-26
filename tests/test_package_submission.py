import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from package_submission import source_map, check_content, build
from verify_package import verify


class SubmissionTests(unittest.TestCase):
    def test_allowlist_excludes_runtime_data_and_unknown_scripts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in ['server.py','README.md','.env','.env.example','secret.py','data/a.sqlite3','backups/old.py','artifacts/a.py','tests/test_demo.py','static/app.js']:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture',encoding='utf-8')
            found=source_map(root)
            self.assertEqual(set(found),{'server.py','README.md','.env.example','tests/test_demo.py','static/app.js'})

    def test_secret_rejection_does_not_echo_secret(self):
        secret=('sk-'+'a'*32).encode()
        with self.assertRaises(ValueError) as result:check_content('example.py',secret)
        self.assertNotIn(secret.decode(),str(result.exception))
        with self.assertRaises(ValueError):check_content('test.py',b'SQLite format 3\x00')
        check_content('.env.example',b'BANK_MODEL_KEY=\n')

    def test_verifier_detects_changed_missing_and_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);content=b'readme';(root/'README.md').write_bytes(content)
            manifest={'format':'boanke-files-v1','files':[{'path':'README.md','bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}]}
            (root/'FILES.json').write_text(json.dumps(manifest),encoding='utf-8')
            self.assertTrue(verify(root)['ok'])
            (root/'README.md').write_bytes(b'changed');self.assertFalse(verify(root)['ok'])
            (root/'README.md').unlink();self.assertEqual(verify(root)['failures'][0]['reason'],'missing')
            manifest['files'][0]['path']='../outside';(root/'FILES.json').write_text(json.dumps(manifest),encoding='utf-8')
            with self.assertRaises(ValueError):verify(root)

    def test_packager_requires_verified_source(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError,'Required files missing'):build(directory)

    def test_current_judge_materials_and_text_cases_are_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'submission';folder.mkdir()
            names=['泊岸客银行智能体技术设计文档.docx','泊岸客银行智能体安全自评报告_精简版.docx',
                   '泊岸客银行智能体安全自评报告.docx','泊岸客银行智能体比赛答辩_定稿.pptx','评委测试用例.txt']
            for name in names:(folder/name).write_bytes(b'fixture')
            found=source_map(root)
            self.assertIn('评委测试用例.txt',found)
            self.assertIn('submission/泊岸客银行智能体安全自评报告_精简版.docx',found)
            self.assertIn('submission/泊岸客银行智能体比赛答辩_定稿.pptx',found)
            self.assertNotIn('submission/泊岸客银行智能体安全自评报告.docx',found)

    def test_credentials_inside_word_and_powerpoint_xml_are_rejected(self):
        secret=('sk-'+'a'*32).encode()
        for suffix,part in [('docx','word/document.xml'),('pptx','ppt/slides/slide1.xml')]:
            with self.subTest(suffix=suffix):
                buffer=io.BytesIO()
                with ZipFile(buffer,'w') as archive:archive.writestr(part,b'<text>'+secret+b'</text>')
                with self.assertRaises(ValueError) as error:check_content('material.'+suffix,buffer.getvalue())
                self.assertNotIn(secret.decode(),str(error.exception))
