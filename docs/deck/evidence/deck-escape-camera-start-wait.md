# Escape checkpoints 3 and 4, camera start and submission waits

Campaign continuation `campaign-deadline-resume-20261122-012750`. Both routes used build `74a4c35c`, 720p, LOD 50%, the guest 30 FPS deadline, a cold cache and the 80 C cutoff. Both had a short Tracy window. See the run directories for the level identity, camera proof, screenshots, CSVs and `active-peak-tracy-review.json`.

At checkpoint 3, the 93.90 ms MangoHud frame aligns with a 94.56 ms Tracy interval. The `WaitGpuIdle` zone overlaps 69.65 ms in `sceGnmSubmitDone`. Two game threads issued synchronous buffer readbacks before that wait. Their overlapping CPU zones cover about 19 ms, including an 18.84 ms Vulkan timeline wait on the graphics command thread.

At checkpoint 4, the 141.07 ms MangoHud frame aligns with a 141.51 ms Tracy interval. The game thread first spends 17.77 ms in `BufferReadbackRequest` and then 119.50 ms in `WaitGpuIdle`. The graphics command thread executes a readback with a 17.86 ms Vulkan timeline wait before the long idle wait. During the idle wait it repeatedly drains the draw pipe. Individual drains overlap 19.75, 15.22 and 15.81 ms. On the draw recording thread, two texture refreshes each spend about 13 ms in `TextureUploadDetilePrepare`; a later `WaitRecordedHostCopyCommands` overlap is 13.99 ms. These concurrent zones explain part of the work pending during the game-thread wait. They cannot be added across threads, and the capture does not identify a single dependency that accounts for the entire interval.

Both intervals overlap the camera-start marker. The peaks end 62.7 ms and 110.7 ms after that marker respectively. The baseline cannot distinguish first route movement from work that would have happened at the same wall time. The unchanged-build checkpoint 4 replay delays the marker by six seconds and starts Tracy at 5.5 seconds. Check checkpoint 2 separately: its 137.32 ms peak occurs at capture time 36.92 s, outside its initial Tracy window, and is already well after movement begins.

`WaitGpuIdle` in gnmdriver waits for the IRQ to release a submission flag. Liverpool drains draw recording and waits for deferred signals before issuing that IRQ. The wait duration alone does not measure how long Vulkan executed. Preserve fence publication and retirement ordering when changing the pipeline.

## Cross-check in The Handler

Checkpoint 3 of chapter 7 reached the industrial area in the same campaign continuation. Its 72.22 ms MangoHud peak (71.91 ms Tracy) ends 4.02 s after camera movement starts. Earlier in that interval, thread 5 waits 12.88 ms for a readback and the graphics command thread spends 12.20 ms awaiting the Vulkan timeline. On the game thread, SubmitDone spends 54.21 ms waiting for idle. The graphics command thread overlaps 31.14 ms inside a Draw zone, without a long DrainDrawPipe zone in that interval. This reproduces the buffer-readback plus submission-wait sequence away from the camera-start transition and shows that the work behind the waits can differ by scene.

Raw artifacts are under the continuation above, chapter 7 checkpoint 3. The 14 saved images passed the noise scan. The sparse samples cannot exclude an intermittent half-second artifact.

## Six-second camera-start control on checkpoint 4

The unchanged build and game overrides reproduced the first-flight hitch after a six-second camera delay. MangoHud moved from 141.071 ms at capture 2.646 s to 111.109 ms at 8.661 s, a shift of 6.015 s. Both frames overlap the first recorded camera movement. Their ends follow it by 110.71 ms and 82.71 ms, respectively. This is evidence that the checkpoint 4 hitch follows the camera trigger on these routes. It does not establish the cause for checkpoint 3 or another build.

The replay peak matched a 111.342 ms Tracy frame. SubmitDone overlapped 89.62 ms. Readback requests overlapped 18.27 ms and 17.81 ms on their corresponding threads. The longest marked Vulkan timeline wait was 17.77 ms and recorded GPU zones covered 37.47 ms. Earlier observations of concurrent command recording and synchronization still apply.

Raw: environment/logs/deck-bench/ch06-cp04-delay6-cool-start-20261122-030905.

## Confirmed Chapter 7 image corruption on the refreshed campaign

Chapter 7 checkpoint 2 reproduced the reported visual corruption in route-006.png. The Gamescope screenshot operation started at capture 59.012 s and returned about 451 ms later. This bounds the operation, not the exact source frame. The overlay reports 30 FPS and 33.4 ms. Scene pixels show dense noise while HUD text remains readable. The prior supplied frame and the new frame show different scenes but share an offset-128 spatial correlation peak on both axes. In a 200:1000 x 120:550 luminance crop, discrete Laplacian correlation at pixel offset 128 was 0.495 horizontal and 0.426 vertical in the original, and 0.518 horizontal and 0.434 vertical in the new frame. Offset 256 was near zero in both. The signature alone does not identify a shader or texture.

Request a single RenderDoc frame within the screenshot operation window, with no blocking screenshot scheduled immediately before the request. Check the capture's own preview before attributing GPU events to corruption. The wide screenshot timing bounds and intermittent reproduction leave a clean capture inconclusive.

Raw: environment/logs/deck-bench/campaign-8598-resume-20261122-172007/20261122-172007-campaign-chapter-07-checkpoint-02.
