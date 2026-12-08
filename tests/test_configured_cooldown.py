import builtins
import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from studio import keys
from studio.rate_limits import default_cooldown, rate_limit_delay


class ConfiguredCooldownTests(unittest.TestCase):
    def setUp(self):
        variables = {'RATE_LIMIT_COOLDOWN_SECONDS': '', 'GEMINI_RATE_LIMIT_COOLDOWN_SECONDS': ''}
        context = patch.dict(os.environ, variables)
        context.start()
        self.addCleanup(context.stop)

    @staticmethod
    def error(headers=None, body=None):
        return urllib.error.HTTPError('https://example.invalid', 429, 'Limited', headers or {},
                                      io.BytesIO(json.dumps(body or {}).encode()))

    def test_global_and_provider_fallback_and_invalid_settings(self):
        self.assertEqual(default_cooldown('gemini'), 120)
        with patch.dict(os.environ, {'RATE_LIMIT_COOLDOWN_SECONDS': '60', 'GEMINI_RATE_LIMIT_COOLDOWN_SECONDS': '15.5'}):
            self.assertEqual(default_cooldown('gemini'), 15.5)
            self.assertEqual(rate_limit_delay(self.error(), 'gemini'), 15.5)
            for value in ('nan', 'inf', '0', '-1', '90000', 'invalid'):
                with patch.dict(os.environ, {'GEMINI_RATE_LIMIT_COOLDOWN_SECONDS': value}):
                    self.assertEqual(default_cooldown('gemini'), 60)

    def test_server_retry_timing_overrides_fallback_and_invalid_header(self):
        body = {'error': {'details': [{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '42.5s'}]}}
        with patch.dict(os.environ, {'RATE_LIMIT_COOLDOWN_SECONDS': '300'}):
            self.assertEqual(rate_limit_delay(self.error({'Retry-After': '2'}), 'gemini'), 2)
            self.assertEqual(rate_limit_delay(self.error({'Retry-After': 'invalid'}, body), 'gemini'), 42.5)
            self.assertEqual(rate_limit_delay(self.error({'Retry-After': '172800'}), 'gemini'), 172800)

    def test_one_cooldown_store_preserves_scope_and_expiry(self):
        with patch.dict(keys._COOLDOWNS, {}, clear=True), patch('studio.keys.time.monotonic', return_value=1000) as clock:
            keys.rate_limited('gemini', 80, key='one')
            keys.rate_limited('gemini', 20)
            self.assertEqual(keys.key_retry_after('gemini', 'one'), 80)
            self.assertEqual(keys.key_retry_after('gemini', 'two'), 20)
            clock.return_value = 1021
            self.assertEqual(keys.key_retry_after('gemini', 'one'), 59)
            self.assertEqual(keys.key_retry_after('gemini', 'two'), 0)
            keys.rate_limited('groq', 5, key='other')
            self.assertNotIn(('gemini', None), keys._COOLDOWNS)
            self.assertIn(('gemini', 'one'), keys._COOLDOWNS)

    def test_credential_safety_checks_work_without_google_installed(self):
        from studio.youtube import SCOPES, YouTubeAccount
        from studio.publishing_accounts import fingerprint_account
        import tempfile
        original = builtins.__import__
        def without_google(name, *args, **kwargs):
            if name == 'google' or name.startswith('google.'):
                raise ModuleNotFoundError(name)
            return original(name, *args, **kwargs)
        with tempfile.TemporaryDirectory() as folder:
            account = YouTubeAccount(folder)
            with patch('builtins.__import__', side_effect=without_google):
                with patch.object(account, '_load_private', return_value={'scopes': [SCOPES[0]]}):
                    with self.assertRaisesRegex(ValueError, 'Kết nối lại YouTube'):
                        account.credentials()
                with patch.object(account, '_load_private', return_value={'refresh_token': 'new', 'scopes': SCOPES}):
                    with self.assertRaisesRegex(ValueError, 'đổi tài khoản'):
                        account.credentials(fingerprint_account('youtube', 'old'))


if __name__ == '__main__':
    unittest.main()
