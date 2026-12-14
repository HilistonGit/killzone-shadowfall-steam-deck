# Chapter 7 checkpoint 4 32 MiB device staging reserve

The cold 720p, LOD 50%, native 30 FPS A/B/B/A used the same engine, saved checkpoint, route and 8,474-recipe shader catalog. Both layouts reserve 504 MiB. B replaces one 64 MiB device entry with two 32 MiB device entries and leaves the host layout intact. B3 and A4 ran in a continuation after the first suite reached its storage floor. Between-run private cache archival was enabled in the continuation.

- A1 had one device-side 32 MiB miss and no host-side 32 MiB miss. Each B had no device-side 32 MiB miss and one host-side 32 MiB miss. A4 had neither.
- In capture seconds 9–13 the peaks were 82.76 ms and 252.82 ms in A, and 71.89 ms and 83.07 ms in B. Whole-run p99 was 54.64/80.85 ms in A and 56.88/68.32 ms in B.
- Peak swap was 10/884 MiB in A and 0/622 MiB in B. A4 also had markedly lower reported RSS and no device miss, so the long A4 frame is not a repeat of the allocation seen in A1. B3 had a 183.07 ms frame elsewhere during a larger upload, with approximately 92 ms in staging allocation.

Keep the layout experimental. The measurements establish how this reserve changes 32 MiB misses, but do not demonstrate a repeatable pacing benefit across both control runs or consistent memory conditions.

Evidence: environment/logs/deck-bench/ch07-cp04-device32-resume-20261122-055454/device32-combined-review.json and the original A1/B2 suite ch07-cp04-device32-abba-20261122-043237.

## Integrated catalog 8648 experiment, control A1

The new control on catalog 8598 reproduced a 333.454 ms present at 11.406 s, versus 327.879 ms at 11.429 s in the preceding survey. Tracy aligned the control frame to 333.055 ms. The game thread waited 314.69 ms in SubmitDone. The graphics command thread spent 298.02 ms within Draw in total, including 95.26 ms in DrawPipelineLookup. Recorded GPU spans cover 14.75 ms.

The longest individual DrawPipelineLookup started at frame-relative 67.19 ms and ended at 152.71 ms. Background driver GPL for 224107cae103210c ran from about 164.86 to 326.54 ms in the port's aligned interval, including 156.84 ms of fragment-library creation. This work overlaps the long Draw and SubmitDone intervals, but starts after their longest lookup zone ends. The background event therefore cannot explain that lookup by direct temporal overlap. The replay candidate contains all three driver job keys that intersected the frame. Assess their contribution via the matched 8648 arms.

Raw: environment/logs/deck-bench/ch07-ch03-catalog-8648-abba-20261122-181108/20261122-181108-ch07-cp04-catalog-8648-a1.

## Completed cold A/B/B/A on Spire checkpoint 4

The matched 8598, 8648, 8648, 8598 runs used one build, one route, identical rendered settings and a 7–16 s Tracy window. Window peaks were 333.45, 52.85, 68.18 and 291.20 ms. Both controls compiled the three target pipeline keys during capture, and both treatments had zero runtime driver GPL events across the route. The counts over 50 ms in the focused window were 4, 1, 3 and 4. Active-flight p99 was 44.90, 40.51, 43.54 and 44.83 ms. Both controls reproduced the late frame at roughly 11.4 s.

Warm-up took 39.71, 40.92, 40.72 and 39.76 s. Peak process swap was 30, 122, 4 and 0 MiB. These results verify the benefit on the matched cold route. The integrated AppImage requires a separate launch check.
