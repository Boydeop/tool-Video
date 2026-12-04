from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from studio.cache_manager import CacheManager
from studio.database import Store
from studio.instance_lock import instance_lock
from studio.publication_schema import backup_before_publication_migration
from studio.webapp import serve_data


class UpgradeSafetyTests(unittest.TestCase):
    def legacy_writer(self,path):
        connection=sqlite3.connect(path)
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA wal_autocheckpoint=0')
        connection.execute('''CREATE TABLE jobs(id TEXT PRIMARY KEY,video_path TEXT NOT NULL,
            caption TEXT NOT NULL,scheduled_at TEXT NOT NULL,status TEXT NOT NULL,
            remote_id TEXT,error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)''')
        connection.execute("INSERT INTO jobs VALUES('old','old.mp4','caption','2099','scheduled',NULL,NULL,'2000','2000')")
        connection.commit()
        return connection

    def test_backup_contains_wal_data_and_legacy_tables_and_is_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'studio.sqlite3'
            with closing(self.legacy_writer(path)) as writer:
                self.assertGreater(Path(str(path)+'-wal').stat().st_size,0)
                Store(path)
                backup=path.with_name('studio.pre-publication-queue.sqlite3')
                self.assertTrue(backup.is_file())
                with closing(sqlite3.connect(backup)) as saved, saved:
                    self.assertEqual(saved.execute('PRAGMA quick_check').fetchone()[0],'ok')
                    self.assertEqual(saved.execute('SELECT caption FROM jobs').fetchone()[0],'caption')
                    self.assertEqual(saved.execute("SELECT type FROM sqlite_master WHERE name='jobs'").fetchone()[0],'table')
                    self.assertIsNone(saved.execute("SELECT 1 FROM sqlite_master WHERE name='publication_queue'").fetchone())
                    # This is the old startup operation that fails against views.
                    saved.execute('CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,scheduled_at)')
                before=hashlib.sha256(backup.read_bytes()).hexdigest()
                Store(path)
                self.assertEqual(hashlib.sha256(backup.read_bytes()).hexdigest(),before)
                self.assertFalse(list(path.parent.glob('.*.tmp')))

    def test_first_snapshot_is_not_overwritten_before_a_migration_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'studio.sqlite3'
            with closing(self.legacy_writer(path)) as writer:
                backup=backup_before_publication_migration(path)
                original=backup.read_bytes()
                writer.execute("UPDATE jobs SET caption='newer'")
                writer.commit()
                second=backup_before_publication_migration(path)
                self.assertNotEqual(second,backup)
                self.assertEqual(backup.read_bytes(),original)
                with closing(sqlite3.connect(second)) as latest:
                    self.assertEqual(latest.execute('SELECT caption FROM jobs').fetchone()[0],'newer')

    def test_backup_api_failure_prevents_schema_changes(self):
        from studio import publication_schema
        real_connect=sqlite3.connect
        class FailedBackup(sqlite3.Connection):
            def backup(self,*args,**kwargs):
                raise OSError('Simulated disk failure')
        def connect(*args,**kwargs):
            if kwargs.get('uri'):
                kwargs['factory']=FailedBackup
            return real_connect(*args,**kwargs)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'studio.sqlite3'
            with closing(self.legacy_writer(path)) as writer:
                with patch.object(publication_schema.sqlite3,'connect',side_effect=connect):
                    with self.assertRaisesRegex(OSError,'disk failure'):
                        Store(path)
                self.assertEqual(writer.execute("SELECT type FROM sqlite_master WHERE name='jobs'").fetchone()[0],'table')
                self.assertIsNone(writer.execute("SELECT 1 FROM sqlite_master WHERE name='publication_queue'").fetchone())
                self.assertFalse(path.with_name('studio.pre-publication-queue.sqlite3').exists())
                self.assertFalse(list(path.parent.glob('.*.tmp')))

    def test_second_instance_does_not_initialize_or_migrate_database(self):
        with tempfile.TemporaryDirectory() as folder:
            with instance_lock(Path(folder)/'studio.instance.lock'), \
                    patch('studio.service.Service') as service:
                with self.assertRaises(OSError):
                    serve_data(folder,port=0)
                service.assert_not_called()

    def test_uuid_tts_staging_files_are_cleaned_without_touching_user_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            generated=['a'*64+'.mp3','b'*64+'.working.mp3','c'*64+'.'+'d'*32+'.working.mp3']
            preserved=['voice.mp3','e'*64+'.'+'f'*32+'.mp3','a'*64+'.bad.working.mp3']
            for name in generated+preserved:
                (root/name).write_bytes(b'audio')
            result=CacheManager(root).clear(dry_run=False)
            self.assertEqual(result['files'],3)
            self.assertTrue(all(not (root/name).exists() for name in generated))
            self.assertTrue(all((root/name).exists() for name in preserved))

    def test_character_index_removal_preserves_entire_deduplication_ledger(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'studio.sqlite3'
            store=Store(path)
            with store.db(immediate=True) as c:
                c.execute("INSERT INTO question_memory(kind,digest,value,length,source_id,topic,first_seen) VALUES('prompt','digest','câu cũ',6,'old','topic','2000')")
                c.execute("INSERT INTO app_migrations VALUES('memory_characters_v1')")
                c.execute('CREATE TABLE memory_characters(character TEXT,memory_id INTEGER,occurrences INTEGER)')
                c.execute('CREATE TRIGGER memory_index_insert AFTER INSERT ON question_memory BEGIN SELECT 1; END')
                before=[tuple(row) for row in c.execute('SELECT * FROM question_memory')]
            restored=Store(path)
            with restored.db() as c:
                self.assertEqual([tuple(row) for row in c.execute('SELECT * FROM question_memory')],before)
                self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='memory_characters'").fetchone())
                self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='memory_index_insert'").fetchone())
                self.assertIsNone(c.execute("SELECT 1 FROM app_migrations WHERE name='memory_characters_v1'").fetchone())
