# Notes

Extra detail that did not fit in the README.

## The sequel benchmark

`python -m eval.sequel_benchmark` takes the 20 most-voted movies of six years (1999,
2004, 2008, 2012, 2016, 2019) and keeps the 63 that belong to a franchise. For each one
it turns the franchise rule off and looks at where the first sequel or prequel lands in
the ranking.

| Variant | Sequel in top 3 | Mean reciprocal rank |
|---|---|---|
| As shipped | 95% | 0.92 |
| All five kinds weighted equally | 94% | 0.94 |
| Without keywords | 94% | 0.92 |
| Without genres | 90% | 0.89 |
| Without director | 94% | 0.91 |
| Without cast | 89% | 0.84 |
| Without companies | 94% | 0.91 |
| Keywords only | 75% | 0.70 |
| Genres only | 27% | 0.22 |

Every kind of attribute helps a little and none is enough alone. The top rows differ by
one or two movies out of 63, so the benchmark cannot tell them apart.

I did not use the benchmark to choose the weights. Sequels share cast, director and
studio, so tuning on them would push those weights up. On movies without sequels that
gives worse picks. With equal weights, *The Count of Monte Cristo* (2024) is matched with
comedies by the same two directors.

## Agreement with TMDB's recommendations

`python -m eval.tmdb_agreement` runs the program for 2019, 2021, 2023 and 2024 and then
asks TMDB for its own two lists for each of the 40 top movies. 36 of the program's 120
picks (30%) are in TMDB's top 40 recommendations. Of the top 3 from TMDB's `/similar`,
1 of 120 is.

The program only considers candidates with at least 200 votes, and `/similar` has no
such floor. To make the comparison fair I also graded `/similar` after applying the same
floor. It still scores 1 of 120.

The script repeats the measurement with other settings:

| Setting | In TMDB's top 40 | Source movies with a hit |
|---|---|---|
| As shipped | 36 of 120 (30%) | 25 of 40 |
| All kinds weighted equally | 36 (30%) | 25 |
| Franchise rule off | 42 (35%) | 25 |
| Without keywords | 26 (22%) | 20 |
| Without genres | 34 (28%) | 24 |
| Without director | 38 (32%) | 26 |
| Without cast | 35 (29%) | 24 |
| Without companies | 36 (30%) | 26 |

What this shows:

- Keywords carry the result. Removing them costs 10 picks. Removing any other kind moves
  the number by two picks at most, which is within noise for 40 movies.
- The weights hardly matter here. Equal weights give the same 30%.
- The franchise rule costs 6 picks. TMDB recommends several sequels for a franchise
  movie, and the program allows only one. I kept the rule, because three sequels tell the
  reader nothing new.

I did not tune anything to raise the 30%. TMDB's list rewards popular movies and
sequels, so pushing agreement higher would make the picks more popular and no more
similar.

## Adding production companies

This was the last change. I compared the picks for 2019, 2021, 2023 and 2024 before and
after, 120 movies in total.

- *Cruella* gained *101 Dalmatians*.
- *Poor Things* gained two other Yorgos Lanthimos films.
- *John Wick: Chapter 4* gained *Ballerina*.

I first tried a weight of 0.5. That brought the same-director comedies back for *The
Count of Monte Cristo*, so I lowered it to 0.25.

## Ignored keywords

TMDB has a group of tone keywords such as "sincere", "approving" and "wistful". Few
movies carry them, so they look rare and scored high. *Finch* was matched with *The Drop*
because both were tagged "unassuming". These keywords are listed in
[`movie_picks/data/ignored_keywords.json`](movie_picks/data/ignored_keywords.json),
together with production tags such as "sequel" and "duringcreditsstinger". The list is
written by hand and is not complete.

## Tried and dropped

- **TMDB user lists.** The idea was that movies appearing in the same lists are similar.
  *Dune* is in 1,659 lists. The first 20 were mostly personal "watched" lists, and the
  movies that appeared with it most often were other recent releases.
- **A separate score per kind of attribute, combined with fixed weights.** Keyword
  overlap scores came out very small, so director and genre decided most results.
  *Cruella* was matched with other films by its director.
- **Fitting the weights on sequels.** See the benchmark section above.
- **Preferring the better-known movie when two scores are within 5%.** Across 40 source
  movies this changed 12 picks. About as many got worse as got better.

## Known weak spots

- *Elemental* (2023) is matched with a direct-to-video Scooby-Doo film. The score is
  0.24, close behind *Luca*.
- Director counts come from TMDB's `with_crew` filter, which matches any crew role. A
  director who also produces looks more common than they are, and gets a lower weight.
- The confidence thresholds (0.30 and 0.15) were set by reading the output for several
  years.
