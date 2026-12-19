# kanjurmarg: Vaurez against the AnyLogic reference

The acceptance of the agent layer (Phase 7, stage 1). Spec: `docs/superpowers/specs/2026-12-19-agent-layer-design.md`, "Acceptance: Kanjurmarg".

Reference: the Kanjurmarg station FOB utilization model, an AnyLogic 8.8 model with the same logic in a Java engine (credit: github.com/biprabhanu/Kanjurmarg-simulation). Its files are not in this repo; only the numbers below are. Its logic, as read from its engine:

- Six independent Poisson streams of passengers, per minute: Naval Colony 10.00 in and 42.00 out, Huma 27.20 in and 50.00 out, Gandhi Nagar 33.33 in and 6.66 out, each times the demand multiplier (1.0, 1.1, 1.2).
- Each passenger takes a route at random, the same split at every entrance: direct to PF1 65.89/169.19, FOB 2 70.00/169.19, FOB 3 33.30/169.19. FOB 1 is closed.
- Each walks straight between way-points at 1.3 m/s: entrance (x 4), concourse (x 12), then PF1 (x 24) on the entrance's line, or along the concourse to the FOB's line, over the FOB deck (mid-point x 36), to PF2 (x 48) and its landing 6 m on. Entrances at y 16, 46, 78; FOB 2 at y 32, FOB 3 at y 62. Leaving passengers walk the same way in reverse.
- A crossing is counted when a passenger reaches the FOB mid-point within the hour. Utilization of a minute is its crossings over the FOB's capacity per minute (width times 60 passengers per metre per minute: FOB 2 321.6, FOB 3 360); the mean utilization is the mean of the 60 minutes.
- 60 minutes, empty start, no warm-up, 30 replications per scenario.

## EXPECTED (written before the first run)

The reference's 30 replications per scenario (AnyLogic batch results), mean and sample standard deviation:

| Scenario | FOB 2 crossings | FOB 3 crossings | Direct PF1 passengers | FOB 2 mean utilization % | FOB 3 mean utilization % |
|---|---|---|---|---|---|
| Baseline (1.0) | 4184.30 (sd 78.72) | 1993.80 (sd 46.17) | 3957.77 (sd 61.97) | 21.6848 (sd 0.4080) | 9.2306 (sd 0.2137) |
| +10% (1.1) | 4598.93 (sd 82.06) | 2191.17 (sd 52.41) | 4355.43 (sd 65.92) | 23.8336 (sd 0.4253) | 10.1443 (sd 0.2426) |
| +20% (1.2) | 5022.63 (sd 87.69) | 2387.80 (sd 55.37) | 4750.57 (sd 68.48) | 26.0294 (sd 0.4545) | 11.0546 (sd 0.2564) |

What I expect Vaurez to give: the same, within chance. Each number of the 15 is compared by Welch's two-sample t test (Vaurez's 30 replications against the reference's mean, sd, and n = 30); none may reject at 99%. Mean utilization is a fixed multiple of crossings (crossings / 60 / capacity times 100), so its test repeats the crossings test; the 15 comparisons are 9 independent ones. At 99% the chance that at least one of 9 rejects by luck alone is about 9%, so a rejection is first checked on 3 more seeds and reported, never tuned away.

The 90 runs (one Parameter Variation recipe, `examples/dogfood/kanjurmarg_scenarios.vzexp.json`) should finish in under 5 minutes.

## Got

(filled in after the run)
