"""Pydantic request/response models for the API (plans/03-api.md).

Request models bound every input (max 4 seeds, alpha 0-1, ...) so bad requests
get a 422 before any query runs. backend.queries checks the same limits again,
so it stays safe when called directly (CLI, tests).

Response models are an allow-list: only the fields declared here are sent to
the browser, so an internal property can't leak by accident. They also
generate the JSON docs at /docs.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend import queries

Slug = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)]


# --- status -------------------------------------------------------------------------

class Health(BaseModel):
    status: str = Field(examples=["ok"])
    films: int = Field(description="Films in the graph", examples=[4129])


class Meta(BaseModel):
    """Public settings the UI needs. Contains no secrets."""
    default_alpha: float = Field(description="Where the niche dial starts (0 = canon, 1 = one-person picks)")
    max_seeds: int
    max_limit: int = Field(description="Most recommendations per request")
    max_fans_per_seed: int = Field(description="Most fans drawn per seed in the graph view")
    poster_base_url: str = Field(description="Prefix for Film.poster_path (TMDB image CDN, no key needed)")
    attribution: str = Field(description="TMDB's required notice; show it in the UI")


class ErrorBody(BaseModel):
    detail: str


# --- films --------------------------------------------------------------------------

class Film(BaseModel):
    slug: str = Field(examples=["whiplash-2014"])
    title: str = Field(examples=["Whiplash"])
    year: int | None = Field(examples=[2014])
    poster_path: str | None = Field(description="Append to Meta.poster_base_url", examples=["/7fn624j5lj3xTme2SgiLCeuedmO.jpg"])
    genres: list[str] = Field(examples=[["Drama", "Music"]])
    fan_count: int = Field(description="People in our data with this film in their top 4", examples=[84])

    @field_validator("genres", mode="before")
    @classmethod
    def no_genres_is_empty_list(cls, value):
        return value or []  # 11 films have no TMDB genres


class SeedFilm(Film):
    neighbors: int = Field(description="Films that share at least one fan with this one")
    component_size: int = Field(description="Films in its connected group (3,919 = the main graph)")


# --- recommendations ----------------------------------------------------------------

class RecommendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{"seeds": ["la-la-land", "whiplash-2014"], "alpha": queries.DEFAULT_ALPHA, "limit": 10}]})

    seeds: list[Slug] = Field(min_length=1, max_length=queries.MAX_SEEDS, description="1-4 film slugs")
    alpha: float = Field(queries.DEFAULT_ALPHA, ge=0, le=1, description="Niche dial: 0 = canon, 1 = one-person picks")
    min_shared: int = Field(1, ge=1, le=50, description="Minimum people linking a 1-hop result to your seeds")
    limit: int = Field(20, ge=1, le=queries.MAX_LIMIT)


class ViaSeed(BaseModel):
    slug: str
    title: str
    people: int = Field(description="People who love this seed and the recommendation")


class ThroughFilm(BaseModel):
    seed: str
    seed_title: str
    slug: str = Field(description="The in-between film")
    title: str


class Recommendation(BaseModel):
    rank: int
    film: Film
    hops: Literal[1, 2] = Field(description="1 = shares a fan with a seed; 2 = one film further out")
    score: int = Field(description="1-hop: taste-overlap score; 2-hop: sum of path weights")
    niche_score: float = Field(description="score / (fan_count + 5)^alpha; ranks results within each hop")
    shared_fans: int = Field(description="1-hop: people linking it to your seeds (2-hop: 0)")
    via: list[ViaSeed] = Field(description="1-hop explanation: people per seed")
    through: list[ThroughFilm] = Field(description="2-hop explanation: in-between films, strongest first")
    shared_genres: list[str] = Field(description="Genres in common with your seeds ([] = surprising)")


class RecommendResponse(BaseModel):
    seeds: list[SeedFilm]
    results: list[Recommendation]
    warnings: list[str] = Field(description="Plain-language notes about seeds with little data")
    reason: str | None = Field(description="Why results is empty; null otherwise")


# --- graph view ----------------------------------------------------------------------

class NeighborhoodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{"seeds": ["la-la-land", "whiplash-2014"], "recs": ["apocalypto", "rocky-iii"]}]})

    seeds: list[Slug] = Field(min_length=1, max_length=queries.MAX_SEEDS)
    recs: list[Slug] = Field(default_factory=list, max_length=queries.MAX_LIMIT,
                             description="Usually the slugs /recommend returned")
    max_fans_per_seed: int = Field(queries.DEFAULT_FANS_PER_SEED, ge=1, le=queries.MAX_FANS_PER_SEED)


class FilmNode(Film):
    id: str = Field(examples=["film:whiplash-2014"])
    kind: Literal["film"]
    role: Literal["seed", "rec", "via"] = Field(description="via = in-between film for a 2-hop result")


class FanNode(BaseModel):
    id: str = Field(description="Anonymous, numbered fresh per response", examples=["fan-1"])
    kind: Literal["fan"]
    films: int = Field(description="How many of the shown films this fan loves")


class GraphEdge(BaseModel):
    source: str = Field(examples=["fan-1"])
    target: str = Field(examples=["film:whiplash-2014"])


class GraphPath(BaseModel):
    seed: str
    through: str | None = Field(description="In-between film slug for 2-hop, else null")
    fans: list[str] = Field(description="Fan node ids to highlight")


class NeighborhoodResponse(BaseModel):
    nodes: list[Annotated[FilmNode | FanNode, Field(discriminator="kind")]]
    edges: list[GraphEdge]
    paths: dict[str, list[GraphPath]] = Field(description="Recommendation slug -> highlight paths")
    fans_hidden: dict[str, int] = Field(description="Seed slug -> fans not drawn")
