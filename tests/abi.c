#include "ship.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static size_t load(const char *path, uint8_t *bytes, size_t cap) {
    FILE *f = fopen(path, "rb");
    assert(f);
    size_t n = fread(bytes, 1, cap, f);
    assert(feof(f) && !ferror(f));
    assert(fclose(f) == 0);
    return n;
}

int main(int argc, char **argv) {
    assert(argc == 5);
    uint8_t base[32768], target[32768], patch[32768], out[32768], empty[1024];
    size_t b = load(argv[1], base, sizeof base);
    size_t t = load(argv[2], target, sizeof target);
    size_t p = load(argv[3], patch, sizeof patch);
    size_t e = load(argv[4], empty, sizeof empty);
    assert(b && t && p && e);
    (void)blood_thread_enter();
    assert(ship_size(patch, p) == (int64_t)t);
    memset(out, 0x55, sizeof out);
    assert(ship_apply(base, b, patch, p, out, t - 1) == SHIP_SHORT_BUFFER);
    base[0] ^= 1;
    assert(ship_apply(base, b, patch, p, out, t) == SHIP_WRONG_BASE);
    base[0] ^= 1;
    patch[p - 1] ^= 1;
    assert(ship_apply(base, b, patch, p, out, t) == SHIP_INVALID);
    patch[p - 1] ^= 1;
    for (size_t i = 0; i < sizeof out; ++i) assert(out[i] == 0x55);
    assert(ship_apply(base, b, patch, p, out, t) == (int64_t)t);
    assert(!memcmp(out, target, t));
    assert(ship_size(NULL, 0) == SHIP_INVALID);
    assert(ship_size(empty, e) == 0);
    assert(ship_apply(NULL, 0, empty, e, NULL, 0) == 0);
    blood_thread_leave();
    puts("ok: C consumer");
    return 0;
}
