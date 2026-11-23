# Test fixtures

The `*.html` files here are real Letterboxd pages. They are **gitignored** on
purpose: they contain real usernames and profile content, and this project
doesn't redistribute user data.

To recreate them locally (9 polite requests, 3 s apart):

```bash
uv run python scripts/spike_fetch.py \
  members_popular=https://letterboxd.com/members/popular/ \
  profile_with_favorites=https://letterboxd.com/<user-with-4-favorites>/ \
  following=https://letterboxd.com/<same-user>/following/ \
  followers_p2=https://letterboxd.com/<same-user>/followers/page/2/ \
  film=https://letterboxd.com/film/cure/ \
  missing_user=https://letterboxd.com/this-user-should-not-exist-4d9x/ \
  profile_no_favorites=https://letterboxd.com/<user-with-no-favorites>/
```

Tests that need a missing fixture are skipped. Exact-value assertions in
`tests/test_parse.py` match the pages saved on Nov 23 2026, so update them if
you re-fetch.
