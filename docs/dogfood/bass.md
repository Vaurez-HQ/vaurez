# bass: Vaurez statecharts against the Bass diffusion model

The acceptance of statecharts (Phase 8, stage 1). Spec: `docs/superpowers/specs/2026-12-19-statecharts-design.md`, "Acceptance: Bass diffusion".

Reference: Harshit's AnyLogic Bass diffusion model from the IE 305 lab 5 (`BassModel.alp`, and its "Phases 1 to 4" submission), read for its logic and numbers only; none of its files are in this repo. Its logic:

- A population of `Consumer` agents, each with a statechart: `PotentialUser` (initial) and `User`.
- `Ad`: PotentialUser to User at rate `AdEffectiveness` per day.
- `Contact`: an internal transition of User at rate `ContactRate` per day whose action is `sendToRandom("Buy")`.
- `WOM`: PotentialUser to User on the message `"Buy"`, with the guard `randomTrue(AdoptionFraction)`.
- Its numbers: 5000 consumers, AdEffectiveness 0.1, ContactRate 1, AdoptionFraction 0.1, 100 days. So p = 0.1 and q = ContactRate times AdoptionFraction = 0.1. They differ from the spec's N = 10,000, p = 0.01, q = 0.4, so by the spec the disk's numbers are the acceptance (case A); the spec's are run as well (case B, ContactRate 1 and AdoptionFraction 0.4).

The Vaurez model (`examples/dogfood/bass.py` and its twin `bass.vz.json`) is that statechart in Vaurez: `adoption` with `Potential` and `Adopter`; `ad` by rate `p`; `word_of_mouth` by the message `"buy"` with the guard `self.rng.random() < self.f`; `contact`, an internal transition of Adopter at rate `c` that sends `"buy"` to `self.population.random()` (anyone, the sender included, as a contact may land on an adopter). Main counts adopters in a traced var on each Adopter entry.

Theory. A potential adopter adopts by advertising at rate p and by word of mouth at rate c f A / N, where A adopters each contact a random one of N people. The mean field is dF/dt = (p + q F)(1 - F) with q = c f, whose solution from F(0) = 0 is the Bass curve F(t) = (1 - exp(-(p+q)t)) / (1 + (q/p) exp(-(p+q)t)).

## EXPECTED (written before the first run of Bass)

The statistical checks are at 99% on fixed seeds; a suspect result is checked on 3 seeds and reported, never tuned.

**1. Advertising only** (q = 0; in `tests/analytical/test_statechart_validation.py`). N = 100, p = 0.1, 400 replications. Adopters at t are Binomial(N, 1 - exp(-p t)), mean 18.127 at t = 2, 39.347 at t = 5, 63.212 at t = 10. The 99% t interval of the mean count over the 400 replications covers each, on seeds 1, 2, and 3. (These formulas were fixed in the test before it ran; this file was written after that test's first run and before any run of the Bass model. Recorded in BUILD-LOG.)

**2. Two state chain** (same test file). 20 agents flip A to B at rate 1 and back at rate 2; the stats' mean count in A over [5, 105] is 20 times 2 / 3 = 13.333. The 99% interval over 50 replications covers it, on seeds 1, 2, and 3.

**3. Full Bass** (`bench/bass.py`; a stated tolerance, not a statistical test: the agent model and the differential equation differ by a finite N term). The mean adopter count of 30 replications lies within 2% of N of N F(t) at the ten times 4, 8, ..., 40 days (40 days is the horizon to saturation: F(40) is 0.9997 in case A).

Case A (the disk's numbers: N = 5000, p = 0.1, q = 0.1; tolerance 100 adopters):

| t | 4 | 8 | 12 | 16 | 20 | 24 | 28 | 32 | 36 | 40 |
|---|---|---|---|---|---|---|---|---|---|---|
| N F(t) | 1899.7 | 3320.2 | 4168.3 | 4608.3 | 4820.1 | 4918.4 | 4963.2 | 4983.4 | 4992.5 | 4996.6 |

Case B (the spec's numbers: N = 10,000, p = 0.01, q = 0.4; tolerance 200 adopters):

| t | 4 | 8 | 12 | 16 | 20 | 24 | 28 | 32 | 36 | 40 |
|---|---|---|---|---|---|---|---|---|---|---|
| N F(t) | 920.2 | 3841.6 | 7683.7 | 9450.6 | 9888.6 | 9978.2 | 9995.8 | 9999.2 | 9999.8 | 10000.0 |

What I expect: both cases inside the tolerance at all ten times. If one is not, it is first run on two more seeds, and reported either way. The largest gap I expect is in case B's steep middle (t = 8 to 16), where a finite population lags the mean field a little.

**4. Triggers**: a small model per trigger with its trace worked out by hand, in the unit tests (`tests/unit/test_statechart_timed.py`, `test_statechart_signals.py`, `tests/golden/test_golden_statechart.py`): timeout, rate, condition, message, arrival, branch, composite, final, internal.

**6. Wall time**: stated below for each case, 30 replications; no limit is set. I expect under 2 minutes for case A.

The file and the Python model give the same rows on the same seed (`tests/modelfile/test_pairs.py`).

## Got

Not run yet.
