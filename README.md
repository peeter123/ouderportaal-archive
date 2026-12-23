# Ouderportaal Archive

Ouderportaal Archive keeps a local copy of what childcare providers share in a Konnect parent portal
(`<provider>.ouderportaal.nl`). It is for parents who want to keep every photo, video and day report, also after
access to the portal ends. It only reads from the portal.

- Photos and videos in full size, filed by date
- One Markdown report per child per day
- One PDF book per child per year

## Requirements

- A parent account on a Konnect portal
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads). You do not
  have to install Python yourself.
- Microsoft Edge, Google Chrome or Chromium, for the login window and the PDF books

The tool is tested on Windows with Microsoft Edge and Google Chrome. Linux and macOS are untested. The login window is
tested on Windows: with Microsoft Edge on a real portal, and with Google Chrome on a local test page.

Examples of portals on Konnect:

| Provider | Portal address |
| --- | --- |
| Bink | `bink.ouderportaal.nl` |
| Kappio | `mijnkappio.ouderportaal.nl` |
| Kosmo | `kosmo.ouderportaal.nl` |
| Partou | `partou.ouderportaal.nl` |
| Prokino | `prokino.ouderportaal.nl` |

As far as known, other portals below `ouderportaal.nl` work the same way. This project is not affiliated with or
endorsed by Ovivio (formerly KidsKonnect), the company behind Konnect, or any provider. The names belong to their
owners. Konnect's app can e-mail you a link to download the photos of a period you choose, and one for the diary with
the day reports. That may be enough for you.

## Installation

1. Install uv and Git with the links under Requirements, and open a new terminal.
2. Run `uv tool install git+https://github.com/peeter123/ouderportaal-archive`. This installs the
   `ouderportaal-archive` command. If uv warns that its folder is not on `PATH`, run `uv tool update-shell` and open a
   new terminal.
3. Run `ouderportaal-archive init`.
4. Enter the folder for the archive.
5. Enter the address of each portal, such as `https://myprovider.ouderportaal.nl` or only `myprovider`. End with an
   empty line.

`init` creates the archive folder and writes the [configuration file](#configuration). It does not change a
configuration file that exists. It also fetches the logo and colour of each portal, so run it again after you add a
provider. A provider is the first part of the portal's address: `myprovider` for `myprovider.ouderportaal.nl`.

To update the tool, run `uv tool upgrade ouderportaal-archive`. To remove it, run
`uv tool uninstall ouderportaal-archive`. Removing the tool keeps your configuration and archive.

## Usage

### Log in

1. Run `ouderportaal-archive login myprovider`.
2. Log in to the portal in the browser window that opens. Do not log out.
3. Wait until the window closes by itself. The tool shows `myprovider: logged in` and until when the session is valid.

You type your password only in the portal's own page. The window uses a temporary browser profile, which the tool
deletes afterwards. You have five minutes to log in.

With another browser, paste the token instead. Open a private window, log in to the portal and press F12. Copy the value
of the cookie `__Host-refresh_token`, under **Application** > **Cookies** in Edge and Chrome, or **Storage** >
**Cookies** in Firefox. Close the window without logging out, run
`ouderportaal-archive login myprovider --paste` and paste the value.

The tool also asks for the value when it finds no Edge, Chrome or Chromium. To read it from a file, use
`--from-file <file>` and delete the file afterwards. A session lasts 60 minutes after the tool last renewed it, which
`login` and `fetch` do at their start, so you need to log in before most runs.

### Download

```sh
ouderportaal-archive fetch
```

For each portal, the tool ends with a line such as `myprovider: 12 downloaded, 0 failed, 5 reports`. The first run
downloads everything. Later runs download only what is new, and a run that was interrupted continues where it stopped.
When one portal cannot be read, `fetch` reports it, goes on with the other portals and ends with an error. Add
`--limit 10` for a small trial. After a trial, `verify` lists the other photos as `not downloaded`, which is normal.

```text
<archive>/
  2026/2026-03/2026-03-04_myprovider_01.jpg   photo or video
  2026/2026-03/2026-03-04_Child.md            day report
  Jaaroverzicht/Child 2026.pdf                PDF book
  _data/                                      portal data and the list of files with checksums
```

A photo without a capture date gets the day from the portal, at 12:00. The image itself is not changed.

### Check the archive

```sh
ouderportaal-archive verify
```

This compares the files with the portal data and their checksums, and ends with `0 problems` when all is well.

### Make the PDF books

```sh
ouderportaal-archive book --year 2026
```

This writes one PDF per child in `Jaaroverzicht` and shows a line such as `Child 2026.pdf: 40 days`. Leave out `--year`
for all years.

## Configuration

The configuration folder is `~/.config/ouderportaal-archive`, on Windows
`%USERPROFILE%\.config\ouderportaal-archive`, which you can paste in the address bar of Explorer. `init` writes
`config.toml` there, and you can also write or change it yourself. Give the providers either as a list, such as
`providers = ["myprovider", "otherprovider"]`, or as one table each for settings per provider. When you add tables,
remove the `providers = [...]` line, because both together are an error.

```toml
archive = "/path/to/archive"  # on Windows in single quotes: 'C:\Users\you\Pictures\Archive'

[providers.myprovider]
url = "https://myportal.ouderportaal.nl"
name = "My Provider"
color = "#0a7d5a"
logo = "logos/myprovider.svg"
```

| Setting | Required | Description |
| --- | --- | --- |
| `archive` | yes | Folder of the archive |
| `providers` | yes | Portals that `fetch` reads |
| `browser` | no | Path of the browser for the login window and the books, above the first `[` line |
| `url` | no | Address of the portal, if it is not `https://<provider>.ouderportaal.nl` |
| `name` | no | Display name in the books; by default the provider with a capital |
| `color` | no | Main colour in the books, `#` with 3 or 6 hexadecimal digits |
| `logo` | no | SVG, PNG or JPEG file of at most 1 MB and 20 million pixels |
| `style` in `[book]` | no | `classic`, the default, or the path of your own [style sheet](docs/yearbook-style.md) |

`color` and `logo` replace what `init` fetched. A relative `logo` or `style` path starts in the configuration folder.
An address must start with `https://`, have a host below `ouderportaal.nl`, and have no user name, port or path.

The name of a table, such as `myprovider`, is the provider in commands and file names, also when its address differs. Do
not rename it later: `fetch` would download everything again under other names.

The configuration folder also holds the session tokens, in `.token` files. These give access to your parent account, so
keep that folder out of backups and synced folders that others can read. The archive holds personal data of children.
Think about where you store it and who you share it with.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| The terminal does not find `ouderportaal-archive` | The folder of uv tools is not on `PATH` | Run `uv tool update-shell` and open a new terminal |
| `Git executable not found` | Git is not installed | Install Git and run the installation again |
| `No configuration file` | `init` has not run | Run `ouderportaal-archive init` |
| `The session for ... has ended` | The refresh token expired or was not accepted | Log in again |
| `the browser stopped responding` | The browser gave no answer within 60 seconds after the start, or within ten seconds later on | Log in again, or paste the token |
| `No Chromium browser found` | Edge, Chrome and Chromium are not in their usual place | Set `browser`, or paste the token |
| `Could not delete the temporary browser profile` | The browser still holds files in it | Close that browser and delete the folder |
| `Media download failed: HTTP 403` | The photo link expired during a long run | Run `fetch` again |
| A folder `ouderportaal-login-...` stays in `%TEMP%`, `$TMPDIR` or `/tmp` | The tool was killed during a login, and the folder can hold the session | Close the login window and delete the folder |

## Limitations

- A photo you delete from the archive is downloaded again on the next run while the portal still has it.
- Videos are in the archive and the day reports, but not in the PDF books.
- Messages, newsletters and invoices are not archived.

## Documentation

- [Yearbook style](docs/yearbook-style.md): your own style sheet for the books
- [Portal API](docs/portal-api.md): the calls this tool uses
- [Development](docs/development.md): work from a clone, tests and code checks

## License

[MIT](LICENSE)
