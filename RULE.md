# The startup rule, locked on 26 December 2026

Written before downloading or looking at any data for plants outside the US. The seven US Gulf Coast terminals were used to find the rule, so they do not count as a test of it.

**The call.** A site makes a call when heat is seen on 3 different nights within 14 nights. Night detections only, from NASA's VIIRS 375 m fire data, within 2.5 km of the plant's published location. Calls less than 60 days apart are one call.

**A correct call.** The first export cargo leaves within 180 days after the call. Anything else is a false alarm.

**Second version, with a neighbor filter.** Same rule, but ignore heat within 1 km of any spot that already had heat on 3 or more nights more than a year earlier. This only uses the past, so it could be run live.

**Which plants.** Every LNG export plant outside the US that opened on a new site, onshore or floating, of at least 0.5 million tonnes a year, with a first cargo from January 2014 to December 2026. New units at existing plants are left out. No plant is dropped after seeing its data.

**What will be reported.** The share of plants called correctly, the share of calls that were correct, how early the calls came, and how often the same rule fires in the period 6 to 24 months before the first cargo, when nothing should be starting.

**What would count as failure.** Fewer than half of the plants called correctly, or false alarms as common as correct calls.

## Details added the same evening, still before any foreign data was downloaded

- The plant list comes from Appendix 1 of the International Gas Union's World LNG Report 2026, plus plants that opened in 2026 and Argentina's Tango FLNG, which closed before that table was made. That gives 23 plants. Congo's second floating unit counts as an addition to an existing project. Algeria's Arzew plant was built inside an existing LNG complex. Both are left out.
- Two floating plants off Malaysia, PFLNG Satu and PFLNG Dua, have no published position good enough to use. They are listed as untestable, not as misses. That leaves 21.
- Cameroon's floating plant has only an approximate position, so its radius is 10 km instead of 2.5 km.
- One satellite is used throughout, Suomi NPP, because it covers every one of these startups. It passes less often than three satellites together, so calls may come later than in the US results. The US terminals are re-scored the same way for a fair comparison.
- Where only the month of the first cargo is known, the 1st of the month is used. This makes the lead look shorter.
- Data covers 730 days before each first cargo to 60 days after.
