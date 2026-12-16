import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
import discovery
from core import DEFAULT, load_bgi_plan
from setup_profiles import make_zzz_plan, apply_plan, restore_backup, target_file


class DiscoveryAndSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def fake_zzz(self):
        root = self.root / 'zzz'
        schema = root / 'src/one_dragon/base/config/game_account_config.py'
        schema.parent.mkdir(parents=True)
        schema.write_text('# schema')
        exe = root / 'OneDragon-RuntimeLauncher.exe'
        exe.touch()
        game = self.root / 'ZenlessZoneZero.exe'
        game.touch()
        return root, str(exe), str(game)

    def test_catalog_uses_internal_names_and_marks_empty_group(self):
        for folder in ['OneDragon', 'ScriptGroup']:
            (self.root / 'User' / folder).mkdir(parents=True)
        (self.root / 'User/OneDragon/file-name.json').write_text(json.dumps({
            'Name': '日常方案', 'TaskDefinitions': {'a': '领取邮件', 'b': '周本'},
            'TaskOrder': ['a', 'b'], 'TaskEnabledList': {'a': True, 'b': False}}))
        (self.root / 'User/ScriptGroup/long.json').write_text(json.dumps({'name': '长任务', 'projects': []}))
        result = discovery.bgi_catalog(str(self.root / 'BetterGI.exe'))
        self.assertEqual(result['onedragon'][0]['name'], '日常方案')
        self.assertEqual(result['onedragon'][0]['tasks'], ['领取邮件'])
        self.assertFalse(result['groups'][0]['ready'])

    def test_empty_group_cannot_be_executed(self):
        folder = self.root / 'User/ScriptGroup'
        folder.mkdir(parents=True)
        (folder / 'long.json').write_text(json.dumps({'name': 'long', 'projects': []}))
        with self.assertRaisesRegex(ValueError, '空组'):
            load_bgi_plan(str(self.root / 'BetterGI.exe'), 'long', '配置组')

    def test_suggestion_selects_current_daily_and_all_accounts(self):
        config = copy.deepcopy(DEFAULT)
        config.update({'daily_name': '旧方案', 'long_name': '旧长任务', 'march_account': ''})
        report = {'chosen': {'bettergi': 'new.exe'}, 'bettergi': {'selected': '默认配置',
            'onedragon': [{'name': '默认配置'}], 'groups': [{'name': '长任务'}]}}
        result = discovery.suggested_settings(config, report)
        self.assertEqual(result['daily_name'], '默认配置')
        self.assertEqual(result['long_name'], '长任务')
        self.assertEqual(result['march_account'], 'all')
        self.assertEqual(config['daily_name'], '旧方案')

    def test_multiple_long_groups_do_not_guess(self):
        report = {'chosen': {}, 'bettergi': {'selected': '', 'onedragon': [],
            'groups': [{'name': 'A'}, {'name': 'B'}]}}
        self.assertEqual(discovery.suggested_settings(DEFAULT, report)['long_name'], '')

    def test_bounded_scan_finds_selected_root(self):
        root = self.root / 'installed'
        root.mkdir()
        (root / 'BetterGI.exe').touch()
        (root / 'YuanShen.exe').touch()
        (root / 'cache').mkdir()
        (root / 'cache/m7a.exe').touch()
        with patch('discovery.common_roots', return_value=[]):
            result = discovery.scan(DEFAULT, [str(root)])
        self.assertEqual(result['chosen']['bettergi'], str(root / 'BetterGI.exe'))
        self.assertEqual(result['paths']['march'], [])
        self.assertLess(result['visited'], 10)

    def test_template_preview_does_not_write_files(self):
        root, exe, game = self.fake_zzz()
        plan = make_zzz_plan(exe, game)
        self.assertTrue(plan['changes'])
        self.assertFalse((root / 'config').exists())

    def test_apply_and_restore_preserve_existing_data_and_new_files(self):
        root, exe, game = self.fake_zzz()
        group = root / 'config/01/one_dragon/_group.yml'
        group.parent.mkdir(parents=True)
        original = b'# keep this comment\napp_list:\n- app_id: lost_void\n  enabled: true\n'
        group.write_bytes(original)
        account = root / 'config/01/game_account.yml'
        account.write_text('account: user\npassword: secret-value\n', encoding='utf-8')
        plan = make_zzz_plan(exe, game)
        with patch('setup_profiles.win.processes', return_value=[]):
            backup = apply_plan(plan, self.root / 'backups')
            data = yaml.safe_load(group.read_text(encoding='utf-8'))
            self.assertFalse(next(x for x in data['app_list'] if x['app_id'] == 'lost_void')['enabled'])
            self.assertEqual(yaml.safe_load(account.read_text())['password'], 'secret-value')
            coffee = yaml.safe_load((group.parent / 'coffee.yml').read_text())
            self.assertFalse(coffee['run_charge_plan_afterwards'])
            restore_backup(backup, exe)
        self.assertEqual(group.read_bytes(), original)
        self.assertFalse((group.parent / 'coffee.yml').exists())
        self.assertEqual(account.read_text(), 'account: user\npassword: secret-value\n')

    def test_apply_rejects_change_after_preview(self):
        root, exe, game = self.fake_zzz()
        plan = make_zzz_plan(exe, game)
        path = root / 'config/01/game_account.yml'
        path.parent.mkdir(parents=True)
        path.write_text('game_region: asia\n')
        with patch('setup_profiles.win.processes', return_value=[]), self.assertRaisesRegex(RuntimeError, '发生变化'):
            apply_plan(plan, self.root / 'backups')

    def test_restore_rejects_changes_made_by_user_later(self):
        root, exe, game = self.fake_zzz()
        with patch('setup_profiles.win.processes', return_value=[]):
            backup = apply_plan(make_zzz_plan(exe, game), self.root / 'backups')
            file = root / 'config/01/game_account.yml'
            file.write_text('game_region: asia\n')
            with self.assertRaisesRegex(RuntimeError, '再次修改'):
                restore_backup(backup, exe)

    def test_path_escape_is_rejected(self):
        with self.assertRaises(ValueError):
            target_file(self.root, '../other.yml')

    def test_running_assistant_blocks_configuration(self):
        root, exe, game = self.fake_zzz()
        with patch('setup_profiles.win.processes', return_value=[object()]), self.assertRaisesRegex(RuntimeError, '先关闭'):
            apply_plan(make_zzz_plan(exe, game), self.root / 'backups')
        self.assertFalse((root / 'config').exists())

    def test_malformed_existing_config_is_not_overwritten(self):
        root, exe, game = self.fake_zzz()
        path = root / 'config/01/game_account.yml'
        path.parent.mkdir(parents=True)
        path.write_text('this: [broken')
        with self.assertRaisesRegex(ValueError, '无法识别已有配置'):
            make_zzz_plan(exe, game)
        self.assertEqual(path.read_text(), 'this: [broken')


if __name__ == '__main__':
    unittest.main()
