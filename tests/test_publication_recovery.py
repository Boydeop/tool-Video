import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from studio.database import Store
from studio.instance_lock import instance_lock
from studio.json_response import parse_json_response
from studio.service import media_operation


class RecoveryTests(unittest.TestCase):
    def test_explicit_retry_and_cancel_preserve_publication_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / 'video.mp4'
            video.write_bytes(b'video')
            store = Store(root / 'store.sqlite3')
            when = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            jid = store.schedule_outbound_batch(video, ['youtube'], 'Title', 'Caption', when,
                                                targets={'youtube':'bound-account'})['youtube']
            store.manage_publication(jid, 'cancel')
            with self.assertRaises(ValueError):
                store.manage_publication(jid, 'retry', when=when)
            store.manage_publication(jid, 'retry', when=when, confirmed=True)
            with self.assertRaises(ValueError):
                store.manage_publication(jid, 'retry', when=when, confirmed=True)
            store.finish_outbound(jid, 'needs_review', error='Network lost')
            store.manage_publication(jid, 'retry', when=when, confirmed=True)
            rows = store.list_outbound()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['id'], jid)
            self.assertEqual(rows[0]['status'], 'scheduled')

    def test_instance_lock_excludes_second_server_and_releases(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'instance.lock'
            with instance_lock(path):
                with self.assertRaises(OSError):
                    with instance_lock(path):
                        self.fail('Second instance acquired lock')
            with instance_lock(path):
                pass

    def test_fenced_json_and_invalid_json(self):
        self.assertEqual(parse_json_response('```json\n{"meaning":"xin chào"}\n```'),
                         {'meaning': 'xin chào'})
        with self.assertRaises(ValueError):
            parse_json_response('```json\ninvalid\n```')

    def test_background_media_waits_for_writer(self):
        class Media:
            _media_lock = threading.RLock()

            @media_operation
            def render(self):
                completed.set()

        completed = threading.Event()
        media = Media()
        with media._media_lock:
            thread = threading.Thread(target=media.render)
            thread.start()
            self.assertFalse(completed.wait(.05))
        thread.join(2)
        self.assertTrue(completed.is_set())

    def test_last_verified_question_renders_after_deadline(self):
        from unittest.mock import Mock, patch
        from studio.autopilot import Plan, run_pipeline
        from studio.run_limits import BudgetExpired

        service = Mock()
        service.generate.return_value = {'accepted': ['last'], 'errors': []}
        service.store.get_questions.return_value = [Mock(missing_answer_details=False)]
        expired = False

        def verify(*args, **kwargs):
            nonlocal expired
            expired = True
            return {'status': 'verified'}

        def check():
            if expired:
                raise BudgetExpired('Deadline passed during final verification')

        service.verify_generated.side_effect = verify
        service.render_approved.return_value = '/tmp/complete.mp4'
        with patch('studio.autopilot.inspect_quiz', return_value=[]), \
                patch('studio.run_limits.check_budget', side_effect=check):
            result = run_pipeline(service, Plan(videos=1, per_video=1),
                                  lambda *args: None, topics=[('Test', 'TOPIK 1')])
        self.assertEqual(result['rendered'], 1)
        service.render_approved.assert_called_once()
