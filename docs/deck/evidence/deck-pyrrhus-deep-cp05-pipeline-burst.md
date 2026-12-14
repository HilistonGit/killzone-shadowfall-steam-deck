# Pyrrhus Deep checkpoint 5 cold pipeline catalog

The 24-second cold-cache A/B/B/A uses the same 720p, LOD 50%, native 30 FPS build, save and verified flight. Only the catalog path differs. The starts match within 0.01 units. Both B runs complete warm-up of 8,479 recipes, compared with 8,472 in both A runs.

- A1 and A4 p99 were 59.47 and 55.88 ms. B2 and B3 were 50.51 and 50.27 ms.
- The count of logged driver GPL creation events fell from 24/25 to 17/18. Their summed durations fell from 219/246 ms to 152/164 ms. These sums quantify logged work and do not directly measure frame latency.
- The largest frame remained 101–103 ms in all four runs and ended at flight time 18.22–18.26 s. Each matching native stall reports zero compiles, 69–86 MiB of streaming copies and 10.5–14.9 ms of write-fault handling. The Tracy window ended before this frame, so the critical path is unresolved.
- Equivalent A4 and B3 screenshots show the same HUD and geometry with no evident new corruption in that sample. The sample cannot exclude intermittent image corruption or input regressions.

Raw report: `environment/logs/deck-bench/ch08-cp05-pipeline-burst-abba-20261122-023035/pipeline-burst-abba-review.json`. The cold launch now warms seven extra recipes in B, but the isolated catalog result leaves the baseline catalog unchanged. The follow-up `ch08-cp05-streaming-peak-tracy.json` retains the B3 route and moves Tracy to 14–24 seconds without taking screenshots in that window.
