/* SPDX-License-Identifier: MIT */
#pragma once

#include "esp_heap_caps.h"
#include "esp_log.h"
#include <stdlib.h>

/* LVGL 8's fixed TLSF pool contains GUI objects/styles, not the SPI DMA draw
 * buffer. Allocate it in PSRAM once, before the LVGL task starts. Keep its
 * normal bounded allocator and reuse the same pool if LVGL is reinitialized.
 * Never silently take internal RAM needed by audio, Wi-Fi and task stacks. */
static inline void *rnbo_lvgl_pool_alloc(size_t bytes)
{
    static void *pool;
    static size_t capacity;
    if (!pool) {
        pool = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!pool) {
            ESP_LOGE("display", "Cannot allocate %u-byte LVGL pool in PSRAM", (unsigned)bytes);
            abort();
        }
        capacity = bytes;
        ESP_LOGI("display", "LVGL pool: %u bytes in PSRAM", (unsigned)bytes);
    }
    if (bytes > capacity) abort();
    return pool;
}
