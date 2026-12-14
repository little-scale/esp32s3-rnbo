# SPDX-License-Identifier: MIT
"""Exercise real radio reconfiguration and retry selection against driver stubs."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


class WifiReconfigureTests(unittest.TestCase):
    def test_stop_config_start_and_retry_exclusion_including_failures(self):
        cc=shutil.which('cc')
        if not cc:self.skipTest('Host C compiler required')
        source=(ROOT/'firmware/components/player_network/player_network.c').read_text()
        first=source.index('static esp_err_t apply_credentials(void)')
        end=source.index('{',first)+1;depth=1
        while depth:
            depth+=(source[end]=='{')-(source[end]=='}');end+=1
        worker=source[source.index('static void network_worker(void *argument)'):]
        worker=worker[:worker.index('        if(!online){')]+'        (void)online;return;\n    }\n}\n'
        prefix=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef int esp_err_t;
enum {ESP_OK=0,ESP_FAIL=-1,ESP_ERR_WIFI_NOT_STARTED=2,WIFI_IF_STA=0};
typedef struct {struct {char ssid[32],password[64];struct {bool capable,required;}pmf_cfg;}sta;}wifi_config_t;
static bool configured=true,driver_initialized=true,station_started=true,connected=true,scanning,reconfiguring,retry_notice;
static uint32_t ip_v4=1;static int64_t retry_at;
static unsigned retry_delay_ms,connects,phase,wipes,lock_depth,fail_case;
static uint8_t credentials[136];static char device_id[13]="001122334455",last_error[96];
static void network_worker(void*);
static void lock(void){assert(!lock_depth);++lock_depth;}
static void unlock(void){assert(lock_depth==1);--lock_depth;}
static int64_t esp_timer_get_time(void){return 12345;}
static void drain_wifi_events(void){}
static int esp_wifi_connect(void){assert(lock_depth==1&&!reconfiguring&&!scanning);++connects;return ESP_OK;}
static void player_remote_network(bool online){assert(!online);}
static int ensure_driver(void){assert(reconfiguring&&!connected&&!station_started&&!ip_v4);return fail_case==1?ESP_FAIL:ESP_OK;}
static int player_remote_start(const char *id){assert(!strcmp(id,device_id));return ESP_OK;}
#define ESP_LOGW(...) ((void)0)
static void wipe(void *p,size_t n){++wipes;memset(p,0,n);}
static int esp_wifi_stop(void){assert(!phase);phase=1;unsigned before=connects;network_worker(NULL);assert(connects==before);return fail_case==2?ESP_FAIL:fail_case==5?ESP_ERR_WIFI_NOT_STARTED:ESP_OK;}
static int esp_wifi_set_config(int mode,const wifi_config_t *c){assert(mode==WIFI_IF_STA&&phase==1&&reconfiguring);assert(!memcmp(c->sta.ssid,"test",4));assert(!memcmp(c->sta.password,"fixture-pass",12));assert(c->sta.pmf_cfg.capable&&!c->sta.pmf_cfg.required);phase=2;network_worker(NULL);assert(!connects);return fail_case==3?ESP_FAIL:ESP_OK;}
static int esp_wifi_start(void){assert(phase==2&&reconfiguring);phase=3;network_worker(NULL);assert(!connects);return fail_case==4?ESP_FAIL:ESP_OK;}
'''
        main=r'''
int main(void){
    credentials[5]=4;memcpy(credentials+8,"test",4);credentials[6]=12;memcpy(credentials+40,"fixture-pass",12);
    for(fail_case=0;fail_case<6;++fail_case){phase=0;wipes=0;connects=0;connected=true;station_started=true;ip_v4=1;
        int result=apply_credentials();assert(!reconfiguring&&!lock_depth&&wipes==1&&!connected&&!ip_v4);
        assert(retry_delay_ms==1000&&retry_at>esp_timer_get_time());
        assert((result==ESP_OK)==(fail_case==0||fail_case==5));
    }
    retry_at=0;station_started=true;reconfiguring=true;network_worker(NULL);assert(!connects);
    reconfiguring=false;scanning=true;network_worker(NULL);assert(!connects);
    scanning=false;connected=true;network_worker(NULL);assert(!connects);
    connected=false;network_worker(NULL);assert(connects==1&&!lock_depth);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='rnbo-wifi-reconfigure-')as temp:
            p=Path(temp);(p/'test.c').write_text(prefix+worker+source[first:end]+main)
            result=subprocess.run([cc,'-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=undefined,bounds',
                '-fno-sanitize-recover=all',str(p/'test.c'),'-o',str(p/'test')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
