# Cassandra checkpoint 4 and 5 streaming survey

Source: campaign-8598-verified-route-refresh-20261122-154852, catalog 8598, 720p, LOD 50%, native 30 FPS. These routes represent different checkpoints and are not an A/B pair.

## Checkpoint 4

At capture 2.676 s, the 170.037 ms MangoHud interval overlaps initial camera movement. The independently calibrated native frame is 170.693 ms (end residual 0.254 ms), and the matching Tracy frame is 170.870 ms. Tracy reports 154.21 ms inside sceGnmSubmitDone on thread 3. Concurrent thread 4 recorded draws for 103.42 ms, including 91.62 ms of resource binding and 46.72 ms of texture refresh uploads across 119 calls. These zones are nested and must not be added together. Thread 5 spent 73.28 ms in DrainDrawPipe. Native telemetry records 382.887 MiB of source texture data, 2.174 ms of GPU tick wait, and zero synchronous compiler time. Background compiler work overlapped the frame. The SubmitDone duration therefore cannot be interpreted as GPU execution time. The post-flight native view averaged 29.95 FPS over 7.48 s.

## Checkpoint 5

At capture 17.875 s, the 262.585 ms MangoHud interval aligns to a 262.648 ms native frame (end residual -0.145 ms). Native counters show 33.984 MiB of source texture data, 14.977 ms of GPU tick wait, 17.242 ms of write faults, and zero synchronous compilation. One driver_gpl worker job for key 96af46c5f38897e5 spans 216.06 ms. It overlapped the peak, but the original short Tracy window ended before the peak and cannot establish a dependency. The post-flight native view also averaged 24.26 FPS over 7.50 s, with 109 frames above 40 ms. Profile this steady window separately from the 17.875 s spike.

## Matched checkpoint 5 catalog A/B/B/A

Catalogs 8598, 8648, 8648, 8598 ran on the same build and route with a 13–22 s Tracy window. Peaks in that window were 257.00, 60.99, 59.20 and 238.97 ms. The two controls compiled 96af46c5f38897e5 during playback at 211.77 and 203.84 ms. Both treatments had zero runtime GPL events across the route. Window counts above 50 ms were 9, 8, 8 and 9. Process swap stayed at zero in all four runs. In the first pair, the restored first-person view still averaged 24.22 FPS in A and 24.69 FPS in B.

The first control aligned to a 257.36 ms Tracy frame. SubmitDone waited 241.50 ms while the graphics command thread spent 213.48 ms inside a Draw zone. The background GPL job ran from approximately 40.93 to 252.70 ms within the same frame. GPU zones covered 14.89 ms. The two warmed runs eliminated the long first-use stall. The restored view remains a separate throughput problem.

Raw: environment/logs/deck-bench/ch07-ch03-catalog-8648-abba-20261122-181108.
