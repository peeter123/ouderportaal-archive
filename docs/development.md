# Development

## Work from a clone

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads).
2. Run `git clone https://github.com/peeter123/ouderportaal-archive`.
3. Go into the folder with `cd ouderportaal-archive`.
4. Run `uv run ouderportaal-archive --help`. This shows the commands.

Run every command as `uv run ouderportaal-archive <command>`. A run from the clone uses the same configuration folder as
an installed tool.

## Checks

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests run offline with made-up data. `uv.lock` pins the tools, and `exclude-newer` in `pyproject.toml` keeps out
releases younger than three days.

| Module | Task |
| --- | --- |
| `config.py` | Configuration file and portal addresses |
| `branding.py` | Logo and colour of a provider: checks, fetching and storage |
| `portal.py` | Session and read-only calls |
| `browser.py` | Finding a Chromium browser, the login window and its DevTools client |
| `archive.py` | Files, stored portal data and checks |
| `media.py` | File types and capture dates |
| `report.py` | Portal HTML to Markdown |
| `book.py` | PDF books and the `classic` style |
| `cli.py` | Commands |

## Branding

`init` reads the theme files of each portal, as in [Portal API](portal-api.md#branding). These requests have no token
or cookie, follow no redirect and have a maximum length. The theme name and logo name come from the portal, so each must
be one plain path segment. Pillow must read a PNG or JPEG logo, with at most 20 million pixels. The first definition of
a colour in `main.css` counts.

The result is in `<archive>/_data/branding/`: `<provider>.json` with the colour, the logo file name and the logo
background, and the logo as `<provider>.svg`, `.png` or `.jpg`. Each part is optional. A provider without the JSON
file has no stored branding, and `init` fetches it. The JSON file is written after the logo. Network trouble stores
nothing for that provider.

`load_branding` merges the stored branding with the provider settings. The settings win, and the stored logo background
does not apply to a logo from the settings.

## Books

`make_books` reads the branding and the style sheet before it makes the first book, so that an error in the configuration
changes no book. It then writes the page, `style.css`, the logos and the small photos to a temporary folder, prints there
and writes the PDF into the archive in one step. The logos get the name `logo-<provider>` and appear only in `img` elements, so a
script in an SVG does not run. The names that a style sheet can use are in [Yearbook style](yearbook-style.md).

## Login window

`login` starts the browser on the portal with a temporary profile and `--remote-debugging-pipe`. The tool and the
browser exchange messages of the Chrome DevTools Protocol over two private pipes. No network port is opened, so no other
program can connect. Each message is JSON and ends with a zero byte.

- On Windows the browser inherits only its own two pipe handles, named in `--remote-debugging-io-pipes`.
- On Linux and macOS it reads file descriptor 3 and writes 4.

The tool polls `Target.getTargets` and then `Storage.getCookies` until the refresh cookie of that portal is there. When
a page was open and none is left, the user has closed the window. A thread reads the replies, because a pipe read has no
time limit of its own. The first reply may take 60 seconds, because it includes the start of the browser. A later reply
may take ten seconds and the whole login five minutes. Error messages never contain a part of a reply, because it can
hold a token.

At the end the tool closes the browser, kills its own browser process if that does not work, and deletes the profile.
A second Ctrl+C does not skip this.

The tests use a small Python process in place of a browser. The start on Linux and macOS is not tested with a real
browser.
