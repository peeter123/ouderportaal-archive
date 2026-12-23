# Working on Ouderportaal Archive

A small Python tool that archives photos and day reports from Konnect parent portals. Start with `README.md`;
`docs/portal-api.md` describes the portal and `docs/development.md` the modules and checks.

## Rules

1. The portal is read-only. Never add a call that sends, changes or deletes something. The token refresh is the only
   exception.
2. Never read, print, log or commit a token. Send a token only to the portal it belongs to, never to the media host.
3. Real names, reports and photos never enter the repo. Tests use made-up data and make no network calls.
4. The archive never loses data: items that disappear from the portal stay, and image data is never re-encoded.
5. Keep requests sequential, with the pause in `portal.py`.
6. Prefer the standard library. A new runtime dependency needs a good reason.
7. A behaviour change comes with a test and updated docs. They describe the current state.
8. Fetching from a real portal, committing and pushing need the user's explicit go.

## Checks

Run all three before finishing: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`.
