# Chapter 9 checkpoint 4 Vulkan pipeline timing

Deck OLED, 1280×720, LOD 50%, native 30 FPS. Run directory under the workspace is
`environment/logs/deck-bench/ch09-cp04-compile-clock-20261122-055654/20261122-055654-ch09-cp04-compile-clock`.
The 92-second capture averaged 29.72 FPS with p99 at 55.40 ms.

- Around 31.7 s, MangoHud measured 127.09 ms and aligned Tracy measured
  127.67 ms. The submitting thread spent 105.29 ms in `WaitGpuIdle`.
  The draw worker spent 95.36 ms in `Draw`. Three nested shader compilation
  zones overlapped this frame by 43.06 ms in total. Instrumented GPU zones
  covered 15.61 ms.
- Pipeline `0c42cdfc791b4b58` spent 49.71 ms in Vulkan graphics pipeline library
  creation, including 44.18 ms in pre-raster and 5.25 ms in fragment. Treat
  these as nested measurements. The recipe is in the run's
  `extra-shader-recipes.zip` and is absent from the repository catalog index.
- The 237.27 ms frame at 23.01 s and the 97.45 ms frame at 46.52 s had no
  overlapping timed compilation stage. Both are outside the 27–37 s Tracy
  window. Their causes and scene classification remain open.

Compare cold A/B/B/A on the same checkpoint with only this recipe and its
missing dependencies added to the catalog. Check pipeline creation and the
peak near 31.7 s independently of the larger event near 23 s.

## Cold catalog A/B/B/A

All four captures used the same executable, save, input route and runtime
settings. B warmed one extra pipeline (8,473 versus 8,472). Pipeline
0c42cdfc791b4b58 produced runtime compile events in both A runs and
zero in both B runs.

In capture seconds 29–34, the consecutive peaks were 103.71, 62.90,
52.03 and 105.79 ms. Whole-capture p99 was 43.67, 45.00, 44.80 and
44.22 ms. Warm-up time was 39.34, 39.75, 39.38 and 39.24 seconds.
The 237 ms event did not recur in the 20–26 s window.
On the selected A1 and B2 peaks, WaitGpuIdle overlap fell from
79.79 to 34.76 ms and measured GPU zone coverage was 14.46 and 16.37 ms.
These are the worst frames in matching windows, at different times.

Promote the recipe and its eight dependencies for the targeted first-use
stall. The global p99 does not show a gain. The packaged catalog still
needs its own first-launch smoke test on Deck.

Raw suite: environment/logs/deck-bench/ch09-cp04-compile-catalog-abba-20261122-070104.

## Built-in AppImage verification

The dedicated AppImage cef904da9501c40148fc1b543c6a8316f3fc692edf62b6e978b2629a7f54a6c1
completed cold startup on Deck with no catalog override and warmed all
8,473 pipelines in 48.19 s. The target pipeline had no runtime compile
events in the same route. The 29–34 s window peaked at 62.48 ms, within
the range of the earlier B runs. Whole-run p99 was 43.82 ms, maximum
62.98 ms, and average 29.99 FPS. The 20–26 s window peaked at 44.06 ms.
This verifies the packaged first-launch path for the promoted recipe.

Raw run: environment/logs/deck-bench/ch09-cp04-built-in-verified-catalog-20261122-083854.

## Integrated 8598 campaign traversal

The 92 s campaign run on AppImage 5ec0a0fb is evaluated after the scripted approach. The 65.5 s screenshot shows the new objective and movement prompt. The 73 s screenshot shows the firing prompt and changed camera pose. The route remains near the exterior obstruction. The confirmed controllable section averages 30.00 FPS with 35.11 ms p99 and a 46.00 ms maximum at 84.784 s.

Pipeline 0c42cdfc791b4b58 logged a 31.55 ms driver compile in prewarm and no capture-time event. The capture contains 44 background GPL events before the confirmed playable section and zero in the 65.5–92 s measurement. This result includes the controllable opening and leaves later traversal unverified.

Raw: environment/logs/deck-bench/campaign-8598-resume-20261122-172007/20261122-172007-campaign-chapter-09-checkpoint-04.
