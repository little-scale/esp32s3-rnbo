# SPDX-License-Identifier: MIT
"""Local licensed runtime checks; runtime source is never redistributed."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from prepare import ExportError, prepare

ROOT = Path(__file__).resolve().parents[2]


class Runtime146Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.common = Path(os.environ.get('RNBO_S3_RUNTIME_146',
            '/Applications/Max.app/Contents/Resources/C74/packages/RNBO/source/rnbo/common'))
        cls.fixture = ROOT / 'build/exports/sine'
        if not (cls.common/'RNBO_Version.h').is_file() or not (cls.fixture/'rnbo_source.h').is_file():
            raise unittest.SkipTest('Local licensed RNBO 1.4.6 runtime and sine fixture required')

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name); self.raw = self.base/'raw'; self.output = self.base/'prepared'
        shutil.copytree(self.fixture,self.raw)
        for name in ('generator.json','source.rnbopat'):
            (self.raw/name).unlink(missing_ok=True)
        shutil.rmtree(self.raw/'common'); shutil.copytree(self.common,self.raw/'common')

    def admit(self):
        return prepare(self.raw,self.output,'rnbos3patch','main')

    def test_native_prepare_records_actual_version_and_preserves_upstream_math_changes(self):
        original = (self.raw/'common/RNBO_Math.h').read_bytes()
        result = self.admit()
        self.assertEqual(result['rnbo_version'],'1.4.6')
        self.assertEqual((self.output/'originals/common/RNBO_Math.h').read_bytes(),original)
        self.assertEqual((self.output/'common/RNBO_Version.h').read_bytes(),
                         (self.raw/'common/RNBO_Version.h').read_bytes())
        provenance = json.loads((self.output/'provenance.json').read_bytes())
        self.assertEqual(provenance['runtime_policy_sha256'],
                         hashlib.sha256((ROOT/'host/rnbo_runtime.py').read_bytes()).hexdigest())
        record = next(r for r in provenance['adaptations'] if r['name']=='rnbo-1.4.4-defined-imul-v1')
        self.assertEqual(record['runtime_guards_sha256']['common/RNBO_Math.h'],hashlib.sha256(original).hexdigest())
        modified = (self.output/'common/RNBO_Math.h').read_bytes()
        # Independently check every original byte outside the audited imul span.
        self.assertEqual(len(record['edits']),1)
        span = record['edits'][0]; a,b = span['input_span_bytes']; x,y = span['prepared_span_bytes']
        self.assertEqual(original[:a],modified[:x]); self.assertEqual(original[b:],modified[y:])
        self.assertIn(b'0x7ff00000',modified); self.assertIn(b'0x7f800000',modified)

    def test_unrelated_runtime_change_warns_and_keeps_required_kernel_checks(self):
        path = self.raw/'common/RNBO_Math.h'; path.write_bytes(path.read_bytes()+b'\n// changed\n')
        result=self.admit()
        self.assertTrue(result['runtime_warnings'])
        self.assertEqual(result['rnbo_version'],'1.4.6')

    def test_compatible_math_difference_warns_without_relabelling_manifest(self):
        shutil.copyfile(self.fixture/'common/RNBO_Math.h',self.raw/'common/RNBO_Math.h')
        result=self.admit()
        self.assertEqual(result['rnbo_version'],'1.4.6');self.assertTrue(result['runtime_warnings'])

    def test_changed_required_imul_kernel_still_stops_preparation(self):
        path=self.raw/'common/RNBO_Math.h';before=path.read_bytes()
        self.assertIn(b'return x * y;',before)
        path.write_bytes(before.replace(b'return x * y;',b'return x * y + 1;'))
        with self.assertRaisesRegex(ExportError,'imul body'):self.admit()
        self.assertFalse(self.output.exists())

    def test_older_and_future_version_labels_do_not_block_compatible_sources(self):
        # Simulated metadata, not qualification of an unavailable runtime.
        path=self.raw/'common/RNBO_Version.h';original=path.read_bytes()
        for version in ('1.3.9','1.4.7'):
            path.write_bytes(original.replace(b'1.4.6',version.encode()))
            self.output=self.base/version
            result=self.admit();self.assertEqual(result['rnbo_version'],version)
            self.assertTrue(result['runtime_warnings'])
