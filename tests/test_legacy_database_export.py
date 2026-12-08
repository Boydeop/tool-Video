"""A downgrade export is a separate, paused copy with all current WAL data."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from qa_fixtures import grant_qa
from studio.database import Store
from studio.publication_schema import export_legacy_database
from studio import publication_schema
from studio.service import Service
from studio.webapp import create_server
from test_krdict_review_thumbnails import quiz


class LegacyDatabaseExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.service = Service(self.root / 'app')
        self.store = self.service.store
        self.qid = self.store.insert_question(quiz())
        grant_qa(self.store, [self.qid])
        self.target = self.root / 'legacy.sqlite3'

    def test_export_preserves_wal_rows_id_collisions_accounts_and_all_content(self):
        with closing(sqlite3.connect(self.store.path)) as writer, writer:
            writer.execute('PRAGMA wal_autocheckpoint=0')
            for index, status in enumerate(('scheduled', 'publishing', 'submitted', 'published', 'cancelled', 'needs_review')):
                writer.execute('''INSERT INTO jobs(id,video_path,caption,scheduled_at,status,
                    created_at,updated_at,target_key) VALUES(?,?,?,?,?,?,?,?)''',
                    (str(index), 'facebook-' + str(index), 'caption', '2099', status, '2000', '2000', 'original-page'))
                writer.execute('''INSERT INTO outbound_posts(id,video_path,platform,title,caption,
                    publish_at,status,created_at,updated_at,target_key) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (str(index), 'youtube-' + str(index), 'youtube', 'title', 'caption', '2099', status, '2000', '2000', 'original-channel'))
            writer.commit()
            self.assertGreater(Path(str(self.store.path) + '-wal').stat().st_size, 0)
            with self.assertRaisesRegex(sqlite3.OperationalError, 'views may not be indexed'):
                writer.execute('CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,scheduled_at)')
            result = export_legacy_database(self.store.path, self.target)
            self.assertEqual(result['paused_publications'], 6)
            self.assertEqual(writer.execute("SELECT COUNT(*) FROM publication_queue WHERE status='scheduled'").fetchone()[0], 2)
            self.assertEqual(writer.execute("SELECT type FROM sqlite_master WHERE name='jobs'").fetchone()[0], 'view')
        with closing(sqlite3.connect(self.target)) as saved, saved:
            objects = dict(saved.execute("SELECT name,type FROM sqlite_master WHERE name IN ('jobs','outbound_posts','publication_queue')"))
            self.assertEqual(objects, {'jobs': 'table', 'outbound_posts': 'table'})
            saved.execute('CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,scheduled_at)')
            saved.execute('CREATE INDEX IF NOT EXISTS outbound_due ON outbound_posts(status,publish_at)')
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 6)
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM outbound_posts').fetchone()[0], 6)
            self.assertEqual(saved.execute("SELECT target_key,status FROM jobs WHERE id='0'").fetchone(), ('original-page', 'needs_review'))
            self.assertEqual(saved.execute("SELECT target_key,status FROM outbound_posts WHERE id='0'").fetchone(), ('original-channel', 'needs_review'))
            self.assertEqual(saved.execute("SELECT status FROM outbound_posts WHERE id='3'").fetchone()[0], 'published')
            self.assertEqual(saved.execute("SELECT status FROM jobs WHERE id='4'").fetchone()[0], 'cancelled')
            self.assertEqual(saved.execute("SELECT status FROM outbound_posts WHERE id='5'").fetchone()[0], 'needs_review')
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM questions').fetchone()[0], 1)
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM question_memory').fetchone()[0], 2)
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM question_qa').fetchone()[0], 1)
            self.assertEqual(saved.execute('PRAGMA quick_check').fetchone()[0], 'ok')
        self.assertFalse(Path(str(self.target) + '-wal').exists())
        self.assertEqual(Store(self.target).get_questions([self.qid])[0], quiz())

    def test_failed_export_or_existing_destination_never_rewrites_source(self):
        self.target.write_bytes(b'keep-existing')
        with self.assertRaises(ValueError):
            export_legacy_database(self.store.path, self.target)
        self.assertEqual(self.target.read_bytes(), b'keep-existing')
        self.target.unlink()
        with patch('studio.publication_schema.os.link', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                export_legacy_database(self.store.path, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob('.*.tmp')))
        self.assertEqual(self.store.get_questions([self.qid])[0], quiz())

    def test_failure_between_materializations_does_not_change_live_schema(self):
        original = publication_schema._materialize_view
        def fail_second(connection, table):
            if table == 'outbound_posts':
                raise RuntimeError('interrupted conversion')
            return original(connection, table)
        with patch.object(publication_schema, '_materialize_view', side_effect=fail_second):
            with self.assertRaisesRegex(RuntimeError, 'interrupted conversion'):
                export_legacy_database(self.store.path, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob('.*.tmp')))
        with self.store.db() as connection:
            types = dict(connection.execute("SELECT name,type FROM sqlite_master WHERE name IN ('jobs','outbound_posts')"))
        self.assertEqual(types, {'jobs': 'view', 'outbound_posts': 'view'})

    def test_unmapped_rows_are_rejected_instead_of_discarded(self):
        with self.store.db(immediate=True) as connection:
            connection.execute('''INSERT INTO publication_queue(id,legacy,video_path,platform,
                publish_at,status,created_at,updated_at) VALUES('unmapped',2,'v.mp4','facebook',
                '2099','scheduled','2000','2000')''')
        with self.assertRaisesRegex(ValueError, 'ngoài ánh xạ'):
            export_legacy_database(self.store.path, self.target)
        self.assertFalse(self.target.exists())
        with self.store.db() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM publication_queue').fetchone()[0], 1)

    def test_pending_thumbnail_and_production_states_only_pause_in_copy(self):
        self.store.create_production_run('active', {'mode': 'manual'})
        with self.store.db(immediate=True) as connection:
            for state in ('pending', 'processing', 'completed'):
                connection.execute('''INSERT INTO youtube_thumbnail_jobs(video_id,video_path,image_path,
                    status,next_attempt,updated_at) VALUES(?,'v.mp4','v.jpg',?,'2000','2000')''', (state, state))
        export_legacy_database(self.store.path, self.target)
        with closing(sqlite3.connect(self.target)) as copy:
            self.assertEqual(copy.execute("SELECT status FROM production_runs WHERE id='active'").fetchone()[0], 'interrupted')
            states = dict(copy.execute('SELECT video_id,status FROM youtube_thumbnail_jobs'))
            self.assertEqual(states, {'pending': 'needs_review', 'processing': 'needs_review', 'completed': 'completed'})
        with self.store.db() as connection:
            self.assertEqual(connection.execute("SELECT status FROM production_runs WHERE id='active'").fetchone()[0], 'running')
            self.assertEqual(connection.execute("SELECT status FROM youtube_thumbnail_jobs WHERE video_id='pending'").fetchone()[0], 'pending')

    def test_http_download_is_legacy_sqlite_and_refuses_active_production(self):
        server = create_server(self.service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = 'http://127.0.0.1:' + str(server.server_address[1]) + '/api/database/legacy-export'
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                self.assertEqual(response.headers['Content-Type'], 'application/vnd.sqlite3')
                self.target.write_bytes(response.read())
            with closing(sqlite3.connect(self.target)) as saved:
                self.assertEqual(saved.execute('PRAGMA quick_check').fetchone()[0], 'ok')
                self.assertEqual(saved.execute("SELECT type FROM sqlite_master WHERE name='jobs'").fetchone()[0], 'table')
            with patch('studio.exports.ExportQueue.is_running', return_value=True):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(url, timeout=5)
                self.assertEqual(error.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


if __name__ == '__main__':
    unittest.main()
