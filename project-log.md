
| Date | What | Hours |
| :--- | :--- | :--- |
| November 17th | Set up Github repo and start researching initial design | 1 hour |
| November 17th | Draft initial design doc and make initial design decisions, work in progress | 2.5 hours |
| November 18th | Made some adjustments to the design after live data modeling and system design interviews | 0.5 hours |
| November 23rd | Ingest pipeline phase 0, environment setup and learning about uv | 1 hour |
| November 23rd | Ingest pipeline phase 1, spike page fetch, parser setup, parser tests | 1 hour |
| November 23rd | Ingest pipeline phase 2, setup docker compose with neo4j and gds locally | 1 hour |
| November 23rd | Ingest pipeline phase 3, python scraper and ingest script, loaded first data into graph db | 2 hours |
| November 24th | Ingest pipeline phase 4, python crawler and 500 user test run success | 2 hours |
| November 24th | Ingest pipeline phase 5 (part 1), ran the main crawler script for ~5 hours. Scraped about 4000 users and stopped the script because I got some cloudflare challenges. I monitored the script closely while it was running and made some small adjustments, coming out to about 2 hours of work | 2 hours |
| November 25th and 26th | Ingest pipeline tmdb enricher, created and ran scripts to pull in tmdb data to enrich the existing movie data in the dataset, loaded this into the graph database and did extra matching for films that didn't match up directly | 4 hours |
| November 26th | Adjustments to plan doc and design doc after ingest pipeline, added functionality to tmdb enricher for films that don't have matches in tmdb search | 1.5 hours |
| November 28th | Create and review plan doc for reccomendation post processing and reccomendation phase 0 | 1 hour |
| November 28th | Post processor phase 1, post processing script that creates co-favorited edges, and fan_count property on film nodes | 1 hour |
| November 28th | post processor phase 2, search query functionality and initial pass on reccomendation query functionality | 2.5 hours |
| November 28th | post processor phase 3, seed diagnostics and empty results messages | 1 hour |
| November 28th | Post processor phase 4, neighborhood queries to return graphs for frontend visualization | 1.5 hours |
| November 30th | Post processor phase 5, manual recommendation formula fine tuning and niche dial functionality | 1.5 hours |
| November 30th | Api phase 0, setup and install fastapi | 0.5 hours |
| November 30th | Api phase 1, backend skeleton, health check and metadata endpoint working | 1 hour |
| December 1st | Api phase 2, search, films, recommend, and neighborhood endpoints wired to use existing queries | 1 hour |
| December 1st | Api phase 3, security hardening | 0.5 hours |
| December 1st | Api phase 4, ensure good coverage for tests | 0.25 hours |
| December 1st | Api phase 5, manual walk through of demo on backend to verify it is complete | 0.25 hours |
| December 1st | Frontend plan created and phase 0 completed, React + Vite scaffolding | 1 hour |
| December 2nd | Frontend phase 1, typed functions for every endpoint, initial ui pass in App.tsx, and status banner added to monitor health of backend | 1 hour |
| December 2nd | Frontend phase 2, search box, niche dial, result cards, explanation tags | 1.5 hours |
| December 3rd and 4th | Frontend phase 3, graph view | 2.5 hours |
| December 5th | Frontend phase 4, testing pass and extra touchups, added README | 1 hour |
| December 8th | Create final report markdown file | 0.5 hours |
| November 17th - December 8th | Throughout the whole project I spent time collaborating with others. This included getting feedback from my brothers on the project, and attending class to learn from others reports, and sharing mine in class as well | 3 hours |

TOTAL TIME SPENT: 41 hours


