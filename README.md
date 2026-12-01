# Movie Picks

Chen Xu · chenxu1098@gmail.com

Give it a year. It asks [TMDB](https://www.themoviedb.org/documentation/api) for that
year's movies and writes two CSV files:

- `top_movies_<year>.csv` has the 10 best movies, listed in three sort orders.
- `similar_movies_<year>.csv` has 3 similar movies for each of the 10, with the reasons
  for each pick.

It also writes `run_manifest_<year>.json` with the settings, request count and timings
of the run. Output for 2024 is in [`sample_output/`](sample_output). Measurements and details that
did not fit here are in [NOTES.md](NOTES.md).

## How to run it

Requires Python 3.10 or newer.

```
pip install -r requirements.txt
cp .env.example .env          # then put your TMDB v3 API key in .env
python -m movie_picks 2024    # writes to ./output
```

`python -m movie_picks --help` lists the options.

The tests need no key:

```
python -m unittest discover -s tests -t .
```

## Assumptions and tradeoffs

### "Best" is a weighted rating

$$
\text{score} \;=\; \frac{v}{v+m}\,R \;+\; \frac{m}{v+m}\,C
$$

- $R$ is the movie's rating and $v$ is its number of votes.
- $C$ is the average rating of the year's movies.
- $m$ is how many votes it takes before I trust a movie's own rating over the average.
  A movie with exactly $m$ votes is scored halfway between its own rating and $C$.

This is the formula IMDb published for its Top 250.

**Movies with few votes.**

- $m$ is the 75th percentile of vote counts among the year's 300 most-voted movies,
  about 1,500 votes for 2024.
- A movie with far fewer than $m$ votes ends up close to the average $C$, so it cannot
  reach the top on a handful of high ratings.
- A movie with fewer than 50 votes is not considered at all.

**Tradeoff.** I only look at the year's 300 most-voted movies, and $C$ and $m$ come
from them. A larger pool lowers $m$, and with 600 one of the ten changes for 2024.

### The top 10 CSV

The brief asks for the same 10 movies in three sort orders, all in one file. So the
file has 30 rows: 10 movies × 3 orders. A `sort_order` column says which order a row
belongs to, and `position` is its place in that order.

| `sort_order` | Sorted by |
|---|---|
| `votes_desc` | number of votes, highest first |
| `title` | the full title |
| `title_ignoring_article` | the title without a leading article |

I chose one table because it has a single header row, so it filters in Excel and loads
into SQL as it is.

**Adding an article** is one line in
[`articles.json`](movie_picks/data/articles.json), with no code change.

### "Similar" is shared attributes, weighted by rarity

The program does not call TMDB's `/similar` or `/recommendations`. A test checks this.

I compare movies on keywords, genres, director, the five lead actors and production
companies. Sharing the keyword "giant worm" says a lot, because few movies have it.
Sharing the genre "Drama" says little. So each attribute is weighted by how rare it is.
This is the idea behind text search (inverse document frequency). I know it from my
research at NYU on information retrieval (SPRAWL), where BM25 scoring is built on it.

$$
\text{similarity}(s, c) \;=\;
\frac{\displaystyle\sum_{a \,\in\, A_s \cap A_c} w_{k(a)} \cdot \text{rarity}(a)}
     {\displaystyle\sum_{a \,\in\, A_s} w_{k(a)} \cdot \text{rarity}(a)}
\qquad\text{with}\qquad
\text{rarity}(a) \;=\; \ln\frac{N+1}{n_a+1}
$$

In words: the share of the source movie's attributes that the candidate also has, from
0 to 1.

- $A_s$ and $A_c$ are the attributes of the source movie $s$ and the candidate $c$.
- $\text{rarity}(a)$ is about 8 for a keyword that only 3 movies have and about 1 for
  the genre "Drama". $n_a$ is the number of movies that have $a$, out of $N$ candidates.
- $w_{k(a)}$ is a fixed weight per kind: keywords 1, genres 2, director 0.5, cast 0.5,
  companies 0.25.

I chose this measure because every score can be explained from its own CSV row. The
row has the score, how much each kind of attribute added (these add up to the score),
the shared keywords, people and companies, a `why` sentence and a `confidence` label.

**Tradeoffs.**

- **I picked the weights by hand.** What a movie is about should count for more than
  who made it. With all weights equal, *The Count of Monte Cristo* was matched with
  comedies by the same directors. With these weights one still remains, as its third
  pick.
- **No repeats.** At most one movie per TMDB collection, and no movie appears twice.
  Otherwise the three picks for *Dune: Part Two* would all be Dune films. TMDB's
  collections are incomplete, so *Transformers One* still gets three Transformers films.
- **A movie whose keywords few others share gets weak matches.** The picks for *I'm
  Still Here* score only 0.08. They are marked `low` in the CSV and not hidden.
- **Similar does not mean good.** *Elemental* is matched with a direct-to-video
  Scooby-Doo film.

### Checking the picks

"Similar" does not come with a benchmark, so I checked the picks in two ways.

- **Sequels.** With the franchise rule off, a sequel or prequel lands in the top 3 for
  94% of 63 franchise movies.
- **TMDB's own recommendations.** The program never uses them to produce output. A
  separate script calls them afterwards to grade the finished picks. Over four years:

| | Found in TMDB's top 40 recommendations |
|---|---|
| This program's 3 picks | 36 of 120 (30%) |
| The 3 most-voted movies with the same genres | 18 of 120 (15%) |
| The top 3 of TMDB's `/similar` | 2 of 120 (2%) |

I did not tune anything to raise the 30%. I would not expect full agreement, because
TMDB's list reflects what people watch and mine reflects similar content.

### Performance

A first run for 2024 sends 620 requests and takes 14 seconds. A second run within 24
hours reads from a local cache and takes about a second.

The 14 seconds come from TMDB's rate limit of roughly 50 requests per second, not from
computation. More threads would not help, so the only way to be faster is to send fewer
requests. Reading a movie's keywords costs one request, so the program searches for
candidates by attribute and fetches full details only for the 40 most promising per
movie.

### Code layout

Each decision above is one module, and the settings are in one file.

| To change | Edit |
|---|---|
| Articles or languages | `data/articles.json` |
| A sort order | add one `SortOrder` in `titles.py` |
| The definition of "best" | add a class with a `rank()` method in `ranking.py` and select it in `cli.py` |
| A kind of similarity attribute | one field in `models.py`, one line in `similarity/features.py`, one weight in `config.py` |
| Any threshold or weight | `config.py` |

Production companies were added this way after everything else was written. The search,
the scoring and the CSV columns needed no changes.

## What I would improve with more time

- **A direct test of similarity**

  My two checks are indirect. I would collect pairs that people agree are similar, such
  as "if you liked *Dune*, watch *Arrival*", and score the program against them.

- **Use what people watch, not only what a movie contains**

  Streaming apps recommend from viewing history: a person who likes X will most likely
  also like Y. TMDB's API does not give that data. With it, I would combine it with the
  content score.

- **Fit the weights to data**

  The five weights are set by judgement. With search and viewing records I would fit
  them, so that the score matches what people actually look for and watch.

- **A faster first run**

  The 14 seconds come from TMDB's limit on requests per second. About 15,000 movies on
  TMDB pass my candidate filter. I would keep a local index of only those, with their
  keywords, genres, cast, director and companies. That is a few megabytes, built once in
  about five minutes and then updated daily. A first run would then take about a second.

## What I used AI for

### What AI did

- Wrote all of the code: the TMDB client, the ranking, the similarity search, the CSV
  writers, the tests and the check scripts in `eval/`.
- Ran the benchmarks and timings.
- Drafted this README.

### What I did

- **Questioned each proposal before accepting it.** For example, I asked how candidates
  can be found among several hundred thousand movies without downloading them. The
  search by attribute came out of that.
- **Proposed grading the picks against TMDB's own recommendations.** The first tests ran
  only against a fake catalogue. I proposed measuring against the live API. That became
  the agreement check: 30% for this program, 15% for a popularity baseline and 2% for
  TMDB's `/similar`.
- **Sped up a first run from 20 to 14 seconds, at a small cost.** I had the number of
  candidates per movie measured against accuracy and chose 40, and raised the send rate
  from 40 to 48 requests per second. Requests fell from 762 to 620. The sequel check went from 95% to 94% and the agreement stayed at 30%.
- **Decided which ideas to try and which to drop.** The ones that did not survive
  measurement are listed in [NOTES.md](NOTES.md).
- **Restructured and edited this README.** I cut it down and reorganised it around the
  four points the brief asks for.
