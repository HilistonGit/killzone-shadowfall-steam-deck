# Guest frame deadline on Steam Deck

CUSA00190 1.81. The profile switch selects the 30 FPS target at game image +0xd67bb0. The render device stores the target at +0xc28. The render loop compares observed CPU and GPU work against about 31.67 ms and varies how many pending flips it tolerates. This can produce more than 30 presents per second on PC. The experimental deadline follows that target and sleeps on the game thread. VideoOut remains at 60 Hz VBlank with a zero port frame limit. Gamescope frame limiting is disabled.

The first experiment waited before calling the guest frame-end routine. Both B runs capped the fast sections but averaged 26.44 and 27.51 FPS during Cassandra CP3. The follow-up submits first and keeps an absolute cadence with a reset after larger misses. It averaged 29.99 and 30.00 FPS over seconds 4–8 in both B runs. The large loading hitch and secondary long frames remained.

| Run | FPS over complete route | p99, ms | Max, ms | Frames over 50 ms |
| --- | ---: | ---: | ---: | ---: |
| A1 | 34.02 | 56.91 | 560.66 | 6 |
| B2 | 27.62 | 76.63 | 565.98 | 7 |
| B3 | 27.66 | 84.42 | 554.34 | 5 |
| A4 | 34.34 | 49.84 | 493.30 | 4 |

Matched 12 s flights, 720p, LOD 50%, native switch on, 80 °C cutoff and 71 °C peak. All four used AppImage 74a4c35cd6ee0689bdb5461a4492925e17506997c72bb9d0042d5396eeda083c. MangoHud measures present intervals. The deadline remains opt-in, with no selection change for the player build. Frame input latency and toggle-off behavior were not measured in this series. The benchmark evidence is under environment/logs/deck-bench/guest-deadline-abba-20261121-233946.

## Separating loading from pacing

On both B runs the 4–8 s window produced exactly 120 presents. A produced 148 and 152, so the full-route average includes faster recovery in A. All four runs recorded one frame over 50 ms in the 2–4 s loading window. The sum of positive frame-time excess above 33.33 ms in that window was 465–529 ms for A and 530–544 ms for B. Across the full route it was 954–1053 ms for A and 1147–1169 ms for B. The latter measure does not allow short frames to cancel delays. B also had more excess in the 4–8 s window (about 120 ms against 56–61 ms), and the worst loading frame remained around half a second. This supports the clamp and separates already-existing loading delays from additional timing variance. Startup, loading, and steady gameplay require separate gates.
