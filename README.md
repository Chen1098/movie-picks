# Movie Picks

Given a year, this program asks [TMDB](https://www.themoviedb.org/documentation/api) for
that year's movies and writes:

1. `top_movies_<year>.csv` – the 10 best movies of the year, in three sort orders.
2. `similar_movies_<year>.csv` – 3 similar movies for each of those 10 (30 rows), with the
   evidence behind every pick.
3. `run_manifest_<year>.json` – the parameters, API usage and timings of the run.

Real output for 2024 is in [`sample_output/`](sample_output), so you can see the result
without running anything.

## How to run it

Requires Python 3.10+ (developed on 3.12) and one dependency, `requests`.

```
pip install -r requirements.txt
cp .env.example .env            # then paste your TMDB v3 API key into .env
python -m movie_picks 2024      # writes to ./output
```

The key can also be supplied as the `TMDB_API_KEY` environment variable.
`python -m movie_picks --help` lists the options (`--output-dir`, `--top-n`,
`--similar-per-movie`, `--max-per-franchise`, `--no-cache`, `--refresh`).

Tests use an in-memory fake of TMDB, so they need neither a key nor a network:

```
python -m unittest discover -s tests -t .      # 76 tests, well under a second
```

## What "best" means

**Bayesian (shrunken) rating**, the approach IMDb uses for its Top 250:

```
score = v/(v+m) * R  +  m/(v+m) * C
```

`R` is the movie's average rating, `v` its vote count, `C` the mean rating of the year's
pool and `m` the prior weight in votes. A movie with few votes is pulled toward the
average; a movie with many votes keeps its own rating.

Sorting by raw rating is not an option. This is what it returns
(`python -m eval.best_comparison 2024`):

| # | Highest raw rating (2024) | rating | votes | This program | rating | votes |
|---|---|---|---|---|---|---|
| 1 | Top 10 staTues tHat CriEd bloOd | 10.0 | 1 | The Wild Robot | 8.3 | 6,910 |
| 2 | Another Day | 10.0 | 1 | Dune: Part Two | 8.1 | 9,104 |
| 3 | Il furto di smash | 10.0 | 1 | Flow | 8.0 | 3,211 |

How movies with very few votes are handled, in three layers:

- **Eligibility:** fewer than 50 votes means not eligible. If a year has fewer than 10
  eligible movies (1920, for example), its 10 most-voted movies are used instead.
- **Shrinkage:** `m` is the 75th percentile of the pool's vote counts, so it adapts to the
  year (about 1,500 votes for 2024, 600 for 1994). It never goes below 300, because an
  average of a few dozen votes is unreliable in any year.
- **Feature films only:** runtime of at least 40 minutes (the Academy's definition).
  Without this, Pixar shorts enter the list.

The pool is the year's 300 most-voted movies (15 requests). The run then *checks* that
this cut-off did not change the answer: a movie outside the pool has at most as many votes
as the pool's last entry, so its best possible score (a perfect 10) is known. If that
bound is below the 10th pick's score, the top 10 is exact. The manifest records it as
`pool_limit_cannot_change_result`.

## The first CSV: three sort orders in one file

**Layout: "long" format.** The 10 movies appear three times, 30 rows in all. The
`sort_order` column says which ordering a row belongs to and `position` its place in it.

| sort_order | position | title | sorted_by_value | vote_count | … |
|---|---|---|---|---|---|
| votes_desc | 1 | Deadpool & Wolverine | 9922 | 9922 | |
| title | 8 | The Count of Monte Cristo | the count of monte cristo | 2208 | |
| title_ignoring_article | 1 | The Count of Monte Cristo | count of monte cristo | 2208 | |

Why this layout: one header and one schema, so the file opens cleanly in Excel (filter on
`sort_order`), pandas or SQL. Three side-by-side blocks or blank-line-separated tables look
fine to a person but break every parser. A fourth sort order would add rows, not columns.
`sorted_by_value` shows the exact value each row was sorted on, so the article-stripping
can be verified by eye.

Details of the orders:

- **votes_desc** – I read "sort by votes" as the *number* of votes, highest first. The
  rating is in the file too, in case the average was meant.
- **title** – the full title. Comparison ignores case and accents, so "Élite" sorts under E.
- **title_ignoring_article** – same, after removing one leading article.

**Articles are data, not code.** They live in
[`movie_picks/data/articles.json`](movie_picks/data/articles.json), keyed by language.
Adding "An", or Spanish articles, is a one-line edit to that file (English, French,
Spanish, German, Italian and Portuguese are already there). Three rules worth knowing:

- An article must be a whole word: "A.I." and "Anchorman" are untouched, and a title that
  is only an article ("A") is kept.
- Elided articles work: `l'` strips "L'Avventura" to "Avventura".
- Foreign articles apply only to untranslated titles. Titles are requested in English, so
  English articles always apply; the original language's articles apply only when TMDB
  kept the original title. "La Haine" (French, untranslated) sorts under H, while
  "La La Land" (an English title) and "Die Hard" are left alone.

## What "similar" means

TMDB's `/similar` and `/recommendations` endpoints are never called (a test asserts it).

**The measure.** A movie's attributes (each keyword, genre, director, top-5 cast member
and production company) form its fingerprint. Each attribute has a weight:

```
weight = rarity of the attribute (IDF)  x  trust in that type of attribute
similarity(source, candidate) =
    weight of the source's attributes the candidate also has
    ---------------------------------------------------------
    weight of all of the source's attributes
```

- **Rarity** is inverse document frequency, `log(N / movies with the attribute)`. Sharing
  the keyword "giant worm" (a handful of movies) counts for far more than sharing the genre
  "Drama" (thousands). One rule covers all five attribute types, so there is no separate
  formula per type. It also handles studios without special cases: a shared major
  distributor means almost nothing, a shared Pixar or Studio Ghibli means a lot.
- **Trust** is five numbers in `config.py`: keywords 1.0, genres 2.0, director 0.5,
  cast 0.5, companies 0.25. What a movie is about says more than who made it; genres are
  doubled because they are curated and always present, but rarity already keeps them small.
- The score is between 0 and 1 and splits exactly into one contribution per type. Those
  contributions are columns in the CSV.

Why this and not something heavier (embeddings, collaborative filtering): every score can
be explained from the CSV row alone, it needs no training data, and it costs no extra
requests.

**Finding candidates.** TMDB has about a million movies and reading one movie's keywords
costs a request, so comparing against everything is impossible. Two stages instead:

1. *Search.* For every attribute of the source movie, one `/discover/movie` search for
   other movies that have it (plus one for its genre combination as a safety net). TMDB
   filters on its side. Each search also returns the total match count, which is exactly
   the document frequency the rarity weights need, so IDF costs no extra requests.
2. *Shortlist, then profile.* The few hundred candidates are scored with the same formula
   using only what the searches revealed. That is a lower bound of the true score. Only
   the top 60 per source get a detail request (keywords, cast, crew), and are then scored
   exactly.

Candidates must have at least 200 votes and be feature length. They may come from any
year.

**Choosing the 3.** Best score first, with three rules:

- **At most one movie per franchise** (`--max-per-franchise`, default 1). Otherwise the
  three movies most similar to *Dune: Part Two* are three Dune films: correct but
  uninformative. One sequel is kept, because leaving it out would look like a miss; the
  other two slots go to films the measure had to find. The `same_franchise` column flags it.
- A top-10 movie is never recommended as "similar".
- No movie is recommended twice, so the file holds 30 distinct movies.

**The second CSV** has one row per pick: source, similar movie, `similarity_score`, a
`confidence` label, the five `*_contribution` columns (they sum to the score), the shared
keywords/genres/people/companies, and a `why` column in plain words, for example:

> `same franchise (Dune Collection); keywords: sand dune, giant creature, messiah; genres: Science Fiction, Adventure; cast: Rebecca Ferguson, Timothée Chalamet`

`confidence` is `high` (score of 0.30 or more), `medium` (0.15 or more) or `low`. Three
movies are always returned, so when the evidence is thin the file says so instead of
presenting a weak match as a strong one. In the 2024 sample 8 picks are high, 16 medium
and 6 low.

**Keyword clean-up.** TMDB has a block of "tone" tags (sincere, approving, wistful…). They
are sparsely applied, so IDF sees them as rare and they dominated matches: *Finch* was
paired with *The Drop* for being "unassuming". These, and production tags like "sequel",
are listed in [`ignored_keywords.json`](movie_picks/data/ignored_keywords.json), another
data file.

### Does it work? A check against a known answer

"Similar" has no ground truth, with one exception: a movie's sequels are similar to it by
any definition. `python -m eval.sequel_benchmark` takes 63 popular franchise movies from
six years, switches the franchise cap off, and asks whether a sibling is ranked in the top 3.

| Variant | Sibling in top 3 | Mean reciprocal rank |
|---|---|---|
| **As shipped** | **95%** | **0.92** |
| All five types trusted equally | 94% | 0.94 |
| Without keywords | 94% | 0.92 |
| Without genres | 90% | 0.89 |
| Without director | 94% | 0.91 |
| Without cast | 89% | 0.84 |
| Without companies | 94% | 0.91 |
| Keywords only | 75% | 0.70 |
| Genres only | 27% | 0.22 |

What I take from it: every attribute type contributes, and no single type is enough.
The differences between the top rows are one or two movies out of 63, so they do not
rank the variants. The benchmark also rewards cast, director and studio by construction,
since sequels share all three. On non-franchise films, trusting people and studios as
much as content gave visibly worse picks: for *The Count of Monte Cristo* (2024) it
returned unrelated comedies by the same directors. So the benchmark is used as a check
and an ablation, not as a target to optimise.

Production companies were added last, and measured the same way: the "without companies"
row is the version before. Beyond the benchmark, the picks for four years (120 movies)
were compared before and after. *Cruella* gained *101 Dalmatians*, *Poor Things* gained
two other Yorgos Lanthimos films, *John Wick: Chapter 4* gained *Ballerina*. A weight of
0.5 brought the same-directors' comedies back for *Monte Cristo*, hence 0.25.

## Code organisation

```
movie_picks/
  cli.py            arguments, wiring, console summary
  bootstrap.py      builds the object graph from Settings
  config.py         every tunable in one frozen dataclass; API key loading
  models.py         Movie, MovieProfile (the only code that reads TMDB JSON)
  pipeline.py       the use case: year -> best -> similar
  ranking.py        RankingStrategy, BayesianRating, eligibility
  titles.py         article stripping, sort orders
  output.py         CSV and manifest writers
  tmdb/             client.py (HTTP, retries, rate limit), cache.py, api.py (endpoints)
  similarity/       features.py, rarity.py, scoring.py, recall.py, recommender.py, service.py
  data/             articles.json, ignored_keywords.json
eval/               sequel_benchmark.py, best_comparison.py (not used by the app)
tests/              76 unit and end-to-end tests against a fake TMDB
```

Dependencies point one way: `cli → pipeline → ranking / similarity → tmdb.api → tmdb.client`.
Only `client.py` does network I/O and only `output.py` writes files.

| To change… | Edit |
|---|---|
| Add an article or a language | `data/articles.json` |
| Ignore a noisy keyword | `data/ignored_keywords.json` |
| Add a sort order | one `SortOrder` entry in `titles.py` |
| Change the definition of "best" | a new class with a `rank()` method in `ranking.py` |
| Add a similarity attribute (e.g. original language) | one line in `similarity/features.py`, one weight in `config.py`; search, scoring, CSV columns and the `why` text follow. Production companies were added this way |
| Any threshold or weight | `config.py` |

## Performance

Measured on my laptop for 2024:

| Run | Requests sent | Time |
|---|---|---|
| Cold (empty cache) | 762 | 21 s |
| Warm (cached) | 0 | 0.6 s |

- **Concurrency:** 16 worker threads over one pooled HTTPS session. Each stage is batched
  across all 10 movies, so the run is four bursts of requests (year pool, source
  profiles, searches, candidate profiles) rather than 10 sequential rounds.
- **Rate limiting:** a shared limiter holds all threads to 40 requests/s, under TMDB's
  limit of about 50. The cold run is therefore bounded by the limit, not by the code:
  762 requests at 40/s is 19 s. HTTP 429 and 5xx are retried with backoff.
- **Fewer requests:** `append_to_response` fetches keywords and credits with the movie in
  one call; the shortlist step avoids profiling about 80% of candidates; document
  frequencies are a by-product of the searches.
- **Cache:** responses are stored in one SQLite file for 24 hours. The API key is never
  part of a cache key, a log line or an error message.

## Assumptions and trade-offs

- **Titles are English** (`en-US`), so some foreign films appear under translated titles.
- **"Year" is TMDB's primary release year.**
- **Asymmetric similarity.** The score measures how much of the *source* the candidate
  covers, not the reverse. This means only source attributes need rarity weights, all of
  which are exact. The cost: a candidate with a very long keyword list has more chances
  to match.
- **Search depth.** Each attribute search reads only the first page (20 most-voted
  matches). Rare attributes have fewer than 20 matches, so they are complete; for common
  ones, less-voted matches can be missed. Those carry little weight anyway.
- **Director counts** come from `with_crew`, which matches any crew role, so a
  director-producer looks slightly more common than they are.
- **Keyword quality is TMDB's.** A movie with few or very unusual keywords gets weak
  matches (the picks for *I'm Still Here* score 0.08). These rows are labelled
  `confidence: low` in the CSV rather than hidden.
- **The confidence thresholds (0.30, 0.15) are judgement calls**, set by reading the
  output of several years. They are settings, not constants.
- **Franchises are TMDB collections.** The one-per-franchise rule only sees what TMDB
  groups into a collection. For *Guardians of the Galaxy Vol. 3* (2023) the picks include
  both *Vol. 2* and *The Guardians of the Galaxy Holiday Special*, because the special is
  not in the collection.
- **Quality is not part of similarity.** A similar movie can be a poor one; the candidate
  vote floor only keeps out obscure titles.
- **The ignored-keyword list is hand-curated** and certainly incomplete.
- **Tried and dropped:** co-occurrence in TMDB user lists as a "people who liked X"
  signal. For *Dune*, the first 20 of 1,659 lists were mostly personal "Watched" lists and
  the top co-occurring titles were simply recent releases. Cleaning that would take
  hundreds of requests per movie.
- **Tried and dropped:** preferring the more widely seen movie when two scores are within
  5% of each other. Over 40 source movies it changed 12 picks, about as many for the
  worse as for the better, and it mixes popularity into a measure that is meant to be
  about similarity only.

## What I would improve with more time

- A symmetric variant of the score with a length penalty, compared on the benchmark.
- A second, less biased benchmark (for example, human-curated "if you liked X" lists).
- Async I/O (`httpx`) instead of threads, and conditional requests (ETags) for the cache.
- Structured logging and a `--verbose` flag; the run is quiet apart from the summary.
- Package it (`pyproject.toml`, console script) and add CI with a type checker.
- Recorded real TMDB responses as test fixtures, in addition to the hand-written fake.

## What I used AI for

I used Claude Code (Anthropic's coding agent) throughout. It wrote the code, the tests
and the first draft of this README under my direction, and ran the experiments. The
design was worked out in conversation with it: I questioned its first proposal as too
generic, asked how candidates would be found without downloading TMDB, and challenged
whether the one-per-franchise rule was what the brief wanted. Several of its own ideas
were dropped after measuring them (user-list co-occurrence, per-type scores with
hand-set weights, fitting weights on sequel data).
