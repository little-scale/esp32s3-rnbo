# SPDX-License-Identifier: MIT
"""Native16 AMOLED control envelopes and genuine fixed-rate export admission."""
from pathlib import Path
import json,shutil,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'host/compiler'))
from prepare import prepare,ExportError
import test_player_store as store

class AMOLEDNative16Tests(unittest.TestCase):
    def test_real_store_admits_16k_touchscreen_and_rejects_wrong_rates(self):
        kind=type('AMOLED16Store',(store.PlayerStoreTests,),{'sample_rate':16000})
        kind.setUpClass()
        try:
            case=kind();case.setUp()
            meta={'name':'Touch16','source_sha256':'a'*64,'initial_volume':3,'audio_profile':'voice-pe-16000-256-v1',
                  'touchscreen_inputs':{'version':1,'board':'amoled','area':'patch','bindings':[]}}
            raw=store.package(meta,version=3,rate=16000)
            case.run_native('parse',case.fixture(raw),'yes')
            for rate in (44100,48000):case.run_native('parse',case.fixture(store.package(meta,version=3,rate=rate)),'no')
            case.run_native('parse',case.fixture(store.package(meta,version=1,rate=16000)),'no')
            wrong=dict(meta,audio_profile='esp32s3-44100-256-v1')
            case.run_native('parse',case.fixture(store.package(wrong,version=3,rate=16000)),'no')
        finally:kind.doClassCleanups()

    def test_actual_16k_export_retains_touch_metadata_without_retagging(self):
        fixture=ROOT/'build/private/voice-pe-native/export-16000'
        if not (fixture/'rnbo_source.h').is_file():self.skipTest('Genuine local Max 16k fixture required')
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'export';shutil.copytree(fixture,source)
            path=source/'description.json';description=json.loads(path.read_text())
            description['parameters'][0]['meta']={'esp32':{'type':'touchscreen','axis':'x'}}
            path.write_text(json.dumps(description))
            manifest=prepare(source,root/'prepared','rnbomatic','main',profile='voice-pe-16000-256-v1')
            self.assertEqual(manifest['sample_rate'],16000)
            self.assertEqual(manifest['touchscreen_inputs']['board'],'amoled')
            with self.assertRaisesRegex(ExportError,'fixed'):
                prepare(source,root/'wrong-rate','rnbomatic','main',profile='esp32s3-44100-256-v1')

if __name__=='__main__':unittest.main(verbosity=2)
