# Chapter 9 checkpoint 1 late multi-second pause

The full campaign run recorded a 2,386.36 ms pause at capture time 49.64 s. A late Tracy repeat was mostly smooth and did not reproduce it. The main-thread syscall-stack repeat recorded 2,960.81 ms at 49.846 s. The native peak was 2,961.177 ms and ended at monotonic 335473.270992 s.

The syscall collector started at capture time 46.855 s, just before the long frame. Its largest timed syscall was a 13.613 ms clock_nanosleep from native_frame_end. The collector ended at about the same time as the pause, and the main-thread profile uses ptrace with stack unwinding overhead. This capture does not isolate an in-game syscall that accounts for the pause or establish that the two pauses share a cause.

During the repeat, six telemetry samples from 46.95 to 49.78 s reported 0% GPU busy. The process major-fault count, swap footprint and full memory PSI counter stayed flat over that interval. Native diagnostics report zero compiles, 0.3 MiB copied and 1.686 ms of GPU timeline waits.

Use the same route for any follow-up and retain an untraced timing control. Any low-overhead scheduler evidence should span the whole suspect interval and distinguish time running from time blocked or runnable off CPU before changing the native limiter.

Evidence: campaign-deadline-resume-20261122-012750 and ch09-cp01-late-wait-diagnosis-20261122-023217 in environment/logs/deck-bench.


The low-overhead follow-up covered 43 to 55 s with main-thread
scheduler sampling and verified route execution. The largest
MangoHud frame from 46 to 53 s was 41.35 ms at 49.215 s.
The repeat's overall maximum was 201.21 ms at 5.491 s, a separate
early event. Keep the multi-second pause on the repeatability
watchlist. This follow-up does not support a late-window limiter
change.
Evidence: ch09-cp01-late-scheduler-20261122-034438 in environment/logs/deck-bench.


## Reproducible early frame near 5.5 s

The early targeted trace reproduced the 201 ms frame from the
scheduler repeat: MangoHud 200.934 ms, Tracy 200.873 ms, native
200.887 ms. The median Tracy alignment residual was 0.174 ms with
five unique slow-frame anchors. The main thread spent 183.62 ms
inside SubmitDone/WaitGpuIdle. Thread 5 had 807 Draw intervals
totalling 166.00 ms, while marked GPU zones covered 25.96 ms.
The draw-thread readback execution took 10.57 ms. Texture refresh
uploads on the recorder thread accounted for 1.27 ms, despite
169.84 MiB of image source data reported in the native peak.
No shader compiled during that frame. Inclusive times across
threads and nested zones must not be added together.

Raw: environment/logs/deck-bench/ch09-cp01-early-upload-tracy-20261122-101741.


### Draw-thread scheduler sampling

The 203.252 ms repeat spent 22.64 ms on CPU on shadPS4:GpuComm
and only 0.05 ms runnable off CPU between samples. 47 of 58
samples were sleeping in futex_do_wait. With DrawPipelineLookup
instrumented, the repeat grew to 348.417 ms native at 5.636 s
MangoHud elapsed. In its 348.371 ms aligned Tracy frame,
the main thread waited 330.04 ms in SubmitDone and the command
thread spent 281.93 ms inside Draw. Its inclusive pipeline
lookups accounted for 39.27 ms and DrainDrawPipe for 35.81 ms.
Most of the Draw interval remains outside these named zones.
The command thread ran for 63.07 ms and was runnable off CPU
for 0.31 ms. 78 of 100 samples were sleeping in futex_do_wait.

Peak process swap was 988 MiB. The telemetry interval from
5.038 to 5.603 s registered 24,294 additional major faults
and 4.49 ms of full memory PSI. Those are process-wide and
system-wide counters respectively; they do not identify which
thread took the faults or establish a causal share of the peak.
A same-build 4096 versus 3072 MiB image reserve pair tests the
memory pressure hypothesis. It changes neither the rendering
profile nor the guest frame deadline.

Raw: environment/logs/deck-bench/ch09-cp01-draw-scheduler-20261122-102922
and ch09-cp01-pipeline-lookup-20261122-104135.


### Image reserve A/B

Both 70-second cold flights verified Pyrrhus Assault on checkpoint
1 and used the same instrumented AppImage. With 4096 versus
3072 MiB image reserve, whole-capture p99 was 42.59 versus
41.31 ms, the longest frame was 270.58 ms at 5.669 s versus
221.07 ms at 5.550 s, and frames above 50 ms dropped from 11
to 8. Peak process swap was 857 versus 555 MiB. At 3072 MiB
a separate 117.9 ms frame recorded 9.7 ms of staging allocation
and 32 MiB of new staging. The worst B frame had no new staging
allocation. Its recorded image source volume was 148.9 MiB,
versus 232.2 MiB in the worst A frame. Both captured the same
early problem region, with different amounts of upload work in
the worst individual frame. A single ordered pair is
insufficient to adopt the reserve globally.
Raw: environment/logs/deck-bench/ch09-cp01-image-reserve-ab-20261122-104706.


The reverse pair changed the direction of the pacing result.
3072 MiB produced 42.80 ms p99, a 318.81 ms peak at 5.690 s,
and nine frames over 50 ms. 4096 MiB produced 41.31 ms p99,
a 223.10 ms peak at 5.557 s, and eight frames over 50 ms.
Peak swap stayed lower at 3072 MiB in both comparisons:
555 vs 857 MiB forward, 469 vs 596 MiB reverse. The early
peak persisted in all four verified flights. The similar
peaks in the second runs of the two pairs used different
reserve sizes, and the observed pacing differences do not
support changing the global reserve based on this route.
Raw: environment/logs/deck-bench/ch09-cp01-image-reserve-ba-20261122-105550.


### DrawPipe A/B and background pipeline work

With DrawPipe on, the verified 70-second Pyrrhus flight averaged
29.84 FPS, p99 40.68 ms, and six frames above 50 ms. Its peak
was 187.33 ms at 5.509 s. With DrawPipe off, the same route
averaged 29.15 FPS, p99 47.05 ms, and 12 frames above 50 ms.
The peak was 263.42 ms at 5.606 s. The off build's aligned
Tracy frame spent 244.31 ms waiting in SubmitDone. DrawRecord
covered 30.20 ms and pipeline lookup 27.51 ms inside 232.57 ms
of Draw, where all three are inclusive CPU zones.

Both native peak windows contained completed asynchronous
driver GPL stages for the same nine graphics pipeline keys.
In the off capture these driver jobs individually took
10.38 to 23.63 ms. The frame-level synchronous compile counter
was zero in both arms, so that counter cannot rule out
asynchronous pipeline work. Both recipe archives contained
identical key and SPIR-V blobs for all of their entries, but
39 metadata blobs differed. The catalog trial takes the
complete coherent archive from DrawPipe-on only. It adds
51 recipes and 78 dependency blobs to the exact 8,472-recipe
diagnostic build catalog. The test changes the catalog as a
unit and cannot attribute any gain to one pipeline.

Raw: environment/logs/deck-bench/ch09-cp01-draw-pipe-ab-20261122-110925.


### Catalog A/B/B/A and built-in AppImage verification

Matched 720p, 50% LOD, native 30 FPS cold flights compared
8472, 8523, 8523 and 8472 prewarmed recipes. Early-window
peaks were 189.86, 66.95, 60.92 and 178.29 ms. The nine
target pipelines compiled in both controls and none in
either candidate gameplay capture. Whole-run p99 was
41.72, 37.82, 39.11 and 40.01 ms.

Commit d1c13556 added the verified recipes to the existing
catalog, retaining the earlier chapter 9 checkpoint 4 recipe.
The standalone AppImage (SHA-256
77049c42e2b9e4d93077f8746f3cf79e7efb6b4f3d1b24975edaa0ccad812d00)
prewarmed 8524 of 8524 recipes in 39.66 s without a catalog
override or a saved driver cache. On the same verified route
it averaged 29.89 FPS, p99 40.46 ms, and peaked at 82.52 ms
at 5.256 s. None of the nine pipeline keys compiled during
the capture. The residual native 83 ms frame had 34.8 ms
of staging allocation and 16 MiB of new staging. This is
the next attributable local cost for this route.

Raw: environment/logs/deck-bench/ch09-cp01-compile-catalog-abba-20261122-112152
and ch09-cp01-built-in-8524-20261122-114330.


### Device staging ring redistribution

With the 8524-recipe package, the control reproduced a device
ring miss while three blocks were recording and seven were
submitted. The resulting 16 MiB allocation took 0.4 ms in
this run versus 34.8 ms in the earlier integrated run.
Replacing one dedicated 24 MiB block with one 16 MiB ring
block eliminated observed ring misses and stall allocations.
Whole-route p99 improved from 39.77 to 37.91 ms, but the
maximum rose from 46.13 to 49.33 ms. Both had zero frames
over 50 ms. Peak process swap differed (105 vs 512 MiB).
Keep the layout experimental and prioritize larger sustained
or repeated stalls on other routes.
Raw: environment/logs/deck-bench/ch09-cp01-device-ring-ab-20261122-114825.

## Integrated 8598 catalog campaign repeat

The resumed survey repeated the same camera route with the integrated AppImage 5ec0a0fb. Runtime driver GPL jobs remained zero. The 4–8 s peak was 49.98 ms, versus 53.87 ms in the previous same-build, same-route integrated check. The entire resumed route averaged 29.94 FPS with p99 39.41 ms. Both runs held 30 FPS in the sampled restored first-person windows. The earlier whole-route peak was 61.76 ms. The values are repeatability observations on a cold-run route, not a new A/B comparison.

Raw: environment/logs/deck-bench/campaign-8598-resume-20261122-172007/20261122-172007-campaign-chapter-09-checkpoint-01 and ch03-ch09-built-in-8598-20261122-123142.
