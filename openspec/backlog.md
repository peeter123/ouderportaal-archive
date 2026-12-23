# Backlog

Ideas that are not started. Each one becomes an OpenSpec change when it is picked up.

## More output on request

Added on 2026-12-23 by the maintainer.

There is no switch for more output. `fetch` shows a summary per provider and a line after every 25 downloads, so a long
run or a problem is hard to follow.

- Add a switch such as `--verbose` that shows each step: the pages of the timeline and album that are read, each photo
  with its file name, retries and waiting times, and the reports that are written.
- To decide: one level or more, for all commands or only `fetch`, and whether the output also goes to a file.
- The output never contains a token or a signed link, because people paste it in public issues.

## Check the fields of portal answers

Added on 2026-12-23, from the review of `prepare-public-release`.

An answer with a missing field, such as a card without `date` or a photo without `fullSizeUrl`, ends the run with a
traceback, and the other providers are not read. The incomplete data is already stored in `_data` by then, so `book`
can fail as well until the portal answers normally.

- Check the required fields before anything is stored, and report a failure of that provider.

## Specs for the existing commands

Added on 2026-12-23, left out of `prepare-public-release`.

`openspec/specs/` covers the session, the configuration and the yearbook. Write baseline specs for `fetch`, `verify` and
the day reports, from the code and tests.

## Test on Linux and macOS

Added on 2026-12-23, left out of `prepare-public-release`.

The tool is tested on Windows only. The start of the login window differs on Linux and macOS and has never run there.

- Run the test suite on both systems. One test starts a Python process over the same pipes as the browser.
- Log in through the window, print a book, and update the README with the result.
- A browser installed as a snap has its own temporary folder, which may break the login window.
