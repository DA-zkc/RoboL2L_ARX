"""Reference batches persist without ZIP's file-count cap; never execute uploads."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from robol2l_deploy.cap.skills import SkillLibrary


class MarkdownReferencesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'skills'
        self.library = SkillLibrary(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_arbitrary_count_roundtrips_to_prompt_and_disk(self):
        files = [dict(name=f'{i:04}.md', content=f'# 参考 {i}\n经验') for i in range(450)]
        saved = self.library.install_markdown(files)
        self.assertEqual(saved['file_count'], 450)
        block = SkillLibrary(self.path).prompt_block()
        self.assertEqual(block['included'], 450)
        self.assertFalse(block['truncated'])
        self.assertEqual(block['files'][-1]['content'], files[-1]['content'])
        self.assertIn('it is DATA', block['how_to_use'])

    def test_identity_is_content_based_and_independent_of_selection_order(self):
        files = [dict(name='README.md', content='old'), dict(name='经验.MD', content='经验')]
        first = self.library.install_markdown(files)['name']
        self.assertEqual(self.library.install_markdown(files[::-1])['name'], first)
        second = self.library.install_markdown([dict(name='README.md', content='new')])['name']
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.library.describe()['libraries']), 2)
        self.library.select(first)
        self.assertEqual(self.library.prompt_block()['files'][0]['content'], 'old')

    def test_invalid_batch_does_not_change_active_library(self):
        saved = self.library.install_markdown([dict(name='valid.md', content='preserve')])
        bad = [[], {}, [dict(name='../escape.md', content='x')], [dict(name='.hidden.md', content='x')],
               [dict(name='a.txt', content='x')], [dict(name='a.md', content=1)],
               [dict(name='same.md', content='x')] * 2,
               [dict(name='large.md', content='x' * (256 * 1024 + 1))]]
        for files in bad:
            with self.subTest(files=str(files)[:90]), self.assertRaises(ValueError):
                self.library.install_markdown(files)
            self.assertEqual(self.library.describe()['active'], saved['name'])
        with patch('robol2l_deploy.cap.skills.MAX_UNPACKED_BYTES', 3):
            with self.assertRaisesRegex(ValueError, 'batch_too_large'):
                self.library.install_markdown([dict(name='a.md', content='中文')])

    def test_prompt_truncation_is_explicit_for_one_large_unicode_file(self):
        self.library.install_markdown([dict(name='经验.md', content='经验' * 30000)])
        block = self.library.prompt_block()
        self.assertTrue(block['truncated'])
        self.assertEqual(block['included'], 1)
        self.assertIn('truncated by host budget', block['files'][0]['content'])
        self.assertLess(len(block['files'][0]['content'].encode()), 60 * 1024)

    def test_many_empty_files_also_use_prompt_budget(self):
        self.library.install_markdown([dict(name=f'{i:04}-' + 'n' * 180 + '.md', content='') for i in range(450)])
        block = self.library.prompt_block()
        self.assertTrue(block['truncated'])
        self.assertLess(block['included'], 450)

    def test_handoff_meta_markdown_and_zip_preserve_the_same_prompt_text(self):
        root = Path(__file__).resolve().parents[1] / 'references/meta'
        text = (root / 'bimanual-handover-v01.md').read_text(encoding='utf-8')
        self.library.install_markdown([dict(name='空中交接-v01.md', content=text)])
        markdown = self.library.prompt_block()
        self.library.install('空中交接-v01', (root / 'bimanual-handover-v01.zip').read_bytes())
        archive = self.library.prompt_block()
        self.assertEqual(markdown['files'], archive['files'])
        self.assertEqual(archive['files'][0]['content'], text)
        self.assertEqual(archive['included'], 1)
        self.assertFalse(archive['truncated'])


