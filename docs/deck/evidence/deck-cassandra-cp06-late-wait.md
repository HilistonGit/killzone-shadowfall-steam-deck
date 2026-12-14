# Cassandra checkpoint 6 late wait

The full campaign sweep measured 1111.44 ms at flight time 42.215 s. The nearest native frame was 1130.63 ms with a 23.3 ms end timestamp residual. It had only 0.2 MiB of image uploads, no new staging allocation, no shader compile, 5.8 ms of GPU timeline waits and 13.4 ms of graphics command CPU time. A telemetry sample just before the stall ended had 0% GPU busy. The game, graphics-command and present threads accumulated no CPU ticks between the two samples at recording times 42.132 and 42.730 s. Process major faults and swap were unchanged. The 43 s screenshot began after the stall. This indicates an idle or blocked interval but does not identify what the threads waited on.

The first-eight-second Tracy trace misses this frame. The follow-up plan targets the same verified spawn and camera route with separate late Tracy and syscall-stack captures. Rerun with only MangoHud if the peak does not reproduce under the heavier instrumentation. This is a different failure mode from the 673 ms checkpoint 5 opening burst.

Raw artifacts under environment/logs/deck-bench/campaign-deadline-full-20261122-002800, chapter 3 checkpoint 6. Plan at environment/checkpoint-flights/campaign-deadline-full/ch03-cp06-late-wait-diagnosis.json.
