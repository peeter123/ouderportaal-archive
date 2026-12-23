# Design

Status: implemented and checked on a real portal, 2026-12-23. Publishing is open.

## Context

A session starts with the refresh token, which the portal keeps in the HttpOnly cookie `__Host-refresh_token`
(portal-observed). Today the user copies it from the browser's developer tools. The tool already needs a Chromium
browser to print the books (`find_browser` in `book.py`).

The reader is a parent who can use a terminal, but does not need to know Python.

## Goals / Non-Goals

**Goals:**

- Log in without developer tools.
- The password is typed only in the portal's own page.
- No new runtime dependency for the login or the book styles.
- A book that shows the branding of each provider, and looks good without any.

**Non-Goals:**

- A graphical interface or an installer.
- Asking for, or storing, the portal password.
- HTML templates, or shipping logos and themes of providers.

## Decisions

### 1. The tool opens a browser window, with paste as the fallback

`login <provider>` opens a Chromium window on the portal. The user logs in, the tool reads the refresh cookie and
closes the window. `login <provider> --paste` asks for the cookie value, as today. Paste is also used when no Chromium
browser is found. The existing `--from-file` option keeps working.

Alternatives:

- Only paste, with better instructions: works in every browser, but keeps the developer tools step.
- Username and password in the tool: rejected, because a public tool should not handle the portal password.
- Reading the user's normal browser profile: rejected. Chrome 136 and later ignore the remote debugging switches for
  the default profile (chromium-docs: "Changes to remote debugging switches to improve security").

### 2. Browser control over a private pipe, with the standard library

1. Start the browser with a temporary `--user-data-dir`, `--remote-debugging-pipe`, `--no-first-run`,
   `--no-default-browser-check` and `--disable-sync`. The messages are JSON, each ended by a zero byte.
   - Linux and macOS: the browser reads from file descriptor 3 and writes to 4 (chromium source: `kRemoteDebuggingPipe`
     in `content/public/common/content_switches.cc`).
   - Windows: the two pipe handles are inherited and named in `--remote-debugging-io-pipes=<in>,<out>` (chromium
     source: `kRemoteDebuggingIoPipes` in the same file, and `AdoptPipes` in
     `content/browser/devtools/devtools_agent_host_impl.cc`).
2. Poll `Target.getTargets` and then `Storage.getCookies` (chromium-docs: DevTools Protocol). Accept only the cookie
   with the right name on the host of that portal. When a page has been open and none is left, the user has closed the
   window; on macOS the browser itself keeps running then.
3. Send `Browser.close`, wait for the browser to end and delete the profile. A second Ctrl+C does not skip this.
4. Store the token and prove it with a refresh.

Alternatives:

- `--remote-debugging-port`: rejected. The port also serves `/json/version`, which gives the address of the browser to
  any program on the computer (chromium-docs: DevTools Protocol, "HTTP endpoints"). While the window is open, such a
  program could read the session. It also needs a WebSocket client.
- A WebSocket package or Playwright: a dependency for a few calls.

### 3. A temporary profile, not a private or guest window

Reading the cookie failed in private and guest windows with this approach. A profile that is deleted afterwards gives
the same separation.

### 4. Installation and first configuration

- Installation with `uv tool install` from the public repository; publishing on PyPI can follow later.
- `init` asks for the archive folder and the portal address and writes `config.toml`. It never overwrites an existing
  file. On an existing configuration it only fetches the branding that is missing, so it can be run again after a
  provider is added.

### 5. Provider settings

```toml
[providers.myprovider]
url = "https://myprovider.ouderportaal.nl"
name = "My Provider"
color = "#0a7d5a"
logo = "logos/myprovider.svg"
```

- Every setting is optional. The short form `providers = ["myprovider"]` keeps working.
- The key stays the identity in file names, manifest keys and stored data. The name, URL and branding can change freely.
- The display name appears in the books. The Markdown day reports keep the name made from the key, so existing reports
  stay identical.
- An unknown setting in a provider table and an invalid key are errors. If they were ignored, a typing error would
  silently use the default address, and a token could go to the wrong portal.
- `url` accepts only `https` and a host under `ouderportaal.nl`, because it decides where a token is sent.

### 6. Branding from the login page

`init` reads the theme that the portal's login page uses (portal-observed: "Branding" in `docs/portal-api.md`): the
theme name, then the manifest for the logo, then the style sheet for `--primary-color`. The rule was the same on three
portals.

- These are four plain reads per provider without a token or cookie, before any login.
- When `--header-logo-background-color` is a hexadecimal colour, the logo is placed on that colour, because it may be
  hard to see on white paper.
- The theme gives no display name. The default is the provider key with a capital, and `name` in the configuration
  changes it. `init` does not ask for it.
- A network error stores nothing, so the next `init` tries again. When only a part of the branding exists, that part is
  stored. Deleting the provider's file in `_data/branding/` makes `init` fetch it again.
- The theme name and the file name come from the portal, so both are checked before they become part of a URL. The
  requests stay on the portal's own host.
- The result is stored in the archive, in `_data/branding/`, so books can still be made after the portal is
  gone. Values in `config.toml` win over fetched values.
- Page content is untrusted: the colour must be a hexadecimal colour, the logo an image of at most 1 MB over `https`.
  Pillow must be able to read a PNG or JPEG, with at most 20 million pixels. An SVG with entity definitions is refused.
- A logo is shown only through an `img` element, never as part of the page, so scripts in an SVG do not run.
- When a colour is defined more than once, the first definition counts.
- When nothing usable is found, `init` says so and continues. The book then looks as it does without branding.
- Logos are trademarks of the providers. The repository contains none, and tests use a made-up logo.

### 7. Yearbook style and covers

```toml
[book]
style = "classic"   # or a path to a .css file
```

- `classic` is the current layout and the default. More built-in styles can follow later.
- A style is a style sheet. Each report in the book gets a stable class and its provider key as an attribute, and the
  accent colour as a CSS variable, so a user's own style sheet can style each provider.
- Each report shows its provider's name, logo and accent colour.
- There is one book per child per year, with the current file name.
- The providers of a book are derived from the entries of that child and year (`Archive.days` in `archive.py`). One
  provider gives a branded cover; more than one gives a neutral cover with all their logos, or the display name of a
  provider without a logo. When no provider has a logo, the cover shows only the child and the year.

Alternatives: full HTML templates, which need a template engine and a stable data model; and a book per provider, which
splits the year and changes the file names.

### 8. Storage

- `archive` in `config.toml` is the only storage setting. The layout inside the archive is fixed, because `verify`, the
  reports and existing archives rely on it. The folder `Jaaroverzicht` keeps its Dutch name, like the texts in the book.
- A relative `archive` follows the current folder, as in existing configurations. `init` always writes an absolute path.
- The configuration and the tokens stay in `.config/ouderportaal-archive` in the user's home folder, on Linux, macOS and
  Windows (`CONFIG_FOLDER` in `cli.py`). One location keeps the README short and existing configurations working. It is
  separate from the archive, so a shared or synced archive contains no token.
- On Linux and macOS the token file is readable only by its owner (mode 600, `TokenStore.save` in `portal.py`). Windows
  ignores that mode; there the permissions of the user's home folder protect the file.

Alternative: `%APPDATA%` on Windows, which is the convention there, but needs a second location in the code, the README
and a migration.

### 9. Publishing

- The licence is MIT and the project keeps the name `ouderportaal-archive`. A search in the trademark registers by the
  maintainer on 2026-12-23 found nothing for Ouderportaal, KidsKonnect and OuderApp, and only unrelated marks for
  Konnect. The provider names were not searched; they are used only to say what the tool works with.
- The README names providers as examples of Konnect portals. It uses their names only to say what the tool works with,
  shows no logos, and states that the project is not affiliated with Konnect or any provider.

## Spike results

Run on 2026-12-23 on Windows, with Edge 159 and Chrome 159, a local test page and a made-up token.

| Test | Edge | Chrome |
| --- | --- | --- |
| Read the HttpOnly, Secure, `__Host-` cookie | yes | yes |
| Notice that the login page was closed before the login | yes, the connection ends | yes, the connection ends |
| Browser ended and profile deleted | yes | yes |
| Private or guest window | failed: browser context not found | failed: browser context not found |

A second spike used the private pipe in place of a local port. Reading the cookie, closing the browser and deleting the
profile worked in both browsers, and no port was opened.

Edge opened a sync confirmation dialog in the temporary profile. With `--disable-sync` the dialog was absent and the
login worked (one run).

## Risks / Trade-offs

- `login` stores a token before the first refresh, so a token that the portal refuses replaces the stored one ->
  accepted, because the user has to log in again in that case.
- The portal may behave differently from the test page -> one authorized live login before release.
- Linux and macOS are untested -> state in the README what was tested.
- The pipe is started differently on Windows than on Linux and macOS -> one small function per system. Only Windows is
  tested with a real browser.
- A login that is killed from outside skips the cleanup -> accepted. The temporary folder can stay behind, and the
  README says where.
- A browser installed as a snap has its own temporary folder -> untested, paste is the way out.
- The profile holds the session until it is deleted -> delete it on every exit path, and report it when that fails.
- A portal changes its theme files -> fetching the branding fails softly, and the settings can be filled in by hand.
- The user closes the window -> report that the login was not finished; no token is changed.

## Open Questions

None. A daily `fetch` does not keep a session alive: a refreshed token is valid for 60 minutes, and the portal answers
HTTP 400 to an expired one (observed on 2026-12-23).
