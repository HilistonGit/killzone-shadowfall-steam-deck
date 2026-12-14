/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef KZSF_STATIC_DISTANCE_HOOK_H
#define KZSF_STATIC_DISTANCE_HOOK_H
#include <math.h>
/* Whole-AABB distance rejection for small objects only. Larger AABBs remain, as do
 * objects intersecting the retained radius. This does not classify terrain.
 * This is a quality setting, not occlusion culling. Invalid bounds fail open. */
static inline int kzsf_static_distance_reject(const float *lo, const float *hi,
                                             const float *eye, float distance,
                                             float max_extent) {
    float squared = 0;
    if (!isfinite(distance) || !isfinite(max_extent) || distance <= 0 || max_extent <= 0) return 0;
    for (unsigned i=0; i<3; ++i) {
        if (!isfinite(lo[i]) || !isfinite(hi[i]) || !isfinite(eye[i]) ||
            hi[i] < lo[i] || hi[i]-lo[i] > max_extent) return 0;
        const float gap = eye[i] < lo[i] ? lo[i]-eye[i] : eye[i] > hi[i] ? eye[i]-hi[i] : 0;
        squared += gap*gap;
    }
    return squared > distance*distance;
}
#endif
