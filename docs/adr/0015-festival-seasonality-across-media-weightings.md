# ADR-0015: Festival seasonality is tag-driven and owned by lucos_time

**Date:** 2026-12-20
**Discussion:** [lucas42/lucos_media_weightings#266](https://github.com/lucas42/lucos_media_weightings/issues/266)

This decision spans four systems: `lucos_media_metadata_api` (the `associatedWith` predicate), `lucos_eolas` (festival data), `lucos_time` (season and currency logic) and `lucos_media_weightings` (the weighting arithmetic).

## Context

Before this decision, two separate mechanisms in `lucos_media_weightings` made festival music seasonal:

1. **Curated collections in `lucos_media_metadata_api`.** `getWeighting` hard-coded three collection slugs. A `christmas` track got ×10 in December and was divided by 100 in every other month. A `halloween` track got ×50 from 26 to 31 October and no out-of-season penalty. The `eurovision` branch was dead code, because no caller ever passed its `isEurovision` flag.
2. **`/current-items` from `lucos_time`.** A track's `about` or `mentions` tags were matched against the temporal items (festivals, months, days of the week, and historical events reached through `commemorates`) that `lucos_time` reports as current today. The match multipliers were multiplied together.

The two mechanisms counted the same thing twice. Each needed its own maintenance, and they disagreed on dates: the code's Hallowe'en was 26–31 October, but `lucos_eolas` records 25 October to 3 November. lucas42 asked to drop the collections from the weighting logic "without missing any of the current functionality".

Three findings shaped the decision:

- **The out-of-season penalty had no equivalent.** `/current-items` only says what *is* current. Nothing could express "this track is seasonal for something that is out of season right now". Dropping the `christmas` collection without a replacement would have put Christmas music into the July shuffle at full weight.
- **"About Christmas" is not the same as "a Christmas song".** Every track `about` Christmas is a Christmas song, but most Christmas songs are not `about` Christmas: *Fairytale of New York*, *The Power of Love*, or *Stay Another Day*, whose association is purely cultural. At migration time, 646 of the 688 `christmas` collection members had no `about` link to Christmas.
- **Multiplication over-rewarded overlapping signals.** In December, `/current-items` returns Christmas, December and Birth of Jesus together. A track that merely `mentions` Christmas and December (*Prettiest Eyes*) scored ×400 and outranked a real Christmas song at ×100.

## Decision

1. **A new track predicate, `associatedWith`**, in `lucos_media_metadata_api`. It means *associated with X, though not about X*, and it includes purely cultural associations. It is multi-valued, and its values are `lucos_eolas` URIs. `evokes` was rejected because it implies that something in the song's content causes the association, which excludes the cultural case. The predicate is not festival-specific. Festivals are what drove it, but it means the same for any eolas entity.

2. **Weightings treats `associatedWith` exactly like `about`.** That covers the in-season multiplier, the bypass of the recency penalty, and the out-of-season penalty. Both make the same seasonal claim; `associatedWith` just doesn't claim the song's content. One consequence is that changing a track's tag from one to the other has no effect on playback. `mentions` stays weaker: a lower in-season multiplier, and no out-of-season penalty, ever.

3. **`lucos_time` owns seasonality.** Weightings does no calendar arithmetic and has no knowledge of eolas's data shapes. `/current-items` carries:
   - **`seasonalFestivals`**: one entry per festival that `lucos_time` can place in time. Each entry has `uri`, `current`, and `seasonLengthDays`. `current` is computed in the same evaluation that produces `items`, so the two cannot disagree. `seasonLengthDays` is the number of distinct days in the union of the festival's defining day and all its periods. Christmas is 31 days (two periods, 1–15 and 16–31 December), not 32, because its defining day, 25 December, falls inside the second period and counts once.
   - **A festival absent from `seasonalFestivals` means its season is unknown**, so it is never penalised. That is what keeps Easter (no fixed date) and the Eurovision Song Contest (no dates yet) safe.
   - **`cluster`** on every entry in `items` (clause 6), and **`intensity`** on every entry in `items` (clause 7).

4. **The out-of-season penalty applies to every festival and scales with season length.** For each track, the claimed festivals are the entries in `seasonalFestivals` whose URI appears among its `about` or `associatedWith` values.
   - There is no penalty if the track claims no festival, or if **any** claimed festival is current. A track associated with both Christmas and Hallowe'en is not penalised for Christmas on 30 October.
   - Otherwise `weighting /= 100 ** (seasonLengthDays / 31)`, using **only the largest divisor** among the claimed festivals. Being out of season for two things is not suppressed twice.
   - The curve is anchored so that Christmas (31 days) keeps exactly the ÷100 the collection applied. Shorter seasons get gentler penalties: Hallowe'en (10 days) ÷4.42, Hanukkah (8) ÷3.28, New Year (3) ÷1.56, a one-day festival ÷1.16. The idea behind it: a long season means seasonality is a strong property of the track, while a one-day festival is a passing topical reference.

5. **The festival collections no longer affect weighting.** Collection membership was copied into `associatedWith` mechanically, by a SQL migration. Where a track was already `about` the festival, no copy was added. The comparison tool from [lucas42/lucos_media_weightings#332](https://github.com/lucas42/lucos_media_weightings/issues/332) was run in production before the logic change merged, and it found no gaps in any of the three collections. The `speech`, `fx`, `podcasts` and `karaoke` collections still zero a track's weighting. They are not festivals and this decision doesn't touch them.

6. **Overlapping current items compose by cluster: the `max` within a cluster, the product across clusters.** A blanket `max` was rejected because it would lose a genuine compounding: lucas42's example is a track about both a day of the week and a month, which should be played more on that day within that month. The cluster key comes from explicit links, not from comparing date spans:

   | Item | `cluster` |
   |---|---|
   | Festival with a defining-day month | that month's URI |
   | Festival with no month | its own URI |
   | HistoricalEvent reached through `commemorates` | the cluster of the festival that brought it in |
   | Month, DayOfWeek, and anything else | its own URI |

   So Christmas, December and Birth of Jesus count once, while Sunday and December still compound. Festivals in the same month share a cluster, so Christmas and Boxing Day don't compound with each other.

7. **Period intensity scales the in-season boost.** `FestivalPeriod` in `lucos_eolas` has an editorial `intensity` field from 0 to 1, defaulting to 1. A festival's intensity is the highest intensity among its current periods. If only its defining day matches, it is 1. A commemorated HistoricalEvent takes its festival's intensity, and every other item has 1. Weightings applies the item multiplier as `base ** intensity`, before taking the within-cluster `max`. It is an exponent rather than a product so that 0 means "no boost", not "never play". The Christmas build-up period is set to 0.5, which gives ×10, the same as the collection's flat December boost. Inferring intensity (for example, "the main period is the one containing the defining day") was rejected: it only yields a binary, and it ties an editorial choice to a calendar coincidence. **Intensity does not affect the out-of-season penalty.** Christmas is the only festival expected to use intensity. If others start to, this should be revisited as a new decision.

8. **The Eurovision Song Contest is a `lucos_eolas` `Festival`** (`festival/43`), with no defining day and no period, so it is never current and never penalised. The type was chosen for what the contest *is*: a recurring occurrence that nobody authors, which tracks are performed *at*, and "performed at" is a relation to an event. The ESC *broadcast* of a given year is a CreativeWork, and that layer can exist alongside the festival. An earlier argument for `Festival` ("`/current-items` already understands festivals") was rejected as reasoning from implementation cost. The conclusion is the same, but this is the reasoning on record.

9. **Weightings does not write a weighting it cannot compute correctly.** The Christmas penalty used to depend only on the date. It now depends on `lucos_time`. If the time API fails, the per-track webhook path raises and writes nothing, and the nightly `all-tracks` run aborts without writing anything. The stored weightings stay as they were until the next successful run.

10. **Production data changes are made by migrations** in the owning system's code (`lucos_media_metadata_api` SQL migrations, `lucos_eolas` Django data migrations), never by manual steps that a deployment depends on. Where a value has some nuance, lucas42 can refine it in the UI afterwards, but nothing waits on him to do so.

11. **The curated collections remain, for ad-hoc playback.** Weightings no longer reads them, and their deletion is on hold. The collections and the tags can now drift apart: a track added to the `christmas` collection gets no seasonal treatment unless it is also tagged. This is accepted for now.

## Consequences

### Positive

- **Seasonality is defined in one place.** Each system owns one piece: festival dates in eolas, calendar arithmetic in `lucos_time`, the weighting rule in weightings, and the per-track claim in the tags. Any festival in eolas gets the in-season boost and the length-scaled penalty without code changes.
- **Overlapping signals no longer stack up.** *Prettiest Eyes* in December drops from ×400 to ×20, below the Christmas songs. Christmas + December + Birth of Jesus counts once.
- **The system fails safe in three ways.** Unknown seasons are never penalised. An outage of `lucos_time` causes no writes rather than wrong ones. And `mentions` can never suppress a track, so "December, 1963" plays all year.
- **Christmas music keeps exactly the same behaviour out of season** (÷100), and Hallowe'en's dates now match the deliberate eolas dates.

### Negative

- **Intended behaviour changes.** In December, collection-only Christmas tracks go from ×10 to ×100, the same as `about` tracks have always had. The build-up period's intensity of 0.5 brings the first half of December back to ×10. Hallowe'en tracks go from ×50 to ×100 over a window four days wider, and they now get a ÷4.42 penalty out of season, where before they had none.
- **Weightings now depends on `lucos_time` at runtime.** While it is down, no weighting is updated. Stale weightings are preferred over wrong ones, but a long outage means weightings stop following the calendar: the in-season boost won't switch on or off until `lucos_time` recovers.
- **Festivals with no known day get the penalty of a whole-month season.** In eolas, a festival with a month but no day is current for the whole month, so its `seasonLengthDays` is 29–31 and its out-of-season penalty is close to Christmas's: ÷74–100. For Ramadan, which is genuinely month-long, that's intended. But four other festivals fall into this category only because their date moves within the month: American Thanksgiving, the Durham Miners' Gala, Holi and Raksha Bandhan, as reported live on 2026-12-20. A track `about` one of those would be all but silenced for eleven months, even though, as a passing reference, it should get the one-day ÷1.16. That doesn't currently affect any track. According to `lucos_arachne`, none of those four is the subject of a track, and the two that are referenced at all are only `mentions`. `associatedWith` doesn't yet appear in `lucos_arachne`, so I couldn't check it there; but the only bulk write of `associatedWith` was the copy of the three collections. This becomes live as soon as a track is tagged `about` or `associatedWith` one of these festivals; see Deferred work.
- **The collections can drift from the tags** (clause 11). Until the collections are deleted or generated automatically, the tags are the authoritative source for seasonality, and adding a track to a collection has no effect on weighting.
- **The penalty curve is a judgement call, not a derivation.** `100 ** (days/31)` was chosen so that Christmas comes out exactly as before, and it covers only a handful of real season lengths. It's a simple rule that works, not a model of how people listen.
- **None of this can be tested end to end in development.** Development weightings can't reach any media API ([lucas42/lucos_media_weightings#267](https://github.com/lucas42/lucos_media_weightings/issues/267), open). The verification was the production comparison-tool run before merge, plus the unit tests.

## Alternatives considered

- **Inherit the association from the album.** Rejected on the data. Albums carry no tags, `album` is single-valued, and the album a track is filed under depends on which release was ripped. *The Power of Love* is filed under a Trevor Horn compilation, not the Christmas album its file path came from.
- **Re-derive associations from lyrics or listening, rather than copying collection membership.** Rejected. The judgement was already encoded in the curated membership, and re-deriving it is exactly where it would be lost.
- **A blanket `max` instead of a product.** Rejected (clause 6), because it would remove the day-of-week-within-month bonus.
- **Clusters by temporal containment** ("Christmas falls within December"). Rejected in favour of explicit links. lucas42 judged containment imperfect, there were no real partial-overlap cases to justify its complexity, and explicit links can be explained from what the eolas admin shows.
- **Infer build-up versus main period** from which period contains the defining day. Rejected (clause 7).
- **Penalise only Christmas, or penalise every festival equally.** Rejected. lucas42 asked for the penalty to apply to every festival but to scale with season length: "it isn't currently the lead-up to Christmas" should count for far more than "today isn't St. Swithin’s Day".
- **Penalise festivals that aren't current**, rather than festivals with a known season that has passed. Rejected: Easter would have been suppressed permanently, because `lucos_time` can never report it as current.
- **ESC as an "all of May" festival period.** lucas42 rejected this: Eurovision music should be boosted on the contest's actual few days, not for a month.

## Deferred work

- [lucas42/lucos_time#451](https://github.com/lucas42/lucos_time/issues/451): currency for festivals with no fixed date. Easter needs a computed date, and the Eurovision Song Contest needs a stored date for each year. Until that's done, both get neither the boost nor the penalty.
- [lucas42/lucos_media_metadata_api#365](https://github.com/lucas42/lucos_media_metadata_api/issues/365): deleting the three festival collections. On hold behind [lucas42/lucos_media_metadata_api#371](https://github.com/lucas42/lucos_media_metadata_api/issues/371) (collections defined by the metadata their tracks match), which would end the drift in clause 11.
- [lucas42/lucos_time#459](https://github.com/lucas42/lucos_time/issues/459): festivals whose day moves within a month get a whole-month season length, and so a near-Christmas out-of-season penalty (see Negative consequences).
