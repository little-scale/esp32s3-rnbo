/* SPDX-License-Identifier: MIT */
/* Exercise the actual restart transaction with explicit storage/audio doubles. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
enum {PLAYER_ROLE_MAIN=1,OK,READ_FAIL,HASH_FAIL,LOAD_FAIL,PARK_FAIL,RESUME_FAIL};
typedef struct {struct {char package_sha256[65];} package;unsigned parameter,delay_state;} player_slot;
static _Atomic(player_slot *) active;
static atomic_uint generation,volume;
static atomic_bool paused,maintenance,park_failed;
static bool store_ready;
static struct {void *bytes;} incoming;
static unsigned mode,loads,activations,unloads,reads,ends,buffer_count;
static const char hash[]="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
static bool begin_maintenance(char *error,size_t size){
    if(mode==PARK_FAIL){snprintf(error,size,"park failed");return false;}
    atomic_store(&maintenance,true);return true;
}
static bool end_maintenance(void){++ends;atomic_store(&maintenance,false);return mode!=RESUME_FAIL;}
static void request_pause(void){atomic_store(&paused,true);}
static bool player_store_read(unsigned role,bool previous,uint8_t **bytes,size_t *length,char *error,size_t size){
    assert(role==1&&!previous&&atomic_load(&maintenance));++reads;
    if(mode==READ_FAIL){snprintf(error,size,"read failed");return false;}
    *bytes=malloc(4);assert(*bytes);*length=4;++buffer_count;return true;
}
static void player_store_free(void *p){if(p){assert(buffer_count);--buffer_count;free(p);}}
static void hash_bytes(const uint8_t *bytes,size_t length,char out[65]){
    assert(bytes&&length==4);memcpy(out,hash,65);if(mode==HASH_FAIL)out[0]='b';
}
static player_slot *load_slot(const uint8_t *bytes,size_t length,char *error,size_t size){
    assert(bytes&&length==4&&atomic_load(&maintenance));++loads;
    if(mode==LOAD_FAIL){snprintf(error,size,"candidate failed");return NULL;}
    player_slot *p=calloc(1,sizeof *p);assert(p);memcpy(p->package.package_sha256,hash,65);return p;
}
static void activate(player_slot *p,bool autostart){
    assert(p&&!autostart&&atomic_load(&maintenance));++activations;
    atomic_store(&active,p);atomic_fetch_add(&generation,1);
}
static void unload_slot(player_slot *p){if(p){assert(p!=atomic_load(&active));++unloads;free(p);}}
#include "player_restart.h"
static player_slot *setup(unsigned selected,bool was_paused){
    mode=selected;loads=activations=unloads=reads=ends=buffer_count=0;
    store_ready=true;incoming.bytes=NULL;
    atomic_store(&maintenance,false);atomic_store(&park_failed,false);
    atomic_store(&generation,7);atomic_store(&volume,13);atomic_store(&paused,was_paused);
    player_slot *p=calloc(1,sizeof *p);assert(p);memcpy(p->package.package_sha256,hash,65);
    p->parameter=77;p->delay_state=456;atomic_store(&active,p);return p;
}
static void cleanup(void){player_slot *p=atomic_exchange(&active,NULL);unload_slot(p);assert(!buffer_count);}
int main(void){
    char error[192];
    for(unsigned was_paused=0;was_paused<2;++was_paused){
        setup(OK,was_paused);assert(restart_saved_patch(7,hash,error,sizeof error));
        player_slot *p=atomic_load(&active);
        assert(p->parameter==0&&p->delay_state==0&&atomic_load(&generation)==8);
        assert(atomic_load(&volume)==13&&!atomic_load(&paused)&&!atomic_load(&maintenance));
        assert(loads==1&&activations==1&&unloads==1&&ends==1&&!buffer_count);cleanup();
    }
    for(unsigned failure=READ_FAIL;failure<=PARK_FAIL;++failure){
        player_slot *old=setup(failure,true);assert(!restart_saved_patch(7,hash,error,sizeof error));
        assert(error[0]&&atomic_load(&active)==old&&old->parameter==77&&old->delay_state==456);
        assert(atomic_load(&generation)==7&&atomic_load(&volume)==13&&atomic_load(&paused));
        assert(!activations&&!unloads&&!atomic_load(&maintenance));cleanup();
    }
    setup(RESUME_FAIL,false);assert(!restart_saved_patch(7,hash,error,sizeof error));
    assert(activations==1&&atomic_load(&paused)&&atomic_load(&generation)==8);cleanup();
    for(unsigned invalid=0;invalid<5;++invalid){
        setup(OK,false);
        if(invalid==0)store_ready=false;
        if(invalid==1)incoming.bytes=(void *)1;
        if(invalid==2)atomic_store(&maintenance,true);
        if(invalid==3)atomic_store(&park_failed,true);
        assert(!restart_saved_patch(invalid==4?6:7,hash,error,sizeof error));
        assert(!reads&&!loads&&!activations&&!ends);cleanup();
    }
    puts("restart transaction: fresh state, retained volume, rollback, stale/busy guards PASS");
}
