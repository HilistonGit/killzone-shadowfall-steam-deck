# Chapter 5 checkpoint 2 train gameplay

720p, LOD 50%, native 30 FPS. Capture ch05-cp02-train-gameplay-tracy-20261122-064330
averaged 22.65 FPS over 45 s with p99 61.92 ms. The 26–36 s Tracy window
matched 222 MangoHud frames. All 222 overlapped both a buffer readback
request and SubmitDone. Median per-frame overlap was 18.11 ms in
BufferReadbackRequest and 19.51 ms in WaitGpuIdle.

At 31.4117 s, MangoHud measured 60.74 ms and Tracy measured 60.45 ms.
A contractually synchronous guest readback waited on the graphics command
thread, which spent 27.92 ms in WaitGpuTimeline. The subsequent SubmitDone
wait overlapped 22.75 ms. Instrumented GPU zones covered 35.57 ms.
The command thread was sampled 10 times inside the DRM syncobj wait,
6 times running or runnable and twice in futex wait during the interval.
Its scheduler ready time grew by only 0.77 ms between the bracketing
samples. Across the ten-second window it grew by 32.09 ms.

This route shows recurring GPU completion waits during steady gameplay.
Trace the producer batch for each readback and identify the GPU work
it waits behind before changing synchronization. The 187.26 ms maximum
was outside the focused window.

## Timestamped Vulkan pass follow-up

Capture ch05-cp02-train-gpu-pass-timestamps-20261122-071836 reproduced
22.60 FPS (p99 63.21 ms). There were 1,016 GPU timestamp samples and
1,016 MangoHud samples, with no missing GPU sequence IDs or saturated
query slices. The timestamp stream covers the measured route. Pairing
individual samples by logging-request time is approximate.

Late five-second reports show about 20–22.5 ms/frame between marked
submissions, alongside roughly 19–23 ms/frame outside that label.
The marking interval can include other Vulkan work, so it is not
a measurement of exact GPU idle residency. The largest recurring
individual labeled pass was the 640x360 pass with three RGBA16F
attachments (VS 3b129b04 / PS f165a77b), at about 2.5–2.9 ms/frame.

The wait-site diagnostic pins the recurring stall on Scheduler::Finish
in BufferCache::DownloadMemory (buffer_cache.cpp:279 in this build).
The final 128 calls spent 2,012.81 ms waiting on the semaphore and
27.96 ms in CPU submission, or 15.73 and 0.22 ms per call respectively.
Another window recorded a maximum 91.93 ms semaphore wait. These figures
justify tracing the guest readback consumer and the preceding submission
boundary before tuning passes or changing queue depth.

## Guest-side fault attribution

The 45 s fault-site capture ch05-cp02-train-readback-fault-sites-20261122-074657
ran at 22.45 FPS (p99 64.03 ms). Guest instruction 0x2f8246 was the most
expensive fault site in all nine reported windows. It produced 1,041
write faults and 16,019.7 ms of inclusive handler time. The two logged
targets, 0x21ae01008 and 0x21ae01010, occupy the same tracked 4 KiB page.
The latter accounted for 1,017 faults and 15,650.0 ms. The heuristic
caller value 0x3db5ef is not independently confirmed as an instruction.

REA decoded the exact faulting instruction at mapped ELF address
0x3f8246 as MOV qword ptr [RAX+RCX*8],RDX (bytes 48 89 14 c8).
It is a guest store to an indexed frame-label slot. The run logged
that the split-frame-label allocation hook was active. Its current
layout still places both observed targets on the same tracked page.
Identify the GPU-written bytes within this page and any consumer that
reads them before bypassing a write fault or changing the split.

REA evidence: environment/logs/rea-streaming/frame-label-instruction-2f8246.json.

Disassembly of the executable's mapped code at guest offset 0x2f8240
confirms a leaf function: load the label array base from [RDI+0x48],
zero-extend the index in ESI to RCX, store RDX at base + index*8, and
return. The neighboring helper at 0x2f8250 independently forms an
address from the same object field and indexing rule before calling
the guest command builder. A fix at the leaf store alone must keep
CPU and GPU users of the shared indexing rule coherent. Capture the
GPU writer's range before assuming the observed CPU addresses are
different slots from the actual GPU stores.

## Confirmed disjoint label access

In ch05-cp02-train-frame-label-writers the only writable GPU binding
reported in the tracked page was 0x21ae01000+8, shader
0xfbf186b147497c6c, present in all nine windows. The recurring guest
stores were still at 0x21ae01008 and 0x21ae01010. They do not overlap
the GPU binding in bytes. Page-level tracking makes them share its
protection. The capture averaged 22.87 FPS with p99 at 63.23 ms.

An experimental layout puts slot 12 at the start of the second 4 KiB
page, while preserving original 16-byte allocation alignment and all
guest indexing. Slot 11 and the earlier CPU label slots remain on the
first page with the compute writer in this layout. Test it against the
existing slot-10 boundary on the train and on routes that used the
earlier CPU slots. This is a workload-specific experiment until road
tests establish the effect on other scenes.

The locally captured SPIR-V for shader 0xfbf186b147497c6c confirms a
single-invocation compute timer. Its inputs are two clock-related words
and a budget. It reads the shader clock, conditionally loops until the
budget is met, and stores a 32-bit elapsed value at index 0 of its output
binding (or zero when no delay is needed). The eight-byte bound range
and the actual four-byte store are distinct observations. The boundary
experiment preserves the timer shader and its result.

The first Escape checkpoint 3 capture with the slot-12 boundary exposed
the expected layout trade-off. The hot write moved to guest offset
0x2f3835, decoded as MOV dword ptr [RCX],EDI (89 39). This instruction
faulted when writing the earlier slots at page offsets 0xfa0 and 0xfc8
(slots 0 and 5 given the new array base). They now share the first page
with compute slot 10. The profiler reported 1,929 faults at this
instruction and 25.16 s inclusive handler time during the 70 s route.
The readback wait-site reported 1,931 calls and 24.65 s semaphore wait.
Escape slot-10 control and Train slot-12 treatment are still required
to quantify the frame-time trade-off under matching test conditions.

On the train, the matching slot-12 run shifted the hot fault to
0x2f3835 as well. The slot-10 and slot-12 arms ran at 22.92 and
17.92 FPS, with p99 63.62 and 72.17 ms. The original 1,062 faults
at 0x2f8246 disappeared, but 821 faults at 0x2f3835 took 18.29 s
inclusive. Total buffer-readback semaphore wait increased from
17.75 to 20.29 s despite peak process swap falling from 804 to
429 MiB. Moving the boundary is not a viable route-specific fix
for the train. Keep the baseline boundary.

The next implementation must keep GPU-owned bytes protected from
CPU reads while allowing known disjoint CPU stores. The existing
page-wide NoWaitWrite path clears GPU read protection, which would
lose that guarantee for the timer result. Validate exact store
width, address and GPU-owned range before bypassing a wait, and
preserve pending CPU-to-GPU uploads of the disjoint labels.

The completed Escape pair also rejects a global slot-12 boundary.
The slot-10 and slot-12 arms averaged 29.12 and 27.52 FPS with p99
42.33 and 48.44 ms, respectively. The buffer-readback semaphore wait
increased from 13.59 to 24.65 s. Both scenes keep the slot-10 layout.

The follow-up experiment uses the original layout and intercepts only
the signature-verified qword store at guest offset 0x2f8246. It tests
byte ownership after draining queued recorder work and only accepts
the two observed qwords if the page's sole GPU-modified range is its
first eight bytes. It writes the CPU value through the guest backing
and marks it CPU dirty while retaining GPU read protection and GPU
ownership of the timer bytes. Failed checks leave the normal fault
handler in control. Deck captures must verify performance, nonzero
use of this path, and correct rendering before any promotion.

## Exact disjoint-store first Deck results

The train pair on AppImage 910a986888c7b09fa0bc271da51d860b6dbc039cb453c1ae2700015d934e8379
had identical controls except GOW3_DISJOINT_TIMER_LABEL_WRITE.
At 720p, LOD 50%, native 30 FPS, the mean rose from 22.75 to 28.61 FPS.
Frames over 50 ms fell from 169 to 69. P95 fell from 53.89 to 50.04 ms,
while p99 rose from 61.54 to 66.72 ms and the maximum stayed near
182–185 ms. Peak process swap was 434 and 480 MiB respectively.
Buffer readbacks at the recorded wait site fell from 1,028 to two,
with semaphore wait falling from 15.65 s to 3.97 ms. The native
184.8 ms stall in B contained zero readback, staging allocation or
compilation. The final screenshots in both train runs show the same
area with intact HUD and weapon, with normal differences in timing.
They do not prove image equivalence throughout the route or input latency.

Escape B averaged 29.93 FPS with p99 39.47 ms and zero readbacks at
this wait site. Its same-build control was still in progress.
Raw suite: environment/logs/deck-bench/disjoint-timer-label-train-escape-ab-20261122-090707.

The completed Escape pair matched binaries, route, settings and snapshot
apart from the exact-store flag. At the same checkpoint, mean frame
rate rose from 29.20 to 29.93 FPS and p99 fell from 42.19 to 39.47 ms.
Readback waits dropped from 2,051 calls and 13.08 s total to zero.
Frames longer than 50 ms increased from three to six. The longest
B frame was 109.73 ms with 38.5 ms of recorded staging allocation.
This first pair demonstrates relief of the repeated readback mechanism.
Keep the option off by default until reverse-order train repetition and
latency verification. The train's near-185 ms event occurred before
the first input pulse in both original runs, outside their Tracy
window, and without simultaneous screenshot capture.

## Reverse-order train repeat

The same build and settings repeated the advantage with B before A.
Mean frame rate was 28.17 FPS in B and 22.67 FPS in A. Readbacks
at the tracked wait site were two in B and 1,171 in A, with
5.92 ms and 16.79 s of semaphore wait. B logged 60 frames over
50 ms against 212 in A. Whole-route p99 remained higher in B
(73.65 versus 67.06 ms). The last 20 seconds averaged 30.00 FPS
in B with no frame above 50 ms, versus 24.50 FPS and five frames
above 50 ms in A. Peak swap was 527 MiB in B and 239 MiB in A.

Tracy matched the 184.71 ms B peak at 1.249 s. SubmitDone accounts
for 33.44 ms at the end of that frame and GPU time marks cover
14.61 ms. In A, the 188.54 ms peak at 0.899 s likewise has 28.39 ms
of SubmitDone near the tail and 17.62 ms of GPU time coverage.
The leading unaccounted interval is present in both arms. It needs
a bounded main-thread performance-counter and scheduling capture.
Raw suite: environment/logs/deck-bench/train-disjoint-timer-label-early-ba-20261122-092126.

## Escape camera latency pair

On Escape checkpoint 3, the identical native stick-pulse route ran
B then A at 720p and native 30 FPS. Both arms produced seven valid
camera/presentation pairs. Median observed input-read to renderer
camera response was 19.20 ms in B and 36.43 ms in A. Median input-read
to observed Vulkan present completion was 53.44 and 72.56 ms.
The matching camera samples break down to 2.41 and 2.85 ms from
input read to guest camera, then 16.66 and 33.64 ms from guest
camera to renderer. Both arms enabled the same present feedback.
This evidence covers the measured software stages on one route.
Vulkan present completion is polled and is not a scanout timestamp.

Raw suite: environment/logs/deck-bench/escape-disjoint-label-input-ba-20261122-092457.

## Early train hitch uses the main CPU thread

A bounded perf and scheduling capture reproduced the early peak at
181.35 ms (MangoHud) and 181.76 ms (native). In the first 146 ms of
the native interval the main thread accumulated 137.64 ms of CPU
time and only 0.09 ms runnable delay. Most sampled states were
running. The final approximately 36 ms included seven futex wait
samples, consistent with the tail SubmitDone wait in Tracy.
This excludes a long sleep or scheduler starvation as the main
explanation for the leading interval in this run.

At 99 Hz perf sampled ten guest PCs in that interval on the main
thread, plus two samples in the host rwlock acquire symbol. Several
guest addresses are near each other. REA decoded 0x298343 as a qword
store, 0x298401 as POP R15, and 0x298df7 as AND RCX,-8 (guest
offsets). None resolved to a procedure in the current listing.
There are too few samples to attribute the CPU time to one function.
Use the existing 997 Hz main-thread stack mode to narrow the caller
path in a repeat.

Raw: environment/logs/deck-bench/train-disjoint-label-early-main-wait-20261122-094021.

## Prologue regression screening

Prologue checkpoint 1 matched runtime, save, settings, and route.
The starting camera positions matched within 0.00001 world units;
active trajectory length was 333.14 and 333.48 units. Enabling the
exact store reduced BufferReadbackRequest calls in the early Tracy
window from 392 to 14 (177 exact-store attempts observed). Active
flight p99 nevertheless rose from 56.96 to 124.15 ms, with 51 to
119 frames above 50 ms. Peak process swap rose from 400 to 627 MiB.

The 261.22 ms treatment peak contained 249.79 ms in SubmitDone,
151.07 ms in DrainDrawPipe, and 42.86 ms of marked GPU work. It had
one exact-store attempt taking 0.105 ms before those waits. It did
not record new staging allocations or synchronous compilation.
The current evidence cannot attribute the regression to the exact
store itself or establish that the improvement on the train transfers
to the prologue. Keep global defaults unchanged.
Raw: environment/logs/deck-bench/disjoint-timer-label-three-level-ab-20261122-094541.


## Spire checkpoint 4 screening

The matched 70-second flights at 720p, 50% LOD and native 30 FPS used
the same runtime with the exact store off (A) and on (B). The early
Tracy window (0.7 to 8.7 s) counted 243 versus 20 buffer readback
requests and 213 exact-store attempts in B. Across active flight,
average FPS was 29.76 versus 29.57, p99 was 44.89 versus 49.68 ms,
and frames over 50 ms rose from 15 to 20. Maximum frame time rose
from 283.19 to 328.02 ms. Peak process swap was 7.20 versus
546.71 MiB. The swap difference limits attribution, and the paired
result does not support enabling the optimization globally.
Raw: environment/logs/deck-bench/disjoint-timer-label-three-level-ab-20261122-094541.


## High-frequency confirmation of the early train hitch

The 997 Hz main-thread capture reproduced the peak at 180.75 ms
native and 180.49 ms in MangoHud. Its monotonic interval was
358791.452189 to 358791.632938 s. During the first 144.75 ms,
the scheduler counters measured 136.00 ms of main-thread CPU time.
The 150 on-CPU stacks in the whole frame contained 139 in that
leading window. No shader compilation, readback wait, or new
staging allocations occurred in the peak.

Guest routine 0x1125270 appeared in 12 distinct leading samples,
all at the leaf PC. Its two recursive return addresses occurred
44 times across those samples, including repeated recursion
levels. Eleven stacks unwind to caller return address 0x191058.
The adjacent sampled intervals (98 and 148 stacks) had no hits in
the routine. REA did not list 0x11252b3. Raw disassembly confirms
the two self-calls and the call from 0x191053 immediately after
0x18fc60. The routine traverses 32-byte records with two child
indices at +0x10 and +0x14, returns one at a sentinel leaf, and
recomputes an unsigned 16-bit three-axis min/max and a summed
child count at +0x18. This is consistent with refitting quantized
bounding volumes. Which subsystem owns the tree is still unverified.
The measured share is approximately 12 of 139 on-CPU samples;
optimizing this routine alone cannot explain the whole hitch.

Raw: environment/logs/deck-bench/train-disjoint-label-early-main-stacks-20261122-094721.


### The hot caller precedes the checkpoint-loaded notification

Counting each stack once per return address, 122 of the 139 leading
samples include guest return address 0x93b92b. Raw disassembly shows
the call at 0x93b926 targets 0x93e0f0. Immediately after return the
caller passes the verified string "checkpoint_loaded" into another
call. The main cost is therefore concentrated in the native phase
immediately before the checkpoint notification. The observation
does not establish which work inside that phase can safely be
deferred. Keep this startup peak distinct from mid-route hitches.

## Chapter 5 street route transfer check

The street route verified across_the_wall with the same chapter navigation, snapshot, 720p, 50% LOD, 30 FPS and AppImage 16e08029d75f11a43f980fcb85359fce481922169465b8a4cb208a16595da481 in both arms. A completed at 28.18 FPS. The initial B lost Gamescope foreground before recording and was rejected. The B retry completed at 28.94 FPS. Peak process swap was 821 MiB in A and 817 MiB in B.

In the 16–26 s Tracy captures, BufferReadbackRequest fell from 412 calls (6.208 s inclusive across threads) to 4 calls (52.7 ms), with 290 WriteDisjointTimerLabel zones in B. The control fault logs recorded 893 writes from guest offset 0x2f8246. P99 rose from 59.38 to 64.08 ms and frames over 50 ms from 25 to 49. Worst present was 73.17 vs 74.56 ms. The optimization reduces readback and improves mean FPS here, but the remaining pacing regression prevents global promotion. Investigate the new limiting GPU passes and account for the repeated profiler and scene timing before changing the player profile.

Raw: environment/logs/deck-bench/ch05-crowd-timer-label-ab-20261122-143217 and ch05-crowd-timer-label-b-retry-20261122-143949.

The aggregate Tracy captures also show WaitGpuTimeline falling from 3704.90 to 889.96 ms and DrawRecord rising from 3391.16 to 4230.51 ms. Recorded draw count grew from 462010 to 490999. Summed marked Vulkan batches grew from 6355.09 to 7919.11 ms. These are window totals, and neither the distinct draw counts nor the aggregate GPU labels establish a per-pass regression. The slowest control frame within the capture aligned to 74.52 ms at 25.618 s and overlapped a DrawPipe drain by 35.49 ms and a readback by 12.79 ms. Matching the B peak by frame intervals failed the alignment confidence check. The next pass-level comparison enables GOW3_GPU_PROFILE and GOW3_GPU_PROFILE_FRAMES in both arms to identify changes with comparable frame and draw counts.

The repeated street pair with Vulkan timestamps covered 708/709 and 746/747 MangoHud presents in A and B, respectively, with no internal sequence gaps or saturated slices. Readbacks in the focused Tracy window were 421 vs 3. The shift repeated at comparable peak process swap (618 vs 589 MiB). MangoHud averaged 27.35 vs 28.81 FPS, with p99 111.93 vs 71.99 ms, maxima 204.97 vs 83.55 ms and counts above 50 ms 18 vs 54. This pair reduces the extreme peaks, while both street pairs increase the count over 50 ms.

The 1280x720 six-color-attachment pass (VS 79437005, PS a764d652) averaged 4.95 vs 7.69 ms per frame in the last five-second GPU report. The marked interval between submissions fell from 13.58 to 6.52 ms per frame. Timestamp labels include transfers and barriers until the next mark and may cover different work after the submission pattern changes. These figures identify a pass to inspect and do not establish that its shaders execute more slowly. In B the largest marked GPU span was 85.17 ms at about 17.0 s. Use per-frame pass timing and a targeted RenderDoc capture to inspect its neighbors.

Raw: environment/logs/deck-bench/ch05-crowd-timer-label-passes-ab-20261122-151009.

AppImage a6b4e86e8fd9e38e80a7e51a72423a9fc2388a2d04fa4a8f3b26ca3b1ed12820 recorded 760 GPU intervals for 760 presents with 346 per-frame pass breakdowns, no missing sequence ids, and no saturated slices. It averaged 29.29 FPS with p99 60.33 ms and peak temperature 74 C. The longest marked GPU interval measured 89.32 ms at about 24.39 s. The top label was the interval between submissions (25.74 ms); the most expensive render-pass label was 15.27 ms for the six-color 720p pass with VS 0395d4ab and PS aea089bc. Shadow/depth at 1024x1024 accounted for 4.72 ms. This identifies another shader variant in the same family as the previous aggregate pass results. The marked GPU interval is not identical to a MangoHud present and labels include neighboring work.

An initial single-frame RenderDoc attempt stopped under the existing 512 MiB disk guard. The aborted capture left 2.24 GB of temporary spill segments and no finished capture. The logs were retained and the scratch was removed after verifying the run was terminal. Retry only with sufficient free space and compressed spills.

Raw: environment/logs/deck-bench/ch05-crowd-frame-passes-detail-20261122-152307 and ch05-crowd-timer-label-single-rdc-20261122-151755.

The 81.256 ms native peak ended at monotonic 377770.165444 s. The longest relevant Tracy frame was 81.333 ms (candidate match by duration), with 35.99 ms in overlapping DrawPipe drains, 26.29 ms in a Vulkan timeline wait and 19.01 ms in constant-ring preparation. The marked GPU span discussed above was stamped 1.24 ms before the start of that native interval. It supplies adjacent GPU context. The general MangoHud/Tracy matcher rejected an exact alignment, so the individual times cannot be added or treated as exclusive costs of one frame.

The compressed single-frame RenderDoc retry on the street route started with 3.50 GiB free, confirmed the compressed capture layer and requested the next frame. It still stopped at the 512 MiB guard, produced no complete capture, and left 2.71 GB of transient spill data. Those segments were removed after confirming a terminal failed run. Increase available archival space before repeating this capture. Raw: environment/logs/deck-bench/ch05-crowd-timer-label-compressed-rdc-20261122-152802.

Ring statistics in the instrumented street run reported up to 538,293 driver queries within one report window, almost one per retire request. The candidate experiment permits at most one repeated refresh for the same unresolved stamp within 25 microseconds. An already completed tick still retires immediately, a changed oldest tick can still refresh, and a failed reservation keeps the existing fallback binding. Compare the actual driver query count and the output pacing on the same build. A drop in queries without a frame-time improvement is insufficient, because delaying ring reuse can shift work to the recorder.

Same-build throttle A/B on the street route reduced the reported driver counter queries from 1,342,713 to 72,559 and skipped 1,534,011 requests under the 25 us gate. Constant-ring preparation in the 10 s Tracy window fell from 2.35 s to 1.13 s of aggregate zone time. DrawBindBuffers increased from 0.75 to 0.82 s. At comparable peak process swap (451 vs 470 MiB), mean FPS fell from 29.06 to 28.76, p99 rose from 64.86 to 69.84 ms, frames above 50 ms rose from 38 to 54, and maximum frame time rose from 73.43 to 82.88 ms. Keep the request throttle disabled. These observations do not establish that the recorder increase alone caused the frame-time regression.

Raw: environment/logs/deck-bench/ch05-crowd-constant-ring-throttle-ab-20261122-153905.

## Integrated catalog campaign pass

The 8598 integrated catalog survey at 720p, LOD 50% and native 30 FPS reproduced several distinct cases. At checkpoint 1 the restored first-person crowd view averaged 23.62 FPS over 7.49 s. The median sampled GPU busy counter was 17%, and sampled execution included 49.4% of one core on GpuComm, 48.2% on DrawRec and 40.4% on the game thread. No major process fault occurred between the telemetry boundaries. The existing capture has no Tracy coverage of that phase.

At checkpoint 2 the screenshots confirm first-person control after the melee sequence at 24 s. From then until 45 s, the route averaged 24.34 FPS, with p99 49.53 ms and a 58.92 ms peak. The 1–11 s Tracy window sampled the preceding sequence. Keep that window separate from the first-person route in A/B reports.

At checkpoint 3, 23 matching anchors link a 99.04 ms MangoHud interval at 5.206 s to a 98.64 ms Tracy frame. SubmitDone overlapped 77.95 ms, while the recording thread spent 48.29 ms in IteratePages nested under DrawBindBuffers. Recorded GPU zones covered 17.54 ms. The restored view averaged 30.10 FPS.

At checkpoint 4, 30 anchors link a 134.25 ms MangoHud interval at 4.462 s to a 134.93 ms Tracy frame. SubmitDone overlapped 110.54 ms. The recording thread spent 77.74 ms in DrawRecord, including 62.94 ms of DrawBindResources and 36.29 ms of BindTextures. On the graphics command thread DrainDrawPipe covered 59.23 ms. Instrumented GPU zones covered 40.21 ms. These nested and concurrent measures do not add to the frame duration. The restored view averaged 30.06 FPS.

Raw: environment/logs/deck-bench/campaign-8598-verified-route-refresh-20261122-154852.

## November 22 player recording

The 900 s player run on AppImage e9a40d78 recorded terrorist_attack and
across_the_wall at 720p and LOD 50%. Ignore the mixed 30.73 FPS session
average. The opening 25 s averaged 87.13 FPS and included the menu.
In the later gameplay segment, 30 s bins from 570 to 750 s averaged
22.2 to 24.1 FPS, with median frame times of 40.4 to 43.6 ms. From
870 to 900 s the average was 21.3 FPS with 147 frames above 50 ms.
The manual recording did not include Tracy or Vulkan timestamps.
Use the verified chapter 5 checkpoint 1 crowd window and checkpoint 2
first-person train window after 24 s to compare sustained performance.
Focus on guest frame production, draw preparation and queue waits.
Sampled GPU busy and thread occupancy alone cannot prove a bottleneck.

The player plan explicitly disabled the Gamescope limiter. The run
recorded the original Gamescope limit as 90 and the capture property
as 0 at 90 Hz. Interactive recording now leaves the Gamescope limiter
alone. A Deck retest with a Steam limit below 90 is still needed to
confirm the end-to-end behavior.

Raw: environment/logs/deck-bench/player-recording-15min-20261122-184752.

## Integrated 8648 catalog, steady chapter 5 performance

All runs used AppImage e9a40d78, 720p, LOD 50%, native 30 FPS, and an
80 C cutoff. The port limiter was disabled. A and B differ by
GOW3_DISJOINT_TIMER_LABEL_WRITE. The train short routes reached the same
level but their melee phase differed at screenshot checkpoints, so their
whole-route FPS is unsuitable for post-melee gameplay comparisons.

The longer B/A route brackets gameplay in the wagon with screenshots at
51 and 66 s. The view angles differ slightly. In the 54-64 s window A
averaged 21.78 FPS and B averaged 29.77 FPS. Median frame time fell from
45.08 to 33.32 ms. P99 was 53.69 and 54.97 ms, respectively. Frames over
50 ms fell from 22 to 12. Tracy logged 219 BufferReadbackRequest zones
totaling 3908 ms in A and zero in B. B logged 301 exact disjoint writes.
Aggregate WaitGpuTimeline fell from 3796 to 350 ms, while DrainDrawPipe
rose from 1203 to 2137 ms. Zone durations can overlap across threads.
Peak process swap in the window rose from 50 to 605 MiB.

In the crowd's 62-70 s window the A/B/B/A results were 23.26, 16.89,
20.45 and 22.89 FPS. A reported 283 and 267 readback requests. B reported
7 and 8. The B runs still had 11962-22711 major process faults in the
bracketing telemetry, compared with 84-100 in A. B also had higher
aggregate DrainDrawPipe time in both repeats. The pressure and repeated
drains warrant separate experiments. Keep the optimization off in the
default player profile. The causal link between the flag and the
observed memory pressure remains open.

The Deck overlay recorder preserved a temporary 30 FPS Gamescope limit
through prepare, recording and close. A separate 18 s automated menu
test verified 29.93 FPS and p99 33.58 ms with that cap and a 90 Hz
display. The check used a temporary compositor limit, and the harness
restored the initial setting of 90.

Raw suites under environment/logs/deck-bench:
ch05-steady-8648-abba-20261122-194453,
ch05-steady-8648-train-ba-20261122-200533,
ch05-train-post-melee-hold-ba-20261122-201042 and
steam-menu-cap-30-smoke-20261122-201834.

## Crowd memory reserve diagnostic

On the same chapter 5 checkpoint 1 route, all three runs enabled the
exact disjoint label path, used 720p, LOD 50%, native 30 FPS and recorded
Vulkan timestamps plus a Tracy window. The 62-70 s crowd window on the
4096 MiB image pool averaged 19.53 FPS, p99 192.71 ms, with 21350 new
major process faults in the surrounding telemetry. The confirmed 3328
MiB pool averaged 18.10 FPS, p99 252.31 ms and 21894 new major faults.
Median marked Vulkan spans were 35.12 and 35.03 ms. Swap at the end of
the window was 622 and 604 MiB.

The requested 3456 MiB run logged the requested size but skipped pool
creation. The default 256 MiB blocks do not divide that size. Treat this
as a no-pool diagnostic. It averaged 15.94 FPS and p99 224.52 ms with
5896 new major process faults and 330 MiB of process swap at the end.
That change lowered measured paging but did not improve performance.

The three captures had near-complete Vulkan timing coverage. The
timestamp spans include work between adjacent marks and are not pure
GPU execution times. Even with reduced paging and almost no buffer
readback requests, DrainDrawPipe still had several seconds of
inclusive time in the Tracy window. Keep the 4096 MiB baseline. A
controlled follow-up should instrument why the recording queue is
drained in these frames, including drain caller, pending draws and
recorder state. Avoid using swap size as the only optimization metric.

Raw suites under environment/logs/deck-bench:
ch05-crowd-disjoint-reserve-ab-20261122-203822 and
ch05-crowd-disjoint-reserve-3328-20261122-203914.

## Waits before ignored stream-out commands

The final 3328 MiB diagnostic report attributed 30.8 percent of GPU
command-thread wall time to DumpConstRam and 19.6 percent to the
StrmoutBufferUpdate pre-dispatch wait. DumpConstRam writes guest
memory and needs its current ordering. The stream-out handler only
logs a warning. An opt-in experiment bypasses the pre-dispatch draw
drain and deferred-signal wait for that handler.

Same-build A/B on AppImage 675e5886 with the 8648 catalog used the
same verified crowd route, 720p, LOD 50%, native 30 FPS, an 80 C cutoff,
and the exact disjoint label path enabled in both arms. The
GOW3_SKIP_IGNORED_STREAMOUT_WAIT flag was the only changed override.
In the 62-70 s crowd window A/B averaged 18.03/21.07 FPS, with medians
41.40/36.32 ms, p99 170.40/189.78 ms and 37/30 frames above 50 ms.
The full route averaged 26.62/28.26 FPS. The late command-thread
stream-out wait fell from 21.5 percent to zero, and inclusive
DrainDrawPipe time in Tracy fell from 3675 to 2391 ms. Buffer
readbacks were five in both arms. B also had fewer major faults
(13603 versus 30545) and lower peak swap (615 versus 839 MiB).
The final screenshots show the same crowd corridor and no visible
artifact in those samples. The mixed p99 and unequal pressure
require a reverse-order repeat before default promotion.

Raw: environment/logs/deck-bench/ch05-crowd-streamout-wait-ab-20261122-210311.

### Reverse order and shipped-profile control

With the disjoint label experiment enabled, the reverse B/A pair
verified the same start, build, settings, and movement route. In
seconds 62-70, A/B averaged 17.94/18.84 FPS with median frame times
37.33/35.20 ms, p99 190.50/187.09 ms and 35/40 frames above 50 ms.
B had 800 MiB peak process swap versus 524 in A. The stream-out
wait disappeared again. ConstRam was 42.5 percent of command-thread
wall time in the final B report, versus 21.2 percent in A.

A separate same-build B/A pair disabled the disjoint label experiment
to match the default player profile. The same crowd window averaged
22.26/22.11 FPS in A/B. Median frame time was 44.95/45.01 ms and
p99 65.61/69.49 ms. The stream-out wait was only 1.1 percent of
command-thread wall time in A. The focused Tracy window recorded
247/269 synchronous readback requests totaling 2414/2673 ms, and
DrainDrawPipe totaled 918/923 ms. Only 27/44 new major process faults
were measured in the bracketing telemetry. The stream-out change was
removed from the worktree after the default-profile test. Retain the
diagnostic AppImage and traces. The recurring CPU-to-GPU readback and
its interaction with recorder backlog remain the primary targets.

Raw: environment/logs/deck-bench/ch05-crowd-streamout-wait-ba-20261122-211208
and ch05-crowd-streamout-main-ba-20261122-212001.

## Copy-source major faults in the crowd

On the same 720p, LOD 50%, native 30 FPS crowd route, the disjoint label
path remained enabled. Parking the draw-pipe producer yielded 19.40 FPS
in seconds 62-70, versus 19.14 with the normal wait. Median fell from
40.03 to 36.02 ms and p99 from 168.72 to 157.90 ms, but the numbers of
major process faults were 14666 in A and 26074 in B. Both runs still
spent long periods under memory pressure. Keep the player setting.

A subsequent 7.5 s process-wide perf capture at 62 s sampled one in
16 user major faults and recorded fault addresses. Perf retained 944
samples with zero lost. The two copy workers accounted for 674 of
them, all in the gow3-guest-memory memfd. Of those, 669 were split
between libc offsets 0x16c1ae and 0x16c22f. The Deck libc disassembly
shows both are AVX reads from RSI during copying. This identifies
guest source page-ins, rather than writes to Vulkan staging memory.
Worker samples span 182 distinct 1 MiB virtual-address buckets.
Test bounded source-page preparation at an earlier verified producer
point. The profile does not establish that those pages are ready
early enough or that prefetching them will reduce total pressure.

Raw suites:
environment/logs/deck-bench/ch05-crowd-disjoint-recorder-park-ba-20261122-212856
and environment/logs/deck-bench/ch05-crowd-copy-major-faults-20261122-213414.

## Bounded buffer source prefetch

GOW3_PREFETCH_BUFFER_COPY_SOURCES=1 issues Linux MADV_WILLNEED on
mapped whole pages of already-selected buffer upload sources. It
runs after resolving overlapping readbacks and before requesting
staging, with a 4 MiB limit per upload and no changes to the copy
or visibility rules. The flag defaults to off.

Same-build A/B/B/A on AppImage e68375c5 preserved the 8648 catalog,
720p, LOD 50%, native 30 FPS and the verified checkpoint 1 route.
Both arms kept the disjoint timer label experiment on. In seconds
62-70, A/B/B/A averaged 11.13/20.89/27.35/19.86 FPS. Median
frame times were 96.15/34.06/33.43/34.25 ms. P99 was
278.78/147.38/140.13/191.65 ms and frames over 50 ms
59/35/7/35. The p99 and counts improved in both orderings.
Major process faults in bracketing telemetry were
29858/4270/3686/21633. Perf samples attributed 1525/42/60/1017
faults to copy workers reading the guest memfd. Peak process
swap in the window was 741/530/559/538 MiB. The reverse pair's
end screenshots match the crowd corridor with no visible
corruption in those samples. Both camera routes were verified.

The effect repeats with similar swap residency in the reverse
pair. The first control was unusually slow. The result supports
testing the combined prefetch and disjoint label path against the
player baseline, including a verified post-melee train window and
another streaming-heavy chapter. Stable 30 FPS and input latency
remain unverified for the combined settings.

Raw: environment/logs/deck-bench/ch05-crowd-prefetch-copy-ab-20261122-215053
and environment/logs/deck-bench/ch05-crowd-prefetch-copy-ba-20261122-215816.

## Combined path against the player baseline

AppImage e68375c5, 720p, LOD 50%, native 30 FPS, 80 C cap.
Each pair held route, settings, binaries and snapshot constant.
A disabled both experimental flags. B enabled disjoint timer-label
writes and buffer source-page prefetch. The verified crowd window
62-70 s measured 23.13/19.62 FPS with 42.49/33.90 ms median and
63.09/215.97 ms p99. Frames over 50 ms rose from 14 to 30.
The bracketing telemetry recorded 2/5508 major faults and peak
process swap of 43/603 MiB. Both paths were sampled with perf and
GPU timestamp logging.

Post-melee first-person screenshots at 51 and 66 s confirmed the
same train interior in both runs. In the 54-64 s window, A/B averaged
20.46/26.61 FPS, median 47.52/36.03 ms and p99 61.92/64.57 ms.
Frames over 50 ms fell from 56 to 48. Tracy records 206 synchronous
BufferReadbackRequest zones totaling 3860 ms in A and zero in B.
There was no buffer source-prefetch zone in B's focused Tracy
window. The observed benefit there cannot be assigned to prefetch.

Escape checkpoint 3, seconds 3-30, averaged 27.92/30.01 FPS with
p99 43.07/37.47 ms. Both arms provided seven valid scripted stick
pulses. Median input read to renderer camera response improved
from 34.62 to 19.03 ms. Input read to observed Vulkan present
completion improved from 71.21 to 53.63 ms. This measures software
stages. Escape uses a warm cache and an interactive camera view
driven by replay, so it does not establish cold streaming behavior.

Keep the combination experimental. The crowd regression precludes
global enablement. Paging pressure remains elevated across all three
B runs, with a large frame-time impact on the crowd route. Compare
prefetch alone against the player baseline on verified streaming
routes and identify why the disjoint label path changes memory
pressure before considering a default.

Raw: environment/logs/deck-bench/combined-prefetch-player-profile-20261122-220700.

## Prefetch alone and startup memory timing

Same-build tests at 720p, LOD 50%, native 30 FPS kept disjoint timer
label writes off. For the warm crowd route in seconds 62-70, A/B
with buffer source prefetch off/on averaged 23.40/23.51 FPS, median
42.76/42.16 ms, p99 63.60/65.02 ms and 14/10 frames over 50 ms.
On the separate cold Cassandra checkpoint 3 flight in seconds
1-10, A/B averaged 27.23/27.26 FPS, p99 46.97/49.98 ms and two
frames over 50 ms in each arm. Both flights and cold cache state were
verified. The largest frames occurred near 2.6 s and measured
82.89/89.76 ms. No PrefetchBufferCopySources zone was recorded in
the focused Cassandra Tracy window. These pairs do not support
enabling the prefetch flag alone by default.

The new startup-memory checkpoints on warm Escape checkpoint 3
sampled before launch, native process discovery, menu, verified scene
and capture start. The B/A pair changed only the disjoint timer
label flag and kept prefetch off. A/B game swap was 8.7/0 MiB at the
menu and 173.6/109.9 MiB when the scene became ready. It stayed at
those values through capture readiness. The A/B 12 s means were
25.95/30.00 FPS with p99 43.08/37.63 ms. Tracy recorded 365
synchronous readbacks in A and zero in B, and 245 exact disjoint
writes in B. Higher game swap is not a consistent consequence of
the label optimization. Startup load and resource residency need
to be controlled in further crowd comparisons. Do not extrapolate
these startup snapshots to the cause of every crowd stall.

Raw: environment/logs/deck-bench/prefetch-alone-player-profile-20261122-222545
and prefetch-alone-cassandra-finish-and-startup-20261122-223629.

## Final crowd startup comparison and median-FPS priority

The final same-build B/A reproduced the crowd regression. On seconds
62-70 A/B averaged 23.30/19.76 FPS, median 43.02/33.68 ms and
p99 70.57/179.31 ms. A reached capture readiness without process
swap. B was at 11 MiB at verified scene entry and reached 630 MiB
during the short warmup before timed capture. System available memory
at capture readiness was comparable at about 2.2 GiB in both arms.
The current comparison changes both experimental flags. It locates
the divergence before the main route but cannot isolate its cause.

The new campaign priority is a median of 30 FPS in confirmed
playable windows (p50 frame time about 33.33 ms). The campaign report
now ranks native gameplay windows by median FPS and keeps the
existing hitch ranking and p99. The stored survey regenerated 38
route records and 38 separate native gameplay windows. Those
windows still require visual confirmation of player control.

Raw: environment/logs/deck-bench/crowd-prefetch-startup-memory-ba-20261122-224348
and environment/logs/deck-bench/campaign-steady-median-20261122.json.
