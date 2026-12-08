"""Credentials never enter new production diagnostics or JSON error output."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from urllib.parse import quote
from unittest.mock import patch

from studio import error_safety, secret_registry
from studio.error_safety import REDACTED, register_secrets, safe_error, sanitize_diagnostics
from studio.keys import write_keys
from studio.local_storage import save_private, load_private
from studio.service import Service
from studio.webapp import create_server
from test_durable_batch import create, run


class DiagnosticSafetyTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(secret_registry, '_REGISTRY', secret_registry.SecretRegistry()))
        self.stack.enter_context(patch.dict(os.environ, {name: '' for name in secret_registry._ENV_NAMES}))
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.service = Service(folder)
        self.key = 'opaque-credential/plus+AbCdEf987654321'
        self.token = 'opaque-oauth-refresh-AbCdEf987654321'
        write_keys('gemini', self.key)
        save_private(Path(folder) / 'youtube_token.local.json', {'refresh_token': self.token})

    def test_known_credentials_and_encodings_are_redacted_before_truncation(self):
        message = 'KRDict HTTP 429 · wait 120s · ' + self.key + ' · ' + quote(self.key, safe='') + ' · ' + self.token
        clean = safe_error(message)
        for value in (self.key, quote(self.key, safe=''), self.token):
            self.assertNotIn(value, clean)
        self.assertIn('HTTP 429', clean)
        self.assertIn('120s', clean)
        self.assertIn(REDACTED, clean)
        long_key = 'x-secret-' + 'a' * 450
        register_secrets([long_key])
        clipped = safe_error('HTTP 429 ' + 'x' * 80 + long_key, 110)
        self.assertNotIn('x-secret-', clipped)
        self.assertEqual(safe_error(clean), clean)

    def test_header_query_userinfo_and_secret_assignments_are_redacted(self):
        message = ('HTTP 401 Authorization: Bearer unknown-bearer-value; '
                   'https://person:unseen-password@api.example.invalid/v1?key=unseen-query#unseen-fragment '
                   '{"client_secret":"unseen-client-value","access_token":"unseen-access-value"}')
        clean = safe_error(message)
        for value in ('unknown-bearer-value', 'unseen-password', 'unseen-query',
                      'unseen-fragment', 'unseen-client-value', 'unseen-access-value'):
            self.assertNotIn(value, clean)
        self.assertIn('HTTP 401', clean)
        self.assertIn('api.example.invalid/v1', clean)
        self.assertEqual(safe_error(clean), clean)

    def test_only_diagnostic_fields_change_and_private_store_stays_usable(self):
        data = {'reason': self.key, 'results': [{'error': self.token}],
                'caption': 'https://shop.example.invalid/book?token=affiliate-link',
                'question_id': 'fixed-id', 'retry_after': 120}
        clean = sanitize_diagnostics(data)
        self.assertEqual(clean['caption'], data['caption'])
        self.assertEqual(clean['question_id'], 'fixed-id')
        self.assertEqual(clean['retry_after'], 120)
        self.assertEqual(clean['reason'], REDACTED)
        self.assertEqual(clean['results'][0]['error'], REDACTED)
        self.assertEqual(load_private(self.service.root / 'youtube_token.local.json')['refresh_token'], self.token)

    def test_nested_secret_fields_and_environment_keys_are_masked(self):
        error = {'error': {'request': {'api_key': 'unseen-opaque-value'}, 'status': 429},
                 'results': [{'reason': 'HTTP 429'}]}
        clean = sanitize_diagnostics(error)
        self.assertEqual(clean['error']['request']['api_key'], REDACTED)
        self.assertEqual(clean['error']['status'], 429)
        self.assertIn('HTTP 429', clean['results'][0]['reason'])
        with patch.dict(os.environ, {'GROQ_API_KEYS': ' "new-opaque-environment-key" '}):
            secret_registry.refresh_environment_secrets()
            self.assertNotIn('new-opaque-environment-key', safe_error('HTTP 401 new-opaque-environment-key'))
        register_secrets([REDACTED])
        self.assertEqual(safe_error(REDACTED), REDACTED)

    def test_known_value_cannot_hide_an_authentication_label(self):
        for short_key, message in (
            ('token', 'HTTP 429 access_token=unseen-opaque-value'),
            ('Bearer', 'HTTP 429 Authorization: Bearer unseen-opaque-value'),
            ('http', 'HTTP 429 https://user:unseen-opaque-value@api.example.invalid/path'),
        ):
            with self.subTest(short_key=short_key):
                register_secrets([short_key])
                clean = safe_error(message)
                self.assertNotIn('unseen-opaque-value', clean)
                self.assertIn('429', clean)

    def test_plain_key_label_preserves_vietnamese_prose(self):
        for message in ('key: từ khóa', 'key: chưa cấu hình', 'key: missing', 'key: lỗi'):
            self.assertEqual(safe_error(message), message)
        for message in ('key: opaqueSecret123', 'key=short', '{"key":"short"}',
                        'api_key: short', 'key: ' + self.key):
            self.assertIn(REDACTED, safe_error(message))

    def test_mixed_percent_encoding_and_long_clipped_prefix_are_masked(self):
        secret = 'MyCustomSecret123/with+suffix987'
        register_secrets([secret])
        values = ('My%43ustomSecret123%2fwith%2bsuffix987',
                  ''.join('%%%02x' % ord(char) for char in secret),
                  'My%2543ustomSecret123%252fwith%252bsuffix987',
                  secret[:18], secret[:18] + '...', secret[:18] + '…',
                  'My%43ustomSecret123%2')
        for value in values:
            with self.subTest(value=value):
                clean = safe_error('HTTP 429 ' + value)
                self.assertIn(REDACTED, clean)
                self.assertNotIn('CustomSecret', clean)
                self.assertEqual(safe_error(clean), clean)
        self.assertEqual(safe_error('unrelated%43ontent retry 120s'), 'unrelated%43ontent retry 120s')
        self.assertEqual(safe_error('HTTP 429 MyCustom'), 'HTTP 429 MyCustom')

    def test_environment_is_cached_and_registration_invalidates_pattern(self):
        with patch.object(secret_registry.os, 'getenv', wraps=os.getenv) as getenv:
            for _ in range(20):
                safe_error('HTTP 429 retry 120s')
            self.assertEqual(getenv.call_count, 0)
            secret_registry.refresh_environment_secrets()
            self.assertEqual(getenv.call_count, len(secret_registry._ENV_NAMES))
        register_secrets(['new-runtime-secret-123456'])
        self.assertEqual(safe_error('new-runtime-secret-123456'), REDACTED)

    def test_payload_shares_unchanged_branches_and_filters_repeated_text_once(self):
        questions = [{'clue': 'key: từ khóa', 'caption': self.key, 'choices': ['a', 'b']} for _ in range(500)]
        data = {'questions': questions, 'results': [{'error': self.key}, {'error': self.key}]}
        with patch.object(error_safety, 'safe_error', wraps=safe_error) as sanitize:
            clean = sanitize_diagnostics(data)
            self.assertEqual(sanitize.call_count, 1)
        self.assertIs(clean['questions'], questions)
        self.assertEqual(data['results'][0]['error'], self.key)
        self.assertEqual(clean['results'][1]['error'], REDACTED)
        plain = {'questions': questions, 'error': 'HTTP 429 retry 120s'}
        self.assertIs(sanitize_diagnostics(plain), plain)

    def test_worker_masks_live_progress_task_errors_and_saved_run_results(self):
        run_id = create(self.service, 1, attempts=1)
        def processor(task, progress):
            progress(10, 'HTTP 429 ' + self.key)
            raise RuntimeError('KRDict HTTP 429 ' + self.key + ' Bearer ' + self.token)
        result, updates, _ = run(self.service, run_id, processor=processor)
        combined = json.dumps([result, updates], ensure_ascii=False)
        self.assertNotIn(self.key, combined)
        self.assertNotIn(self.token, combined)
        self.assertIn('HTTP 429', result['phase'])
        with self.service.store.db() as connection:
            task_error = connection.execute('SELECT error FROM production_tasks WHERE run_id=?', (run_id,)).fetchone()[0]
            history = connection.execute('SELECT error,results FROM production_runs WHERE id=?', (run_id,)).fetchone()
        stored = task_error + str(tuple(history))
        self.assertNotIn(self.key, stored)
        self.assertNotIn(self.token, stored)
        self.assertIn(REDACTED, stored)

    def test_http_hides_legacy_error_text_and_missing_cache_age_never_deletes(self):
        run_id = create(self.service, 1)
        # Model a record written before the redaction layer existed.
        with self.service.store.db(immediate=True) as connection:
            connection.execute('UPDATE production_runs SET error=?,results=? WHERE id=?',
                (self.key, json.dumps([{'reason': self.token}]), run_id))
        cache = Path(self.service.production.settings()['cache_dir'])
        cache.mkdir(parents=True, exist_ok=True)
        audio = cache / ('c' * 64 + '.mp3')
        audio.write_bytes(b'audio')
        server = create_server(self.service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = 'http://127.0.0.1:' + str(server.server_address[1])
        def post(payload):
            request = urllib.request.Request(base + '/api/cache/clear', data=json.dumps(payload).encode(),
                                             headers={'Content-Type': 'application/json'})
            return urllib.request.urlopen(request, timeout=5)
        try:
            with urllib.request.urlopen(base + '/api/status', timeout=5) as response:
                body = response.read().decode('utf-8')
            self.assertNotIn(self.key, body)
            self.assertNotIn(self.token, body)
            for payload in ({'confirmed': True}, {'confirmed': False, 'older_than_days': 0},
                            *({'confirmed': True, 'older_than_days': value} for value in (None, True, 0.5, '0', -1, 3651))):
                with self.subTest(payload=payload):
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        post(payload)
                    self.assertEqual(error.exception.code, 400)
                    self.assertTrue(audio.exists())
            with post({'confirmed': True, 'older_than_days': 0}) as response:
                self.assertEqual(json.load(response)['deleted'], 1)
            self.assertFalse(audio.exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


if __name__ == '__main__':
    unittest.main()
