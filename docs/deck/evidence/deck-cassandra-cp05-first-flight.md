# Cassandra checkpoint 5 initial flight stall

The campaign sweep confirmed a distinct starting position, over 22 world units from the nearest prior accepted Cassandra spawn. At the first camera movement MangoHud measured 673.16 ms and the matched Tracy frame was 673.71 ms. Median frame-alignment residual was 0.194 ms, compared with 2.28 ms for the next candidate alignment. The guest spent 652.4 ms waiting in SubmitDone. A single Draw zone on the graphics command thread occupied 217.8 ms of the same frame, with no child zone long enough to explain it in the current instrumentation.

The frame had 387.6 MiB of streaming copies (79.3 ms inclusive), no new staging allocations and no synchronous shader compiles. A stats window also reported asynchronous shader activity. Native telemetry reported 61.9 ms of CPU time on the graphics command thread for the frame. Therefore the Draw wall duration cannot be counted as draw CPU work. Capture a matched route without Tracy first to test profiler perturbation, then instrument the Draw command handoff and blocking path if the stall repeats. RenderDoc should be a separate diagnostic capture.

Raw matched zones are in active-peak-tracy-review.json, campaign-deadline-full-20261122-002800, chapter 3 checkpoint 5.

## Upload budget comparison

The 128 MiB control was resumed after the free-space guard. Both runs
match the snapshot, route, runtime hashes, and overrides apart from
the upload-batch budget. At 128 and 64 MiB the peaks were 644.37 and
516.89 ms. P99 was 49.14 and 49.64 ms. Counts above 50 ms were 16 and
20. Peak process swap was 287 MiB in the control and zero at 64 MiB.
Neither long frame recorded new Vulkan staging allocations or
synchronous compilation. Tracy placed 495.77 ms of the 64 MiB peak
inside WaitGpuIdle while marked GPU work covered 49.76 ms.
The lower cap did not eliminate the draw-side stall and the swap
difference weakens the peak comparison. Keep the 128 MiB baseline.

Raw records: environment/logs/deck-bench/upload-budget-airbrake-cassandra-ab-20261122-080507
and environment/logs/deck-bench/train-and-cassandra-disk-resume-20261122-082944.
