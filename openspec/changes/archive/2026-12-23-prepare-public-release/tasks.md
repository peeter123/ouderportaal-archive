# Tasks

Validation for every group: `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass. Tests use
made-up names, logos and tokens and make no network calls.

## 1. Configuration and providers

- [x] 1.1 Move the configuration from `cli.py` to a `config.py` module that returns the archive folder, the providers
  with key, URL, display name, colour and logo, the browser and the book style. Verify with tests for the list form, the
  table form, a missing `archive` and relative paths.
- [x] 1.2 Check portal addresses with a pure function and use the configured URL in `Portal`. Verify with tests that
  other hosts, `http`, ports, user names and paths are refused before a request is sent.
- [x] 1.3 Verify with a test that a changed name or URL keeps file names and manifest keys, and downloads nothing again.
- [x] 1.4 Describe the provider table with `url` in the configuration section of `README.md` and the module in
  `docs/development.md`. The other settings are described in the group that uses them. Verify that the README example
  loads in a test.

## 2. Login in a browser window

- [x] 2.1 Move `find_browser` from `book.py` to a `browser.py` module and add the macOS paths of Chrome, Edge and
  Chromium. Verify that the browser tests pass from the new place.
- [x] 2.2 Add the DevTools client over a private pipe with the standard library in `browser.py`. Verify with tests over
  local pipes: split messages, long messages, events between replies, an error reply, a reply that does not come and a
  closed connection.
- [x] 2.3 Add the login window as described in design decisions 1 to 3, with a limit of five minutes. Verify with a fake
  client: success, a cookie of another host, a closed window, the time limit, and the deleted profile in each case.
- [x] 2.4 Connect it to `login`, with `--paste`, the fallback without a browser, and `--from-file`. Verify with tests
  that an unfinished login keeps the stored token and that no output contains a token.
- [x] 2.5 Rewrite the login steps and the troubleshooting table in `README.md`, and update `docs/development.md`. Verify
  the commands against `login --help`.

## 3. First configuration and branding

- [x] 3.1 Add `branding.py`: pure functions that check the theme name, the logo name, the colour and the logo file.
  Verify with tests for valid values, paths, other hosts, non-hexadecimal colours, wrong file types and files over 1 MB.
- [x] 3.2 Fetch the theme, manifest, style sheet and logo from the portal's own host without a token, and store them in
  `_data/branding/`. Verify with a fake portal, including a missing file, and that `verify` and the list of providers
  ignore the new folder.
- [x] 3.3 Add `init` as described in design decision 4. Verify with tests: a new configuration, a name without an
  address, a Windows path that reads back the same, an existing configuration that stays identical, and a portal that
  does not answer.
- [x] 3.4 Describe `init` in `README.md` as the first step after installation, and the modules in `docs/development.md`.
  Verify the commands against `init --help`.

## 4. Yearbook branding and styles

- [x] 4.1 Wrap each report in the book HTML in an element with a class, the provider key and the colour variable, and
  show the display name and logo. Verify with HTML tests for one provider, two providers, no branding and a logo
  background.
- [x] 4.2 Make the cover from the providers of that child and year. Verify with tests for one provider, two providers
  and a provider that only another child has.
- [x] 4.3 Add `[book] style` with `classic` or a style sheet. Verify with tests that an own style sheet replaces
  `classic`, and that a missing file is an error before any book is written.
- [x] 4.4 Print a book from made-up data with an installed browser and check the cover, the logos and the colours by
  eye. Verify that the PDF of a year with two providers matches the scenarios of the yearbook spec.
- [x] 4.5 Document the class, the provider attribute and the colour variable in `docs/yearbook-style.md`, with a short
  example, and link it from `README.md`. Describe `name`, `color`, `logo` and `style` in the README configuration
  section. Verify that the example style sheet prints a book and that the README example loads in a test.

## 5. Publishing

- [x] 5.1 Add an MIT `LICENSE` and the licence field in `pyproject.toml`. Verify that `uv build` includes the licence.
- [x] 5.2 Complete `README.md` for a parent who can use a terminal: installation with `uv tool install`, `init`,
  `login`, `fetch` and `book`, the configuration path written out for Windows, and which systems were tested. Verify by
  following it from top to bottom against the command help.
- [x] 5.3 Name example providers with their portal addresses in `README.md` (Bink, Kappio, Kosmo, Partou and Prokino, in
  alphabetical order), and say that other Konnect portals work the same way. State that the project is not affiliated
  with Konnect or any provider, and mention Konnect's own photo download. Verify each address against a public source or
  the check in 6.1.
- [x] 5.4 Check the project name and the provider names against the trademark registers of BOIP and EUIPO. Verify that
  the result, with its date, is reported to the maintainer before publishing.
- [x] 5.5 Check all tracked files and the whole git history, including author data, for names, addresses, paths and
  tokens. Verify that the report has no open findings.

## 6. Live checks

Every task in this group needs the maintainer's explicit authorization at that moment.

- [x] 6.1 Request the public theme of each portal named in `README.md`, without logging in. Verify that each one
  answers, and correct the README when one does not.
- [x] 6.2 Run `init` on an existing configuration. Verify that the file stays identical and that the branding of each
  provider is stored.
- [x] 6.3 Log in to one real portal through the browser window. Verify that the token is accepted, the window closes and
  the profile is deleted.
- [x] 6.4 Run `fetch`, `verify` and `book` on the real archive. Verify `0 problems` and that the maintainer approves a
  book.
- [x] 6.5 Install from the public repository with `uv tool install` in a clean folder after the maintainer has published
  it. Verify that `ouderportaal-archive --help` runs.

## 7. Findings of the live checks

- [x] 7.1 Treat HTTP 400 at a token refresh as an ended session, like 401 and 403. Verify with tests that the message
  asks the user to log in again, and record the answer and the lifetime of a refreshed token in `docs/portal-api.md`.
- [x] 7.2 Let `fetch` continue with the other providers when one cannot be read, report each failure and end with an
  error. Verify with tests for a first and a last provider that fails, and describe it in `README.md`, together with the
  60 minutes that a session lasts.
- [x] 7.3 Stop `fetch` at a write error, so that a full disk leads to no further downloads and no duplicate photos.
  Verify with a test that a second run after a write error completes the archive without duplicates.
- [x] 7.4 Report an answer of the portal with an unexpected shape as a failure of that provider, keep links out of error
  messages, and refuse `manifest` as a provider key. Verify with a test for each.
