# SPDX-License-Identifier: MIT
"""Compile the real USB status formatter; credentials must never reach JSON."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NetworkStatusTests(unittest.TestCase):
    def test_saved_ssid_and_password_presence_are_reported_without_secrets(self):
        compiler=shutil.which('cc')
        cjson=Path(os.environ.get('IDF_PATH',str(Path.home()/'esp/esp-idf')))/'components/json/cJSON'
        if not compiler or not (cjson/'cJSON.c').is_file():self.skipTest('Host C compiler and ESP-IDF cJSON required')
        source=(ROOT/'firmware/components/player_network/player_network.c').read_text()
        first=source.index('void player_network_add_status(')
        end=source.index('{',first)+1;depth=1
        while depth:
            depth+=(source[end]=='{')-(source[end]=='}');end+=1
        prefix=r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "cJSON.h"
#define PLAYER_NETWORK_PORT 8789
#define IPSTR "%u"
#define IP2STR(p) ((p)->addr)
typedef struct {uint32_t addr;} esp_ip4_addr_t;
static void *mutex=(void*)1;
static bool configured=true,connected=false,retry_notice=true;
static uint32_t ip_v4;
static unsigned disconnect_reason=201;
static char device_id[13]="001122334455",last_error[96];
static uint8_t credentials[136];
static void drain_wifi_events(void){}
static void lock(void){}
static void unlock(void){}
'''
        main=r'''
int main(int argc,char **argv){
    if(argc!=2)return 2;
    const char *ssid="Fixture cafe";
    credentials[5]=(uint8_t)strlen(ssid);memcpy(credentials+8,ssid,strlen(ssid));
    credentials[6]=12;memcpy(credentials+40,"secret-value",12);memset(credentials+104,0xaa,32);
    if(!strcmp(argv[1],"open"))credentials[6]=0;
    if(!strcmp(argv[1],"unconfigured"))configured=false;
    cJSON *root=cJSON_CreateObject();player_network_add_status(root);
    char *text=cJSON_PrintUnformatted(root);if(!text)return 3;
    puts(text);cJSON_free(text);cJSON_Delete(root);return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='rnbo-network-status-')as temp:
            p=Path(temp);(p/'test.c').write_text(prefix+source[first:end]+main)
            result=subprocess.run([compiler,'-std=c11','-O2','-Wall','-Wextra','-Werror',
                '-fsanitize=undefined,bounds','-fno-sanitize-recover=all','-I'+str(cjson),
                str(p/'test.c'),str(cjson/'cJSON.c'),'-lm','-o',str(p/'test')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            for mode in ('secured','open','unconfigured'):
                with self.subTest(mode=mode):
                    result=subprocess.run([str(p/'test'),mode],capture_output=True,text=True,timeout=10)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertNotIn('secret-value',result.stdout);self.assertNotIn('aaaaaaaa',result.stdout)
                    v=json.loads(result.stdout)['wifi']
                    self.assertEqual(v['ssid'],''if mode=='unconfigured'else'Fixture cafe')
                    self.assertIs(v['password_set'],mode=='secured')
                    self.assertNotIn('password',v);self.assertNotIn('keyhex',v)


if __name__=='__main__':unittest.main()
