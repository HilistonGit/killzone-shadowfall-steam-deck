# Staging ring balance at 504 MiB

Two cold pairs, 14 s with MangoHud and an 8 s Tracy window. Same AppImage 74a4c35cd6ee0689bdb5461a4492925e17506997c72bb9d0042d5396eeda083c and matched camera starts within each pair. Both use 720p, LOD 50%, the experimental 30 FPS deadline, early submission and overlap. B trades one dedicated device-local 32 MiB buffer for two 16 MiB device-local ring blocks. Both reserve exactly 504 MiB.

| Route | Variant | Max all, ms | Max active flight, ms | p99 all, ms | Staging allocation in main stall, ms |
| --- | --- | ---: | ---: | ---: | ---: |
| 2/2 | A | 133.32 | 64.82 | 55.43 | 34.1 |
| 2/2 | B | 92.58 | 64.13 | 52.37 | 13.0 |
| 5/3 | A | 472.72 | 90.74 | 63.64 | 248.6 |
| 5/3 | B | 288.55 | 84.20 | 57.51 | 49.9 |

On chapter 2 B avoided the device ring miss observed in A, but allocated the exact 32 MiB dedicated buffer just removed from the reserve. The allocation remains on the critical path. On chapter 5 B increased total ring misses from five to eight, and both runs missed the same 22,374,400-byte host dedicated allocation while two matching buffers were still recording. Active flight excess above 33.33 ms per second was almost identical (88.85 ms/s A, 88.73 ms/s B). Differences in allocator wall time and whole-window maxima are insufficient to promote B. A follow-up should preserve the device 32 MiB class while testing reuse or provision of the busy host size class separately.

The first chapter 2 attempt was rejected before launching due to a route longer than the capture. The corrected A/B truncated both routes identically and was collected separately. Raw data under environment/logs/deck-bench/staging-ring-ch02-retry-20261122-000233 and staging-ring-balance-abba-20261122-000044.
