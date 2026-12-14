# Cassandra checkpoint 6 repeated stall at 29.7 seconds

Four repeats on the same build, save, and route produced 234.87, 227.04, 228.36 and 234.03 ms frames at MangoHud times 29.725, 29.718, 29.765 and 29.736 s. All three syscall-stack runs recorded this event before their collectors attached. The matching native frames reported no compiles. Image source traffic was about 42 MB in the Tracy pass and 18 MB in the two syscall-stack passes; timeline wait took 1.45РІР‚вЂњ1.74 ms. The graphics work logged in those frames does not explain the whole interval.

The nearest recorded camera poses at the three native peaks are within 0.17 world units of one another, with heading within 0.03 rad. Since both route and screenshot timing were identical, this does not identify the trigger. The delayed-camera control shifts the same route by four seconds and captures a window containing both the original and shifted times.

The screenshot scheduled at 29 seconds precedes the slow frame. In the first two runs, monotonic timestamps put the start of the slow frame 177 and 159 ms after the screenshot finished. The follow-up retains the same flight, removes screenshots at 25РІР‚вЂњ35 seconds and records Tracy and main-thread scheduler state in that interval. Reproduction would establish that the screenshot is unnecessary for the stall. If it disappears, a control with the screenshot shifted in time is needed before attributing the pause to capture.

A separate frame at 41.816 s in the first run aligned at 88.71 ms MangoHud / 89.06 ms Tracy. It contains 14.48 ms in a synchronous GPU buffer readback and then 64.93 ms waiting for SubmitDone, with two overlapping Draw scopes of 15.38 and 16.54 ms. It is distinct from the 29-second event.

The main and graphics-thread ptrace repeats each added a frame near three seconds during the active collector window. The present-thread repeat added 1.90 s and 1.06 s frames inside that window. The longest timed syscall in the present-thread trace was a 0.106 ms DRM command submission. These pauses occurred after the repeatable 29-second event. Treat these captures as diagnostic. The priority report excludes ptrace timings.

Evidence: environment/logs/deck-bench/ch03-cp06-late-wait-diagnosis-20261122-024936.

## Exact frame-label stores screening

The same-build pair at this checkpoint matched settings, save and
camera route. The early Tracy window recorded 230 buffer readbacks
in control and 12 with exact label stores, while the late hitch
persisted. The late peak was 231.23 ms at 29.714 s in control and
316.54 ms at 29.830 s in treatment. No shader compilation, new
staging allocation, or buffer readback was reported in the native
316.70 ms frame. That late frame falls outside the 0.7–8.7 s Tracy
window and still requires separate attribution.

Active-flight p99 rose from 46.01 to 82.55 ms and frames over 50 ms
rose from 10 to 54. Peak process swap was 0 and 459 MiB respectively,
which prevents attributing the pacing regression to label stores
alone. These data do not support enabling the experiment globally.
Raw suite: environment/logs/deck-bench/disjoint-timer-label-three-level-ab-20261122-094541.


## Background pipeline compilation at 29.7 seconds

The compile-stage clock found 16 shared driver GPL jobs completing
inside the native 231.407 and 316.701 ms frames. The earlier zero
compile counts measured synchronous compilation only. All 16
recipes were absent from the base catalog and present in both
archives. A cold 70-second A/B/B/A verified that this work was
causal for most of the late pause. The 25–34 s peaks were
231.491, 46.648, 46.923 and 236.935 ms. Both controls compiled
all 16 keys during capture, both candidates compiled none.
The candidate warmed 8546 recipes versus 8472. The last two runs
were resumed after archiving verified duplicate traces, with
the same runtime, scenario and settings.

The original candidate adds 74 recipes to its exact base.
Four SPIR-V blobs and five metadata blobs collide with the
newer 8524-recipe build under identical filenames. The shader
binary filename uses program hash plus positional permutation
index, so archive merges must not overwrite either variant.
Recollect this route against the 8524-recipe package for the
integrated patch. The late pause is fixed in the experimental
catalog only. Other early spikes and below-target sections
remain in the route.

Raw: environment/logs/deck-bench/ch03-cp06-compile-catalog-abba-20261122-115917
and ch03-cp06-compile-catalog-abba-resume-20261122-120827.


## Combined catalog regression check

Recollection on the current 8524-recipe AppImage reproduced the
late peak at 229.172 ms and yielded 74 new recipes and 118 blobs
with no filename collisions. The tested 8598-recipe catalog
prewarmed all recipes in 40.13 s on Cassandra and 40.04 s on
Pyrrhus. The same-build Cassandra peak in 25–34 s fell to
49.796 ms, and runtime driver GPL jobs on this route fell from
38 to zero. The full-route p99 was 44.55 ms and the peak was
90.67 ms outside the target window. Pyrrhus retained its
previous improvement with zero runtime driver GPL jobs,
39.43 ms p99 and a 59.98 ms peak. These two runs used an
external catalog override on the same AppImage. The catalog
files were promoted in 5072b524. An integrated cold boot
still needs separate verification.

Raw: environment/logs/deck-bench/ch03-cp06-recollect-8524-20261122-121523
and ch03-ch09-catalog-8598-20261122-121957.


The integrated 8598-recipe AppImage (SHA-256
5ec0a0fb0e237169b95db9fec29ccac6154252ab856c03f3f930f810b39b9396)
passed both cold checks without a catalog override. Cassandra
warmed all recipes in 40.25 s and reached 49.38 ms in the
25–34 s window, with a 97.42 ms peak elsewhere. Pyrrhus
warmed all recipes in 39.62 s and reached 53.87 ms in the
4–8 s window, with a 61.76 ms full-route peak. Both had zero
runtime driver GPL jobs. Whole-route p99 was 45.20 and
39.56 ms respectively. These timings verify the shipped
catalog on these routes. They leave campaign pacing open.

Raw: environment/logs/deck-bench/ch03-ch09-built-in-8598-20261122-123142.

## Campaign retest with the integrated catalog

The 70 s campaign capture finished at 28.93 FPS and 45.96 ms p99. Runtime driver GPL jobs remained at zero. At capture 2.629 s, the 110.792 ms MangoHud interval aligned with a 111.293 ms native frame and a 111.413 ms Tracy frame. The frame contained 296.551 MiB of source texture data and 12.164 ms of native GPU tick wait. Tracy showed 89.49 ms in SubmitDoneWaitCurrent, concurrent with 59.67 ms in DrawRecord and 48.88 ms in DrainDrawPipe. The upload batch drain contained 18.57 ms waiting for copy worker completion. These zones overlap across threads. The early peak persists with the catalog warm.

After camera restore, the campaign pass averaged 25.78 FPS over 7.45 s, and the earlier integrated-catalog validation averaged 25.95 FPS over 7.44 s at this same checkpoint. Capture the restored view separately to diagnose recurring throughput loss. The earlier validation profiled the late shader window, while the campaign retest profiled initial camera movement.

Raw: environment/logs/deck-bench/campaign-8598-verified-route-refresh-20261122-154852/20261122-154852-campaign-chapter-03-checkpoint-06.
