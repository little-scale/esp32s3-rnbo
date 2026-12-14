# SPDX-License-Identifier: MIT
"""Exercise the real fixed-pool hook without ESP hardware or an internal fallback."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LvglPoolTests(unittest.TestCase):
    def test_pool_uses_psram_once_and_fails_closed_on_exhaustion_or_growth(self):
        compiler = shutil.which('cc')
        if not compiler:
            self.skipTest('A host C compiler is required')
        with tempfile.TemporaryDirectory(prefix='rnbo-lvgl-pool-') as temp:
            directory = Path(temp)
            (directory / 'esp_heap_caps.h').write_text('''
#include <stddef.h>
#define MALLOC_CAP_SPIRAM 0x400
#define MALLOC_CAP_8BIT 0x4
void *heap_caps_malloc(size_t bytes, unsigned caps);
''')
            (directory / 'esp_log.h').write_text('''
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
''')
            (directory / 'test.c').write_text('''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "rnbo_lvgl_pool.h"
static unsigned calls;
static int fail;
void *heap_caps_malloc(size_t bytes, unsigned caps) {
    assert(caps == (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    assert(bytes == 65536); ++calls;
    return fail ? NULL : malloc(bytes);
}
/* Keep the expected failure cases out of the OS crash reporter/core dumps. */
void abort(void) { _Exit(93); }
int main(int argc, char **argv) {
    fail = argc > 1 && !strcmp(argv[1], "fail");
    unsigned char *pool = rnbo_lvgl_pool_alloc(65536);
    assert(pool && calls == 1); memset(pool, 0x5a, 65536);
    if (argc > 1 && !strcmp(argv[1], "grow")) rnbo_lvgl_pool_alloc(65537);
    /* LVGL's deinit/init may ask for the pool again; do not leak or fall back. */
    assert(rnbo_lvgl_pool_alloc(65536) == pool);
    assert(rnbo_lvgl_pool_alloc(32768) == pool);
    assert(pool[0] == 0x5a && pool[65535] == 0x5a && calls == 1);
    return 0;
}
''')
            executable = directory / 'test'
            result = subprocess.run([compiler, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-I' + str(directory), '-I' + str(ROOT / 'firmware/components/board_display/include'),
                str(directory / 'test.c'), '-o', str(executable)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for arguments, expected in (([], 0), (['fail'], 93), (['grow'], 93)):
                with self.subTest(arguments=arguments):
                    result = subprocess.run([str(executable), *arguments], capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, expected, result.stderr)


if __name__ == '__main__':
    unittest.main()
