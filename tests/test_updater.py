import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from io import BytesIO
import updater


class UpdateTests(unittest.TestCase):
    def test_default_official_repository(self):
        import update_ui
        from app_paths import DEFAULT_REPOSITORY
        with tempfile.TemporaryDirectory() as root, patch.object(update_ui, 'DATA_DIR', Path(root)):
            self.assertEqual(update_ui.UpdateUI().update_options()['repository'], DEFAULT_REPOSITORY)
            (Path(root)/'updates.json').write_text('{"repository":"","check_at_startup":false}')
            config=update_ui.UpdateUI().update_options()
            self.assertEqual(config['repository'], 'LiJone/Daily-Management')
            self.assertFalse(config['check_at_startup'])
    def release(self):
        return {'tag_name': 'v99.1.0', 'assets': [{'name': 'DailyManager-Setup-99.1.0.exe',
            'browser_download_url': 'https://github.com/test/project/releases/download/v99.1.0/DailyManager-Setup-99.1.0.exe',
            'digest': 'sha256:' + 'a'*64}]}
    def test_version_comparison_is_numeric(self):
        self.assertGreater(updater.version_tuple('v2.10.0'), updater.version_tuple('2.9.0'))
    def test_stable_release(self):
        self.assertEqual(updater.choose_release('test/project', self.release())['version'], 'v99.1.0')
    def test_untrusted_asset_rejected(self):
        r=self.release();r['assets'][0]['browser_download_url']='https://evil.invalid/a.exe'
        with self.assertRaises(ValueError):updater.choose_release('test/project', r)
    def test_hash_required(self):
        r=self.release();r['assets'][0].pop('digest')
        with self.assertRaises(ValueError):updater.choose_release('test/project', r)
    def test_prerelease_ignored(self):
        r=self.release();r['prerelease']=True
        self.assertIsNone(updater.choose_release('test/project', r))
    def test_invalid_repo(self):
        with self.assertRaises(ValueError):updater.validate_repo('https://github.com/owner/repo')
    def test_bad_download_hash_removes_partial(self):
        response=BytesIO(b'corrupt');response.url='https://release-assets.githubusercontent.com/a'
        with tempfile.TemporaryDirectory() as root, patch('urllib.request.urlopen', return_value=response):
            with self.assertRaises(ValueError):
                updater.download({'name':'a.exe','url':'https://github.com/a','sha256':'a'*64},Path(root))
            self.assertFalse(list(Path(root).iterdir()))
