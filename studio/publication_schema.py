"""Atomic migration of legacy publishing tables into one durable queue.

Writable views preserve old IDs and SQL callers while all publications share
one physical table. Composite identity preserves even colliding legacy IDs.
"""


from contextlib import closing
from pathlib import Path
import sqlite3
import logging
import os
from datetime import datetime,timezone
import uuid

from .instance_lock import instance_lock
from .messages import DatabaseMessages as messages


# Both bootstrap and downgrade exports use these definitions. Keep historical
# column order: older callers may use positional INSERT statements.
LEGACY_SCHEMAS = {
    'jobs': """id TEXT PRIMARY KEY,video_path TEXT NOT NULL,caption TEXT NOT NULL,
        scheduled_at TEXT NOT NULL,status TEXT NOT NULL,remote_id TEXT,error TEXT,
        created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',target_key TEXT NOT NULL DEFAULT ''""",
    'outbound_posts': """id TEXT PRIMARY KEY,video_path TEXT NOT NULL,platform TEXT NOT NULL,
        caption TEXT NOT NULL,title TEXT NOT NULL,publish_at TEXT NOT NULL,
        public_url TEXT NOT NULL DEFAULT '',privacy TEXT NOT NULL DEFAULT 'private',
        status TEXT NOT NULL DEFAULT 'scheduled',remote_id TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
        target_key TEXT NOT NULL DEFAULT '',UNIQUE(video_path,platform)""",
}


def legacy_tables_sql():
    return '\n'.join(f'CREATE TABLE IF NOT EXISTS {table}({definition});'
                     for table, definition in LEGACY_SCHEMAS.items())


def _backup_sqlite(source, destination_path):
    with closing(sqlite3.connect(destination_path)) as destination:
        source.backup(destination, pages=256, sleep=.01)
        destination.execute('PRAGMA journal_mode=DELETE')


def _legacy_database(connection):
    objects=dict(connection.execute("SELECT name,type FROM sqlite_master WHERE name IN "
                                    "('jobs','outbound_posts','publication_queue')"))
    return 'publication_queue' not in objects and any(
        objects.get(name)=='table' for name in ('jobs','outbound_posts'))


def _verify_backup(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as saved:
        if saved.execute("PRAGMA quick_check").fetchone()[0]!="ok" or not _legacy_database(saved):
            raise RuntimeError(messages.PUBLICATION_BACKUP_INVALID)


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
                _backup_sqlite(source, staged)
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
            raise RuntimeError(messages.PUBLICATION_MIGRATION_MISMATCH)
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


def _validate_export_schema(connection):
    objects = dict(connection.execute(
        "SELECT name,type FROM sqlite_master WHERE name IN ('jobs','outbound_posts')"))
    has_queue = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='publication_queue'").fetchone()
    if has_queue:
        if any(objects.get(name) != 'view' for name in LEGACY_SCHEMAS):
            raise ValueError(messages.LEGACY_SCHEMA_INCONSISTENT)
        mapped = sum(connection.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]
                     for name in LEGACY_SCHEMAS)
        if mapped != connection.execute('SELECT COUNT(*) FROM publication_queue').fetchone()[0]:
            raise ValueError(messages.LEGACY_UNMAPPED_PUBLICATIONS)
    if any(objects.get(name) not in ('table', 'view') for name in LEGACY_SCHEMAS):
        raise ValueError(messages.LEGACY_PUBLICATIONS_MISSING)
    return objects


def _materialize_view(connection, table):
    columns = [row[1] for row in connection.execute(f'PRAGMA table_info({table})')]
    count = connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    temporary = 'rollback_' + table
    connection.execute(f'CREATE TABLE {temporary}({LEGACY_SCHEMAS[table]})')
    names = ','.join(columns)
    connection.execute(f'INSERT INTO {temporary}({names}) SELECT {names} FROM {table}')
    if connection.execute(f'SELECT COUNT(*) FROM {temporary}').fetchone()[0] != count:
        raise RuntimeError(messages.LEGACY_PUBLICATIONS_MISMATCH)
    connection.execute(f'DROP VIEW {table}')
    connection.execute(f'ALTER TABLE {temporary} RENAME TO {table}')


def _pause_active(connection):
    paused = 0
    for table in LEGACY_SCHEMAS:
        result = connection.execute(f"""UPDATE {table} SET status='needs_review',
            error=COALESCE(error,'') || ' [Paused in legacy-compatible export]'
            WHERE status IN ('scheduled','publishing','submitted')""")
        paused += result.rowcount
    connection.execute("UPDATE production_runs SET status='interrupted' WHERE status='running'")
    connection.execute("UPDATE youtube_thumbnail_jobs SET status='needs_review' WHERE status IN ('pending','processing')")
    return paused


def _convert_legacy_snapshot(connection):
    objects = _validate_export_schema(connection)
    for table in LEGACY_SCHEMAS:
        if objects[table] == 'view':
            _materialize_view(connection, table)
    paused = _pause_active(connection)
    connection.execute('DROP TABLE IF EXISTS publication_queue')
    connection.execute('CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,scheduled_at)')
    connection.execute('CREATE INDEX IF NOT EXISTS outbound_due ON outbound_posts(status,publish_at)')
    if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise RuntimeError(messages.LEGACY_INTEGRITY_FAILED)
    return paused


def export_legacy_database(source_path, destination_path):
    """Export current WAL data to a separate legacy-compatible, paused copy.

    The live database and its unified queue are never rewritten. Exported
    schedules require review so an older scheduler cannot replay uploads.
    """
    source_path = Path(source_path).resolve()
    destination_path = Path(destination_path).absolute()
    if destination_path.exists() or destination_path.is_symlink():
        raise ValueError(messages.LEGACY_DESTINATION_EXISTS)
    if not source_path.is_file():
        raise ValueError(messages.LEGACY_SOURCE_MISSING)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    staged = destination_path.with_name('.' + destination_path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with closing(sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True, timeout=30)) as source:
            _backup_sqlite(source, staged)
        with closing(sqlite3.connect(staged)) as exported, exported:
            paused = _convert_legacy_snapshot(exported)
        _verify_backup(staged)
        # Atomic exclusive publication; never replace a file created meanwhile.
        os.link(staged, destination_path)
        return {'path': str(destination_path), 'paused_publications': paused}
    finally:
        staged.unlink(missing_ok=True)
