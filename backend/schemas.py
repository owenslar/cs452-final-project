"""Pydantic request/response models for the API (plans/03-api.md).

Request models bound every input (max 4 seeds, alpha 0-1, ...) so bad requests
get a 422 before any query runs. Response models are an allow-list: only the
fields declared here are sent to the browser.
"""

from pydantic import BaseModel, Field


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
