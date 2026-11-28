// Constraints and indexes. Safe to re-run (IF NOT EXISTS).
// Apply with: uv run python -m ingest.schema

// One node per user / film. Unique constraints also create the lookup index MERGE uses.
CREATE CONSTRAINT user_id IF NOT EXISTS FOR (u:User) REQUIRE u.user_id IS UNIQUE;
CREATE CONSTRAINT film_slug IF NOT EXISTS FOR (f:Film) REQUIRE f.slug IS UNIQUE;

// Lets the enricher find films by TMDB id later.
CREATE INDEX film_tmdb_id IF NOT EXISTS FOR (f:Film) ON (f.tmdb_id);

// Search box: full-text search on Letterboxd title plus TMDB's English and original
// titles, so "Three Colors" and "Nausicaa" both find their films. The
// standard-folding analyzer ignores accents (nausicaa matches Nausicaä).
// To change these options: DROP INDEX film_titles, then rerun.
CREATE FULLTEXT INDEX film_titles IF NOT EXISTS
FOR (f:Film) ON EACH [f.title, f.tmdb_title, f.original_title]
OPTIONS {indexConfig: {`fulltext.analyzer`: 'standard-folding'}};
