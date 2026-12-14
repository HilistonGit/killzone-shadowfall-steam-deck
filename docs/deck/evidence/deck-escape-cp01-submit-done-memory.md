# The Escape checkpoint 1 SubmitDone and memory pressure

The matching cold 720p, LOD 50%, native 30 FPS pair changed only GOW3_SUBMIT_DONE_WAIT. Start coordinate distance was under 0.001 m. A and B averaged 29.30 and 29.25 FPS. A p99 was 48.47 ms with 17 frames above 50 ms. B p99 was 75.76 ms with 44 frames above 50 ms. The first 25 seconds account for all those long frames. The average WaitGpuIdle zone fell from 4.15 ms to 0.05 ms.

In the targeted flight interval, MangoHud measured 84.25 ms in A and 107.17 ms in B. Tracy recorded 59.47 ms in WaitGpuIdle and 20.58 ms in BufferReadbackRequest for A's peak. B recorded 78.94 ms in DrainDrawPipe, overlapping a game-thread BufferReadbackRequest of 37.50 ms. The two frames do not establish that the same work shifted between calls.

The OS memory state was materially different. At the first telemetry sample B already had 638 MiB in swap. Capture-time samples bracketing seconds 5–8 show B rising from 657 to 778 MiB in process swap, with 34,894 pages swapped out system-wide and 3,444 new process major faults. A had zero process major faults and no pages swapped out at the equivalent interval. These counters cover approximately 3.6 seconds and cannot attribute a whole individual frame to swap. Keep the current baseline until an A/B pair with comparable memory states can be measured.

Raw pair: environment/logs/deck-bench/ch06-cp01-intro300-20261122-040551 and environment/logs/deck-bench/ch06-cp01-submit-done-deferred-B-20261122-051217.

## 3 GiB image reserve follow-up

The cold follow-up kept the original SubmitDone behavior. The manifest matches
the 4 GiB reference on runtime binaries, snapshot, route and game settings.
The only override difference is GOW3_IMAGE_RESERVE_MB at 3072 versus 4096.
Peak RSS fell from 4866 to 4055 MiB. Peak process swap increased from 0 to
764 MiB. P99 rose from 48.47 to 53.94 ms, worst frame from 84.25 to 118.70 ms,
and the count above 50 ms from 17 to 26. All 26 occurred before capture second
25. The 3 GiB run reported zero Vulkan image-allocation time in its captured
stall samples. Keep the 4 GiB reference. This pair gives no evidence that
shrinking the reserve improves pacing, and the differing swap conditions
limit attribution of the regression to the reserve itself.

Raw follow-up: environment/logs/deck-bench/ch06-cp01-image-reserve-3072-20261122-060633.
