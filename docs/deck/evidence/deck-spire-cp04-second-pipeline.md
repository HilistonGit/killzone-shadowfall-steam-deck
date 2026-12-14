# The Handler checkpoint 4 second pipeline prewarm

All four cold A/B/B/A measurements used the same build, save, settings, route and matching camera start. A warmed 8,473 pipelines, including the previous first-use fix. B warmed 8,474 and adds e20ca4f979f28b3a.

- In flight seconds 6–9, A peaked at 180.30 and 182.58 ms; B peaked at 53.64 and 49.29 ms. The target pipeline compiled during both A flights and neither B flight.
- Over the full route p99 was 60.30/53.01 ms in A and 58.04/56.95 ms in B. The tail improvement is specific to the target hitch. Full-route maxima were 180–183 ms in A and 94–99 ms in B. Peak B RSS was about 4.94 GiB, within baseline run-to-run variation.
- Both B traces match a different late hitch at capture time 10.93 s. The native logs attribute 45.3 and 52.7 ms to a new 32 MiB device staging allocation. The draw-recording thread was inside TextureUploadDetilePrepare while the graphics command thread waited for the draw pipe. These are nested/overlapping intervals.
- The follow-up keeps the combined catalog in both arms and redistributes 64 MiB of device reserve into two extra 32 MiB allocations while preserving a 504 MiB total and the existing host reserve. Check for regressions from removing the 64 MiB size class before any promotion.

Raw report: environment/logs/deck-bench/ch07-cp04-second-pipeline-abba-20261122-032037/compile-catalog-abba-review.json.

## Packaged first-launch check

The packaged 8,474-recipe build completed cold warm-up on Deck in
39.23 seconds at 1,219 MiB peak process memory during warm-up.
Neither tested pipeline emitted a compile event during the route.
Flight-window peaks were 59.90 ms at 6–9 s and 77.12 ms at 8–15 s.
Whole-route p99 was 59.45 ms, maximum 131.38 ms. This confirms the
packaged first-launch path and removal of these first-use compiles.
High process swap (3,880 MiB peak) limits comparisons of pacing
against the earlier external-catalog A/B/B/A.

Raw capture: environment/logs/deck-bench/ch07-cp04-spire-integrated-catalog-cold-20261122-064543.
