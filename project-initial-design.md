# Project Initial Design — "Four Degrees"

*Updated Nov 26 to match the finished ingest pipeline (crawl size, enrichment
method, crawl rate). Details: `plans/01-ingest-pipeline.md`.*

## 1. Summary

**A movie recommender built on one signal: other people's top 4.**

Every Letterboxd profile has four favorite films. Those four films often have
nothing in common except that one person loves all of them. This project
collects thousands of those top-4 lists, stores them in a graph database, and
uses the connections to recommend movies you probably haven't heard of.

Most recommenders say "you liked a sci-fi movie, here's another sci-fi movie."
This one says "someone who loves the same movie you love also loves *this*,"
even when the two films share no genre, decade, director, or country.

```
   YOU                    OTHER PEOPLE                     RECOMMENDATION
                     ┌──── @user_a ──── Paddington 2
 Stalker ────────────┤                                 →  "Stalker fans also
 (your favorite)     ├──── @user_b ──── Paddington 2       love Paddington 2"
                     └──── @user_c ──── Jeanne Dielman     (2 people, 0 shared genres)
```

### Goals
- **Recommend niche, surprising films.** Favor less popular films and films
  that are *not* similar to your input, instead of the same blockbusters every
  recommender pushes.
- **Explain every recommendation.** Show the path: *your film → N people who
  also love it → recommended film.*
- **Make the graph explorable.** An interactive visualization of films and the
  people that connect them is the main interface.
- **Cost $0.** Use only free tiers and open-source tools.

### Features
| MVP | Stretch |
| :--- | :--- |
| Scraper that collects top-4 favorites from Letterboxd profiles | Enter your Letterboxd username to import your top 4 automatically |
| Neo4j graph of Users → Films | "Adventurousness" slider: 1-hop (safe) vs. 2–3-hop (weird) recommendations |
| Pick 1–4 seed films, get ranked recommendations | "Surprise score": how few genres the recommendation shares with your seeds |
| "Niche dial" that penalizes popular films | Whole-graph "galaxy map" of every film with a precomputed layout |
| Interactive graph view of the seed films' neighborhood | Community detection (Louvain) to find "taste clusters" |
| Path explanation for each recommendation | |
| Posters and metadata from TMDB | |

Everything runs locally. The final deliverable is a recorded demo, not a
deployed site.

---

## 2. Data model (ERD)

### Graph model (Neo4j)

```mermaid
erDiagram
    USER ||--|{ FAVORITED : "has 1-4"
    FILM ||--o{ FAVORITED : "is in"
    FILM ||--o{ CO_FAVORITED : "derived edge"

    USER {
        string user_id PK "hash of Letterboxd username"
        datetime scraped_at
    }
    FAVORITED {
        int position "1-4"
    }
    FILM {
        string slug PK "Letterboxd film slug"
        string title
        int year
        int tmdb_id
        string tmdb_type "movie | tv (miniseries, specials)"
        string tmdb_title "TMDB's English title"
        string release_date
        string poster_path "TMDB image path, e.g. /abc123.jpg"
        list genres "e.g. [Drama, Sci-Fi]"
        float tmdb_popularity "niche-ness signal"
        string overview
        string tmdb_match "exact | fuzzy | manual | none"
        int fan_count "number of users who favorited it"
    }
    CO_FAVORITED {
        int weight "number of users who favorited both films"
    }
```

In Cypher terms, there are only two node types and two relationship types:

```
(:User)-[:FAVORITED {position}]->(:Film)       // raw data, from the scraper
(:Film)-[:CO_FAVORITED {weight}]-(:Film)       // derived, rebuilt from FAVORITED
```

**How you get from one film to another:** go from a film *back* along
`FAVORITED` to a user, then *forward* along another `FAVORITED` to a different
film. Each user is a hub connecting their (up to) four films:

```
Example data: three users' top 4s

  user_a: Stalker, Paddington 2, Jeanne Dielman, Heat
  user_b: Stalker, Paddington 2, Mulholland Dr., Ratatouille
  user_c: Heat, Ratatouille, Paddington 2, Alien

How it's stored: each ● is one FAVORITED edge (user → film).
Every film and every user is stored exactly once.

                   user_a   user_b   user_c
  Stalker            ●        ●
  Paddington 2       ●        ●        ●
  Jeanne Dielman     ●
  Heat               ●                 ●
  Mulholland Dr.              ●
  Ratatouille                 ●        ●
  Alien                                ●

Film → film = go across a row to a ● (a user), then down that column
to another ● (another film). Starting from Stalker:

                    ┌──► Paddington 2
       ┌── user_a ──┼──► Jeanne Dielman
       │            └──► Heat
  Stalker
       │            ┌──► Paddington 2
       └── user_b ──┼──► Mulholland Dr.
                    └──► Ratatouille

Path from Stalker to Paddington 2:
  Stalker ◄─FAVORITED─ user_a ─FAVORITED─► Paddington 2
  Stalker ◄─FAVORITED─ user_b ─FAVORITED─► Paddington 2
  → 2 people connect them, so CO_FAVORITED(Stalker, Paddington 2).weight = 2
```

- **User → Film (`FAVORITED`)** is the source of truth. Re-scraping a user
  replaces their four edges, so loading is idempotent and nothing gets
  double counted.
- **`CO_FAVORITED`** is a precomputed shortcut for the two-hop
  Film → User → Film path, with `weight` = how many users make that path. Each
  user with 4 favorites creates 6 film pairs. One Cypher query rebuilds it
  from `FAVORITED` at any time. It makes multi-hop queries and the
  visualization fast.
- **Genres** come from TMDB and are stored as a list on the film.
  Recommendations don't use them. They *measure* how surprising a
  recommendation is, e.g. "shares 0 genres with your seeds."
- **Usernames are hashed.** The app shows "a person who loves X," never the
  Letterboxd handle.

### Crawl state (SQLite, scraper side only)

```mermaid
erDiagram
    CRAWL_QUEUE {
        string username PK
        string status "pending | done | missing | failed"
        int attempts
        datetime last_attempt
        string discovered_from
        int favorites_count
        bool expanded "followers/following already read"
    }
```

This keeps the scraper resumable and stops it from re-crawling profiles. It
stays out of Neo4j because it's operational data, not graph data. It's also
the only place real usernames are stored (gitignored, never committed).

### Size (and why it fits the free tier)
| | Original estimate (25k users) | Actual (Nov 26) |
| :--- | :--- | :--- |
| User nodes | 25,000 | 4,630 |
| Film nodes | ~20,000 | 4,129 |
| `FAVORITED` edges | ~100,000 | 18,160 |
| `CO_FAVORITED` edges | ≤150,000 | ≤27,000 (not built yet) |

This runs on Neo4j Community in Docker on my laptop, which has no node or edge
limits, so the only constraint is how long the crawl takes. The crawl ran at
one request every 3–4 seconds and stopped at 4,630 users when Letterboxd's
Cloudflare started showing challenge pages (see risks). 88% of favorite slots
are on films with 2+ fans, which is enough for co-occurrence recommendations.

---

## 3. System design

```mermaid
flowchart LR
    LB[(Letterboxd<br/>public profiles)]
    TMDB[(TMDB API<br/>free key)]
    IMG[(TMDB image CDN<br/>no key needed)]

    subgraph Ingest ["Ingest (Python, run locally)"]
        S[Scraper<br/>httpx + selectolax<br/>1 req / 3–4 sec]
        Q[(SQLite<br/>crawl queue)]
        E[Enricher<br/>posters, genres,<br/>popularity]
        P[Post-processor<br/>builds CO_FAVORITED,<br/>fan_count, search index]
    end

    subgraph Local ["My laptop (docker compose)"]
        DB[(Neo4j Community<br/>+ GDS plugin)]
        API[FastAPI backend<br/>read-only Cypher queries<br/>localhost:8000]
        FE[React + Vite frontend<br/>Sigma.js graph view<br/>localhost:5173]
    end

    U((User's browser))

    LB -->|HTML pages| S
    S <-->|next username / mark done| Q
    S -->|MERGE users, films, favorites| DB
    TMDB -->|film metadata| E
    E -->|SET film properties| DB
    P -->|batch Cypher| DB
    DB -->|Cypher results| API
    API -->|JSON: film search, recs, subgraph| FE
    IMG -->|poster images by poster_path| FE
    FE <--> U
```

### Components
| Component | Technology | Why | Cost |
| :--- | :--- | :--- | :--- |
| Scraper | Python, `httpx`, `selectolax`/BeautifulSoup | Letterboxd's API is invite-only, so profile HTML is the only source | Free |
| User discovery | Snowball crawl: popular members page → their followers/following | Builds a connected graph instead of random isolated users | Free |
| Enrichment | TMDB API search by title + year (Letterboxd's film data comes from TMDB, so 99% match exactly; hand-checked overrides for the rest) | Posters, genres, popularity. No extra Letterboxd requests | Free with API key |
| Graph DB | **Neo4j Community** (Cypher) in Docker, with the free Graph Data Science (GDS) plugin | Native graph traversal, good tooling (Neo4j Browser), the most widely used graph DB. Local means no size caps or idle pauses | Free |
| Backend | **FastAPI** + official `neo4j` Python driver | Same language as the scraper, generates API docs automatically | Free (runs locally) |
| Frontend | **React + Vite** with **Sigma.js + graphology** | Sigma renders large graphs with WebGL. graphology includes ForceAtlas2 layout and Louvain | Free (Vite dev server) |
| Orchestration | **Docker Compose** | One `docker compose up` starts Neo4j (and optionally the API), so the demo is easy to start for the video | Free |

**Local only.** The deliverable is a demo video recorded on my machine, so
there's no hosting, no public URL, and no cloud accounts besides a TMDB API key.

**Alternatives I considered:** Postgres with an edges table (works, but
multi-hop queries are clumsy, and the graph is the point of the project);
Memgraph (Cypher-compatible, but a smaller ecosystem); Cytoscape.js or
react-force-graph for visualization (simpler, but slow beyond a few thousand
nodes).

### Film search & selection
When choosing seed films, users search **our own Film nodes in Neo4j**, not
TMDB directly.
- **Why not search TMDB?** TMDB has ~1M movies and our graph has ~4k. A film
  that no scraped user favorited has no edges, so selecting it would return
  zero recommendations. Searching Neo4j guarantees every selectable film is
  connected to the graph.
- **It's still TMDB data.** The enricher copies each film's `tmdb_id`, title,
  year, genres, and `poster_path` from TMDB into its Film node, so search
  results show the same titles and posters TMDB would.
- **How:** the post-processor creates a Neo4j full-text index on
  `Film.title`. The frontend calls `GET /films/search?q=stalk` as the user
  types, and FastAPI returns the top matches (title, year, poster), ranked by
  text match and `fan_count`.
- **Posters** load in the browser straight from TMDB's image CDN
  (`https://image.tmdb.org/t/p/w342/{poster_path}`), which needs no API key.
  The TMDB API key is only used by the enricher and never reaches the browser.
- **Films not in the graph:** if a search returns no matches, the UI says
  "We don't have data on that movie yet" and nothing can be selected. Only
  films that exist in the graph can be chosen as seeds.

### Recommendation algorithm (v1 → v3)
1. **Taste-overlap co-occurrence (v1).** For seed films *S*, find every user
   who favorited any film in *S* and count how many of the seeds they share
   (`overlap`). Each of their other favorites earns `overlap²` points. One
   person who shares *two* of your seeds counts for more than two people who
   each share one. This only works because User nodes keep each person's
   top 4 together. A Film–Film-only graph would lose it.
   ```cypher
   MATCH (seed:Film)<-[:FAVORITED]-(u:User)
   WHERE seed.slug IN $seeds
   WITH u, count(seed) AS overlap
   MATCH (u)-[:FAVORITED]->(rec:Film)
   WHERE NOT rec.slug IN $seeds
   RETURN rec, sum(overlap * overlap) AS score, count(u) AS shared_fans
   ORDER BY score DESC LIMIT 20
   ```
2. **Niche adjustment (v2).** Raw counts always surface *The Godfather*,
   *Parasite*, etc., because everyone favorites them. Divide by popularity:
   `final = score / (fan_count + 5)^α`, where α (0–1) is the "niche dial."
   The +5 keeps a film with a single fan from automatically winning, so the
   dial moves gradually (chosen in tuning on Nov 30; default α = 0.75).
   Lift or PMI work the same way: how much *more* likely this film is among
   fans of your seeds than among everyone.
3. **Multi-hop / serendipity (v3).** Personalized PageRank or random walks with
   restart from the seed films over `CO_FAVORITED`. Going 2–3 hops out gives
   stranger results. Neo4j GDS (free plugin on Community) has personalized
   PageRank built in.

Every recommendation returns the **path(s)** that produced it, so the UI can
draw *seed → fans → rec* and explain why it was chosen.

### Security & ethics
Because everything runs on localhost, security is mostly good hygiene, not
defending a public service.
- **Secrets:** DB credentials and the TMDB key live in `.env` (gitignored) and
  only on the backend. The browser never talks to Neo4j directly. Neo4j ports
  are bound to `127.0.0.1` only.
- **Read-only API:** the backend opens sessions in `READ` access mode and only
  runs fixed, **parameterized** Cypher (no string concatenation, so no Cypher
  injection). Only the ingest scripts write.
- **Input validation:** Pydantic validates inputs (max 4 seeds, bounded hop
  count and result limit) so one request can't start a huge traversal.
- **Privacy:** store a hash of each username and never show handles in the UI.
  Collect only public favorites.
- **Polite scraping:** honor `robots.txt`, one request every 3–4 seconds with
  an honest User-Agent, cache pages so nothing is fetched twice, back off on
  429/5xx, stop at the first Cloudflare challenge (no attempts to bypass it),
  and keep the dataset small and non-commercial. Letterboxd's terms restrict automated collection, so this is
  scoped as a small academic project and the raw data is not redistributed.
- **No user accounts** in the MVP, so there are no passwords to protect.

---

## 4. UX sketch

```
┌───────────────────────────────────────────────────────────────────────┐
│  FOUR DEGREES          [ Import from Letterboxd: ________ ]  [Go]         │
├───────────────────────────────────────────────────────────────────────┤
│  Your four:  [Stalker ×] [In the Mood for Love ×] [+ add] [+ add]     │
│  Niche dial:  popular ●━━━━━━━○━━━ obscure                            │
│  Adventure:   1 hop  ●━━○━━━ 3 hops                                   │
├──────────────────────────────────────┬────────────────────────────────┤
│                                      │  RECOMMENDATIONS               │
│        (interactive graph)           │  1. [poster] Jeanne Dielman    │
│                                      │     7 people who love Stalker  │
│     ○ fan       ○ fan                │     also love this · 0 shared  │
│       \        /                     │     genres  [show path]        │
│   [Stalker]──○──[Jeanne Dielman]     │  2. [poster] Paddington 2      │
│       /        \                     │     ...                        │
│     ○ fan     [Paddington 2]         │  3. ...                        │
│                                      │                                │
│  click a film → re-center graph      │                                │
└──────────────────────────────────────┴────────────────────────────────┘
```

- Film nodes show posters. Fan nodes are small anonymous dots.
- Clicking a recommendation highlights its path(s) in the graph.
- Clicking any film node re-centers the graph on it for open-ended exploration.

---

## 5. Daily goals

*Target: MVP done before my presentation on **Mon Dec 7**. Last day of class
is Dec 10. Thanksgiving break is Nov 25–28.*

*Actual progress is tracked in `project-log.md`. The ingest pipeline took until
Nov 26 (crawl, then TMDB enricher), so the Nov 23–24 goals (v1 query,
post-processor) are next.*

| Date | Goal |
| :--- | :--- |
| Tue Nov 17 | Repo set up, initial design doc |
| Wed Nov 18 | Inspect Letterboxd profile HTML. Scrape one profile's top 4 with Python. Check `robots.txt` and rate limits |
| Thu Nov 19 | `docker-compose.yml` with Neo4j Community + GDS. Constraints/indexes. Write `MERGE` loader and load 10 hand-picked users |
| Fri Nov 20 | Build SQLite crawl queue + snowball user discovery. Run first unattended crawl (~500 users) |
| Sat Nov 21 | Get a TMDB API key. Write the enricher (poster, year, genres, popularity). Start the long crawl (target 10–25k users) in the background |
| Mon Nov 23 | Write v1 co-occurrence Cypher query, check results by hand in Neo4j Browser |
| Tue Nov 24 | Post-processor: `fan_count`, `CO_FAVORITED` edges. v2 niche-adjusted scoring |
| Nov 25–28 | *Thanksgiving: light work.* Let the crawler finish. Re-run enricher + post-processor on the full dataset |
| Mon Nov 30 | FastAPI: `/films/search`, `/recommend`, `/graph/neighborhood`. Read-only sessions, parameterized queries |
| Tue Dec 1 | React + Vite scaffold. Film search/autocomplete and seed picker |
| Wed Dec 2 | Sigma.js graph view of the seeds' neighborhood, wired to the API |
| Thu Dec 3 | Recommendation list with posters + path highlighting in the graph. **MVP complete** |
| Fri Dec 4 | Niche dial + hop-count controls. Tune α on real data. Fix bugs |
| Sat Dec 5 | Record demo video. Prepare presentation slides |
| **Mon Dec 7** | **Present** |
| Tue Dec 8 | Stretch: Letterboxd username import or personalized PageRank (v3) |
| Wed Dec 9 | README with screenshots and setup instructions. Final cleanup |
| Thu Dec 10 | Final submission |

---

## 6. Open questions & risks
- **Scraping may get blocked** (Cloudflare / 403s). *What happened:* managed
  challenges after ~4k requests in a day, then right away on the next day. We
  slowed to 3–4 s/request, made the crawler stop at the first challenge, and
  accepted a smaller dataset (4,630 users) rather than impersonating a browser.
- **Popularity bias.** Without the niche adjustment, recommendations will be
  dominated by the same ~50 canon films. This needs tuning.
- **Sparse niche films.** A film with 1 fan gives a noisy signal. Require a
  minimum `shared_fans ≥ 2`? With the actual data, v1 works well for films
  with ~25+ fans; sparser films need multi-hop (v3).
- **Disconnected films.** The graph has 60 small islands (~210 films) not
  connected to the main component, so some seeds can't reach most of the
  graph. The UI needs a "not enough data for this film" message.
- **Crawl time.** A long crawl at a polite rate takes hours, so it needs to
  start early (by Nov 21) and be resumable if my laptop sleeps. *Done:* the
  crawler is resumable and can add more users on later days.
