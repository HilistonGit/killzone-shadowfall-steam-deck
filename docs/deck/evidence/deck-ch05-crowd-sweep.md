# Chapter 5 crowd and free-camera coverage

The campaign sweep reached the opening crowd before the transport. The start image matches the orange-lit bridge in the older grounded benchmark. In the first two recording seconds the new build averaged 24.51 FPS. In seconds 5–15 it averaged 29.46 FPS, after the scripted camera had moved away from the initial crowd. Full capture p99 was 49.41 ms and planned active-flight p99 was 43.87 ms. The free-camera average cannot prove that the crowd sequence stays at 30 FPS with the player view.

The previous grounded on/off experiment on 5dd5cfae held approximately 24.7 FPS with constant-ring demand polling disabled and 30.0 FPS enabled. Later build f35c37a7 defaulted to demand polling and measured 30.0 FPS with p99 34.59 ms. Those runs used different pacing/builds from this sweep. Current source defaults demand polling to enabled. Repeat the grounded route on the new build with the same pacing and camera inputs before deciding whether the opening 24.5 FPS requires a new renderer fix.

Evidence under environment/logs/deck-bench/campaign-deadline-full-20261122-002800, chapter 5 checkpoint 1, and deck-plan-ch05-street-default-20261119-200531.
