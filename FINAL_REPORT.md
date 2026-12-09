# Four Degrees: Final Report (No, don't share)

## Project summary

Four Degrees is a movie recommender built from the "top 4" favorite films of
4,632 public Letterboxd profiles, stored as a graph in Neo4j. You pick up to
four films you love, and it recommends niche films loved by the people who
love yours. A graph view shows exactly which (anonymous) people connect each
recommendation to your picks.

## Diagrams

**System architecture**

```mermaid
flowchart LR
    LB[Letterboxd profiles] -->|polite crawler| ING[Python ingest]
    TMDB[TMDB API] -->|posters, genres| ING
    ING --> NEO[(Neo4j + GDS<br/>Docker, localhost)]
    NEO -->|read-only Cypher| API[FastAPI backend]
    API -->|JSON| WEB[React + Sigma.js frontend]
```

**Graph model**

```mermaid
erDiagram
    USER ||--|{ FILM : "FAVORITED (1-4 per user)"
    FILM }o--o{ FILM : "CO_FAVORITED {weight}"
```

- `User`: a salted hash of the username, never the username itself
- `Film`: title, year, poster, genres, `fan_count`
- `CO_FAVORITED`: precomputed; its weight is how many people favorited both
  films

**How a recommendation is made**

```
your film ──► people who also have it in their top 4 ──► their other favorites
                                     score = shared fans / (fan_count + 5)^α
```

α is the "niche dial": higher values push popular films down.

## Demo video

> 🎬 **[Demo video](https://youtu.be/qKQVO-5R2So)**

## What did I learn?

1. **Graph modeling** Precomputing `CO_FAVORITED` edges and `fan_count` up
   front turned slow multi-hop queries into fast ones. In a graph database,
   considering the shape of the data that is stored is maybe just as important as the queries themselves.
2. **Scraping politely was a big constraint** I made my script that crawled Letterboxd be really slow and single threaded. Despite this, I started getting Cloudflare challenges from Letterboxd after scraping about 4,000 users. I designed the crawler to stop at the first challenge and resume later, instead of trying to get around it, and eventually I wasn't able to scrape any more profiles at all.
3. **Ranking the movies is a design choice** A raw connection score was always
   recommending the same few popular films (like Interstellar). By fine tuning a popularity penalty (and
   smoothing it with +5 so the dial behaves gradually) I was able to make the
   recommendations more interesting.
4. **Matching data across sources was messy** Joining Letterboxd films to
   TMDB by title and year needed fallbacks, fuzzy matching, and a few
   films checked by hand because they weren't matching up to anything.

## Does my project integrate with AI?

No. Recommendations come from graph queries and a scoring formula, not from
a machine learning model or an LLM.

## How did I use AI to build my project?

I used Claude Code throughout. For each part (ingest, recommendations, API,
frontend), I had it draft a phased plan (`plans/`), reviewed and adjusted
the plan, then had it build one phase at a time. After each phase I checked
the results myself and made the commits. It also helped tune the
recommendation formula, write tests, and check the frontend with
screenshots. There was a few rules I set myself such as: no usernames stored, no getting around
Cloudflare, and nothing committed without me reviewing it first.

## Why this project is interesting to me

Most recommenders suggest more of what you already watch. I don't watch a TON of movies, but I do watch more than the average person if I had to guess. My older brother watches way more than the average person. Both of us are always wanting to find hidden gem movies, and it is really hard to do that. I wanted to see if I could build an interesting data set that could give me movie recommendations for things I had never heard of that I might like. I am aware this recommendation system is volatile and probably will frequently give a recommendation that people would hate, but I am ok with that because of the spirit of this project. I am ok with watching a werid movie that I hate because that means I was close to watching a weird movie that I love.

## Failover, scaling, performance, authentication, concurrency

The app runs locally for a recorded demo, so these are kept simple:

- **Failover:**
  - The API starts even when Neo4j is down, and returns a clear 503 instead
    of crashing.
  - The frontend checks `/health` and shows a banner with the exact command
    to fix the problem, then recovers on its own.
  - The crawler's queue is saved in SQLite, so a stopped crawl resumes where
    it left off.
- **Scaling and performance:**
  - Expensive work (co-favorite edges, fan counts, connected components) is
    precomputed once, after ingest.
  - A full-text index serves search.
  - Two-hop recommendations only walk each seed's 30 strongest neighbors,
    which brought them from about 2 s to about 240 ms.
- **Authentication and security:**
  - There are no user accounts, since it's a local single-user demo.
  - Neo4j credentials live in `.env`, which is never committed, and Neo4j
    only listens on localhost.
  - The API uses read-only transactions and parameterized queries, and only
    accepts requests from the frontend's address (CORS).
  - Usernames are stored only as salted hashes and are never returned by
    the API.
- **Concurrency:**
  - FastAPI and the Neo4j driver's connection pool handle requests in
    parallel.
  - The frontend cancels outdated search and recommendation requests, so an
    old response can't overwrite a newer one.
  - A lock file allows only one crawler to run at a time.
