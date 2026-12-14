# Chapter 8 checkpoint 1 two pipeline prewarms

Cold A/B/B/A on the same 24-second Airbrake camera route used 720p, LOD 50% and the native 30 FPS lock. Runtime identities, checkpoint, settings and route matched. A warmed all 8,472 supplied recipes. B warmed all 8,474 with the overlay for graphics pipelines 5e16155db443fcdc and 3f6132997b88ab37. Warmup took 39.36–39.80 s.

- Each A capture compiled both keys once during play. Neither B capture compiled either key.
- At flight seconds 0.7–2.0 the longest frames were 88.10/83.85 ms in A and 48.71/45.25 ms in B. At 4.5–6.5 they were 97.96/96.12 ms in A and 89.43/88.03 ms in B.
- The 89.43 ms B2 frame included 70.66 ms in sceGnmSubmitDone. This remains a separate investigation. Whole-route p99 was 73.33/67.59 ms in A and 51.64/82.76 ms in B. B3 used up to 421.71 MiB of swap. The pair establishes target prewarm behavior and local frame-time gains, with no consistent whole-route p99 improvement.
- Sampled screenshots showed similar terrain and HUD. The automated flight does not verify ground combat or latency. The overlay remains a candidate for the next combined built-in catalog.

Raw suite and summary: environment/logs/deck-bench/ch08-cp01-two-pipeline-abba-20261122-052428/two-pipeline-review.json.
