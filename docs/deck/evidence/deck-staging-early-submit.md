# Early texture upload submission on Steam Deck

Same AppImage 082a0c9e6c7f6dce8ff5beb541308ae5c11f503483c805769a7cf222bdb15bd3, unified reserve B and upload overlap enabled. A uses the 128 MiB upload boundary. B also submits at 64 MiB between complete draws. Vulkan timeline ownership still guards staging reuse. Tests used 720p, LOD 50%, native 30 FPS and an 80 °C stop, with 8 s Tracy windows. Camera start matched within each pair. Chapter 3 used checkpoint 3, chapter 9 used checkpoint 2.

| Checkpoint | Variant | MangoHud p99, ms | Max frame, ms | Frames >50 ms | Ring misses | Max WaitGpuIdle, ms | Staging allocation in main stall, ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3/3 | A | 48.31 | 324.97 | 4 | 12 | 303.10 | 76.8 |
| 3/3 | B | 49.59 | 231.27 | 4 | 2 | 210.87 | 17.6 |
| 9/2 | A | 47.49 | 122.21 | 1 | 1 | 102.08 | 15.1 |
| 9/2 | B | 48.14 | 80.15 | 1 | 0 | 60.70 | 0.0 |

On Cassandra, the main stall allocated 192 MiB in A and 32 MiB in B. On Pyrrhus the allocation was 16 MiB in A and absent in B. Tracy showed two additional early submits in each B window. The 71 °C peak remained below the cutoff. Tail maxima improved in both pairs; p99 increased slightly and counts above 50 ms were unchanged. Keep this as an experimental flag pending reversed repeated comparisons without Tracy and player validation of presentation and input response.

The suite stopped before 9/2 A at its 2 GiB free-space guard. The original private cold caches were verified against archives on D: and removed from Deck before resuming just 9/2 A. This inserted a gap in the 9/2 B/A sequence. For longer suites enable archive_extra_recipes so private caches can be reclaimed where the packaged recipe catalog matches.

Raw evidence under environment/logs/deck-bench/staging-early-cross-chapter-20261121-225947 and staging-early-ch09-control-20261121-230741.
