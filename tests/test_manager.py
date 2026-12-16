import copy
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import zipfile

from core import DEFAULT, Engine, RunLog, LogTail, bgi_finished, export_errors, load_bgi_plan, zzz_records_ok, Cancelled, CleanupFailed


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = copy.deepcopy(DEFAULT)

    def tearDown(self):
        self.temp.cleanup()

    def test_simulation_keeps_serial_order_and_long_last(self):
        self.config['order'] = ['星铁日常', '绝区零日常', '原神日常']
        e = Engine(self.config, self.root, simulate=True)
        with patch('core.win.processes', side_effect=AssertionError('模拟不应访问进程')):
            result = e.run()
        self.assertEqual(result['status'], 'success')
        self.assertEqual([x['name'] for x in result['tasks']], self.config['order'] + ['原神锄大地'])
        self.assertTrue((e.folder / 'summary.json').exists())

    def test_failure_prevents_next_game_and_long_task(self):
        e = Engine(self.config, self.root)
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'run_bgi', side_effect=RuntimeError('test failure')), patch.object(e, 'run_cli') as cli:
            result = e.run()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(result['tasks']), 1)
        cli.assert_not_called()
        self.assertIn('test failure', (e.folder / 'errors.log').read_text(encoding='utf-8'))

    def test_stop_prevents_task_start(self):
        e = Engine(self.config, self.root, simulate=True)
        e.stop.set()
        self.assertEqual(e.run()['status'], 'cancelled')
        self.assertEqual(e.summary['tasks'], [])

    def test_log_delta_separation_and_multiline_error(self):
        source = self.root / 'source'
        source.mkdir()
        log_file = source / 'today.log'
        log_file.write_text('旧错误\n', encoding='utf-8')
        log = RunLog(self.root / 'logs')
        tail = LogTail([source], log)
        with log_file.open('a', encoding='utf-8') as f:
            f.write('[12:00:00] [INF] normal\n正常消息\n[12:00:01] [ERR] fail\n异常堆栈第一行\n异常堆栈第二行\n')
        tail.poll()
        tail.poll()
        log.close()
        errors = (log.folder / 'errors.log').read_text(encoding='utf-8')
        self.assertIn('异常堆栈第二行', errors)
        self.assertNotIn('旧错误', errors)
        self.assertEqual(errors.count('异常堆栈第一行'), 1)
        self.assertNotIn('异常堆栈', (log.folder / 'normal.log').read_text(encoding='utf-8'))

    def test_split_utf8_and_log_rotation(self):
        source = self.root / 'source'
        source.mkdir()
        path = source / 'a.log'
        path.write_bytes(b'')
        log = RunLog(self.root / 'logs')
        tail = LogTail([source], log)
        raw = '中文\n'.encode()
        path.write_bytes(raw[:2])
        self.assertEqual(tail.poll(), [])
        with path.open('ab') as f:
            f.write(raw[2:])
        self.assertEqual(tail.poll()[0][1], '中文')
        path.write_bytes(b'x\n')
        self.assertEqual(tail.poll()[0][1], 'x')
        log.close()

    def test_completion_requires_target_session_across_polls(self):
        state = {}
        self.assertFalse(bgi_finished([('x', '[12:00:00] [INF] [Primary:S1:P100:T1]')], 'daily', '一条龙', 2, state))
        self.assertFalse(bgi_finished([('x', '一条龙和配置组任务结束')], 'daily', '一条龙', 2, state))
        self.assertFalse(bgi_finished([('x', '[12:00:00] [INF] [ChildSession:S2:P101:T2]')], 'daily', '一条龙', 2, state))
        self.assertTrue(bgi_finished([('x', '一条龙和配置组任务结束')], 'daily', '一条龙', 2, state))

    def test_group_requires_exact_name(self):
        lines = [('x', '[INF] [ChildSession:S2:P5:T1]'), ('x', '配置组 "锄大地2" 执行结束')]
        self.assertFalse(bgi_finished(lines, '锄大地', '配置组', 2))
        lines[-1] = ('x', '配置组 "锄大地" 执行结束')
        self.assertTrue(bgi_finished(lines, '锄大地', '配置组', 2))

    def test_no_untagged_completion(self):
        self.assertFalse(bgi_finished([('x', '一条龙和配置组任务结束')], 'a', '一条龙', 1))

    def test_missing_duplicate_and_shutdown_plan_rejected(self):
        exe = self.root / 'BetterGI.exe'
        folder = self.root / 'User' / 'OneDragon'
        folder.mkdir(parents=True)
        with self.assertRaises(ValueError):
            load_bgi_plan(str(exe), '', '一条龙')
        (folder / 'a.json').write_text(json.dumps({'Name': 'a', 'CompletionAction': '关机'}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '关机'):
            load_bgi_plan(str(exe), 'a', '一条龙')
        (folder / 'b.json').write_text(json.dumps({'Name': 'a'}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '唯一'):
            load_bgi_plan(str(exe), 'a', '一条龙')

    def test_existing_process_blocks_run(self):
        self.config['enabled'] = ['星铁日常']
        e = Engine(self.config, self.root)
        p = MagicMock()
        p.name.return_value = 'StarRail.exe'
        with patch('core.Path.is_file', return_value=True), patch('core.C_admin', return_value=True), patch('core.win.processes', return_value=[p]), patch('core.win.child_session', return_value=None):
            self.assertTrue(any('开始前请关闭' in item for item in e.check()))

    def test_error_export_includes_context_and_redacts(self):
        log = RunLog(self.root / 'logs')
        log.write('INFO', 'before failure')
        log.write('ERROR', 'token=secret123 UID=123456789')
        log.close()
        (log.folder / 'summary.json').write_text('{}')
        path = export_errors(log.folder)
        with zipfile.ZipFile(path) as z:
            text = z.read('context.log').decode()
            self.assertIn('before failure', text)
            self.assertNotIn('secret123', text)
            self.assertNotIn('123456789', text)
            self.assertNotIn('settings.json', z.namelist())

    def test_zzz_requires_current_game_day_and_all_apps_success(self):
        folder = self.root / 'config' / '01'
        (folder / 'one_dragon').mkdir(parents=True)
        (folder / 'app_run_record').mkdir()
        (folder / 'one_dragon' / '_group.yml').write_text('app_list:\n- app_id: email\n  enabled: true\n', encoding='utf-8')
        record = folder / 'app_run_record' / 'email.yml'
        self.assertFalse(zzz_records_ok(self.root, '1', 0)[0])
        today = (datetime.now() - timedelta(hours=4)).strftime('%Y%m%d')
        record.write_text(f'run_status: 1\ndt: "{today}"\n', encoding='utf-8')
        self.assertTrue(zzz_records_ok(self.root, '1', 0)[0])
        record.write_text(f'run_status: 2\ndt: "{today}"\n', encoding='utf-8')
        self.assertFalse(zzz_records_ok(self.root, '1', 0)[0])

    def test_bgi_exception_cleans_current_game(self):
        self.config['daily_name'] = 'daily'
        e = Engine(self.config, self.root)
        e.log = RunLog(self.root / 'logs')
        with patch('core.load_bgi_plan', return_value={}), patch('core.win.session_id', return_value=1), patch('core.subprocess.Popen', side_effect=OSError('launch failed')), patch('core.win.close_exact') as close:
            with self.assertRaises(OSError):
                e.run_bgi(False)
            close.assert_called_once()
            self.assertEqual(close.call_args.args[1], 1)
        e.log.close()

    def test_long_dispatch_only_in_child_session(self):
        self.config['long_name'] = 'farm'
        e = Engine(self.config, self.root)
        e.log = RunLog(self.root / 'logs')
        e.sleep = lambda x: None
        fake_tail = MagicMock()
        fake_tail.poll.side_effect = [[], [], [('x', '[INF] [ChildSession:S2:P101:T1]'), ('x', '配置组 "farm" 执行结束')], [], []]
        with patch('core.load_bgi_plan', return_value={}), patch('core.LogTail', return_value=fake_tail), patch('core.win.session_id', return_value=1), patch('core.win.request_twin_window'), patch('core.win.child_session', return_value=2), patch('core.win.processes', return_value=[MagicMock()]), patch('core.win.launch_in_child') as launch, patch('core.win.close_exact'), patch('ctypes.windll.wtsapi32.WTSLogoffSession', return_value=1):
            e.run_bgi(True)
            self.assertEqual(launch.call_args.args[2], 2)
        e.log.close()

    def test_three_twin_failures_fallback_to_same_long_task(self):
        self.config['enabled'] = ['原神锄大地']
        e = Engine(self.config, self.root)
        e.sleep = lambda _: None
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'ensure_bgi_clear'), patch.object(e, 'run_bgi', side_effect=[RuntimeError('fail1'), RuntimeError('fail2'), RuntimeError('fail3'), None]) as run:
            result = e.run()
        self.assertEqual(run.call_count, 4)
        self.assertEqual(run.call_args_list[-1].args, (True,))
        self.assertEqual(run.call_args_list[-1].kwargs, {'use_twin': False})
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['long_execution_mode'], 'main_desktop')
        self.assertEqual([x['status'] for x in result['long_attempts']], ['failed', 'failed', 'failed', 'success'])
        self.assertEqual(len(result['tasks']), 1)
        self.assertIn('fail1', (e.folder / 'errors.log').read_text(encoding='utf-8'))

    def test_twin_success_on_second_attempt_does_not_fallback(self):
        self.config['enabled'] = ['原神锄大地']
        e = Engine(self.config, self.root)
        e.sleep = lambda _: None
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'ensure_bgi_clear'), patch.object(e, 'run_bgi', side_effect=[RuntimeError('retry'), None]) as run:
            result = e.run()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['long_execution_mode'], 'desktop_twin')

    def test_manual_stop_never_falls_back(self):
        self.config['enabled'] = ['原神锄大地']
        e = Engine(self.config, self.root)
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'ensure_bgi_clear'), patch.object(e, 'run_bgi', side_effect=Cancelled('stopped')) as run:
            result = e.run()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result['status'], 'cancelled')

    def test_failed_cleanup_never_retries_or_falls_back(self):
        self.config['enabled'] = ['原神锄大地']
        e = Engine(self.config, self.root)
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'ensure_bgi_clear'), patch.object(e, 'run_bgi', side_effect=CleanupFailed('busy')) as run:
            result = e.run()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result['status'], 'failed')

    def test_fallback_failure_is_not_reported_as_success(self):
        self.config['enabled'] = ['原神锄大地']
        e = Engine(self.config, self.root)
        e.sleep = lambda _: None
        with patch.object(e, 'check', return_value=[]), patch.object(e, 'ensure_bgi_clear'), patch.object(e, 'run_bgi', side_effect=[RuntimeError('twin')]*3 + [RuntimeError('main failed')]):
            result = e.run()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['long_attempts'][-1]['status'], 'failed')

    def test_main_fallback_starts_long_name_in_main_session(self):
        self.config['daily_name'] = 'daily-not-farm'
        self.config['long_name'] = 'farm'
        e = Engine(self.config, self.root)
        e.log = RunLog(self.root / 'logs')
        e.sleep = lambda _: None
        tail = MagicMock()
        tail.poll.side_effect = [[], [('x', '[INF] [Primary:S1:P10:T1]'), ('x', '配置组 "farm" 执行结束')], [], []]
        with patch('core.load_bgi_plan', return_value={}), patch('core.LogTail', return_value=tail), patch('core.win.session_id', return_value=1), patch('core.win.launch_in_child') as child, patch('core.win.request_twin_window') as twin, patch('core.subprocess.Popen') as launch, patch('core.win.close_exact'):
            e.run_bgi(True, use_twin=False)
        child.assert_not_called()
        twin.assert_not_called()
        self.assertEqual(launch.call_args.args[0][-2:], ['--startGroups', 'farm'])
        e.log.close()


if __name__ == '__main__':
    unittest.main()
