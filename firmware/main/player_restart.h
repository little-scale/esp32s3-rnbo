/* SPDX-License-Identifier: MIT */
/* Private control-task transaction. Included after the slot/maintenance helpers;
 * never called from audio. The old instance survives every pre-activation error. */
static bool restart_saved_patch(unsigned expected_generation,const char *expected_hash,char *error,size_t size)
{
    player_slot *old=atomic_load(&active),*candidate=NULL;
    uint8_t *bytes=NULL;size_t length=0;
    if(!store_ready||!old){snprintf(error,size,"Load a saved Main patch before restarting");return false;}
    if(incoming.bytes||atomic_load(&maintenance)||atomic_load(&park_failed)){
        snprintf(error,size,"Finish the current operation before restarting the patch");return false;
    }
    if(atomic_load(&generation)!=expected_generation||strcmp(old->package.package_sha256,expected_hash)){
        snprintf(error,size,"Active patch changed; refresh before restarting");return false;
    }
    unsigned saved_volume=atomic_load(&volume);
    if(!begin_maintenance(error,size))return false;
    if(!player_store_read(PLAYER_ROLE_MAIN,false,&bytes,&length,error,size))goto failed;
    char actual[65];hash_bytes(bytes,length,actual);
    if(strcmp(actual,expected_hash)){
        snprintf(error,size,"Saved patch differs from the active patch; no restart performed");goto failed;
    }
    candidate=load_slot(bytes,length,error,size);
    player_store_free(bytes);bytes=NULL;
    if(!candidate)goto failed;
    /* activate(false) retains the live master level instead of the package's
     * startup volume. A restart explicitly starts playback, including if paused. */
    activate(candidate,false);candidate=NULL;
    atomic_store(&volume,saved_volume);atomic_store(&paused,false);
    unload_slot(old);
    if(!end_maintenance()){
        request_pause();snprintf(error,size,"Patch reloaded but audio DMA could not resume; restart the player");return false;
    }
    return true;
failed:
    player_store_free(bytes);unload_slot(candidate);
    if(!end_maintenance())request_pause();
    return false;
}
