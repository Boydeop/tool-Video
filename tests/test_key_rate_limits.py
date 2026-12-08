"""Offline reproduction of six-key failover and rate-limit recovery."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from studio import keys
from studio.ai import ProviderError, ai_progress, post
from studio.models import list_models, test_model as verify_model, ModelError


class RateLimitRotationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {'THSE_KEYS_FILE': str(Path(tmp.name) / 'keys.json')}
        for provider in keys.PROVIDERS:
            env[provider.upper() + '_API_KEY'] = ''
            env[provider.upper() + '_API_KEYS'] = ''
        for context in (patch.dict(os.environ, env),
                        patch.dict(keys._BLOCKED_UNTIL, {}, clear=True),
                        patch.dict(keys._KEY_BLOCKED_UNTIL, {}, clear=True),
                        patch.dict(keys._CURSOR, {}, clear=True)):
            context.start()
            self.addCleanup(context.stop)
        clock_patch = patch('studio.keys.time.monotonic', return_value=1000)
        self.clock = clock_patch.start()
        self.addCleanup(clock_patch.stop)
        self.pool = [f'owned-key-{index}' for index in range(1, 7)]
        keys.write_keys('gemini', self.pool)

    @staticmethod
    def limited(seconds=30, body=None):
        return urllib.error.HTTPError('https://example.invalid', 429, 'Limited',
            {'Retry-After': str(seconds)} if seconds is not None else {},
            io.BytesIO(json.dumps(body or {}).encode()))

    @staticmethod
    def ok():
        return io.BytesIO(b'{"ok":true}')

    def request(self, provider='gemini'):
        key = keys.next_key(provider)
        header = {'x-goog-api-key': key} if provider == 'gemini' else {'Authorization': 'Bearer ' + key}
        return post(provider, 'https://example.invalid', {}, header)

    def test_all_six_are_tried_once_and_next_call_uses_successor(self):
        messages = []
        with ai_progress(messages.append), patch('studio.ai.urllib.request.urlopen',
                side_effect=[self.limited() for _ in range(5)] + [self.ok()]) as network:
            self.assertTrue(self.request()['ok'])
        used = [call.args[0].get_header('X-goog-api-key') for call in network.call_args_list]
        self.assertEqual(used, self.pool)
        self.assertEqual(keys.next_key('gemini'), self.pool[5])
        self.assertTrue(any('key 6/6' in message for message in messages))
        self.assertFalse(any(key in ' '.join(messages) for key in self.pool))
        state = keys.readiness()['gemini']
        self.assertEqual((state['available_keys'], state['cooling_keys'], state['cooldown_seconds']), (1, 5, 0))

    def test_progress_reports_actual_key_position_on_every_request(self):
        messages = []
        with ai_progress(messages.append), patch('studio.ai.urllib.request.urlopen',
                side_effect=[self.ok(), self.ok()]):
            self.request()
            self.request()
        self.assertIn('key 1/6', messages[0])
        self.assertIn('key 2/6', messages[1])
        self.assertIn('lần thử 1', messages[1])

    def test_all_limited_waits_for_earliest_key_then_resumes_without_restart(self):
        with patch('studio.ai.urllib.request.urlopen', side_effect=[self.limited(delay) for delay in (90, 20, 80, 70, 60, 50)]) as network:
            with self.assertRaises(ProviderError) as caught:
                self.request()
        self.assertEqual(network.call_count, 6)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.keys_attempted, 6)
        self.assertEqual(caught.exception.retry_after, 20)
        self.assertFalse(any(key in str(caught.exception) for key in self.pool))
        with patch('studio.ai.urllib.request.urlopen') as network:
            with self.assertRaises(keys.KeyPoolUnavailable) as unavailable:
                self.request()
            self.assertEqual(unavailable.exception.retry_after, 20)
            network.assert_not_called()
        self.assertEqual(keys.readiness()['gemini']['cooldown_seconds'], 20)
        self.clock.return_value = 1021
        with patch('studio.ai.urllib.request.urlopen', return_value=self.ok()) as network:
            self.assertTrue(self.request()['ok'])
        self.assertEqual(network.call_args.args[0].get_header('X-goog-api-key'), self.pool[1])

    def test_stale_selected_key_is_skipped_if_another_call_limited_it(self):
        first = keys.next_key('gemini')
        keys.rate_limited('gemini', 30, key=first)
        with patch('studio.ai.urllib.request.urlopen', return_value=self.ok()) as network:
            post('gemini', 'https://example.invalid', {}, {'x-goog-api-key': first})
        self.assertEqual(network.call_args.args[0].get_header('X-goog-api-key'), self.pool[1])

    def test_google_retry_info_body_and_header_are_honored(self):
        body = {'error': {'details': [{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '42.5s'}]}}
        with patch('studio.ai.urllib.request.urlopen', side_effect=[self.limited(None, body), self.ok()]):
            self.request()
        self.assertEqual(keys.key_retry_after('gemini', self.pool[0]), 42.5)
        keys.write_keys('gemini', [self.pool[0]])
        with self.assertRaises(keys.KeyPoolUnavailable) as caught:
            keys.next_key('gemini')
        self.assertEqual(caught.exception.retry_after, 43)

    def test_bearer_providers_rotate_and_preserve_authorization(self):
        for provider in ('groq', 'openrouter'):
            with self.subTest(provider=provider):
                keys.write_keys(provider, self.pool)
                with patch('studio.ai.urllib.request.urlopen', side_effect=[self.limited(), self.ok()]) as network:
                    self.assertTrue(self.request(provider)['ok'])
                self.assertEqual([c.args[0].get_header('Authorization') for c in network.call_args_list],
                                 ['Bearer ' + self.pool[0], 'Bearer ' + self.pool[1]])
                self.assertEqual(keys.next_key(provider), self.pool[2])

    def test_model_listing_uses_other_keys_but_explicit_test_keeps_selected_key(self):
        rows = {'models': [{'name': 'models/gemini-test', 'supportedGenerationMethods': ['generateContent']}]}
        with patch('studio.models.urllib.request.urlopen', side_effect=[self.limited(), io.BytesIO(json.dumps(rows).encode())]) as network:
            result = list_models('gemini')
        self.assertEqual(result['key_position'], 2)
        self.assertEqual(network.call_count, 2)
        with patch('studio.models.urllib.request.urlopen') as network:
            with self.assertRaises(ModelError):
                verify_model('gemini', 'gemini-test', 1)
            network.assert_not_called()
        self.assertEqual(keys.next_key('gemini'), self.pool[2])


if __name__ == '__main__':
    unittest.main()
