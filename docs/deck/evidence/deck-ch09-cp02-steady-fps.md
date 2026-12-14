# Chapter 9 checkpoint 2 steady frame time

Cold same-build A/B on AppImage e68375c5 used 720p, LOD 50%, native
30 FPS and the same Pyrrhus Assault flight. Both final screenshots
show the same first-person corridor and working HUD. Both runs
restored the native view at about 62.5 s. Only the disjoint timer
label flag changed. Source-page prefetch was off.

In the restored 7.46 s window, A/B median FPS was 22.20/29.55 and
p50 was 45.05/33.85 ms. Average FPS was 21.97/29.20, p99 was
51.63/43.03 ms, and frames above 40 ms fell from 164 to 11.
Both runs reported zero process swap. Tracy recorded 181 synchronous
buffer-readback requests totaling 2015 ms in A and zero in B.
B recorded 236 exact timer-label writes. Aggregate GPU timeline
wait fell from 1914 ms to below 1 ms in the focused Tracy window.

Vulkan frame timing in A covered all 2007 presents. The median
labeled interval between GPU submissions in the restored window
was 27.45 ms. The largest named render pass had a 4.08 ms median.
These intervals can contain other Vulkan work. They do not justify
reducing image quality. The matched experiment instead shows that
the steady bottleneck includes a CPU-to-GPU synchronization path.

Keep the fix opt-in pending reverse-order repetition and a broader
native gameplay check. The crowd results prohibit global promotion
of the earlier combined profile. The campaign tracks median 30 FPS
as its primary steady gameplay metric and keeps p99 as a separate
frame-pacing measure.

Raw: environment/logs/deck-bench/ch09-cp02-native-view-current-gpu-20261122-224807
and ch09-cp02-native-view-disjoint-b-20261122-225423.

## Reverse pair and chapter 2 transfer

Same AppImage, cold cache, 720p, LOD 50%, native 30 FPS. The reverse
chapter 9 pair reproduced the native-view result. A/B median FPS
was 22.21/29.27 (45.03/34.17 ms), p99 51.62/40.92 ms and frames
above 40 ms 163/5. A again had 181 synchronous readbacks; B had
zero and recorded 238 exact disjoint writes. Peak process swap
was 0/461 MiB in this pair. The original forward pair had zero
in both. The median gain survived both memory conditions.

Chapter 2 checkpoint 3 (forest) was evaluated on the same build in
the restored native view at the end of the flight. A/B median FPS
was 23.47/30.00 (42.61/33.33 ms), p99 48.37/44.32 ms and frames
above 40 ms 127/5. Synchronous readbacks fell from 221 to one.
Peak process swap was 397/145 MiB. The final screenshots show
the same tower approach and intact HUD. Combat timing differs:
B shows incoming-fire effects in the final sample. Repeat the
forest pair in reverse order before treating the exact FPS gain
as stable. This evidence covers two checkpoints and does not
establish a campaign-wide default.

Raw: environment/logs/deck-bench/median-disjoint-reverse-and-forest-20261122-225949.

## Forest reverse pair and chapter 7 transfer

The same AppImage and cold-cache 720p, 50% LOD, native 30 FPS
configuration repeated the forest checkpoint 3 with B before A.
In the restored native gameplay window A/B median FPS was
27.11/30.02 (36.88/33.31 ms). P99 was 48.65/39.13 ms and frames
above 40 ms fell from 61 to 2. Tracy showed 244/3 synchronous
readbacks. This repeats the approximately 30 FPS candidate median
despite the control varying and B using more process swap in the
reverse pair (763 MiB versus 85 MiB during the restored window).

In chapter 7 checkpoint 1 the restored native view averaged
22.79/28.49 FPS; A/B median FPS was 23.44/29.23 (42.67/34.21 ms).
P99 fell from 53.00 to 51.65 ms in that window. Tracy recorded
186/0 synchronous readbacks, and the final screenshots show the
same EVA view and intact HUD. The full flight showed a different
result: whole-route p99 rose from about 50.10 to 79.70 ms.
B had 58 frames over 50 ms in the first 25 s and about 785 MiB
process swap in the restored view versus zero in A. Keep the
candidate opt-in until the longer frame tail is addressed.

The retrospective report contains 38 native gameplay windows,
with an unweighted median of their individual median FPS values
of 29.89 and 13 windows below 29 FPS. This is route coverage data,
not a playtime-weighted measurement or completion of the campaign
target. Swap residency alone did not predict the median gain.
Compare system paging stalls and timed phase boundaries before
attributing regressions to specific memory code.

Raw: environment/logs/deck-bench/median-disjoint-forest-reverse-and-spire-20261122-231454.

## Spire early stalls and Broadcast transfer

Spire checkpoint 1 reverse cold A/B with the same AppImage e68375c5
and focused Tracy at 8-16 s. The native-view median rose from
24.45 to 29.91 FPS, but the worst frame in the early window rose
from 52.34 to 239.81 ms. Unique Tracy alignment matched 240.30 ms.
SubmitDone covered 213.30 ms while the command thread drained
the draw pipe for 149.40 ms. Recorder work included three
DrawBindGuestBuffer intervals of about 40 ms and a 30.07 ms
TextureUploadHostPrepare. DrawBindClampGuestRange totaled 0.021 ms.
Measured GPU zones covered 13.43 ms, and no recorded synchronous
compile stage overlapped this frame. Concurrent times do not add.

A same-build comparison with the disjoint flag enabled changed the
image reserve from 4096 to 3584 MiB. In seconds 8-16, p99 fell from
120.63 to 98.13 ms and the peak from 239.81 to 123.79 ms, while
frames above 50 ms rose from 13 to 18. In seconds 0-25, the counts
fell from 68 to 62 and major process faults from 8055 to 3573.
Native-view medians were 29.91 and 29.99 FPS. This first pair
is mixed and does not warrant a new default reserve.

On Broadcast checkpoint 3 the matched cold A/B transferred the
median gain. The restored native view measured 23.46/29.72 FPS,
p50 42.63/33.64 ms, and p99 99.26/44.50 ms. Tracy showed
243/0 synchronous readbacks. Final screenshots show the same
exterior and HUD, with no visible corruption in those samples.

Raw: environment/logs/deck-bench/median-disjoint-spire-tail-and-broadcast-20261122-233433
and ch07-cp01-disjoint-reserve3584-20261122-234610.

## Broadcast reverse pair

On the same cold-cache build and route, B then A repeated the
Broadcast checkpoint 3 result. The restored native view measured
22.76/29.73 median FPS and 98.72/53.22 ms p99 in A/B. Over the full
route, frames over 50 ms fell from 25 to 6. Focused Tracy showed
244 synchronous buffer readbacks in A and zero in B. B recorded
297 disjoint timer-label writes. Peak process RSS fell from 5332
to 4546 MiB, while peak process swap rose from 125 to 694 MiB.
The flag remains experimental given the regressions seen on other routes.

Raw: environment/logs/deck-bench/ch08-cp03-median-disjoint-reverse-20261123-000112.

## Cassandra checkpoint 5 transfer

The first attempt with 150 ms directional presses selected chapter 10.
The resource identity guard detected epilogue instead of the_cassandra
and aborted before capture. With 45 ms direction presses inside the
chapter list, both arms loaded the intended Cassandra interior. The
final screenshots show the same first-person corridor and HUD.

With the same cold-cache build, 720p, LOD 50%, native 30 FPS and 80 C
cutoff, the restored view measured 21.56/29.19 median FPS and
60.63/65.82 ms p99 in A/B. Focused Tracy recorded 299/0 synchronous
buffer readbacks. B recorded 233 exact disjoint timer-label writes.

Across the entire 70 s route, A/B averaged 28.44/27.13 FPS, p99
53.41/144.65 ms, with 52/98 frames over 50 ms. Most of B's slow
frames were in the first 25 s of the flight. Peak process swap was
503/887 MiB and temperature peaked at 70/71 C. The late Tracy
window explains the steady gain only. The early regression needs
a matched trace covering the affected phase. Keep the flag opt-in.

Raw: environment/logs/deck-bench/ch03-cp05-median-disjoint-short-menu-ab-20261123-001941.

In the existing forward pair, seconds 16-25 had 3/30 frames over
50 ms in A/B. The nearest telemetry samples bracketed 1561/30308
new game-process major faults and about 649/1456 ms of system-wide
full memory-pressure stall time. The largest Vulkan marked span
in B was a separate event at about 47.6 s. Of 236.7 ms, 223.4 ms
were marked between submissions. The timing labels show a gap in
GPU work supply. They do not identify the host-side blocker.
The early reverse pair tracks startup residency and covers seconds
16-25 with Tracy.

The reverse Cassandra pair repeated both effects. In the restored
view A/B measured 24.27/30.19 median FPS and 47.85/39.40 ms p99.
Whole-route A/B p99 was 47.71/126.22 ms and 11/71 frames exceeded
50 ms. Process swap at capture readiness was about 420/469 MiB
and peaked at 420/929 MiB. The larger gap emerged during the route.

The 446.79 ms B frame at 18.65 s matches a 446.74 ms Tracy frame
with 11 unique alignment anchors. SubmitDone waited 421.30 ms.
The command thread spent 313.19 ms draining the draw pipe. The
recorder included 105.24 and 50.44 ms texture host preparation
intervals and several long guest-buffer binds. Only 15.40 ms of
measured GPU zones overlapped. The game log reports 195.6 ms host
texture preparation, zero staging allocation or recorded compile
time for that frame. These times are nested or concurrent. Copy,
residency, and readback work inside host preparation remain to be
distinguished before changing memory budgets.

Raw: environment/logs/deck-bench/ch03-cp05-early-paging-ba-20261123-002800.

## Instrumented Cassandra residency wait

The diagnostic AppImage preserves the 8648 catalog. AppRun links
the GPU library in usr/lib, and the capture manifest records its
SHA-256. Substituting the copy under usr/share alone produced no
new Tracy events and was discarded for attribution.

With the instrumented library loaded, the 125.39 ms frame at
19.13 s aligns to 125.80 ms in Tracy with 22 unique anchors.
The guest waited 112.45 ms in SubmitDone and the command thread
spent 96.54 ms draining the recorder. On the recorder, four
guest-buffer residency intervals totaled 91.90 ms (28.29,
25.40, 23.27 and 14.94 ms). That frame logged 0.44 ms in sparse
queue submission, no staging allocation and no compile. It had
16.59 ms of measured GPU zones. The residency zone includes
EnsureResident and GetArena. The result directs the next change
to sparse backing ownership and allocation, with an allocation
sub-zone needed to distinguish it from CPU preparation.

Over the nine-second window, the residency zone covered 949.92
ms inclusive and peaked at 35.41 ms. Image-upload staging requests
peaked at 0.0043 ms in this trace. This frame is a separate
sample from the 446.8 ms host texture stall. Use a matched Deck
comparison before crediting any change in FPS to instrumentation.

Raw: environment/logs/deck-bench/ch03-cp05-buffer-acquire-zones-20261123-004519.

## Sparse backing allocation and two-MiB batch

The first comparison inherited different timer-label settings and
was excluded. The corrected B/A used the same runtime hash, 8648
catalog, cold caches, 720p, LOD 50%, native 30 FPS and an 80 C cutoff.
Both arms enabled disjoint timer-label writes. Only B batched small
sparse backing requests into two-MiB allocations.

In the 16-25 s Tracy window, Vulkan sparse backing allocations fell
from 174 to 32, but their inclusive CPU wall time rose from 641 to
830 ms. That covers nearly all of EnsureResident in both arms.
Whole-route A/B p99 was 116.90/117.13 ms, maximum 241.95/330.75 ms
and frames over 50 ms 67/69. Peak process swap was 594/692 MiB.
The restored view had median 30.11/30.17 FPS. The batch reduces
Vulkan call count without reducing frame-path allocation time.
The current branch retains the allocation zones. The batch code
is isolated in experiment/sparse-backing-2m.

Raw: environment/logs/deck-bench/ch03-cp05-sparse-backing-controlled-ba-20261123-010134.

## Patriot checkpoint 2 transfer

The same 8648 catalog build, cold caches, 720p, LOD 50% and
native 30 FPS were used. The only override difference was the
disjoint timer-label flag. Both runs verified the terrorist_attack
assets and their camera flights. Terminal screenshots show the same
industrial combat area with different camera angles and damage effects.

The restored view measured 21.68/29.32 median FPS and
54.78/60.26 ms p99 in A/B. Focused Tracy recorded 268/0 synchronous
buffer readbacks and 245 disjoint writes in B. Whole-route average
FPS was 28.65/28.85, p99 was 53.28/84.14 ms and frames above 50 ms
numbered 44/45. During the first 25 s those counts were 13/39,
and peak process swap was 5.7/767.2 MiB. At 50-70 s the count fell
from 30 to 6. The observed gain transfers to another combat area,
while the early frame pacing regression still prevents promotion.

Raw: environment/logs/deck-bench/ch04-cp02-median-disjoint-ab-20261123-010944.

## Patriot image reserve comparison

The checkpoint 2 reverse pair held the disjoint label path on
in both arms and changed only the image reserve. Game logs
confirmed active pools of 4096 MiB in A and 3072 MiB in B, both
using 256 MiB blocks. B used up to 2543 MiB in captured reserve
snapshots. At capture readiness, B had 233 MiB more system
available memory. Peak process swap was 605/640 MiB in A/B.

Restored-view median was 29.97/29.91 FPS and p99 was 38.76 ms
in both arms. Whole-route p99 was 74.20/94.23 ms and frames
over 50 ms numbered 50/38. The worst frame was 393.03/376.85 ms.
The workload still had large waits and the smaller pool had no
consistent pacing or swap benefit on this checkpoint.

B's 376.85 ms frame at 5.65 s matches 376.82 ms in Tracy with
32 unique anchors. SubmitDone covered 364.07 ms, the draw-pipe
drain 353.77 ms, and measured GPU zones 17.34 ms. Several
recorder guest-buffer binds lasted tens of milliseconds. The
game reported 0.14 ms for image allocations and 0.62 ms in
sparse queue submission, with zero recorded compiles. This
run did not have the dedicated sparse backing allocation zones.

Raw: environment/logs/deck-bench/ch04-cp02-image-reserve-ba-20261123-011742.

## Sparse BDA table on Patriot checkpoint 2

The Deck driver reports sparseResidencyBuffer and
residencyNonResidentStrict. The experimental table preserves the
512 MiB virtual layout. It commits 2 MiB of coherent backing and
binds 64 KiB pages as addresses are published. New backing is
zeroed before binding because sparse bindings precede the command
batch. The original dense path remains the default.

Both captures used the same GPU library and 8648 catalog at 720p,
LOD 50%, native 30 FPS. The manifest overrides differ only in
GOW3_SPARSE_BDA_TABLE. The first control lost Gamescope focus
before capture, so the comparison uses the retried control. Both
valid captures verified the camera route and level. Final images
show the same combat area and HUD at slightly different angles.

A/B physical BDA backing was 512/2 MiB. Peak process swap was
808/499 MiB. The restored-view median measured 29.96/30.04 FPS
and p99 39.99/40.15 ms. Full-route CSV p99 (inclusive percentile)
was 83.14/89.09 ms, peak 293.61/346.43 ms and frames over 50 ms
46/58. This single pair establishes the reduction in backing
used on this route. Longer frame times still require attention.
The patch compiles with and without Tracy. Keep it opt-in.

Raw: environment/logs/deck-bench/ch04-cp02-sparse-bda-ba-20261123-013354
and ch04-cp02-sparse-bda-control-retry-20261123-014044.

## Sparse BDA transfer to Spire checkpoint 1

The same diagnostic AppImage and 8648 catalog compared dense and
sparse BDA with disjoint timer-label writes enabled in both arms.
The sparse table again committed only 2 MiB. The restored view
measured 29.89/29.92 median FPS and 40.43/39.75 ms p99. The full
route measured 132.29/158.09 ms p99 with 74/72 frames over 50 ms.
Peak process swap was 600/889 MiB, opposite to the Patriot pair.
The backing reduction transfers. A reduction in swap or long
frames has not repeated across checkpoints.

Separately, Tracy matched Patriot's 346.43 ms sparse-BDA peak
to 346.20 ms with 55 unique anchors at 11.04 s. Four exact Vulkan
sparse arena allocations took 113.04, 60.41, 55.48 and 46.76 ms
on the graphics recorder. The BDA table already had backing.
The measured GPU zones covered 14.31 ms. An arena reserve
allocated before gameplay targets the observed call sites.

Raw: environment/logs/deck-bench/ch07-cp01-sparse-bda-ab-20261123-014526
and ch04-cp02-sparse-bda-ba-20261123-013354.

## Startup reserve for sparse geometry backing

Cassandra checkpoint 5, B then A, same build and cold route with
sparse BDA and disjoint timer writes in both arms. B reserved
320 MiB at startup. The reserve was nearly full at the first
capture snapshot. Total arena backing was already 657 MiB in B,
so most later requests still used exact allocations.

In the 16-25 s Tracy window, exact allocations were 158/150 in
A/B, totaling 133/225 ms inclusive. Restored-view median FPS was
30.02/29.98. Full-route p99 was 74.99/78.65 ms, maximum
140.17/188.28 ms, and peak process swap 551/689 MiB. The fixed
reserve exhausted before the measured interval and failed to
improve the route. Kept in experiment/sparse-arena-startup.

Raw: environment/logs/deck-bench/ch03-cp05-sparse-arena-reserve-ba-20261123-015742.

## Escape checkpoint 4, repeated readback comparison

The cold A/B and B/A held 720p, LOD 50%, native 30 FPS, 8648
catalog and GPU library constant. Only the disjoint timer-label
write flag changed. Both pairs verified the Escape route. Forward
terminal screenshots show the same stairs and HUD.

Restored-view A/B median FPS was 25.10/30.05 forward and
25.37/29.97 reverse. P99 was 45.08/38.18 ms forward and
44.65/38.12 ms reverse. Whole-route p99 was 44.21/38.67 ms
forward and 44.07/39.36 ms reverse. The rare worst frame varied:
92.22/83.61 and 87.79/96.91 ms respectively.

In the focused Tracy window, A had 353 and 355 synchronous
buffer readbacks. B had zero in both runs and 242 and 244
disjoint writes. Peak swap in the reverse pair was nearly
equal (285/284 MiB). This checkpoint establishes a repeatable
steady gameplay gain and improved p99 across the full route.
Other routes still show early regressions with the same flag.

Raw: environment/logs/deck-bench/ch06-cp04-median-disjoint-ab-20261123-020513
and ch06-cp04-median-disjoint-ba-20261123-021222.

## Escape checkpoint 4 with native stick input

The 32 s route executes nine inputs through the game's controller
path: movement toward the stairs, six alternating yaw pulses and
a short retreat. Both captures loaded Escape, verified every
scheduled input and showed the character approaching the same
stairs with the first-person HUD. No flight override was set.

A/B median FPS was 28.88/30.02, p99 43.46/37.95 ms and maximum
68.47/53.84 ms. Three/one frames exceeded 50 ms. In the 4-14 s
Tracy window synchronous readbacks were 502/0. The A/B input
latency reports each accepted all six yaw pulses. Median stick
read to rendered camera response was 35.13/18.54 ms, and to
observed Vulkan present completion 72.14/53.27 ms. This software
measurement does not cover the controller or display scanout.

The disk guard stopped the original suite before B. After archiving
an older run's private cache, the B-only replay used the same
scenario, build, GPU library and overrides except the tested flag.
The sample validates mobile traversal and response in this scene.
It does not measure heavy combat or campaign-wide pacing.

Raw: environment/logs/deck-bench/ch06-cp04-native-stairs-ab-20261123-022028
and ch06-cp04-native-stairs-candidate-20261123-022408.

## Patriot checkpoint 2 with native combat input

The 36 s route used the same build, 8648 catalog, 720p, LOD 50%
and native 30 FPS. The disjoint timer-label flag was the only
override difference. The flight override was absent. Both arms
executed every planned input, and screenshots show incoming damage,
weapon ammunition decreasing, a reload, and camera movement in
the same industrial scene. Enemy timing and lighting differ.

Native gameplay median FPS was 28.47/29.96 in A/B, with p99
51.06/44.55 ms, maximum 77.39/61.10 ms, and 12/6 frames over
50 ms. Focused Tracy recorded 333/0 synchronous readbacks and
303 disjoint writes in B. Peak process swap was 192/26 MiB.
This is a positive result in native combat at the checkpoint
where the 70 s stress flight had worse early frame pacing.

Incoming fire prevented the camera from settling before most yaw
pulses. Only two A pulses and one B pulse qualified, so the
capture cannot establish a combat input-latency difference.

Raw: environment/logs/deck-bench/ch04-cp02-native-combat-ab-20261123-022841.
