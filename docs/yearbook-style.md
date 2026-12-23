# Yearbook style

A book is one HTML page that a browser prints to PDF. A style sheet sets how it looks. The built-in style is
`classic`. To use your own, set its path in `config.toml`:

```toml
[book]
style = "book.css"
```

A relative path starts in the folder of `config.toml`. Your style sheet replaces `classic` completely, so it also sets
the page size and the size of the logos and photos. The tool copies the style sheet next to the page, so a relative
`url()` in it does not work.

## Parts of a book

| Selector | Part |
| --- | --- |
| `.cover` | The first page, with `h1` for the child and `p` for the year |
| `.single-provider` | The cover of a book with one provider |
| `.multiple-providers` | The cover of a book with more providers |
| `.logos` | The row of logos on the cover, absent without logos |
| `.cover-name` | A `span` in that row with the display name of a provider without a logo |
| `.logo` | A logo, an `img` on the cover and in the heading of a report |
| `h2` | The date above the reports of a day |
| `.report` | What one provider recorded on one day |
| `.provider-name` | The display name in the `h3` heading of a report |
| `.author` | Who wrote the report, when the portal says so |
| `.photos` | The photos of a report |

The moments of a day are a list, `ul`, inside the report. Dates and other fixed texts are in Dutch.

## Providers

Each `.report` has the attribute `data-provider` with the provider name from the configuration, such as
`data-provider="myprovider"`. Its main colour is in the CSS variable `--provider-color`. The variable is absent when the
provider has no colour, so give it a fallback: `var(--provider-color, #ccc)`.

A main colour can be light. Use it for lines and areas rather than for text.

A logo that needs a coloured background has that colour set on the `img` itself.

## Covers

The providers of a book are those with reports of that child in that year.

- One provider: the cover has the class `single-provider`, the attribute `data-provider` and `--provider-color`.
- More providers: the cover has the class `multiple-providers`, no attribute and no colour. Its logos are side by side,
  in the order of the provider names. A provider without a logo has its display name there, in a `span` with the class
  `cover-name`. When no provider has a logo, the cover has only the child and the year.

## Example

```css
@page { size: A4; margin: 18mm; }
body { font: 11pt/1.5 Georgia, serif; color: #222; margin: 0; }

.cover { height: 250mm; box-sizing: border-box; padding-top: 70mm; text-align: center; }
.cover h1 { font-size: 40pt; } .cover p { font-size: 18pt; }
.single-provider { border-top: 8mm solid var(--provider-color, #ccc); }
.multiple-providers { border-top: 8mm solid #ccc; }
.logos { display: flex; justify-content: center; align-items: center; gap: 10mm; margin-top: 20mm; }
.logo { height: 9mm; max-width: 50mm; object-fit: contain; box-sizing: border-box; padding: 1mm; vertical-align: middle;
  margin-right: 2mm; }
.logos .logo { height: 30mm; max-width: 70mm; padding: 4mm; }
.cover-name { font-size: 18pt; }

h2 { font-size: 14pt; break-after: avoid; }
h3 { font-size: 10pt; break-after: avoid; }
.report { border-top: 1mm solid var(--provider-color, #ccc); padding-top: 2mm; margin-bottom: 8mm; }
.report[data-provider="myprovider"] h3 { background: #f6f6f6; padding: 2mm; }
.author { font-weight: normal; }
.photos img { height: 55mm; max-width: 100%; margin: 0 2mm 2mm 0; break-inside: avoid; }
```
