# Chapter 5 checkpoint 1 grounded crowd on the native pacing build

The grounded benchmark selected Chapter 5 with five down inputs and no right inputs. It tested checkpoint 1. The camera stayed with the player and the recorded stick inputs advanced through the orange-lit bridge crowd toward the checkpoint sign. This trace does not replace checkpoint 2 coverage.

The 60-second capture recorded 23.80 FPS on average, a 41.80 ms median and 54.13 ms p99. Several native log windows held 22–26 FPS with zero shader compiles. The 93.35 ms route peak fell outside the short Tracy capture. The longest matched frame inside the reviewed window measured 55.33 ms in MangoHud and 55.07 ms in Tracy, with a 0.218 ms median alignment residual. Two threads waited concurrently for synchronous buffer reads for about 9 ms, followed by 33.00 ms inside SubmitDone. Across 153 matched frames the median SubmitDone overlap was 20.69 ms and the median readback overlap was 12.21 ms. These durations describe overlapping zones and are not additive across threads.

An earlier grounded run reached 30 FPS on a different build with different pacing, upload and profiler settings, although the snapshot digest matched. In current stall samples the Vulkan counter query typically took about 0.1 ms for 24–31 calls. The previous constant-ring request storm is not visible in those samples.

The queued A/B/B/A changes only GOW3_SUBMIT_DONE_WAIT on the same build, scene and settings. A performance improvement must be checked for input latency and rendering correctness before promotion.

Evidence: campaign-gameplay-coverage-followup-20261122-024826, ch05-grounded-deadline-tracy, window-1-7.6-peak-tracy-review.json.

## Disjoint timer-label writes, same grounded route

The reverse-order pair used 720p, LOD 50%, native 30 FPS and the
same cold 8648 build. Only the disjoint write flag changed.
The grounded route moved through the crowd toward the orange
checkpoint sign in both arms. Character spacing and final
position differed, so individual NPC encounters cannot be paired.

A/B median FPS was 23.34/29.77, while p99 worsened from
59.78 to 116.32 ms and the maximum from 131.61 to 164.24 ms.
Peak process swap was 7/844 MiB and peak temperature 72/77 C.
In seconds 20-60 the telemetry brackets contained 81/52741 new
process major faults and about 1/2548 ms of system full memory
pressure stalls. Tracy in seconds 30-40 counted 338/0 synchronous
buffer readbacks and 276 exact disjoint writes in B.

B's 164.24 ms frame at 30.38 s matches 164.26 ms in Tracy with
36 unique anchors. SubmitDone covers 148.83 ms, recorder drain
122.45 ms, and the GPU zones cover 82.63 ms. The game logged
no synchronous compile, staging allocation, or buffer readback
in that frame. Overlapping CPU and GPU times are not additive.
This reproduces the median-versus-pacing trade-off with native
player movement and supports keeping the flag experimental.

Raw: environment/logs/deck-bench/ch05-cp01-native-crowd-label-ba-20261123-023549.

The native pair's startup snapshots already show the divergence.
A/B process swap was 7/443 MiB at scene readiness and 7/796 MiB
at capture readiness. By the last periodic memory snapshot,
A/B sparse arena backing was 55/1482 MiB. Read-only shader
bindings first touched 46/1349 MiB of this backing. The largest
new resident regions in B were 0x1060000000 through 0x10a0000000.
Image reserve occupancy was 3074/2921 MiB in those snapshots.
These tags and snapshots identify the primary differing GPU
allocation class, without proving why those addresses were bound.

## Read-only buffer attribution

A same-build diagnostic repeat changed only disjoint writes.
The per-shader first-touch accounting attributed 1337440 KiB
of read-only arena backing in B to compute shader
d1c4ffa0877dbef0. The same shader did not appear in A's top eight.
The next shader after it in B accounted for just 6480 KiB.
The repeat peaked at 0/877 MiB process swap and recorded
55.43/133.33 ms full-route p99 in A/B.

The shader is the streaming-pool defragmentation copy recognized
by ExecuteStreamCopyHLE. Vulkan pass labels show that B repeatedly
ran the direct 128x1x1-group dispatch instead. The existing HLE
rejects before its GPU-written-range diagnostic if the shape or
descriptor count differs. A candidate in the worktree separates
guest source and destination operands from a compiler-internal
Flatbuf. The live descriptor shape and the benefit of that
candidate remain to be verified.

Raw: environment/logs/deck-bench/ch05-cp01-crowd-shader-residency-ba-20261123-025204.
