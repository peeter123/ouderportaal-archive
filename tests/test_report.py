from ouderportaal_archive.report import Entry, Moment, escape, markdown, moments, text_lines

RHYTHM = (
    "<table class='day-rythm-moment'><tr><td class='day-rythm-icon-journal-cell'><div class='icon'></div></td>"
    "<td class='day-rythm-moment-journal-cell'><div class='moment-title'><span class='moment-title-span'>09:10 Fruit"
    "</span><span class='moment-subtitle'>(half)</span></div><div class='moment-entry-description'>1 Fruit </div>"
    "<div class='moment-remarks'>Peer &amp; appel</div></td></tr></table>"
    "<table class='day-rythm-moment'><tr><td><div class='moment-title'><span class='moment-title-span'>12:00 Slapen"
    "</span></div><div class='moment-remarks'></div></td></tr></table>"
)


def test_moments():
    assert moments(RHYTHM) == [Moment("09:10 Fruit (half)", ["1 Fruit", "Peer & appel"]), Moment("12:00 Slapen")]


def test_text_lines():
    assert text_lines("<p>Hoi <b>daar</b></p><p>een<br/>twee</p><p></p>") == ["Hoi daar", "een", "twee"]
    assert text_lines(None) == []


def test_escape():
    assert escape("*a* [b]") == r"\*a\* \[b\]"
    assert escape("12. keer") == r"12\. keer"
    assert escape("# kop") == r"\# kop"


def test_markdown():
    entry = Entry("demo", "Juf", ["Leuke dag"], [Moment("09:10 Fruit", ["1 Fruit"])], ["a.jpg", "b.mp4"])
    text = markdown("Kind", "2026-03-04", [entry])
    assert text.startswith("# Kind, 2026-03-04\n\n## Demo\n\nGeschreven door: Juf\n\nLeuke dag\n")
    assert "- **09:10 Fruit**: 1 Fruit\n" in text
    assert "![a.jpg](a.jpg)" in text and "\n[b.mp4](b.mp4)" in text
