# Cassandra CP3 Vulkan upload waits

Steam Deck OLED, 720p, LOD 50%, native 30 FPS switch, Gamescope cap off, 80 °C cutoff. Four automatic runs on the same deployed build and camera route. MangoHud order A/B, short Tracy order B/A. A finishes each 128 MiB upload batch synchronously. B submits the new batch and waits for the previous timeline tick, keeping staging ranges protected by their scheduler ticks.

The original Tracy zone measured 266.772 ms inside WaitGpuIdle on the guest thread. Liverpool releases this wait through the GpuIdle interrupt after retiring command work, draining queued draws and waiting for deferred signals. Three TextureUploadBatchDrain zones on the command thread overlapped that wait by about 65 ms, including two Vulkan timeline waits of about 23 ms each. Native diagnostics for the corresponding 289 ms frame reported 532.4 MiB of streaming copies and zero shader compiles. Zone durations on different threads and nested zones overlap.

| Run | MangoHud p99, ms | MangoHud max, ms | Frames >50 ms | Upload batch drains, ms | Longest WaitGpuIdle, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 77.00 | 749.74 | 4 | 64.0 | |
| B | 54.97 | 644.23 | 6 | 5.2 | |
| A + Tracy | 55.73 | 453.27 | 6 | 62.36 | 426.71 |
| B + Tracy | 55.71 | 228.18 | 5 | 5.29 | 206.16 |

The narrower upload-batch improvement repeated in both pairs. Improvement in the longest frame varied. Fresh Tracy A/B also differed in staging allocation time for the longest native frame (86.4 vs 14.0 ms), and the prior Tracy pair showed nearly identical maximum WaitGpuIdle (269.76 vs 269.88 ms). In the fresh MangoHud-only B run the 644.7 ms native stall contained 427.5 ms of nested staging allocations. Preserve the overlap candidate on the experimental branch. There is insufficient evidence to promote it as a fix for the full hitch. Check staging allocation and memory pressure next. The thermal peak was 72 °C. Native lock state was verified through runtime telemetry. MangoHud sampled presents and is used here for frame-time comparison.

Evidence directories under environment/logs/deck-bench include selective-tracy-only-20261121-214059, upload-overlap-ab-20261121-215556 and upload-overlap-ab-20261121-224729.
