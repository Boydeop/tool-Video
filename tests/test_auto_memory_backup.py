"""Portable history survives media deletion and restores independently of SQLite."""
import base64
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from qa_fixtures import grant_qa
from studio.database import DuplicateQuestion, Store
from studio.keys import write_keys
from studio.service import Service
from studio.webapp import create_server
from test_krdict_review_thumbnails import quiz


class AutoMemoryBackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.service = Service(self.root / 'app')
        self.store = self.service.store
        self.qid = self.store.insert_question(quiz())

    def test_successful_render_snapshots_history_before_mp4_is_created(self):
        grant_qa(self.store, [self.qid])
        write_keys('gemini', 'PRIVATE_API_KEY_NOT_IN_MEMORY')
        def render(questions, path, **kwargs):
            history = gzip.decompress(self.store.memory_backup_path().read_bytes()).decode('utf-8')
            self.assertIn('물', history)
            self.assertNotIn('PRIVATE_API_KEY_NOT_IN_MEMORY', history)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'synthetic-video')
            return str(path)
        with patch('studio.service.render', side_effect=render), patch('studio.metadata.verify_metadata'), patch('studio.thumbnails.ensure_thumbnail'):
            video = Path(self.service.render_approved([self.qid], filename='lesson.mp4'))
        thumbnail = video.with_name('lesson_thumbnail.jpg')
        thumbnail.write_bytes(b'synthetic-thumbnail')
        cache = Path(self.service.production.settings()['cache_dir'])
        cache.mkdir(parents=True, exist_ok=True)
        audio = cache / ('a' * 64 + '.mp3')
        audio.write_bytes(b'synthetic-audio')
        video.unlink()
        thumbnail.unlink()
        self.assertEqual(self.service.clear_cache()['deleted'], 1)
        self.assertFalse(audio.exists())
        reopened = Service(self.service.root)
        self.assertEqual(reopened.store.memory_stats()['answers'], 1)
        with self.assertRaises(DuplicateQuestion):
            reopened.store.insert_question(quiz())
        self.assertEqual(len(reopened.store.list_videos()), 1)  # Registry and history remain.

    def test_backup_alone_restores_deduplication_on_another_machine(self):
        self.store.save_memory_backup()
        target = self.root / 'another-machine'
        target.mkdir()
        shutil.copyfile(self.store.memory_backup_path(), target / 'question-memory.jsonl.gz')
        restored = Service(target)
        self.assertEqual(restored.store.list_questions(), [])
        self.assertEqual(restored.store.memory_stats()['answers'], 1)
        with self.assertRaises(DuplicateQuestion):
            restored.store.insert_question(quiz())
        self.assertIn('물', ' '.join(restored.store.recent_prompts()))
        self.assertEqual(Service(target).store.memory_stats()['answers'], 1)

    def test_upgrade_creates_backup_from_existing_history_even_with_no_videos(self):
        self.store.memory_backup_path().unlink()
        upgraded = Service(self.service.root)
        data = gzip.decompress(upgraded.store.memory_backup_path().read_bytes()).decode('utf-8')
        self.assertIn('물', data)
        self.assertTrue(upgraded.store.memory_stats()['automatic_backup']['exists'])

    def test_failed_atomic_replace_keeps_previous_backup_and_removes_temp(self):
        self.store.save_memory_backup()
        previous = self.store.memory_backup_path().read_bytes()
        with patch('studio.memory.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.save_memory_backup()
        self.assertEqual(self.store.memory_backup_path().read_bytes(), previous)
        self.assertFalse(list(self.service.root.glob('question-memory*.tmp')))
        self.assertEqual(self.store.memory_stats()['answers'], 1)

    def test_backup_failure_prevents_render_and_cache_removal(self):
        cache = Path(self.service.production.settings()['cache_dir'])
        cache.mkdir(parents=True, exist_ok=True)
        audio = cache / ('b' * 64 + '.mp3')
        audio.write_bytes(b'audio')
        grant_qa(self.store, [self.qid])
        with patch.object(self.store, 'save_memory_backup', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.service.clear_cache()
            self.assertTrue(audio.exists())
            with patch('studio.service.render') as render:
                with self.assertRaises(OSError):
                    self.service.render_approved([self.qid])
                render.assert_not_called()

    def test_plain_and_compressed_backups_merge_idempotently(self):
        target = Store(self.root / 'other.sqlite3')
        for name in ('memory.jsonl.gz', 'memory.jsonl'):
            path = self.root / name
            self.store.export_memory(path)
            expected = 2 if name.endswith('.gz') else 0
            self.assertEqual(target.import_memory(path)['added'], expected)
            self.assertEqual(target.import_memory(path)['added'], 0)
            with self.assertRaises(ValueError):
                self.store.export_memory(path)

    def test_invalid_or_oversized_gzip_import_rolls_back_entire_merge(self):
        header = json.dumps({'format': 'thse-question-memory', 'version': 1})
        row = {'kind': 'prompt', 'value': 'Lịch sử thử', 'source_id': 'old', 'topic': 'Test', 'first_seen': '2026'}
        target = Store(self.root / 'empty.sqlite3')
        path = self.root / 'invalid.jsonl.gz'
        path.write_bytes(gzip.compress((header + '\n' + json.dumps(row) + '\n{}\n').encode()))
        with self.assertRaises(ValueError):
            target.import_memory(path)
        self.assertEqual(target.memory_stats()['questions_seen'], 0)
        path.write_bytes(gzip.compress((header + '\n' + json.dumps(row) + '\n').encode()))
        with self.assertRaises(ValueError):
            target.import_memory(path, max_uncompressed_bytes=20)
        self.assertEqual(target.memory_stats()['questions_seen'], 0)

    def test_corrupted_auto_backup_is_preserved_and_not_silently_replaced(self):
        path = self.store.memory_backup_path()
        path.write_bytes(b'broken-gzip')
        with self.assertRaisesRegex(ValueError, 'question-memory.jsonl.gz'):
            Service(self.service.root)
        self.assertEqual(path.read_bytes(), b'broken-gzip')
        self.assertEqual(self.store.memory_stats()['answers'], 1)

    def test_http_download_and_import_compressed_history(self):
        server = create_server(self.service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = 'http://127.0.0.1:' + str(server.server_address[1])
        try:
            with urllib.request.urlopen(base + '/api/memory/export?compressed=1', timeout=5) as response:
                archive = response.read()
                self.assertEqual(response.headers['Content-Type'], 'application/gzip')
            self.assertIn('물', gzip.decompress(archive).decode('utf-8'))
            def upload(data):
                request = urllib.request.Request(base + '/api/memory/import', data=json.dumps(data).encode(),
                    headers={'Content-Type': 'application/json'})
                return urllib.request.urlopen(request, timeout=5)
            with upload({'gzip_base64': base64.b64encode(archive).decode()}) as response:
                self.assertEqual(json.load(response)['added'], 0)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                upload({'gzip_base64': base64.b64encode(b'bad-gzip').decode()})
            self.assertEqual(caught.exception.code, 400)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                upload({'gzip_base64': 'not valid base64'})
            self.assertEqual(caught.exception.code, 400)
            self.assertEqual(self.store.memory_stats()['answers'], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


if __name__ == '__main__':
    unittest.main()
