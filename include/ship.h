#ifndef ZROW_SHIP_H
#define ZROW_SHIP_H

#include "ship_raw.h"

/* All buffers are caller-owned and borrowed only until return. A NULL
   pointer requires length 0. Output must not overlap either input.
   Success returns a byte count, including zero for an empty target. */
enum {
    SHIP_INVALID = -1,
    SHIP_SHORT_BUFFER = -2,
    SHIP_WRONG_BASE = -3,
    SHIP_RUNTIME_ERROR = -4
};

/* A size query checks structure, not the contents or the publisher. */
static inline int64_t ship_size(const uint8_t *patch, size_t length) {
    int64_t n = ship_patch_size(patch, length);
    return n == 0 && blood_last_trap_code() ? SHIP_RUNTIME_ERROR : n;
}

static inline int64_t ship_apply(const uint8_t *base, size_t base_len,
                                 const uint8_t *patch, size_t patch_len,
                                 uint8_t *out, size_t capacity) {
    int64_t n = ship_patch_apply(base, base_len, patch, patch_len, out, capacity);
    return n == 0 && blood_last_trap_code() ? SHIP_RUNTIME_ERROR : n;
}

#endif
