"""Sequential, durable video queue with bounded retry and restart recovery."""
from dataclasses import replace
import time

from .autopilot import Plan, run_pipeline
from .error_safety import safe_error, sanitize_diagnostics
from .messages import ProductionMessages as messages
from .run_limits import RunCancelled


class BatchRunner:
    def __init__(self, service, run_id, cancel, on_update, *, clock=time.time,
                 wait=None, processor=None, backoff=None):
        self.service = service
        self.store = service.store
        self.run_id = run_id
        self.cancel = cancel
        self.on_update = on_update
        self.clock = clock
        self.wait = wait or cancel.wait
        self.processor = processor or self._produce
        self.backoff = backoff or (lambda attempt: min(60, 5 * 2 ** (attempt - 1)))
        self.plan = Plan.parse(self.store.batch_run(run_id)['plan'])
        self.tasks = self.store.batch_tasks(run_id)
        self._last_phase = None
        self._last_publish = 0

    def _produce(self, task, progress):
        with self.service.production_scope(task):
            return run_pipeline(
                self.service,
                replace(self.plan, videos=1, levels=(task['level'],), formats=(task['format'],)),
                progress, cancel=self.cancel, topics=[task['topic']],
            )

    def snapshot(self, status, phase, *, persist=True, percent=None):
        if persist:
            self.tasks = self.store.batch_tasks(self.run_id)
        results = [
            {'task_id': task['id'], 'slot': task['slot'] + 1, 'topic': task['topic'],
             'status': task['status'], 'attempts': task['attempts'],
             'max_attempts': task['max_attempts'], 'video': task['video_path'],
             'reason': safe_error(task['error']), 'next_attempt': task['next_attempt']}
            for task in self.tasks
        ]
        videos = [task['video_path'] for task in self.tasks if task['status'] == 'completed']
        if persist:
            state = {'needs_retry': 'partial', 'cancelled': 'paused'}.get(status, status)
            self.store.update_production_run(self.run_id, state, results)
        message = sanitize_diagnostics({
            'mode': 'autopilot', 'status': status, 'phase': phase, 'topics': results,
            'videos': videos, 'total_videos': self.plan.videos,
            'percent': int(len(videos) * 100 / self.plan.videos) if percent is None else percent,
            'failed_count': sum(task['status'] in ('failed', 'blocked') for task in self.tasks),
            'pending_count': sum(task['status'] in ('queued', 'retry_wait', 'running') for task in self.tasks),
        })
        self.on_update(message)
        return message

    def run(self):
        self.snapshot('running', 'Bắt đầu hàng đợi · video đã hoàn tất sẽ không dựng lại')
        while not self.cancel.is_set():
            task = self.store.claim_batch_task(self.run_id, self.clock())
            if task is None:
                self.tasks = self.store.batch_tasks(self.run_id)
                pending = [
                    row for row in self.tasks
                    if row['status'] in ('queued', 'retry_wait') and row['attempts'] < row['max_attempts']
                ]
                if not pending:
                    break
                next_task = min(pending, key=lambda row: row['next_attempt'])
                remaining = max(0, next_task['next_attempt'] - self.clock())
                reason = safe_error(next_task.get('error') or messages.BATCH_WAIT_DEFAULT, 240)
                phase = messages.BATCH_WAITING.format(seconds=int(remaining) + 1, reason=reason)
                if phase != self._last_phase:
                    self.snapshot('running', phase, persist=False)
                    self._last_phase = phase
                self.wait(min(1, max(.05, remaining)))
                continue
            self.snapshot(
                'running', f"Video {task['slot'] + 1}/{self.plan.videos} · lần {task['attempts']}/{task['max_attempts']}",
            )

            def progress(percent, phase):
                now = self.clock()
                if phase != self._last_phase or now - self._last_publish >= .5:
                    done = sum(row['status'] == 'completed' for row in self.tasks)
                    self.snapshot(
                        'running', f"Video {task['slot'] + 1}/{self.plan.videos} · lần {task['attempts']} · {phase}",
                        persist=False,
                        percent=min(99, int((done + max(0, min(98, percent)) / 100) * 100 / self.plan.videos)),
                    )
                    self._last_publish = now
                    self._last_phase = phase

            blocked = False
            delay = 0
            reason = 'Chưa tạo đủ câu đạt QA'
            result = None
            try:
                self.service.prepare_production_task(task)
                result = self.processor(task, progress)
            except RunCancelled:
                self.cancel.set()
            except Exception as exc:
                reason = safe_error(exc, 700) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
            # The atomic registry checkpoint wins even if thumbnail, SEO,
            # cancellation or a late callback failed after the MP4 was committed.
            latest = next(row for row in self.store.batch_tasks(self.run_id) if row['id'] == task['id'])
            if latest['status'] == 'completed':
                self.store.discard_task_questions(task['id'])
                done = sum(row['status'] == 'completed' for row in self.store.batch_tasks(self.run_id))
                self.snapshot('running', f'Đã xong {done}/{self.plan.videos} MP4')
                continue
            self.store.discard_task_questions(task['id'])
            try:
                self.service.discard_production_output(task)
            except OSError:
                # A locked orphan stays hidden from the library; the next
                # attempt retries removal before any new generation starts.
                reason = 'Không dọn được MP4 tạm; kiểm tra ứng dụng đang giữ file'
            if self.cancel.is_set():
                self.store.pause_batch_task(task['id'])
                break
            if result:
                item = (result.get('topics') or [{}])[0]
                reason = safe_error(item.get('reason') or reason)
                blocked = bool(item.get('blocked'))
                delay = float(item.get('retry_after') or 0)
            provider_wait = delay > 0
            delay = max(delay, self.backoff(task['attempts']))
            self.store.fail_batch_task(task['id'], reason, delay, blocked, self.clock(), shared=provider_wait)
            if blocked:
                return self.snapshot('blocked', messages.BATCH_BLOCKED.format(reason=safe_error(reason, 240)))
            self.snapshot('running', 'Tác vụ chưa đạt · đã bỏ nội dung tạm và lên lịch tạo lại từ đầu')
        tasks = self.store.batch_tasks(self.run_id)
        done = sum(task['status'] == 'completed' for task in tasks)
        if done == self.plan.videos:
            return self.snapshot('completed', f'Hoàn tất {done}/{self.plan.videos} MP4')
        if self.cancel.is_set():
            return self.snapshot('cancelled', f'Đã tạm dừng · giữ {done}/{self.plan.videos} MP4 · có thể tiếp tục')
        reason = next(
            (task['error'] for task in tasks if task['status'] != 'completed' and task['error']),
            messages.BATCH_RETRY_DEFAULT,
        )
        return self.snapshot('needs_retry', messages.BATCH_RETRY_SUMMARY.format(
            done=done, total=self.plan.videos, reason=safe_error(reason, 240),
        ))
