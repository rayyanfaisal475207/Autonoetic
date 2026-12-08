"""HTML email bodies to plain text, with quoted blocks set aside.

Mail clients wrap the quoted earlier message in ``<blockquote>`` or a ``gmail_quote`` /
``yahoo_quoted`` container; that text goes to ``quoted``, not to the body. Scripts, styles and
the document head are dropped. Block elements end a line, so paragraphs survive.
"""

from html.parser import HTMLParser

_BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "footer",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "ol", "p", "pre", "section",
        "table", "tbody", "td", "th", "thead", "tr", "ul",
    }
)  # fmt: skip
_SKIPPED = frozenset({"script", "style", "head", "title", "noscript", "template"})
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_QUOTE_CLASSES = ("gmail_quote", "yahoo_quoted", "moz-cite-prefix")


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.body: list[str] = []
        self.quoted: list[str] = []
        self._stack: list[tuple[str, bool, bool]] = []  # (tag, opens a quote, opens a skip)

    def _in(self, quote: bool) -> bool:
        index = 1 if quote else 2
        return any(entry[index] for entry in self._stack)

    def _out(self) -> list[str]:
        return self.quoted if self._in(quote=True) else self.body

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = " ".join(value or "" for name, value in attrs if name == "class")
        opens_quote = tag == "blockquote" or any(c in classes for c in _QUOTE_CLASSES)
        if tag in _BLOCK_TAGS:
            self._out().append("\n")
        if tag not in _VOID:
            self._stack.append((tag, opens_quote, tag in _SKIPPED))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self._out().append("\n")

    def handle_endtag(self, tag: str) -> None:
        # Close the nearest open element with this name (HTML in mail is often unbalanced).
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                break
        if tag in _BLOCK_TAGS:
            self._out().append("\n")

    def handle_data(self, data: str) -> None:
        if not self._in(quote=False):
            self._out().append(data)


def _tidy(parts: list[str]) -> str:
    lines = [" ".join(line.split()) for line in "".join(parts).split("\n")]
    text = "\n".join(lines)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def html_to_text(html: str) -> tuple[str, str]:
    """(body text, quoted text) of an HTML email part."""
    extractor = _Extractor()
    extractor.feed(html)
    extractor.close()
    return _tidy(extractor.body), _tidy(extractor.quoted)
