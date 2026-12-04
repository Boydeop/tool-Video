import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from studio.database import Store
from studio.instance_lock import instance_lock


class PublicationSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / 'studio.sqlite3')
        self.video = self.root / 'video.mp4'
        self.video.write_bytes(b'video')
        self.when = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

    def legacy(self, key='original-page'):
        return self.store.add_job(self.video, 'caption', self.when, target_key=key)

    def outbound(self, key='original-page'):
        return self.store.schedule_outbound_batch(
            self.video, ['facebook'], 'title', 'caption', self.when,
            targets={'facebook':key})['facebook']

    def test_unbound_retry_refused_in_both_queues_without_modifying_record(self):
        for legacy in (True, False):
            with self.subTest(legacy=legacy):
                jid = self.legacy('') if legacy else self.outbound('')
                table = 'jobs' if legacy else 'outbound_posts'
                with self.store.db(immediate=True) as c:
                    c.execute(f"UPDATE {table} SET status='needs_review',remote_id='123' WHERE id=?", (jid,))
                with self.assertRaisesRegex(ValueError, 'chưa gắn tài khoản'):
                    self.store.manage_publication(jid, 'retry', legacy=legacy,
                                                  when=self.when, confirmed=True)
                with self.store.db() as c:
                    row = c.execute(f'SELECT * FROM {table} WHERE id=?', (jid,)).fetchone()
                    self.assertEqual((row['status'], row['remote_id']), ('needs_review','123'))
                with self.assertRaises(ValueError):
                    self.store.manage_publication(jid, 'cancel', legacy=legacy)
                self.store.manage_publication(jid, 'cancel', legacy=legacy, confirmed=True)

    def test_retry_refuses_conflicts_in_other_queue_in_all_active_states(self):
        for retry_legacy in (True, False):
            for status in ('scheduled','publishing','submitted','needs_review','published'):
                with self.subTest(retry_legacy=retry_legacy, status=status):
                    with self.store.db(immediate=True) as c:
                        c.execute('DELETE FROM jobs')
                        c.execute('DELETE FROM outbound_posts')
                    retry = self.legacy() if retry_legacy else self.outbound()
                    self.store.manage_publication(retry,'cancel',legacy=retry_legacy)
                    conflict = self.outbound() if retry_legacy else self.legacy()
                    other = 'outbound_posts' if retry_legacy else 'jobs'
                    with self.store.db(immediate=True) as c:
                        c.execute(f'UPDATE {other} SET status=? WHERE id=?',(status,conflict))
                    with self.assertRaises(ValueError):
                        self.store.manage_publication(retry,'retry',legacy=retry_legacy,
                                                      when=self.when,confirmed=True)
                    rows = self.store.list_jobs() if retry_legacy else self.store.list_outbound()
                    self.assertEqual(rows[0]['status'],'cancelled')
                    self.assertEqual(rows[0]['target_key'],'original-page')

    def test_retry_refuses_another_legacy_job_and_accepts_cancelled_other_queue(self):
        old = self.legacy()
        self.store.cancel_job(old)
        new = self.legacy()
        with self.assertRaises(ValueError):
            self.store.manage_publication(old,'retry',legacy=True,when=self.when,confirmed=True)
        self.store.cancel_job(new)
        outbound = self.outbound()
        self.store.manage_publication(outbound,'cancel')
        self.store.manage_publication(old,'retry',legacy=True,when=self.when,confirmed=True)
        self.assertEqual(next(j for j in self.store.list_jobs() if j['id']==old)['target_key'], 'original-page')

    def test_concurrent_retry_and_new_schedule_allow_one_scheduled_job(self):
        old = self.legacy()
        self.store.cancel_job(old)
        other_store = Store(self.store.path)
        barrier = threading.Barrier(2)
        outcomes = []

        def operation(retry):
            barrier.wait(timeout=5)
            try:
                if retry:
                    self.store.manage_publication(old,'retry',legacy=True,when=self.when,confirmed=True)
                else:
                    other_store.schedule_outbound_batch(self.video,['facebook'],'title','caption',
                                                        self.when,targets={'facebook':'original-page'})
                outcomes.append('scheduled')
            except ValueError:
                outcomes.append('rejected')

        threads = [threading.Thread(target=operation,args=(retry,)) for retry in (True,False)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
            self.assertFalse(thread.is_alive())
        self.assertCountEqual(outcomes,['scheduled','rejected'])
        rows = self.store.list_jobs() + self.store.list_outbound()
        self.assertEqual(sum(row['status']=='scheduled' for row in rows),1)

    def test_worker_cannot_recover_or_run_while_dashboard_owns_lock(self):
        import main
        from studio.service import Service
        service = Service(self.root / 'app')
        with instance_lock(service.root / 'studio.instance.lock'), \
                patch('sys.argv',['main.py','--data',str(service.root),'worker']), \
                patch.object(main,'Service',return_value=service), \
                patch.object(service.store,'recover_incomplete_runs') as recover, \
                patch.object(main,'Scheduler') as scheduler:
            import io
            with patch('sys.stderr', new_callable=io.StringIO) as errors:
                with self.assertRaises(SystemExit) as exit_status:
                    main.main()
            self.assertEqual(exit_status.exception.code, 1)
            self.assertIn('Studio đang chạy', errors.getvalue())
            self.assertNotIn('Traceback', errors.getvalue())
            recover.assert_not_called()
            scheduler.assert_not_called()

    def test_cancelled_unbound_outbound_can_be_scheduled_fresh_with_explicit_account(self):
        jid = self.outbound('')
        self.store.finish_outbound(jid,'needs_review')
        self.store.manage_publication(jid,'cancel',confirmed=True)
        with self.assertRaises(ValueError):
            self.store.schedule_outbound(self.video,'facebook','title','caption',self.when)
        new = self.outbound('explicit-new-page')
        self.assertEqual(new,jid)
        row = self.store.list_outbound()[0]
        self.assertEqual((row['target_key'],row['status']),('explicit-new-page','scheduled'))
        with self.store.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit WHERE kind='publication_replaced_cancelled'").fetchone()[0],1)
