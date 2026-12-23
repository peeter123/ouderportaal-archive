# Portal API

Konnect has no public API. These calls come from the portal's own web app. The calls with a session were checked on
2026-12-22, and the branding calls and the end of a session on 2026-12-23. All of them are read-only, except that a
token refresh replaces the session's refresh token.

| Call | Result |
| --- | --- |
| `PUT /auth-api/token`, body `{}`, cookie `__Host-refresh_token` | `authToken`, and a new refresh token as a cookie |
| `GET /restservices-parent/timeline/cards/v2/<offset>` | Up to 6 cards, newest first; `[]` at the end |
| `GET /restservices-parent/v2/albums/?nrOfPhotos=<n>&index=<offset>&type=ALL` | Photos and videos in `photos` |
| `GET /auth-api/theme`, without a session | `theme`, the name of the portal's theme |
| `GET /themes/<theme>/manifest.json`, without a session | Theme files in `resources`, with `type` and `filename` |
| `GET /themes/<theme>/main.css`, without a session | The colours of the theme as CSS variables |

## Sessions

- The access token is sent as `Authorization: Bearer` and is valid for 15 minutes.
- A refresh token is valid for 60 minutes, also one that came from a refresh. Its cookie lasts 24 hours, but the token
  in it 60 minutes.
- The portal answers a refresh with an expired token with HTTP 400.

## Timeline

- The number in the path counts cards, not pages.
- A `journal` card holds one day report of one child: `journalContent` is the written text and `dayRythmContent` the
  meals and naps, both as HTML. Photos of the report are in `journal.photos`.
- A `photo` card holds the photos of a day, and can belong to more than one child. A photo can be in several cards.
- The album is read as well, because the timeline and the album can differ.
- Dates are milliseconds at midnight in the Netherlands. Photos have a day but no time.

## Media

`fullSizeUrl` is a signed link on `kidskonnect.cloud`. It works without a token and expires between one and two hours
after it was issued. Photos are at most 2400 pixels on the long side.

## Branding

- The login page is the same web app for every provider. It loads the theme that `/auth-api/theme` names.
- The theme name can differ from the provider name, and can end in a version.
- The logo is the resource with type `logo`, at `/themes/<theme>/<filename>`. The logos checked were SVG files.
  A theme can also have a `login_logo`, a white version for a dark background.
- `--primary-color` in `main.css` is the main colour, as a hexadecimal value.
- `--header-logo-background-color` is a hexadecimal value when the logo is made for a coloured background. In other
  themes it refers to a default.
