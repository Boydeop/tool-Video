from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from studio.database import Store


class PublicationMigrationTests(unittest.TestCase):
    def test_legacy_ids_accounts_and_history_survive_atomic_migration_and_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'studio.sqlite3'
            with closing(sqlite3.connect(path)) as c, c:
                c.executescript("""
                    CREATE TABLE jobs(id TEXT PRIMARY KEY,video_path TEXT NOT NULL,
                      caption TEXT NOT NULL,scheduled_at TEXT NOT NULL,status TEXT NOT NULL,
                      remote_id TEXT,error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
                      title TEXT NOT NULL DEFAULT '',target_key TEXT NOT NULL DEFAULT '');
                    CREATE TABLE outbound_posts(id TEXT PRIMARY KEY,video_path TEXT NOT NULL,
                      platform TEXT NOT NULL,title TEXT NOT NULL,caption TEXT NOT NULL,
                      publish_at TEXT NOT NULL,public_url TEXT NOT NULL DEFAULT '',
                      privacy TEXT NOT NULL DEFAULT 'private',status TEXT NOT NULL,
                      remote_id TEXT NOT NULL DEFAULT '',error TEXT NOT NULL DEFAULT '',
                      created_at TEXT NOT NULL,updated_at TEXT NOT NULL,target_key TEXT NOT NULL DEFAULT '',
                      UNIQUE(video_path,platform));
                """)
                c.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          ('same-id','old.mp4','caption','2099','needs_review','123','review','2000','2001','title','old-page'))
                c.execute("INSERT INTO outbound_posts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          ('same-id','new.mp4','youtube','title','caption','2099','','unlisted',
                           'submitted','456','','2002','2003','old-grant'))
            store=Store(path)
            self.assertEqual(store.list_jobs()[0]['target_key'],'old-page')
            self.assertEqual(store.list_outbound()[0]['remote_id'],'456')
            with store.db() as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM publication_queue').fetchone()[0],2)
                for name in ('jobs','outbound_posts'):
                    self.assertEqual(c.execute('SELECT type FROM sqlite_master WHERE name=?',(name,)).fetchone()[0],'view')
                c.execute("UPDATE jobs SET status='cancelled' WHERE id='same-id'")
            reopened=Store(path)
            rows=reopened.publication_page()['history']
            self.assertEqual(len(rows),2)
            self.assertEqual(next(row for row in rows if row['legacy'])['created_at'],'2000')
            self.assertEqual(next(row for row in rows if not row['legacy'])['privacy'],'unlisted')
            self.assertEqual(reopened.list_jobs()[0]['status'],'cancelled')
