"""Atomic migration of legacy publishing tables into one durable queue.

Writable views preserve old IDs and SQL callers while all publications share
one physical table. Composite identity preserves even colliding legacy IDs.
"""


from contextlib import closing
from pathlib import Path
import sqlite3
import logging
from datetime import datetime,timezone
import uuid

from .instance_lock import instance_lock


def _legacy_database(connection):
    objects=dict(connection.execute("SELECT name,type FROM sqlite_master WHERE name IN "
                                    "('jobs','outbound_posts','publication_queue')"))
    return 'publication_queue' not in objects and any(
        objects.get(name)=='table' for name in ('jobs','outbound_posts'))


def _verify_backup(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as saved:
        if saved.execute("PRAGMA quick_check").fetchone()[0]!="ok" or not _legacy_database(saved):
            raise RuntimeError("Bản sao lưu trước migration không hợp lệ. Hãy giữ file và kiểm tra trước khi nâng cấp.")


def backup_before_publication_migration(path):
    """Capture committed WAL data before initialization changes any schema.

    Each migration attempt gets a current snapshot. Earlier backups are kept.
    An already migrated database cannot supply its original legacy snapshot.
    """
    path=Path(path).resolve()
    if not path.is_file() or path.stat().st_size==0:
        return None
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=30)) as source:
        if not _legacy_database(source):
            return None
        backup=path.with_name(path.stem+".pre-publication-queue.sqlite3")
        with instance_lock(backup.with_suffix(".lock")):
            if not _legacy_database(source):
                return None
            if backup.exists():
                stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup=path.with_name(path.stem+".pre-publication-queue."+stamp+"."+uuid.uuid4().hex[:8]+".sqlite3")
            staged=backup.with_name("."+backup.name+"."+uuid.uuid4().hex+".tmp")
            try:
                with closing(sqlite3.connect(staged)) as destination:
                    source.backup(destination,pages=256,sleep=.01)
                    destination.execute("PRAGMA journal_mode=DELETE")
                _verify_backup(staged)
                staged.replace(backup)
            finally:
                staged.unlink(missing_ok=True)
        logging.getLogger("tienghansoeasy.database").info("Pre-migration SQLite backup saved: %s",backup)
        return backup


def migrate_publications(connection):
    if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publication_queue'").fetchone():
        return
    connection.execute("""CREATE TABLE publication_queue(
        id TEXT NOT NULL,legacy INTEGER NOT NULL DEFAULT 0,
        video_path TEXT NOT NULL,platform TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',caption TEXT NOT NULL DEFAULT '',publish_at TEXT NOT NULL,
        public_url TEXT NOT NULL DEFAULT '',privacy TEXT NOT NULL DEFAULT 'private',
        status TEXT NOT NULL,remote_id TEXT,error TEXT,created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,target_key TEXT NOT NULL DEFAULT '',PRIMARY KEY(legacy,id))""")
    connection.execute("""INSERT INTO publication_queue
        SELECT id,0,video_path,platform,title,caption,publish_at,public_url,privacy,status,
               remote_id,error,created_at,updated_at,target_key FROM outbound_posts""")
    connection.execute("""INSERT INTO publication_queue
        SELECT id,1,video_path,'facebook',title,caption,scheduled_at,'','private',status,
               remote_id,error,created_at,updated_at,target_key FROM jobs""")
    connection.execute("CREATE UNIQUE INDEX publication_video_platform ON publication_queue(video_path,platform) WHERE legacy=0")
    connection.execute("CREATE INDEX publication_due ON publication_queue(status,publish_at)")
    connection.execute("CREATE INDEX publication_video ON publication_queue(video_path,platform)")
    for table,legacy in (("jobs",1),("outbound_posts",0)):
        columns=[row['name'] for row in connection.execute(f'PRAGMA table_info({table})')]
        mapping={column:('publish_at' if column=='scheduled_at' else column) for column in columns}
        select=','.join(f'{field} AS {column}' for column,field in mapping.items())
        count=connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        copied=connection.execute('SELECT COUNT(*) FROM publication_queue WHERE legacy=?',(legacy,)).fetchone()[0]
        if copied!=count:
            raise RuntimeError('Không thể bảo toàn lịch đăng cũ.')
        connection.execute(f'DROP TABLE {table}')
        connection.execute(f'CREATE VIEW {table} AS SELECT {select} FROM publication_queue WHERE legacy={legacy}')
        fields=list(mapping.values())
        values=[f'NEW.{column}' for column in columns]
        # Preserve the defaults that SQLite tables previously supplied.
        defaults={'title':"''",'target_key':"''",'public_url':"''",'privacy':"'private'",'remote_id':"''",'error':"''"}
        values=[f'COALESCE({value},{defaults[column]})' if column in defaults else value
                for column,value in zip(columns,values)]
        if legacy:
            fields.append('platform');values.append("'facebook'")
        fields.append('legacy');values.append(str(legacy))
        connection.execute(f'''CREATE TRIGGER {table}_insert INSTEAD OF INSERT ON {table}
            BEGIN INSERT INTO publication_queue({','.join(fields)}) VALUES({','.join(values)}); END''')
        updates=','.join(f'{field}=NEW.{column}' for column,field in mapping.items())
        connection.execute(f'''CREATE TRIGGER {table}_update INSTEAD OF UPDATE ON {table}
            BEGIN UPDATE publication_queue SET {updates} WHERE legacy={legacy} AND id=OLD.id; END''')
        connection.execute(f'''CREATE TRIGGER {table}_delete INSTEAD OF DELETE ON {table}
            BEGIN DELETE FROM publication_queue WHERE legacy={legacy} AND id=OLD.id; END''')
