# Across the Wall checkpoint 4 texture-streaming peak

The full campaign sweep found a 141.11 ms MangoHud frame at capture time 4.426 s. The matched Tracy frame is 141.44 ms with a median alignment residual of 0.19 ms. The frame ended 1.90 s after the first camera update, so the camera-start transition is outside the frame.

- The game thread spent 112.74 ms in SubmitDone waiting for the graphics worker to retire work. On that worker, a 16.01 ms draw and several DrawPipe drains overlap this wait. The longest overlapping drain lasted 20.42 ms.
- The corresponding native stall logged 356.5 MiB of streamed copies, 75.16 ms summed copy wall time across workers, 66.99 ms summed draw drains and 23.0 ms resident work. These counters can overlap. The trace does not establish that any single interval accounts for all 112.74 ms of waiting.
- The native frame had no synchronous compilation or new staging allocation. It created or registered images, but vkCreateImage and vkBindMemory together took under 0.4 ms. Increasing the staging reserve or adding recipes therefore has no direct evidence as an intervention for this peak.
- The earlier checkpoint 3 comparison of two and three copy workers went from 34.22 to 37.88 ms p99 and 202.28 to 533.01 ms maximum at three workers. That experiment used a different checkpoint. It does not establish the best worker count here.

Raw evidence: campaign-deadline-resume-20261122-012750, chapter 5 checkpoint 4, active-peak-tracy-review.json and capture-game.log.
