import json
from pathlib import Path
import tempfile
import unittest
from core import RunLog

class LogRecordTests(unittest.TestCase):
    def test_structured_results_and_real_errors(self):
        cases = [
            ({"schema": 1, "status": "success", "exit_code": 0, "error": None, "lock_error": None,
              "rotation": {"accounts": [{"status": "success"}, {"status": "success"}]}}, 0),
            ({"schema": 1, "status": "failed", "error": "login failed"}, 1),
            ({"schema": 1, "status": "success", "exit_code": 1}, 1),
            ({"schema": 1, "status": "success", "error": "unexpected failure"}, 1),
            ({"schema": 1, "status": "success", "rotation": {"accounts": [{"status": "failed"}]}}, 1),
        ]
        for record, errors in cases:
            with self.subTest(record=record), tempfile.TemporaryDirectory() as folder:
                log = RunLog(Path(folder))
                try:
                    log.raw('stdout', json.dumps(record))
                    self.assertEqual(log.error_count, errors)
                finally:
                    log.close()

    def test_success_resets_previous_error_and_real_error_still_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            log = RunLog(Path(folder))
            try:
                log.raw('stdout', '[ERROR] real failure')
                log.raw('stdout', '{"schema":1,"status":"success","error":null}')
                log.raw('stdout', 'finished')
                self.assertEqual(log.error_count, 1)
                log.raw('stdout', '\x1b[91mERROR\x1b[0m real failure')
                self.assertEqual(log.error_count, 2)
            finally:
                log.close()
