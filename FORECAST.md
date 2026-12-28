# Live forecast for 2027

Written 28 December 2026, before any of these plants shipped a cargo.

| Terminal | What is public today | What the satellites show today |
|---|---|---|
| Rio Grande, Texas | Gas entered the site on 19 December 2026. The company expects first LNG in Q2 2027. | No heat anywhere in the area since mid-November |
| CP2, Louisiana | The US Energy Information Administration expects it around July 2027 | Nothing that can be told apart from Calcasieu Pass, about 1 km away |
| Port Arthur, Texas | The same agency expects it near the end of 2027 | Nothing that can be told apart from steady heat about 2.5 km north |

**The forecast.** When the rule in `RULE.md` fires at Rio Grande, the forecast for first cargo is that date plus 75 days, the median lead at the earlier US terminals. The public forecast is the company's own date, read the same way as in `PUBLIC_CHECK.md`. Whichever is closer to the real first cargo wins, and a gap under two weeks is a tie.

**What I expect.** Past results say the company's date will probably win or tie. The point is to have a forecast on record before the answer exists.

**Before relying on it.** A call only counts if the heat is within 2.5 km of the plant (26.0236, -97.2542, from Global Energy Monitor). SpaceX launches from the coast nearby, outside that circle. CP2 and Port Arthur are watched but not forecast.

Sources: NextDecade October 2026 investor update; NextDecade announcement of 21 December 2026; EIA, December 2026.

Check it any time with `bash run.sh --watch`.
