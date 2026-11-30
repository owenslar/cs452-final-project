# Plan 02: Post-processor + recommendation queries (Nov 28–29)

**Goal:** turn the graph into recommendations we've checked by hand before
building any API or UI. At the end, a CLI prints ranked, explained
recommendations for any 1–4 seed films, and every query the API needs exists
as a tested Python function.

**Out of scope (next plans):** FastAPI endpoints, frontend, personalized
PageRank (v3, stretch), Letterboxd username import (stretch).

**Builds on:** plan 01's graph: 4,630 users, 4,129 films, 18,160 `FAVORITED`
edges, TMDB metadata on films.

---

## What the data looks like (measured Nov 28)

| | |
| :--- | :--- |
| Film pairs that share ≥1 fan | 24,573 |
| Film pairs that share ≥2 fans | 1,689 |
| Most fans any pair shares | 11 |
| Films with exactly 1 fan | 2,259 (55%) |
| Films with ≥25 fans | 152 |
| Most-favorited film | La La Land (146) |

**What this means for the design:**
- Scores will be small integers with lots of ties. A tiebreak is required
  (niche-adjusted score, then `fan_count`, then title).
- A hard `shared_fans ≥ 2` rule would leave most seeds with almost nothing.
  The threshold is a parameter, defaulting to 1. **One-person links are a
  feature, not noise:** the point of the project is "someone who loves your
  film also loves this weird thing." Results say how many people back each
  recommendation so the UI can show it ("1 person who loves Stalker").
- A niche seed (1–3 fans) gets only a handful of 1-hop results. A simple
  **2-hop fill** (see Phase 3) handles that case now; full PageRank (v3) stays
  a stretch goal.

---

## Phase 0: Layout (~15 min) ✅

New package shared by the CLI now and FastAPI later, so queries are written
once:
```
backend/
  __init__.py
  queries.py        # all read-only Cypher + Python functions returning plain dicts
  recommend_cli.py  # `uv run python -m backend.recommend_cli ...`
ingest/
  postprocess.py    # write side: fan_count, CO_FAVORITED, full-text index
tests/
  test_postprocess.py
  test_queries.py
```
- `backend/` reuses `ingest/db.py`'s `get_driver()` (move it to a shared spot
  later if it gets awkward).
- Done: `backend/queries.py` has `read()`, which every query goes through.
  It's a READ-mode transaction, and a test confirms Neo4j rejects a write sent
  through it. The CLI is a stub that connects and prints film counts.
- Every query in `backend/queries.py` runs in a **READ** session with
  **parameters only** (no string-built Cypher), as the design doc requires.

## Phase 1: Post-processor (~1 hr) ✅

`uv run python -m ingest.postprocess`: idempotent, rerun after any crawl or
enrich. Prints counts when done.

1. **`fan_count`** on every film:
   ```cypher
   MATCH (f:Film) SET f.fan_count = COUNT { (f)<-[:FAVORITED]-() }
   ```
2. **`CO_FAVORITED {weight}`**: delete and rebuild (cheap at ~25k edges).
   One edge per pair, stored in one direction (`a.slug < b.slug`) and queried
   undirected:
   ```cypher
   MATCH ()-[c:CO_FAVORITED]->() DELETE c;   // in batches if needed
   MATCH (a:Film)<-[:FAVORITED]-(u:User)-[:FAVORITED]->(b:Film)
   WHERE a.slug < b.slug
   WITH a, b, count(u) AS weight
   CREATE (a)-[:CO_FAVORITED {weight: weight}]->(b)
   ```
3. **Full-text index** for the search box, on title and TMDB's English and
   original titles (so "Three Colors" and "Nausicaa" both work):
   ```cypher
   CREATE FULLTEXT INDEX film_titles IF NOT EXISTS
   FOR (f:Film) ON EACH [f.title, f.tmdb_title, f.original_title]
   ```
   Add it to `ingest/schema.cypher` so a fresh database gets it too.
4. **Component id** for the disconnected-island fallback: run GDS WCC over
   `CO_FAVORITED` and store `f.component` plus `f.component_size`. The UI can
   then say "this film is only connected to N others."

**Check:**
- `fan_count` sums to 18,160.
- There are 24,573 `CO_FAVORITED` edges with a max weight of 11.
- `SHOW INDEXES` lists `film_titles`.
- Running it twice gives the same counts.

**Result (Nov 28):**
- Runtime: 2–8 s, and a rerun gives identical counts.
- `fan_count` covers 4,129 films and sums to 18,160.
- 24,573 `CO_FAVORITED` edges (1,689 with weight ≥ 2), max weight 11
  (Dead Poets Society ↔ The Perks of Being a Wallflower).
- 61 components:
  - main: 3,919 films
  - 2 groups of 7
  - 45 groups of 4 (one person's top 4 that nobody else shares)
  - 3 pairs
  - 10 films with no edges at all (their only fans list just 1 favorite)
- The full-text index uses the `standard-folding` analyzer, so `nausicaa`
  finds Nausicaä and `amelie` finds Amélie. To change index options:
  `DROP INDEX film_titles`, then rerun.
- Search note for Phase 2: plain `three colors` matches *any* word (¡Three
  Amigos! ranks first). Build queries that require every word
  (`+three +colors*`).

## Phase 2: Search + v1 + v2 (~2 hrs) ✅

Functions in `backend/queries.py`:

1. **`search_films(q, limit=10)`**: full-text query with prefix matching
   (`stalk*`), ranked by text score and then `fan_count`. Returns slug, title,
   year, poster_path, fan_count. User input is escaped for Lucene syntax and
   passed as a parameter.
2. **`recommend(seeds, alpha=0.5, min_shared=1, limit=20)`**, using v1 + v2
   from the design doc:
   ```cypher
   MATCH (seed:Film)<-[:FAVORITED]-(u:User)
   WHERE seed.slug IN $seeds
   WITH u, collect(seed.slug) AS seeds_hit, count(seed) AS overlap
   MATCH (u)-[:FAVORITED]->(rec:Film)
   WHERE NOT rec.slug IN $seeds
   WITH rec, sum(overlap * overlap) AS score, count(u) AS shared_fans,
        collect(seeds_hit) AS via
   WHERE shared_fans >= $min_shared
   RETURN rec, score, shared_fans, via,
          score / (rec.fan_count ^ $alpha) AS niche_score
   ORDER BY niche_score DESC, rec.fan_count ASC, rec.title
   LIMIT $limit
   ```
   - `alpha = 0` gives raw v1, and `alpha = 1` is fully niche.
   - Each result includes **why**: how many people connect it to each seed
     (from `via`, flattened in Python). For example, "4 people who love Stalker,
     1 who loves Heat."
   - Also return `shared_genres` (the recommendation's genres ∩ the seeds'
     genres) for the "surprise" label.
3. **Input validation in Python:** 1–4 unique seeds that exist in the graph,
   `0 ≤ alpha ≤ 1`, `1 ≤ limit ≤ 50`. Pydantic comes with FastAPI later; plain
   checks are fine for now.

**Result (Nov 28):**
- `search_films` reduces input to plain words (`normalize()`), drops
  stopwords, requires every word, and prefix-matches the last one:
  `"three colors: re"` → `+three +colors +(re re*)`. Lucene syntax can't get
  through. Ranked by text score, then `fan_count`.
- `recommend` returns `{seeds, results}`. Each result has `film`, `score`,
  `niche_score`, `shared_fans`, `via` (people per seed), `shared_genres` and
  `hops`. Bad input raises `InvalidRequest` (→ 400 in the API).
- Ties are common, so the order is niche_score, then fewer fans, then TMDB
  popularity, then title. (A plain alphabetical tiebreak put "A Monster Calls"
  and "Barbie…" first.)
- ~10 ms per query once warm.
- The CLI works now (moved up from Phase 5):
  `uv run python -m backend.recommend_cli stalker "paddington 2"`
- **Note for tuning (Phase 5):** a 1-fan film always has niche_score 1 at
  any α > 0. A film with s shared fans and n total fans beats it only when
  s > n^α. At α = 0.5 that means 3 shared fans for a 9-fan film, which is rare,
  so α = 0.5 is already "almost all one-person picks." The useful range is
  probably 0–0.4.

## Phase 3: Fallbacks + 2-hop fill (~1 hr) ✅

1. **Seed diagnostics:** for each seed return `fan_count`, its number of
   `CO_FAVORITED` neighbors and `component_size`. The CLI and UI use this to
   warn "only 1 person in our data loves this film."
2. **2-hop fill:** if 1-hop returns fewer than `limit` results, top up from
   films two `CO_FAVORITED` steps away. Score them as the product of the two
   edge weights, scaled down (e.g. × 0.25) so they always rank below 1-hop
   results. Label them `hops: 2` so the UI can mark them as farther from your
   taste.
3. **Nothing reachable** (an isolated film or a tiny island): return an empty
   list plus a `reason`. Never an error.

**Result (Nov 28):**
- `recommend` now returns `{seeds, results, warnings, reason}`.
  - Seeds carry `neighbors` and `component_size`.
  - `warnings` are ready-to-show sentences: no other favorites / small cut-off
    group / only 1 fan.
  - `reason` is set only when `results` is empty. Valid seeds never raise.
- 2-hop fill: when 1-hop gives fewer than `limit`, top up with films two
  `CO_FAVORITED` steps out that aren't directly linked to any seed. They always
  rank after 1-hop results and are labelled `hops: 2`, with `through` = the
  in-between films (strongest path first).
- Each seed only walks its 30 strongest neighbors, which took the worst case
  (4 popular seeds forced into 2-hop) from ~2 s to ~240 ms. A typical niche
  seed takes ~25 ms.
- Real examples:
  - VisionQuest (1 fan) → 3 one-hop picks + 47 two-hop
  - At Sea (a 4-film island) → its 3 island-mates plus a "small group" note
  - Skin Flick (no links) → empty list with a reason
- **Note for tuning:** 2-hop scores add up path weights, so they lean popular
  (VisionQuest → Project Hail Mary, La La Land). A higher α pushes back.

## Phase 4: Graph view data (~1 hr) ✅

**`neighborhood(seeds, rec_slugs, max_fans_per_seed=15)`** returns
`{nodes, edges}` ready for Sigma.js:
- **Film nodes:** the seeds and recommendations, with title and poster_path.
- **Fan nodes:** anonymous ids only. Hashed user_ids are never exposed; they're
  replaced with `fan-1`, `fan-2`, … per response.
- **`FAVORITED` edges:** between those fans and those films.
- **Cap on fans:** fans per seed are capped, preferring fans who connect to a
  recommendation, so popular seeds like La La Land (146 fans) don't flood the
  view.

**`paths(seed, rec)`**: the fans connecting one seed to one recommendation,
for "show path" highlighting.

**Result (Nov 28):**
- `neighborhood(seeds, recs, max_fans_per_seed=15)` returns
  `{nodes, edges, paths, fans_hidden}`.
  - Film nodes: `film:<slug>`, role seed / rec / via. Fan nodes: `fan-1`, …,
    numbered fresh per response, with no user_ids (a test checks the JSON).
  - Fans are picked in three steps:
    1. each seed's fans, preferring ones linked to a recommendation
    2. one fan for any recommendation still not linked
    3. 2-hop recommendations get their strongest in-between film (role
       `via`) plus one fan on each side
  - Every recommendation ends up with a drawn path.
- **Changed:** no separate `paths()` query. Fan ids differ between responses,
  so highlight paths are returned in the same response
  (`paths[rec] = [{seed, through, fans}]`). The frontend makes one call.
- Each query takes 1–7 ms. The first call of a new query is slower (~1 s)
  while Neo4j plans it; the API server pays that once.
- Typical size: ~20 films, ~20–30 fans, ~50 edges, ~10 KB of JSON.
- CLI: `--graph` prints a summary and the highlight paths.

## Phase 5: CLI + hand tuning (~1 hr, needs you) ✅

```
uv run python -m backend.recommend_cli "stalker" "paddington 2" --alpha 0.5
uv run python -m backend.recommend_cli --search "three colors"
```
- Seeds can be given as search text. The CLI picks the top search hit and
  prints which film it used.
- Output columns: rank, title (year), score, shared_fans, fan_count, hops,
  "via" explanation, shared genres.

**Tuning session:** you pick 4–5 seed sets you know well, from popular
(La La Land, Interstellar) to niche. We compare `alpha = 0, 0.3, 0.5, 0.7, 1`
and choose the default that gives "surprising but believable." Record the
choice and a few example outputs in this plan, as material for the
presentation.

**Result (Nov 30 tuning session):**
- Seeds tried:
  - *La La Land* (146 fans)
  - *Whiplash* (84)
  - *Napoleon Dynamite* (13)
  - *The Sasquatch Gang* (3)
  - *The History of Concrete* (1)
  - two pairs of the above
- **Finding:** `score / fan_count^α` acted like a switch, not a dial. A film
  whose only fan loves your seed scores 1 at every α > 0, so:
  - popular seeds didn't change from α = 0 to 0.3, then became all one-fan
    picks at 0.5
  - niche seeds already flipped at 0.2
- **Decision:** smooth it to `score / (fan_count + 5)^α`. The dial now moves
  gradually. For *La La Land*:
  - α = 0: canon (*The Social Network*, *Interstellar*)
  - α = 0.5: *Gladiator*, *Blade Runner 2049*
  - α = 0.75: *When Marnie Was There*, *John Wick*, *Marty Supreme*
  - α = 1: mostly one-fan picks
- **Default α = 0.75** ("weird but backed"). `DEFAULT_ALPHA` and
  `NICHE_SMOOTHING` are in `backend/queries.py`.
- Niche seeds (Napoleon Dynamite, Sasquatch Gang) barely change with α, since
  they only have 8–36 candidates. That's expected.
- Known quirk: in a mixed pair, the seed with more one-fan neighbors can take
  over the whole list (Napoleon Dynamite + Sasquatch Gang = Napoleon's list).
  A possible later fix is to interleave results per seed.

Examples at the default (α = 0.75), for the presentation:

| Seeds | Top 6 |
| :--- | :--- |
| *La La Land* | *The Social Network* (52 fans), *When Marnie Was There* (5), *John Wick* (6), *Gladiator* (15), *Call Me by Your Name* (46), *Marty Supreme* (17) |
| *Whiplash* | *Prisoners* (35), *I Saw the Devil* (6), *Oldboy* (24), *Dune: Part Two* (83), *Apocalypto* (1), *Wonka* (1) |
| *Napoleon Dynamite* | *The Big Short* (1), *That Night* (1), *Which Way Is The Front Line From Here?* (1), *School's Out!* (1), *The Fugitive* (2), *Jarhead* (2) |
| *The Sasquatch Gang* | *Bo Burnham: Inside* (4), *Four Lions* (5), *A Real Pain* (6), *Sound of Metal* (12), *Dune: Part Two* (83), *About Time* (35) |
| *The History of Concrete* | *Ghost World* (7), *Inside Llewyn Davis* (12), *The Holdovers* (30), then 2-step: *Real Steel*, *Tomorrowland*, *Pavane* |
| *La La Land* + *Whiplash* | *Apocalypto* (1), *Rocky III* (1), *Central Station* (4), *Romeo + Juliet* (9), *Cold War* (7), *Oldboy* (24) |

The *La La Land* + *Whiplash* result is the best demo: *Apocalypto* and
*Rocky III* are each the favorite of one person who loves **both** seeds
(overlap² = 4 points). That's the "someone who loves your films also loves
this weird thing" idea working as designed.

## Phase 6: Tests (alongside each phase)

- `test_postprocess.py`:
  - Load a few `zz-test-` users into the live Neo4j (same pattern as
    `test_loader.py`).
  - Check `fan_count` and `CO_FAVORITED` weights against hand-computed values.
  - Clean up afterwards.
  - Restrict the rebuild to test films so it doesn't take long.
- `test_queries.py`:
  - Small hand-made graph: the design doc's user_a/b/c example.
  - Check v1 scores (the `overlap²` effect), that α reorders results, that
    seeds are excluded, the 2-hop fill and its labels, the empty-result
    reason, and that the neighborhood contains no user_ids.
  - Check that search escapes Lucene special characters.

---

## Done when
- [x] `ingest.postprocess` runs idempotently. Counts match the table above
- [x] `film_titles` full-text index is in `schema.cypher` and the database
- [x] `search_films`, `recommend` and `neighborhood` (with paths) exist in
  `backend/queries.py`, read-only and parameterized
- [x] Niche seeds get 2-hop results or a clear reason, never an error
- [x] Default α chosen from the hand-tuning session, with examples recorded here
- [x] Tests pass (100)
- [ ] Project log updated

## Risks
- **Single-person links** (most pairs) are intended. They're the "weird
  thing someone loves" the project is about. Just make it visible ("1
  person") so it reads as a personal pick, not a consensus.
- **Popularity bias** may still show through at the α we choose, because the
  ~150 films with 25+ fans connect to everything. α tuning is the fix, and the
  "via" counts make it visible.
- **Snowball bias** (from plan 01): taste leans toward "film Twitter." Worth a
  slide.
