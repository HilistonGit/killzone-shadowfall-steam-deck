/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef KZSF_DRAW_DISTANCE_HOOK_H
#define KZSF_DRAW_DISTANCE_HOOK_H
#include <stdint.h>
#include <string.h>
#include "signature.h"
/* Camera::GetFrustum: near -> xmm0, far -> xmm1. Only the camera's far load is
 * replaced; light/shadow frustum construction at 0x2bd5a0 is untouched.
 * This is a visible quality tradeoff, NOT occlusion culling. Default disabled. */
static const Gow3Signature kzsf_draw_distance_site = {
    "c5 fa 10 43 64 c5 fa 10 4b 68 44 0f b6 4b 74", 5};
static inline unsigned kzsf_draw_distance_stub(unsigned char *out, uintptr_t address,
                                               uintptr_t site, float limit) {
    const unsigned char code[] = {
        0xc5,0xfa,0x10,0x4b,0x68, /* vmovss xmm1,[rbx+0x68] */
        0x9c,                   /* preserve flags */
        0xc5,0xf8,0x2e,0x05,0,0,0,0, /* vucomiss xmm0,[rip+limit] */
        0x73,0x08,              /* near >= limit: retain original far */
        0xc5,0xf2,0x5d,0x0d,0,0,0,0, /* vminss xmm1,xmm1,[rip+limit] */
        0x9d,0xe9,0,0,0,0
    };
    const int64_t back = (int64_t)(site+5)-(int64_t)(address+sizeof(code));
    if (back < INT32_MIN || back > INT32_MAX) return 0;
    memcpy(out,code,sizeof(code));
    const int32_t compare_disp = sizeof(code)-14, min_disp = sizeof(code)-24;
    const int32_t jump = (int32_t)back;
    memcpy(out+10,&compare_disp,4); memcpy(out+20,&min_disp,4);
    memcpy(out+26,&jump,4); memcpy(out+sizeof(code),&limit,4);
    return sizeof(code)+4;
}
#endif
