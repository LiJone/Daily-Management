from pathlib import Path
import copy
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from core import DEFAULT, Engine, RunLog, decode_cli_output, zzz_recovered_wait_errors

FAIL = '[11:10:18.969] [operation.py 702] [ERROR]: 指令[ 等待大世界画面 ] 执行失败 返回状态 未到达大世界'
OK = '[11:10:26.793] [operation.py 700] [INFO]: 指令[ 等待大世界画面 ] 执行成功 返回状态 大世界-普通'

class RecoveryTests(unittest.TestCase):
    def test_only_later_success_in_same_source_recovers_probe(self):
        self.assertEqual(zzz_recovered_wait_errors([('a', FAIL)]), 0)
        self.assertEqual(zzz_recovered_wait_errors([('a', OK), ('a', FAIL)]), 0)
        self.assertEqual(zzz_recovered_wait_errors([('a', FAIL), ('b', OK)]), 0)
        self.assertEqual(zzz_recovered_wait_errors([('a', FAIL)] * 6 + [('a', OK)]), 6)

    def test_unrelated_errors_are_not_recovered(self):
        self.assertEqual(zzz_recovered_wait_errors([('a', '[ERROR] Unhandled exception'), ('a', OK)]), 0)

    def test_windows_output_encodings(self):
        for encoding in ('utf-8', 'gb18030'):
            self.assertEqual(decode_cli_output(OK.encode(encoding)), OK)

    def test_cli_requires_records_and_keeps_real_errors_blocking(self):
        for records_ok, extra_error, succeeds in [(True, False, True), (False, False, False), (True, True, False)]:
            with self.subTest(records_ok=records_ok, extra_error=extra_error), tempfile.TemporaryDirectory() as tmp:
                config = copy.deepcopy(DEFAULT)
                config['zzz'] = str(Path(tmp) / 'launcher.exe')
                e = Engine(config, Path(tmp))
                e.log = RunLog(e.folder)
                output = FAIL + '\n' + OK + '\n'
                if extra_error:
                    output += '[ERROR] Unhandled exception\n'
                def launch(*args, **kwargs):
                    kwargs['stdout'].write(output.encode('gb18030'))
                    proc = MagicMock()
                    proc.poll.return_value = 0
                    proc.returncode = 0
                    return proc
                try:
                    with patch('core.subprocess.Popen', side_effect=launch), patch('core.win.close_exact'), patch('core.win.session_id', return_value=1), patch('core.zzz_records_ok', return_value=(records_ok, 'test')):
                        if succeeds:
                            e.run_cli('绝区零日常')
                            self.assertEqual(e.recovered_errors, 1)
                            self.assertEqual(e.log.error_count, 1)
                        else:
                            with self.assertRaises(RuntimeError):
                                e.run_cli('绝区零日常')
                finally:
                    e.log.close()
