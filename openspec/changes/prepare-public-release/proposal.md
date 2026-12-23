# Proposal

Status: implemented, 2026-12-23. Publishing is open.

## Why

The tool works for one family. Other parents with a Konnect parent portal have the same need, but getting a session
takes developer tools, the book has one fixed layout, and the repository is not ready to be published.

## What Changes

1. **Login workflow.** `login` opens a browser window on the portal, the user logs in, and the tool reads the refresh
   token. Pasting the cookie stays as the fallback.
2. **Storage path.** `archive` in `config.toml` stays the only storage setting, and the layout inside the archive is
   fixed. An `init` command asks for the folder and makes the first configuration.
3. **Yearbook styling.** The book shows each provider's name, logo and colour, and users can supply their own style
   sheet. A year with one provider gets a branded cover, a year with more providers a neutral cover with all logos.
4. **Providers.** A provider is a name that becomes `https://<name>.ouderportaal.nl`. Users can configure a URL, a
   display name and branding per provider. `init` fetches the logo and colour from the portal's login page.
5. **README.** A README that takes a parent from nothing to a first archive and book. The reader can use a terminal, but
   does not need to know Python. Installation is with `uv tool install` from the public repository. It
   names example providers, and states that the project is not affiliated with them or with Konnect.

Also needed before publishing: the MIT licence, a check for private data in the files and the git history, and a check
of the project name against vendor trademarks.

## Capabilities

### New Capabilities

- `portal-session`: getting, storing and renewing a session per provider
- `configuration`: the configuration file, the storage path and the providers
- `yearbook`: PDF books, their style and the provider branding

### Modified Capabilities

None.

## Impact

- Code: `cli.py`, `portal.py`, `archive.py` and `book.py`, and the modules `config.py`, `browser.py` and `branding.py`.
- Existing configuration files, tokens and archives keep working. A provider's name is part of file names, manifest
  keys and the stored portal data, so a URL can change but a name cannot without a migration.
- Archives: `init` adds the fetched branding in `_data/branding/`; existing files stay as they are.
- Dependencies: none for the login; a spike showed that the standard library is enough (see `design.md`).
- Real portal: the login workflow needs one authorized live login to verify, and `init` an authorized run. Tests stay
  offline.
- Safety: a configurable URL decides where a token is sent, so the rules for accepted URLs belong in the design.

## Existing tools

A first web search on 2026-12-23 found no open-source tool that archives a Konnect portal. Konnect's own manual
describes a download of the photos of a period, and of the diary with the day reports, through an e-mailed link. It is
an export by hand, without a local archive that is kept up to date or a book.

## Out of scope

- A check of the required fields in the portal's answers before they are stored. This can be a follow-up change.
- A graphical interface or an installer. No follow-up change is planned.
- Specs for the existing `fetch`, `verify` and day reports. These can be a follow-up change.
- Book settings for the content or a cover photo. These can be a follow-up change.
- HTML templates and more built-in styles. These can be a follow-up change.
- Publishing on PyPI. This can be a follow-up change.
- Archiving messages, newsletters and invoices. No follow-up change is planned.
- Portals outside `ouderportaal.nl`, and output texts in another language than Dutch. No follow-up change is planned.
- Portals that do not run on Konnect. No follow-up change is planned.
