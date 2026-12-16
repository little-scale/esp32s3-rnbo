# SPDX-License-Identifier: MIT
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]


class RestartTransactionTests(unittest.TestCase):
    def test_actual_firmware_transaction_and_failure_ownership(self):
        compiler=shutil.which('cc')
        if not compiler:self.skipTest('C compiler required')
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary)/'restart'
            result=subprocess.run([compiler,'-std=c11','-O2','-Wall','-Wextra','-Werror',
                '-fsanitize=undefined','-I',str(ROOT/'firmware/main'),
                str(ROOT/'tests/player/restart_host.c'),'-o',str(output)],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(output)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('rollback, stale/busy guards PASS',result.stdout)
