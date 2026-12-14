# The Handler checkpoint 4 first-use compilation

Two cold runs of build `74a4c35c` at 720p, LOD 50% and the guest 30 FPS deadline recorded a long present at the same point in the flight. The first run in `campaign-deadline-resume-20261122-012750` measured 308.02 ms at capture time 11.42 s. The second run in `ch07-navigation-followup-20261122-021210` measured 359.42 ms at 11.48 s.

Both logs report first-use compilation of shader `000000007ffd2b71` and graphics pipeline `224107cae103210c`. First run shader translation was 83.03 ms and driver graphics pipeline work 137.13 ms. In the second run the corresponding times were 110.88 and 146.61 ms, including 141.81 ms for the fragment library. These are nested driver timings. Do not add the fragment library time to the driver total.

In the second run, the unique 21-frame neighborhood matches MangoHud against Tracy with median duration residual 0.21 ms and maximum 0.73 ms. The matching Tracy span was 359.30 ms. The game thread was inside SubmitDone for 339.90 ms and a Draw zone on the graphics command thread overlapped 282.39 ms. Calibrated instrumented Vulkan zones covered 15.58 ms of the interval. This counters a pure GPU-throughput explanation for this spike without assigning every millisecond to shader compilation.

The two archived recipe bundles contain identical pipeline key and SPIR-V bytes but differing shader metadata. The candidate catalog uses the five-file dependency set from one observed run and adds one pipeline to the reference catalog of 8,472. In A/B/B/A only the catalog selection changes; each run starts from a disposable cold recipe and Mesa cache. Verify startup import and warm-up count, removal of the timed compile records, the 8–15 s frame-time window, images, and memory independently. Candidate metadata remains outside the default catalog pending this comparison.

See `late-compile-recipe-review.json` in the original checkpoint directory, `window-8-15-peak-tracy-review.json` in the follow-up, and the plan `ch07-cp04-compile-catalog-abba.json`.
