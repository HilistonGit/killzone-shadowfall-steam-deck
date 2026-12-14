# Chapter 8 checkpoint 1 Airbrake stalls

The native-input capture on Deck used 720p, LOD 50%, the in-game 30 FPS lock, a cold cache and an 80 °C cutoff. The route starts in the scripted descent. Screenshots confirm the descent and HUD. They do not establish that the scripted steering was effective or that the route continued into ground combat. The full capture averaged 28.66 FPS with p99 60.50 ms.

- At 41.777 s capture time, MangoHud measured 639.61 ms and Tracy measured 639.88 ms. The game thread spent 611.72 ms in sceGnmSubmitDone. The recording thread had two BindTextures spans of 198.39 and 278.76 ms. Texture upload preparation recorded 519.3 ms of nested staging allocation. The buffer allocator made 17 calls taking 519.01 ms. Nine host and eight device allocations of 24 MiB matched those calls. About 336 MB of image source data was involved. The runtime recorded zero synchronous pipeline compiles. GPU zones covered 33.61 ms.
- At 42.531 s capture time, MangoHud measured 546.19 ms and Tracy measured 546.20 ms. The game thread spent 36.38 ms in BufferReadbackRequest before waiting 502.85 ms in sceGnmSubmitDone. No staging allocation was recorded. During the latter wait, the command processor was inside Draw for a union of 404.49 ms and DrainDrawPipe for 94.59 ms. On the recorder thread BindTextures covered 5.70 ms. GPU zones covered 17.60 ms. Draw marks include wait time and do not establish CPU execution time. The DrawPipeWaitForSpace zone isolates the contended producer path in a diagnostic build.

The baseline reserved two host and three device chunks of 24 MiB. The first peak logged nine more host and eight more device allocations, motivating a trial with eleven chunks of that class on each side. The trial must match the recorded scene and streaming load, then report staging calls, frame peaks and memory use. The reserve targets the first peak. Leave promotion pending a repeat and image and latency checks.

Raw capture and analysis are in the project archive under `environment/logs/deck-bench/ch08-cp01-native-airbrake-20261122-040826`. The per-frame reports are `window-40-49-peak-tracy-review.json`, `window-42.4-42.7-peak-tracy-review.json`, and `airbrake-second-peak-cpu-coverage.json`.

## CPU sampling of the later loading burst

Capture ch08-cp01-airbrake-perf-20261122-061228, 720p, LOD 50%, native
30 FPS. Perf sampled capture seconds 39–48. The 796.68 ms frame ending
at 42.1945 s overlaps graphics command handling, draw recording and both
copy threads. REA maps the eight guest Asset Streaming samples at
0x61f3ea, 0x61f3f4 and 0x61f3fa to the previously identified streaming
worker (guest offset 0x61f270). These samples establish activity, with
no exclusive wall-time attribution.

In the following 562.79 ms frame ending at 43.1881 s, 48 of 50 Asset
Streaming samples landed in host direct_allocate. That function uses
an unsorted 4096-slot array. Its first-fit search starts over after every
overlap, while holding the memory write lock. The capture also contains
the 256 KiB direct allocations and mappings from this burst. Preserve
the guest's lowest-aligned-address behavior and test a single ordered
gap walk under equivalent memory pressure. Sampling indicates a hot
path for the second frame, with a distinct CPU distribution in the
first frame.

## Recording work inside the 530 ms control frame

In ch08-cp01-direct-ordered-search-abba-20261122-074038 A1, the
530.33 ms MangoHud interval at 42.339 s matches a 530.25 ms Tracy frame.
SubmitDone waited for 488.03 ms. GPU timestamp zones covered 18.12 ms
across the frame. Computing the interval union on each thread within
the wait shows:

- Graphics command thread: 437.80 ms in Draw, including 430.56 ms
  within 1,139 DrawPostPacket intervals. The longest of these was
  4.30 ms. DrainDrawPipe covered 45.74 ms as a separate named zone
  whose coverage can overlap Draw.
- Draw recorder: 294.67 ms in DrawRecord, including 280.67 ms in
  DrawBindBuffers (2,283 intervals with a 2.19 ms maximum). BindTextures
  covered 5.75 ms. WaitRecordedHostCopyCommands covered 19.57 ms.

This control frame contains many short operations. The coarse single
longest-zone view hid the aggregate buffer binding and posting work.
The intervals include time when threads may be blocked or descheduled.
Use the repeated arms and per-binding child zones before attributing
the entire wait to one of these functions.

## Ordered direct allocation first comparison

B2 with ordered guest direct allocation still peaked at 579.92 ms at
41.137 s, versus 530.33 ms in A1. Whole-capture p99 was 80.01 versus
54.56 ms. Peak process swap was 545 versus 453 MiB.

B2's matching native stall (580.33 ms) logged 743.15 MiB of texture
source uploads. Nested Vulkan staging allocation took 266.8 ms, with
80 MiB newly acquired on the host side and 48 MiB on the device side.
That staging path is separate from the guest direct address allocator.
In Tracy, one DrawPipe drain covered 265.61 ms and individual texture
refreshes took 105 and 79 ms. The longest refresh spent 61.35 ms in
host preparation and 43.42 ms in detile preparation. These inclusive
intervals overlap the drain and must not be summed with it.

Pending B3 and A4. The first pair does not justify promoting the
ordered search as an Airbrake pacing fix.

In B3 the largest frame in the profiled window was 368.47 ms
at 41.681 s. The native frame was 370.32 ms, with 323.15 MiB of texture
source uploads, zero compiler events, and 261.1 ms of staging allocation.
The allocator recorded 17 calls totaling 260.39 ms and allocated
216 MiB of host staging plus 192 MiB of device staging. Peak process swap
was zero in B3. Vulkan staging can therefore dominate this burst even
without process swap or the guest allocator's legacy search.

The B2 ring misses and B3 large-allocation burst have different demand
profiles. A fixed reserve for either one can displace slots the other
needs. For a staging policy trial, compare pending versus retired
blocks by type and class and charge pauses introduced by any bounded wait
to the same frame budget.

The completed A/B/B/A matched build binaries, snapshot, route and
settings. The only override difference was GOW3_DIRECT_ORDERED_SEARCH.
Peaks in seconds 39–48 were 530.33, 579.92, 368.47 and 550.52 ms.
Whole-route p99 was 54.56, 80.01, 56.16 and 57.58 ms. Counts above 50 ms
were 34, 66, 35 and 35. Peak process swap was 453, 545, 0 and 0 MiB.
There is no repeatable Airbrake frame-time gain. Leave the ordered
search disabled in the baseline. A follow-up changes the upload-batch
budget from 128 to 64 MiB with per-checkpoint controls on Airbrake and
Cassandra checkpoint 5, to test whether earlier retirement reduces
synchronous staging allocations without adding larger queue waits.

## Upload batch budget follow-up

Airbrake at 128 and 64 MiB used the same binaries, route, save and
settings. The peak near 42.28 s was 529.81 and 549.68 ms respectively.
The full-capture p99 was 67.19 and 54.45 ms, and counts above 50 ms
were 43 and 33. Peak process swap differed substantially (357 MiB
versus zero), so the p99 improvement cannot be attributed to the cap.
Native stall diagnostics still recorded staging allocations in both
runs, at 27.7 and 25.5 ms. The 64 MiB arm did not eliminate the
persistent half-second stall. Keep the 128 MiB baseline pending the
comparison on Cassandra.

Raw suite: environment/logs/deck-bench/upload-budget-airbrake-cassandra-ab-20261122-080507.


## Integrated catalog 8598 repeat

On the updated AppImage the 42.479 s peak measured 535.77 ms in
MangoHud and 536.52 ms in Tracy. The main thread was in SubmitDone
for 491.98 ms. The graphics command thread spent 409.81 ms in
DrawPostPacket and 69.85 ms in DrainDrawPipe. The recorder spent
295.38 ms in DrawBindBuffers and 10.91 ms in BindTextures. These
are unions within one named zone and thread, not exclusive CPU
time. The relevant Vulkan timed zones covered 19.76 ms.
DrawPipelineLookup covered 7.40 ms and GPU timeline waits 1.19 ms.

This reproduces the previous recording-side distribution on the
latest catalog. The native peak reported 160.42 ms of write-fault
handling, 14.22 MiB of image source data, and no synchronous
compilation. An individual page-watcher/protection event on a
different thread lasted 31.28 ms. Do not add these times across
threads. Check the constant ring copy and guest-memory protection
paths inside PostDraw and BindBuffers before altering queue depth.

Raw: environment/logs/deck-bench/ch05-ch08-current-catalog-validation-20261122-123939.


## Constant and guest-buffer breakdown

A diagnostic repeat at 42.225 s matched a 542.83 ms MangoHud
frame to 542.93 ms in Tracy. SubmitDone covered 498.12 ms and
marked GPU zones covered 18.30 ms. The command thread's
DrawPostPacket covered 403.37 ms, with 401.73 ms in
DrawCollectConstantBindings. Actual constant-ring copies,
including reserve and flush, covered 14.98 ms. The recorder's
DrawBindGuestBuffer covered 284.87 of the 285.63 ms inside
DrawBindBuffers. These are inclusive wall-time unions on
separate threads. Both paths perform ClampRangeSize, which
takes a shared mapping lock outside the thread-local cache.
Added diagnostic scopes around the check in both paths to
test this common dependency before changing its behavior.

Raw: environment/logs/deck-bench/ch05-ch08-buffer-zones-20261122-125441.


### Guest range checks

The repeat with clamp scopes matched 554.58 ms in MangoHud
to 555.10 ms in Tracy at 42.377 s. ClampRangeSize covered
378.18 of 394.41 ms in constant-binding collection (8392
checks, largest 2.50 ms). It covered 323.58 of 326.31 ms
in guest-buffer binding (2054 checks, largest 2.78 ms).
These scopes are on different threads and overlap. SubmitDone
covered 506.90 ms and marked Vulkan GPU work 19.01 ms.
The common hot operation is now localized to range clamping.
The profile does not separate shared lock acquisition from
the protected mapping walk.

flush_hooks also invalidates the per-thread mapping cache
while popping a host-only pending notification. The opt-in
GOW3_HOOK_QUEUE_PRESERVE_VMA_CACHE test preserves that cache
for the queue-only critical section. It uses the same RW lock
and still calls hooks outside it. Measure its effect separately
from actual mapping changes before considering the default.

Raw: environment/logs/deck-bench/ch05-ch08-range-zones-20261122-130835.

### Queue-only mapping-cache preservation

Same AppImage (SHA-256 fa207b42d170c78d86feee760ff011a51f22d9015676c53cffca50cd8fb939dc), same 86 s Airbrake CP1 route, 720p, 50% LOD, native 30 FPS. A disables queue-only cache preservation and B enables it. MangoHud p99 was 60.76 vs 56.97 ms, frames over 50 ms were 45 vs 41, and the maximum was 708.41 vs 534.94 ms. Peak swap was 536 MiB in A and 0 in B.

The maxima have different profiles. A's 708.41 ms frame includes 447.4 ms in staging allocation. Its separate 572.75 ms frame has 403.16 ms in producer-side ClampRangeSize and 339.80 ms in the overlapping recorder work. In B at 42.160 s, Tracy aligns the 534.94 ms present to 535.09 ms, with 490.92 ms inside SubmitDone and 18.56 ms covered by measured GPU zones. These measurements do not establish a causal gain from the flag. Keep it opt-in. Separate shared-lock wait from the VMA walk before changing clamping, and control memory pressure in follow-up comparisons.

Raw: environment/logs/deck-bench/ch08-cp01-hook-queue-vma-cache-ab-20261122-132319.

### Shared-lock timing during streaming

A Tracy diagnostic run at Airbrake CP1 (AppImage SHA-256 53d10cc455598f3204a03a60f41ccc47a2419d7dff7e555ce4d916e84b00fc86) timed acquisition and lookup separately on the clamp cache-miss path. Across reported batches, GpuComm accumulated 369.491 ms acquiring the read lock and 0.284 ms in the protected lookup. DrawRec accumulated 168.128 ms acquiring the lock and 0.096 ms in the lookup. These totals are per-thread across selected batches, can overlap, and do not identify the writer. Individual waits reached 4.219 ms. Timing includes time descheduled while trying to acquire the lock.

MangoHud recorded 24.13 FPS, p99 220.01 ms and a 2440.04 ms peak. The corresponding native interval was 2440.33 ms and processed 342.223 MiB of image source data. The logged clamp batches do not account for that peak. Resident swap for the game was 935–1047 MiB during this run. Tracy captured 72 frames in its 10.1 s window, but the exact MangoHud-to-Tracy alignment failed the confidence check. Treat the global frametimes as a pressure observation and the clamp timing as evidence to investigate writer ownership. Do not infer a performance regression from the diagnostic versus the earlier A/B pair.

Raw: environment/logs/deck-bench/ch08-cp01-vma-clamp-profile-20261122-134322.

The native streaming window associated with the 2440.33 ms peak logged 17 dedicated allocations for 22,374,400-byte requests, rounded to 24 MiB each. They allocated another 216 MiB of device and 192 MiB of host staging. Buffer allocation consumed 2043.16 ms of inclusive instrumented process time. Image allocation was 6.59 ms in the same window. Draw drain and guest-copy times include nesting and parallel workers, so they cannot be added to allocation time. The path to test is earlier retirement and reuse of the existing staging buffers via the upload batch boundary. Expanding reserves under this amount of swap can raise memory pressure.

Independent native-clock confirmation is available for the 2440.33 ms interval. The two native long frames at 2440.33 and 1570.38 ms match Tracy spans of 2440.30 and 1570.37 ms with the same end-time offset within 0.04 ms. In the first interval the guest spent 2411.39 ms waiting in SubmitDone, the graphics producer spent 2270.87 ms in DrawPipe drains, and recorder-side TextureRefreshUpload covered 2061.57 ms. Nested detile preparation covered 1499.47 ms and host preparation 561.82 ms. The 17 dedicated misses all showed matching buffers only on the current recording tick, with zero submitted and zero retired. Waiting for submitted work inside the pool would therefore not recover any of those matching buffers. Inspect what delays the upload boundary before adding another allocation policy. The earlier 64 MiB trial remains insufficient evidence for changing the default.

### Exclusive lock owners

On diagnostic AppImage 6e81eee31831bec356c11b089ca1f184efee232dc2d4a64144b0b768dfbedb86, the native 573.734 ms Airbrake frame overlapped 485.722 ms of measured direct_allocate lock ownership and 34.296 ms of direct_release ownership. Within that frame the reported clamp batches contained 418.430 and 172.202 ms of lock-acquisition time across two concurrent threads. Across the run, direct_allocate held the lock for 1419.005 ms across 821 reported holds of at least 100 us. Its largest individual hold was 6.449 ms. Therefore a burst of physical allocation searches occupies the mapping writer lock used by draw preparation. Isolate the physical reservation bookkeeping from VMA lookups, preserving serialization with direct map and release. Measure the experimental synchronization independently of the staging burst.

Raw: environment/logs/deck-bench/ch05-ch08-vma-writers-20261122-135437.

The physical-lock experiment builds successfully. The project runtime test passed with either setting. A four-thread stress test passed 256 allocation/map/release cycles with both settings, checking non-overlapping physical reservations, clamp results and zero-on-reuse. The general test invocation stopped at the file-mods fixture assertion in both settings. On-Deck A/B/B/A is a separate performance gate.

### Chapter 5 comparison

An initial menu replay selected the epilogue and was rejected by the level identity guard. Shorter chapter-menu presses and longer gaps then verified across_the_wall with section_urban, section_wall and section_shared. The recorded route averaged 26.70 FPS, p99 110.37 ms, with 77 C peak and 504 MiB peak process swap. The 184 ms maximum overlapped the opening screenshot request and was outside Tracy. In the 16–26 s Tracy window, the 60.79 ms frame at 17.496 s matched 60.27 ms. Two overlapping BufferReadbackRequest calls waited about 34 ms while the Vulkan timeline wait was 33.47 ms and measured GPU coverage was 48.44 ms. No writer holds above the 100 us reporting threshold or clamp batches above the logging threshold were observed in this run. The chapter 5 hotspot therefore merits investigation of dependent readback and GPU work separately from the chapter 8 allocation-lock change.

Raw: environment/logs/deck-bench/ch05-vma-writers-retry-20261122-140529.

### Separate physical reservation lock A/B/B/A

All four runs completed on AppImage 16e08029d75f11a43f980fcb85359fce481922169465b8a4cb208a16595da481 at 720p, 50% LOD and native 30 FPS. The same chapter 8 checkpoint 1 route verified pyrrhus_deep in each run. The only override difference was GOW3_SEPARATE_PHYSICAL_LOCK. A1/B2/B3/A4 averaged 28.78/29.26/29.23/28.75 FPS. P99 was 64.25/49.18/48.96/58.73 ms, counts above 50 ms were 46/21/23/41, and maximum frame time was 531.97/469.71/494.21/530.91 ms. Peak process swap was 535/0/6/0 MiB, and peak temperature was 75/73/73/73 C. The comparison with A4 reproduces the improvement at similar swap pressure.

In the localized long frames, producer clamp coverage was 428.86/0.48/0.62/384.83 ms and recorder clamp coverage was 291.07/0.14/0.19/312.30 ms. These per-thread zones overlap. B2 uses the 476.82 ms native interval and its matching 476.89 ms Tracy candidate because the exact MangoHud correspondence did not pass the alignment guard. B3 directly aligns 494.21 ms to 495.51 ms. The remaining B peaks spent 352.70 and 369.71 ms in texture upload preparation. In the matching native windows, nested staging allocation consumed 350.7 and 367.8 ms. The experiment removes the measured lock bottleneck on this route while exposing a separate staging bottleneck. Validate other routes, image stability and input latency before enabling the option in the player build.

Raw: environment/logs/deck-bench/ch08-cp01-physical-lock-abba-20261122-140947.

### Staging reserve follow-up after lock separation

The earlier valid 512 MiB layout h:16:1,h:24:10,d:16:1,d:24:10 in ch08-cp01-airbrake-staging-24-budget-B-20261122-053212 logged zero dedicated misses for the 22,374,400-byte class. It separately grew the pool by 112 MiB host and 224 MiB device in one window, taking 39.3 ms. Its main 543.47 ms peak still reproduced on the old lock path. Peak process swap was 469 MiB. This does not establish the interaction with the separated lock or justify using the layout globally. The matched follow-up holds GOW3_SEPARATE_PHYSICAL_LOCK at 1 and changes only the reserve layout. Compare missed classes, new bytes, memory and pacing across the whole route, including the later ring demand.

### Transfer check on Cassandra and Pyrrhus

The same AppImage and per-scene controls completed all four runs. Cassandra CP6 averaged 29.05 FPS with the lock split off and 28.94 FPS on. P99 was 44.12 vs 45.07 ms and the maximum was 82.14 vs 88.86 ms, with 7 vs 9 frames over 50 ms and zero swap in both. The worst native frames both uploaded 284.609 MiB of image data. During seconds 25–34 median SubmitDone time was 9.92 vs 10.31 ms.

Pyrrhus CP1 averaged 29.92 FPS in both arms, with p99 41.63 vs 39.66 ms, maximum 58.54 vs 91.66 ms, and three frames over 50 ms in each. Peak swap was zero vs 9.67 MiB. The B peak aligned to 92.19 ms, with 78.61 ms in SubmitDone; the native upload burst logged 47.9 ms of staging allocation versus 18.4 ms in A. Shader compilation did not explain the B peak. The lock split has a confirmed narrow benefit on Airbrake. These transfer runs offer limited evidence of broad benefit and leave global enablement pending.

Raw: environment/logs/deck-bench/ch03-ch09-physical-lock-ab-20261122-144357.

Visual review of the physical-lock A4 native-input route confirms the descent HUD and earlier streaming interval. Later samples (57 and 82 s and the final image) show the same position beside clipped terrain with the descent HUD still present. Sending three brake inputs did not establish landing, checkpoint progression, or combat. Keep the 40–49 s loading comparisons as bounded evidence for this route. Treat the post-descent portion as a gameplay coverage gap and use independently verified later cards for grounded scenes.

With the physical reservation lock split in both arms, the 504 MiB baseline versus 512 MiB 24 MiB-focused layout yielded 29.18 vs 29.35 FPS, p99 53.32 vs 50.97 ms, and 31 vs 27 frames over 50 ms. The maximum fell from 338.34 to 296.93 ms. The runtime confirmed each layout. Misses for 22,374,400-byte requests fell from 16 to zero, while other classes still grew. Across reported stall windows incremental staging allocations fell from 520 to 352 MiB and nested allocation time fell from 111.7 to 50.1 ms. The largest streaming burst still processed about 730 MiB in either arm. Peak process swap rose from 420 to 770 MiB, so these results support the specific allocation saving and leave global adoption pending. The reserve trades ring capacity for dedicated chunks. Both profiles used the same AppImage, verified chapter 8 checkpoint 1, 720p, LOD 50%, native 30 FPS and an 80 C stop.

Raw: environment/logs/deck-bench/ch08-cp01-physical-lock-reserve24-ab-20261122-145822.

## Integrated catalog survey, adjacent checkpoint

The resumed 8598 campaign recorded checkpoint 2 at 29.93 FPS and 39.17 ms p99. A 116.391 ms present at 5.920 s aligns to a 117.094 ms Tracy frame by the surrounding interval sequence. Within that frame, SubmitDone overlaps 94.13 ms. The graphics command thread spent 77.17 ms in DrainDrawPipe. The recorder spent 87.42 ms in DrawRecord, of which 71.98 ms was TextureUploadDetilePrepare. Instrumented Vulkan intervals cover 29.32 ms. The detile preparation mark includes parameter stream allocation, device staging request, rendering and barrier handling, pipeline lookup and recording. It measures host-side time and does not establish detile shader runtime. The restored first-person view held 30.00 FPS, 35.11 ms p99 and zero frames above 40 ms.

Checkpoint 1 of the same campaign had a 268.67 ms present at 43.721 s, outside Tracy, aligned to a 269.053 ms native frame. The capture screenshot operation had finished about 107 ms before the native frame start. The counters show 27.15 ms of host copy wait and no compilation. Use the repeat with a 39–48 s Tracy window and a control omitting the 43 s screenshot to test its influence.

Raw: environment/logs/deck-bench/campaign-8598-resume-20261122-172007, chapter 8 checkpoints 1 and 2.
