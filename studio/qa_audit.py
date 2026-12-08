"""Persistent, cursor-based evidence log for dictionary QA and render gates."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
import hashlib
import json
import uuid
from .error_safety import sanitize_diagnostics

_SUBJECT = ContextVar('qa_audit_subject', default={})


@contextmanager
def qa_subject(question_id='', task=None):
    task = task or {}
    previous = _SUBJECT.get()
    token = _SUBJECT.set({
        'question_id': question_id,
        'run_id': task.get('run_id', previous.get('run_id', '')),
        'task_id': task.get('id', previous.get('task_id', '')),
    })
    try:
        yield
    finally:
        _SUBJECT.reset(token)


def current_subject():
    return dict(_SUBJECT.get())


def audited_run(method):
    @wraps(method)
    def wrapped(self, jid, *args, **kwargs):
        with qa_subject(task={'run_id': jid}):
            return method(self, jid, *args, **kwargs)

    return wrapped


def content_digest(quiz):
    payload = json.dumps(quiz.to_dict(), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


class QAAuditStore:
    @staticmethod
    def init_qa_audit(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS qa_live_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                run_id TEXT NOT NULL, kind TEXT NOT NULL, detail_json TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS qa_events_run ON qa_live_events(run_id,id);
            CREATE INDEX IF NOT EXISTS qa_events_kind ON qa_live_events(kind,id);
        ''')

    def append_qa_event(self, event):
        with self._lock, self.db(immediate=True) as connection:
            connection.execute(
                'INSERT INTO qa_live_events(created_at,run_id,kind,detail_json) VALUES(?,?,?,?)',
                (datetime.now(timezone.utc).isoformat(), event.get('run_id', ''),
                 event['kind'], json.dumps(sanitize_diagnostics(event), ensure_ascii=False, allow_nan=False)),
            )

    def list_qa_events(self, *, after=None, before=None, limit=100, run_id='', final_only=False):
        invalid_cursor = any(
            value is not None and (not isinstance(value, int) or value < 0)
            for value in (after, before)
        )
        if (not isinstance(limit, int) or not 1 <= limit <= 200 or invalid_cursor or
                (after is not None and before is not None) or len(run_id) > 100):
            raise ValueError('Thông số trang nhật ký không hợp lệ.')
        clauses, params = [], []
        if final_only:
            clauses.append("kind IN ('qa_saved','render_gate_passed','render_blocked')")
        if run_id:
            clauses.append('run_id=?')
            params.append(run_id)
        if after is not None:
            clauses.append('id>?')
            params.append(after)
        if before is not None:
            clauses.append('id<?')
            params.append(before)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        order = 'ASC' if after is not None else 'DESC'
        with self.db() as connection:
            rows = connection.execute(
                'SELECT * FROM qa_live_events' + where + ' ORDER BY id ' + order + ' LIMIT ?',
                (*params, limit + 1),
            ).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        if after is None:
            rows = list(reversed(rows))
        events = [
            {**json.loads(row['detail_json']), 'id': row['id'], 'created_at': row['created_at']}
            for row in rows
        ]
        return {
            'events': events, 'has_more': more,
            'next_after': events[-1]['id'] if events else (after or 0),
            'next_before': events[0]['id'] if events else (before or 0),
        }


class VerificationAudit:
    def __init__(self, store, quiz, *, attempt_id=None, question_id=None):
        self.store = store
        self.quiz = quiz
        self.base = {
            **_SUBJECT.get(), 'attempt_id': attempt_id or uuid.uuid4().hex,
            'topic': quiz.topic, 'level': quiz.level, 'clue': quiz.short_clue,
            'content_digest': content_digest(quiz), 'source': 'KRDict',
        }
        if question_id is not None:
            self.base['question_id'] = question_id

    def record(self, kind, **detail):
        self.store.append_qa_event({**self.base, 'kind': kind, **detail})

    def choice(self, quiz, word, entry, *, access, fetched_at=''):
        correct = word == quiz.correct
        clue_score = entry.get('match_to_clue', 0)
        passed = (
            entry.get('exact') is True and any(entry.get('headword_codes', [])) and
            bool(entry.get('translations')) and
            entry.get('match_to_displayed_meaning', 0) >= .6 and
            (clue_score >= .6 if correct else clue_score < .7)
        )
        self.record(
            'choice_result', word=word, role='correct' if correct else 'distractor',
            passed=bool(passed), access=access, fetched_at=fetched_at,
            displayed_meaning=quiz.answer_details(word)['meaning'],
            translations=entry.get('translations', [])[:12],
            headword_codes=entry.get('headword_codes', [])[:5],
            match_to_clue=clue_score,
            match_to_displayed_meaning=entry.get('match_to_displayed_meaning', 0),
            reason=entry.get('reason', ''),
        )

    def decision(self, report):
        from .qa_policy import certified
        self.record(
            'verification_result', passed=certified(self.quiz, report),
            confirmed=report.get('dictionary_confirmed', 0), total=4,
            issues=report.get('issues', []), qa_version=report['version'],
        )


def record_saved(store, question_id, quiz, report):
    from .qa_policy import certified

    fields = ('headword_codes', 'translations', 'match_to_clue',
              'match_to_displayed_meaning', 'cache_hit', 'fetched_at')
    evidence = {
        word: {field: entry.get(field) for field in fields}
        for word, entry in report.get('dictionary', {}).items()
    }
    audit = VerificationAudit(store, quiz, attempt_id=report.get('audit_id'), question_id=question_id)
    audit.record(
        'qa_saved', passed=certified(quiz, report), qa_version=report.get('version'),
        confirmed=report.get('dictionary_confirmed', 0), total=4,
        evidence=evidence, issues=report.get('issues', []),
    )
