# Movie Picks

Give it a year. It asks [TMDB](https://www.themoviedb.org/documentation/api) for that
year's movies and writes two CSV files:

- `top_movies_<year>.csv` has the 10 best movies, listed in three sort orders.
- `similar_movies_<year>.csv` has 3 similar movies for each of the 10, with the reasons.

It also writes `run_manifest_<year>.json`, which records the settings and request counts
of the run. Output for 2024 is in [`sample_output/`](sample_output).

## How to run it

You need Python 3.10 or newer. The only dependency is `requests`.

```
pip install -r requirements.txt
cp .env.example .env          # then put your TMDB v3 API key in .env
python -m movie_picks 2024    # writes to ./output
```

The key can also be set as the `TMDB_API_KEY` environment variable.
`python -m movie_picks --help` lists the options.

To run the tests:

```
python -m unittest discover -s tests -t .
```

There are 76. They replace the HTTP layer with an in-memory catalogue, so the results
are the same on every run and no API key is needed. The checks against the live API are
separate scripts in `eval/`, described under "Checking it" below.

## What "best" means

I rank by a weighted rating. It is the formula IMDb uses for its Top 250:

```
score = v/(v+m) * R  +  m/(v+m) * C
```

`R` is the movie's average rating and `v` is its number of votes. `C` is the average
rating across the year's movies. `m` is how many votes it takes before I trust a movie's
own rating over the average. A movie with few votes ends up close to `C`. A movie with
many votes keeps its own rating.

I did not sort by raw rating because for 2024 that gives three movies rated 10.0 by one
voter each.

Movies with few votes are handled in three ways:

- A movie with fewer than 50 votes is not considered. Some early years (1920, for
  example) do not have 10 movies above that line. For those I take the 10 most-voted.
- `m` is the 75th percentile of vote counts among the year's 300 most-voted movies, and
  never less than 300. For 2024 it is about 1,500.
- Movies shorter than 40 minutes are left out. Without this, short films make the list.

I only look at the year's 300 most-voted movies. The program checks that this is enough.
A movie outside the 300 has fewer votes than the 300th, so I can work out the highest
score it could reach if it were rated a perfect 10. If that is below the 10th place
score, looking at more movies would not change the top 10. The manifest records the
result of this check.

## The first CSV

The file has 30 rows: the 10 movies, three times. The `sort_order` column says which
ordering a row belongs to, and `position` is its place in that ordering.

| sort_order | position | title | sorted_by_value | vote_count |
|---|---|---|---|---|
| votes_desc | 1 | Deadpool & Wolverine | 9922 | 9922 |
| title | 8 | The Count of Monte Cristo | the count of monte cristo | 2208 |
| title_ignoring_article | 1 | The Count of Monte Cristo | count of monte cristo | 2208 |

I chose one table over three blocks side by side. With a single header row, the file
can be filtered in Excel or loaded with pandas or SQL as it is. `sorted_by_value` shows
the value each row was sorted on, so you can see what the article removal did.

The three orders:

- `votes_desc` sorts by number of votes. I read "votes" as the count. The average rating
  is in the file as well.
- `title` sorts by the full title, ignoring case and accents.
- `title_ignoring_article` does the same after removing one leading article.

The articles are in [`movie_picks/data/articles.json`](movie_picks/data/articles.json),
grouped by language. Adding "An", or a new language, is an edit to that file. No code
changes. English, French, Spanish, German, Italian and Portuguese are there now.

Two details about articles:

- An article has to be a whole word, so "A.I." and "Anchorman" are left alone.
- Titles are requested in English, so English articles always apply. Articles of another
  language apply only when the title is still in that language. "La Haine" sorts under H.
  "Die Hard" is not treated as starting with a German article.

## What "similar" means

The program does not call TMDB's `/similar` or `/recommendations`. A test checks this.

I compare movies on five kinds of attributes: keywords, genres, director, the five lead
actors and production companies. Shared attributes do not all count the same. Sharing
the keyword "giant worm" says a lot, because very few movies have it. Sharing the genre
"Drama" says little. So each attribute is weighted by how rare it is. This is inverse
document frequency, the same idea text search uses.

Each kind of attribute also has a fixed weight: keywords 1, genres 2, director 0.5, cast
0.5, companies 0.25. I set these by judgement. What a movie is about should count for
more than who made it. They are in `config.py`.

```
similarity = weight of the source movie's attributes that the candidate also has
             ------------------------------------------------------------------
             weight of all of the source movie's attributes
```

The score runs from 0 to 1. I chose this measure because every score can be explained
from its row in the CSV. The row shows which keywords, people and companies matched and
how much each kind added.

### Finding candidates

Reading one movie's keywords costs one request, so I cannot compare against all of TMDB.
For each attribute of the source movie, the program runs one `/discover/movie` search for
other movies that have it. This gives a few hundred candidates per movie. Each search
also returns how many movies have that attribute in total, and that count is the rarity
figure, so it costs no extra requests. The program then fetches full details for the 60
most promising candidates and scores those.

A candidate needs at least 200 votes and 40 minutes of runtime. It can be from any year.

### Picking the three

The three highest scores win, with two rules:

- At most one movie from the same franchise. Otherwise the three movies most similar to
  *Dune: Part Two* are three Dune films. `--max-per-franchise` changes the limit.
- A movie already in the top 10 is not used, and no movie is used twice. The file always
  has 30 different movies.

### The second CSV

Each row has the source movie, the similar movie, the score, how much each kind of
attribute contributed (these add up to the score), the shared items, and a `why` column:

> `same franchise (Dune Collection); keywords: sand dune, giant creature, messiah; genres: Science Fiction, Adventure; cast: Rebecca Ferguson, Timothée Chalamet; director: Denis Villeneuve; companies: Legendary Pictures`

There is also a `confidence` column: `high` for a score of 0.30 or more, `medium` for
0.15 or more, `low` below that. The program always returns three movies, even when the
best matches are weak. This column marks those cases.

### Checking it

There is no correct answer for "similar", so I checked the results in two ways. Both
run against the live API.

**Sequels.** A movie's sequels should rank near the top by any definition.
`python -m eval.sequel_benchmark` takes 63 franchise movies, turns the franchise rule
off, and checks whether a sequel or prequel lands in the top 3. It does for 95% of them.

**TMDB's own recommendations.** The program never calls `/recommendations` or `/similar`
to produce its output. `python -m eval.tmdb_agreement` calls them afterwards, only to
grade the finished picks. `/recommendations` is based on what TMDB users do, so I used
its top 40 as the reference. For the top 10 movies of 2019, 2021, 2023 and 2024:

| | Found in TMDB's top 40 recommendations |
|---|---|
| This program's 3 picks | 36 of 120 (30%) |
| The top 3 of TMDB's `/similar` | 1 of 120 (1%) |

25 of the 40 source movies have at least one pick that TMDB also recommends. I would
not expect full agreement, because TMDB's list reflects viewing habits and mine reflects
content. The second row is there for scale: it is what TMDB's own content-based list
scores on the same test. It stays at 1 of 120 when given the same 200-vote floor as my
candidates. I did not tune anything to raise the 30%. [NOTES.md](NOTES.md) explains why.

[NOTES.md](NOTES.md) has the full sequel table, including what happens when each kind of
attribute is removed.

## Code layout

```
movie_picks/
  cli.py          arguments and console output
  bootstrap.py    builds the objects from Settings
  config.py       all settings in one place; loads the API key
  models.py       Movie and MovieProfile; the only code that reads TMDB JSON
  pipeline.py     year -> best movies -> similar movies
  ranking.py      the "best" score
  titles.py       article removal and the sort orders
  output.py       CSV and manifest writers
  tmdb/           HTTP client (retries, rate limit), cache, endpoints
  similarity/     attributes, rarity, scoring, candidate search, picking
  data/           articles.json, ignored_keywords.json
eval/             checks against the live API; the program does not use them
tests/
```

| To change | Edit |
|---|---|
| Articles or languages | `data/articles.json` |
| A sort order | add one `SortOrder` in `titles.py` |
| The definition of "best" | add a class with a `rank()` method in `ranking.py` |
| A kind of similarity attribute | one line in `similarity/features.py` and one weight in `config.py` |
| Any threshold or weight | `config.py` |

Production companies were added the last way, after everything else was written. The
search, the scoring and the CSV columns picked the new attribute up without changes.

## Performance

For 2024 on my laptop, a first run sends 762 requests and takes 21 seconds. A second run
within 24 hours reads from a local SQLite cache and takes about a second.

- Requests go out on 16 threads, in batches that cover all 10 movies at once.
- A shared rate limiter keeps the program at 40 requests per second, under TMDB's limit
  of about 50. Most of the 21 seconds is this limit.
- 429 and 5xx responses are retried with a growing delay.
- Keywords and credits come with the movie details in a single request
  (`append_to_response`).
- Only 60 candidates per movie get a details request.

## Assumptions and trade-offs

- Titles are requested in English, so some foreign films appear under a translated title.
- "Year" means TMDB's primary release year.
- The score measures how much of the source movie a candidate covers, and not the other
  way round. A candidate with a very long keyword list has more chances to match.
- Each attribute search reads only the first page, the 20 most-voted matches. Rare
  attributes have fewer matches than that. For common ones some matches are missed, but
  common attributes carry little weight.
- Results depend on TMDB's keywords. A movie with few keywords, or unusual ones, gets
  weak matches. For 2024 the picks for *I'm Still Here* score 0.08. They are marked `low`.
- The franchise rule uses TMDB collections. *The Guardians of the Galaxy Holiday Special*
  is not in the Guardians collection, so it can appear next to *Vol. 2*.
- Similarity ignores quality. A similar movie can be a bad one.

## With more time

- Try a score that also penalises candidates with very long attribute lists.
- Build a reference that measures similarity itself, for example hand-made "if you liked
  X" lists. Both checks I have are indirect.
- Record real TMDB responses for the tests. The fake is written by hand.
- Add logging, a `pyproject.toml` and CI with a type checker.

## What I used AI for

I used Claude Code (Anthropic's coding agent) throughout. It wrote the code, the tests
and the first draft of this README under my direction, and ran the experiments. The
design was worked out in conversation with it. I questioned its first proposal as too
generic, asked how candidates would be found without downloading TMDB, and challenged
whether the one-per-franchise rule was what the brief wanted. Several ideas were dropped
after measuring them. They are listed in [NOTES.md](NOTES.md).
