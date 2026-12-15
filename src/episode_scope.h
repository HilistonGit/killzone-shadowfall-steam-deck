#pragma once
#include <stdint.h>
#include <string.h>

// The file service calls this only after a successful regular-file open.
// Low bits mark distinct Epilogue resources. The rest holds CLOCK_MONOTONIC ms.
static inline uint64_t kz_episode_note(uint64_t old, const char *path, uint64_t now) {
    static const char prefix[] = "/app0/localcachepink/lumps/levels.single_player.";
    if (strncmp(path, prefix, sizeof(prefix)-1)) return old;
    const char *asset = path + sizeof(prefix)-1;
    if (strncmp(asset, "epilogue.", 9)) return 0;
    unsigned bit = 0;
    if (!strcmp(asset, "epilogue.section_01.assets_art_mipstats_01.core")) bit = 1;
    if (!strcmp(asset, "epilogue.section_01.assets_gameplay_gameplay.core")) bit = 2;
    if (!bit) return old;
    if (!old || now - (old >> 2) > 30000) old = now << 2;
    return old | bit;
}

typedef struct {
    uint64_t consumed;
    int active;
} KzEpisodeScope;

static inline int kz_episode_update(KzEpisodeScope *scope, uint64_t evidence,
                                    uint64_t now, const char *name, int changed) {
    if (changed || !evidence || strcmp(name, "Section_01")) scope->active = 0;
    // Never switch an existing Forest object on a background load. Bind the
    // pair once at section entry. Empty polls before the first entry are OK.
    if (changed && *name && (evidence & 3) == 3 && evidence != scope->consumed) {
        scope->consumed = evidence;
        scope->active = !strcmp(name, "Section_01") && now - (evidence >> 2) <= 30000;
    }
    return scope->active;
}
