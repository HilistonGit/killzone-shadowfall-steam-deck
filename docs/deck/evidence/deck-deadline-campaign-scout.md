# Guest deadline campaign scout

Three 70 s automatic flights with MangoHud and an 8 s Tracy window at 0.7 s. The experimental post-submit deadline, upload overlap and early upload submission were enabled. This is a coverage pass, with no per-feature A/B. All ran at 720p, LOD 50%, native 30 FPS and an 80 °C cutoff. Peak temperature was 71 °C. The player profile was isolated.

| Chapter/checkpoint | FPS, whole run | p99, active flight ms | Worst active flight ms | Active flight frames above 50 ms |
| --- | ---: | ---: | ---: | ---: |
| 2/2 | 29.40 | 47.31 | 61.68 | 8 |
| 7/3 | 29.69 | 41.83 | 56.36 | 6 |
| 10/1 | 29.84 | 41.64 | 54.50 | 3 |

Chapter 2 had a 130.7 ms present interval outside the active-flight window. The corresponding 131.3 ms native stall reported 42.6 ms of staging allocations for 32 MiB of device buffers, zero shader compilations and 0.1 ms of GPU timeline waits. Tracy's longest WaitGpuIdle was 109.7 ms during its initial window. Chapters 7 and 10 had no new staging allocations in the reported stalls. They need targeted captures at their own slow frames to establish their causes.

Asset identity and camera movement passed for all three. Spot-reviewed screenshots depict the expected areas. This proves three routes only. The chapter 7 start screenshot did not show the intermittent noise issue. Still images from the scout do not prove that symptom is fixed.

Evidence under environment/logs/deck-bench/campaign-deadline-scout-20261121-234944.

## Complete integrated-catalog campaign survey

The 8598 built-in catalog survey completed all 38 configured checkpoints across ten chapters on AppImage 5ec0a0fb, at 720p, LOD 50%, native 30 FPS and an 80 C cutoff. The first series saved 24 checkpoints and stopped at the disk guard. The continuation saved the remaining 14. All 38 have a Tracy file, checkpoint and asset verification, and a recorded camera flight or reviewed native input. Tracy was focused within each route, so five of the 14 active-route peaks at or above 100 ms fell outside the planned trace windows. This survey does not include whole-route RenderDoc or full player traversal.

The worst active-route frames were chapter 7 checkpoint 4 at 327.88 ms, chapter 8 checkpoint 1 at 268.67 ms, chapter 3 checkpoint 5 at 262.59 ms, chapter 2 checkpoint 1 at 198.65 ms, and chapter 3 checkpoint 3 at 183.61 ms. Ten restored first-person windows averaged 27 FPS or less, led by chapter 5 checkpoint 1 at 23.62 FPS. Chapter 5 checkpoint 2 is a separately verified native route and averaged 24.34 FPS after returning control. The known corruption was reproduced on chapter 7 checkpoint 2.

The combined report is environment/logs/deck-bench/campaign-8598-combined-priorities.json. Sources are campaign-8598-verified-route-refresh-20261122-154852 and campaign-8598-resume-20261122-172007.
