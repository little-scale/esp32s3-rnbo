# SPDX-License-Identifier: MIT
"""Cache regression and finite-output parity using the actual preparation pass."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from prepare import cpp_code_mask
from lores_cache import fix_lores_cache

# A small authored cache fixture; no vendor runtime/generated export is bundled.
SOURCE = b'''
struct Filter {
    number lores_01_last_resonance;
    number gain = 0;
    void lores_01_perform(number cutoff, const SampleValue *in, SampleValue *out, Index n) {
        auto __lores_01_last_resonance = this->lores_01_last_resonance;
        for (Index i = 0; i < n; ++i) {
            if (0.9 != __lores_01_last_resonance) {
                gain = rnbo_cos(cutoff);
                __lores_01_last_resonance = 0.9;
            }
            out[i] = in[i] * gain;
        }
        this->lores_01_last_resonance = __lores_01_last_resonance;
    }
};
'''


class LoresCacheTests(unittest.TestCase):
    def fix(self, source=SOURCE):
        return fix_lores_cache(source, code_mask=cpp_code_mask)

    def test_only_compared_literal_changes_and_repeated_preparation_is_stable(self):
        prepared, report = self.fix()
        self.assertEqual(prepared, SOURCE.replace(b'if (0.9 !=', b'if (number(0.9) !='))
        self.assertEqual(len(report['converted']), 1)
        again, audit = self.fix(prepared)
        self.assertEqual(again, prepared); self.assertEqual(audit['converted'], [])

    def test_signed_decimal_exponents_and_multiple_objects(self):
        for literal in (b'.9', b'9e-1', b'-0.9', b'+0.9', b'0.9e0'):
            with self.subTest(literal=literal):
                source=SOURCE.replace(b'0.9',literal)
                prepared,report=self.fix(source)
                self.assertEqual(len(report['converted']),1)
                self.assertIn(b'if (number('+literal+b') !=',prepared)
        source=SOURCE+SOURCE.replace(b'lores_01',b'lores_02').replace(b'struct Filter',b'struct Other')
        self.assertEqual(len(self.fix(source)[1]['converted']),2)

    def test_exact_constants_and_unrecognised_cache_shapes_remain_intact(self):
        for source in (SOURCE.replace(b'0.9',b'0.5'),SOURCE.replace(b'0.9',b'0.9f'),
                SOURCE.replace(b'number lores_01_last_resonance',b'double lores_01_last_resonance'),
                SOURCE.replace(b'auto __lores',b'number __lores'),
                SOURCE.replace(b'= 0.9;',b'= 0.8;'),
                SOURCE.replace(b'if (0.9 !=',b'if (cutoff + 0.9 !='),
                SOURCE.replace(b'lores_01',b'other_01'),SOURCE.replace(b'0.9',b'9e99')):
            with self.subTest(source=source):
                prepared,report=self.fix(source)
                self.assertEqual(prepared,source);self.assertEqual(report['converted'],[])

    def test_comments_strings_and_duplicate_generated_names_do_not_get_rewritten(self):
        comment=b'// if (0.9 != __lores_01_last_resonance)\n'
        literal=b'const char *note="if (0.9 != __lores_01_last_resonance)";\n'
        prepared,_=self.fix(comment+literal+SOURCE)
        self.assertTrue(prepared.startswith(comment+literal))
        source=SOURCE+SOURCE.replace(b'struct Filter',b'struct Other')
        self.assertEqual(self.fix(source)[0],source)

    def test_compiled_cache_reuses_coefficients_without_changing_finite_samples(self):
        compiler=shutil.which('c++')
        if not compiler:self.skipTest('A C++ compiler is required')
        prepared,_=self.fix()
        prefix=b'''#include <cassert>
#include <cmath>
#include <cstring>
using number=float;using SampleValue=float;using Index=int;
static unsigned calls;
static number rnbo_cos(number x){++calls;return std::cos(x);}
'''
        main=b'''
int main(){Filter original{};Fixed corrected{};float in[256],a[256],b[256];
for(int i=0;i<256;++i)in[i]=float(i-127)/128;
for(int block=0;block<2;++block){
calls=0;original.lores_01_perform(.7f,in,a,256);assert(calls==256);
calls=0;corrected.lores_01_perform(.7f,in,b,256);assert(calls==unsigned(block==0));
assert(!std::memcmp(a,b,sizeof a));}
}
'''
        with tempfile.TemporaryDirectory(prefix='rnbo-lores-cache-')as temp:
            p=Path(temp);(p/'test.cpp').write_bytes(prefix+SOURCE+prepared.replace(b'struct Filter',b'struct Fixed')+main)
            result=subprocess.run([compiler,'-std=c++17','-O2','-fno-fast-math','-ffp-contract=off','-fno-builtin',
                str(p/'test.cpp'),'-o',str(p/'test')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
