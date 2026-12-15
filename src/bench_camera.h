/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef GOW3_BENCH_CAMERA_H
#define GOW3_BENCH_CAMERA_H
#include "free_camera_hook.h"
#include <stdio.h>
/* Bounded benchmark-only route: start,duration,right,up,forward,yaw_rate,speed;... .
 * Time is seconds since hook installation, speed is world units/s. No player teleport. */
typedef struct { float start, duration; Gow3FreeCameraInput input; } Gow3BenchFlight;
static inline unsigned gow3_bench_flight_parse(const char *text, Gow3BenchFlight *out, unsigned capacity) {
    unsigned count=0; float end=0;
    if (!text || !*text) return 0;
    while (*text) {
        Gow3BenchFlight s={0}; int n=0;
        if (count==capacity || sscanf(text,"%f,%f,%f,%f,%f,%f,%f%n",&s.start,&s.duration,
            &s.input.right,&s.input.up,&s.input.forward,&s.input.yaw_rate,&s.input.speed,&n)!=7 || !n) return 0;
        const float v[]={s.start,s.duration,s.input.right,s.input.up,s.input.forward,s.input.yaw_rate,s.input.speed};
        for(unsigned i=0;i<7;++i) if(!isfinite(v[i])) return 0;
        if(s.start<end || s.duration<=0 || s.start+s.duration>600 ||
           fabsf(s.input.right)>1 || fabsf(s.input.up)>1 || fabsf(s.input.forward)>1 ||
           fabsf(s.input.yaw_rate)>2 || s.input.speed<0 || s.input.speed>160) return 0;
        text+=n;
        if(*text && *text!=';') return 0;
        out[count++]=s; end=s.start+s.duration;
        if(*text && !*++text) return 0;
    }
    return count;
}
static inline int gow3_bench_follow_pose(Gow3FreeCamera *out,const float *native,float yaw,float tilt) {
    for(int i=0;i<16;++i) if(!isfinite(native[i])) return 0;
    memcpy(out->matrix,native,sizeof(out->matrix));
    const float c=cosf(yaw),s=sinf(yaw),ct=cosf(tilt),st=sinf(tilt);
    for(int i=0;i<3;++i) {
        const float r=native[i],f=native[4+i],u=native[8+i];
        const float forward=c*f-s*r;
        out->matrix[i]=c*r+s*f;
        out->matrix[4+i]=ct*forward+st*u;
        out->matrix[8+i]=ct*u-st*forward;
    }
    out->heading=atan2f(out->matrix[5],out->matrix[4]);
    out->pitch=asinf(fmaxf(-1.f,fminf(1.f,out->matrix[6])));
    return 1;
}
#endif
