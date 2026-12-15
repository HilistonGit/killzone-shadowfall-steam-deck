#include "../src/episode_scope.h"
#include <assert.h>

#define ROOT "/app0/localcachepink/lumps/levels.single_player."
#define A ROOT "epilogue.section_01.assets_art_mipstats_01.core"
#define B ROOT "epilogue.section_01.assets_gameplay_gameplay.core"
#define FOREST ROOT "behind_enemy_lines.section_01.assets_gameplay_gameplay.core"
int main(void) {
    KzEpisodeScope s = {0};
    assert(!kz_episode_note(0, A ".patch", 10));
    uint64_t a = kz_episode_note(0, A, 100);
    assert(kz_episode_note(a, A, 200) == a);
    assert(!kz_episode_update(&s, a, 300, "Section_01", 1));
    uint64_t pair = kz_episode_note(a, B, 500);
    assert(!kz_episode_update(&s, pair, 501, "Section_01", 0));
    assert(!kz_episode_update(&s, pair, 502, "", 1));
    assert(kz_episode_update(&s, pair, 503, "Section_01", 1));
    assert(kz_episode_update(&s, pair, 40000, "Section_01", 0));
    assert(!kz_episode_update(&s, kz_episode_note(pair, FOREST, 40001), 40001, "Section_01", 0));
    assert(!kz_episode_update(&s, pair, 40002, "Section_01", 1));
    s = (KzEpisodeScope){0};
    assert(!kz_episode_update(&s, pair, 40002, "Section_01", 1));
    assert((kz_episode_note(a, B, 40000) & 3) == 2);
    pair = kz_episode_note(kz_episode_note(0, B, 50000), A, 50010);
    assert(!kz_episode_update(&s, pair, 50011, "Section_02", 1));
    assert(!kz_episode_update(&s, pair, 50012, "Section_01", 1));
    return 0;
}
