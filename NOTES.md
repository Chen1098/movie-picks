# Notes

Extra detail that did not fit in the README.

## How "best" handles votes

- `m` is computed per year, because a 1950 movie has far fewer votes than a 2024 one. A
  fixed number would be too strict for old years or too loose for new ones.
- `m` is never less than 300. In early years every movie has few votes, the 75th
  percentile can be a few dozen, and a movie with a dozen votes could then top the list.
- A movie with exactly `m` votes is scored halfway between its own rating and `C`. For
  2024 (`m` about 1,500, `C` about 6.64) a movie rated 10.0 by 10 voters scores 6.67.
  *Deadpool & Wolverine*, with 9,922 votes, keeps 87% of its own rating.
- Some early years (1920, for example) do not have 10 movies with 50 votes. For those
  the program takes the 10 most-voted.

## The 300-movie pool

`C` and `m` are computed from the year's 300 most-voted movies, so the number is part of
the definition of "best" and not only a speed limit. With 600 movies `m` for 2024 falls
from about 1,500 to about 630, and *Look Back* enters the top 10 in place of *Furiosa*.

The program checks that the cut-off itself hides nothing. A movie outside the 300 has
fewer votes than the 300th, so the program works out the highest score it could reach,
with the same `C` and `m`, if it were rated a perfect 10. If that is below the 10th place
score, no movie was left out that would have made the list. The manifest records the
result as `no_outsider_can_outscore_the_list`. For 2024 the 300th movie has about 260
votes.

## Other assumptions

- "Year" means TMDB's primary release year.
- The franchise rule uses TMDB collections. *The Guardians of the Galaxy Holiday Special*
  is not in the Guardians collection, so it can appear next to *Vol. 2*. For 2024,
  *Bumblebee* and *Rise of the Beasts* are in no collection, so *Transformers One* gets
  three Transformers films.
- Movies shorter than 40 minutes are left out, both from the top 10 and as candidates.
  Without this, short films make the list.
- "Sort by votes" is read as the number of votes. The average rating is in the file as
  well.
- An article must be a whole word, so "A.I." and "Anchorman" are left alone.
- Titles are requested in English, so some foreign films appear under a translated
  title, and English articles always apply. Articles of another
  language apply only when the title is in that language. "La Haine" sorts under H, and
  "Die Hard" is not treated as starting with a German article.

## Finding candidates

For each attribute of the source movie, the program runs one `/discover/movie` search
for other movies that have it. One more search per movie asks for movies with all of
its genres (two pages), as a safety net. This gives a few hundred candidates per movie. Each
search also returns how many movies have that attribute in total. That count is the
rarity figure, so it costs no extra requests. A candidate needs at least 200 votes and
40 minutes of runtime, and can be from any year.

Each attribute search reads only the first page, the 20 most-voted matches. Rare attributes have
fewer matches than that. For common ones some matches are missed, but common attributes
carry little weight.

## Ignored keywords

TMDB has a group of tone keywords such as "sincere", "approving" and "wistful". Few
movies carry them, so they look rare and scored high. *Finch* was matched with *The Drop*
because both were tagged "unassuming". These keywords are listed in
[`movie_picks/data/ignored_keywords.json`](movie_picks/data/ignored_keywords.json),
together with production tags such as "sequel" and "duringcreditsstinger". The list is
written by hand and is not complete.

## Adding production companies

This was the last change. I compared the picks for 2019, 2021, 2023 and 2024 before and
after, 120 picks in total.

- *Cruella* gained *101 Dalmatians*.
- *Poor Things* gained two other Yorgos Lanthimos films.
- *John Wick: Chapter 4* gained *Ballerina*.

I first tried a weight of 0.5. That brought the same-director comedies back for *The
Count of Monte Cristo*, so I lowered it to 0.25. One same-director film still remains as
the third pick for 2024.

## Tried and dropped

- **TMDB user lists.** The idea was that movies appearing in the same lists are similar.
  *Dune* is in 1,659 lists. The first 20 were mostly personal "watched" lists, and the
  movies that appeared with it most often were other recent releases.
- **A separate score per kind of attribute, combined with fixed weights.** Keyword
  overlap scores came out very small, so director and genre decided most results.
  *Cruella* was matched with other films by its director.
- **Fitting the weights on sequels.** See the sequel benchmark below.
- **Preferring the better-known movie when two scores are within 5%.** Across 40 source
  movies this changed 12 picks. About as many got worse as got better.

## Known weak spots

- The score is a share of the source movie's own attributes. A movie with many rare
  keywords that no other movie shares gets low scores. *I'm Still Here* (2024) has 37
  keywords and its best pick shares three, so its picks score 0.08. They are marked
  `low`.
- *Elemental* (2023) is matched with a direct-to-video Scooby-Doo film. The score is
  0.24, close behind *Luca*.
- Director counts come from TMDB's `with_crew` filter, which matches any crew role. A
  director who also produces looks more common than they are, and gets a lower weight.
- The confidence thresholds (0.30 and 0.15) were set by reading the output for several
  years.

## The sequel benchmark

`python -m eval.sequel_benchmark` takes the 20 most-voted movies of six years (1999,
2004, 2008, 2012, 2016, 2019) and keeps the 63 that belong to a franchise. For each one
it turns the franchise rule off and looks at where the first sequel or prequel lands in
the ranking.

| Variant | Sequel in top 3 | Mean reciprocal rank |
|---|---|---|
| As shipped | 94% | 0.91 |
| All five kinds weighted equally | 92% | 0.92 |
| Without keywords | 94% | 0.92 |
| Without genres | 90% | 0.89 |
| Without director | 92% | 0.89 |
| Without cast | 87% | 0.82 |
| Without companies | 92% | 0.89 |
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
2 of 120 are.

The program only considers candidates with at least 200 votes, and `/similar` has no
such floor. To make the comparison fair I also graded `/similar` after applying the same
floor. It still scores 2 of 120. `/similar` is a weak opponent, so the script also grades
a popularity baseline: for each movie, the 3 most-voted movies that have all of its
genres. That scores 18 of 120 (15%), half of what the program reaches.

TMDB does not have 40 recommendations for every movie. The shortest list among the 40
source movies has 9, which makes those movies harder to hit.

The script repeats the measurement with other settings:

| Setting | In TMDB's top 40 | Source movies with a hit |
|---|---|---|
| As shipped | 36 of 120 (30%) | 25 of 40 |
| All kinds weighted equally | 36 (30%) | 25 |
| Franchise rule off | 42 (35%) | 25 |
| Without keywords | 26 (22%) | 20 |
| Without genres | 34 (28%) | 24 |
| Without director | 37 (31%) | 25 |
| Without cast | 35 (29%) | 24 |
| Without companies | 35 (29%) | 25 |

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

## Where the requests go

For 2024: 15 requests list the year's 300 movies, 10 fetch the top 10, about 260 are
attribute searches and about 340 fetch candidate details. A single request answers in
about 20 ms. TMDB allows roughly 50 per second per client, and the program sends 48.

- Requests go out on 16 threads, in batches that cover all 10 movies at once.
- A request that appears twice in a batch is sent once. About 30 searches per run
  overlap, because movies of one year share genres and keywords.
- Keywords and credits come with the movie details in one request
  (`append_to_response`).
- 429 and 5xx responses are retried with a growing delay.

| Candidates per movie (send rate) | First run | Effect |
|---|---|---|
| 60 (40 per second) | 20 s | reference |
| 40 (48 per second) | 14 s | agreement unchanged, 1 of 120 picks differs, sequel check loses 1 of 63 |
| 30 | not timed | 6 of 120 picks differ |
| 20 | not timed | 10 of 120 picks differ |
