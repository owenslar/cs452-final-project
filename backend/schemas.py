"""Pydantic request/response models for the API (plans/03-api.md, Phase 2).

Request models bound every input (max 4 seeds, alpha 0-1, ...) so bad requests
get a 422 before any query runs. Response models are an allow-list: only the
fields declared here are sent to the browser.
"""
