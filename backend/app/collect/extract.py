"""Readable page text from an official-source HTML page.

The snapshot body is what every excerpt is matched against, so extraction is
narrow by design: drop scripts, styles and page chrome, keep block structure as
line breaks, and never let inline markup split a sentence. CMS templates also
leave escaped markup behind (``</p>\\n<h3>`` inside a JSON field), so a second
pass strips tags that survived unescaping.

Preferring a page's ``main`` region keeps navigation and search chrome out of
the retained text; when a page has no usable main region the whole body is kept,
because a noisy snapshot still quotes real text while a truncated one invents
silence.

Four renderings exist, named by parser version, because a snapshot's body is
matched against excerpts and compared by the monitor: changing the rendering of
an already-retained page would look like a source change. ``html-text/1`` is
kept byte-for-byte. ``html-text/2`` also:

* renders each table row as one line, cells joined by `` | `` (empty cells
  dropped, line breaks inside a cell become spaces), so a row's label, amount,
  currency and date stay together for a single-line quote;
* drops elements hidden from readers (``aria-hidden="true"``, ``hidden``) and
  component configuration fields (``data-slot`` names such as
  ``appliedCssClassNames``, ``srcset``, ``linkTarget``, ``isInvisible``);
* removes template debug text (``ispopup: false``) and icon-tile scaffolding
  (``Link URL:``, ``Icon: /path.svg``, the ``Title :``/``Description :`` labels).

``html-text/3`` corrects one fault in version
2: accordions and tabs keep their closed panels in the page with ``hidden`` or
``aria-hidden``, and version 2 dropped them, losing whole eligibility sections.
Version 3 keeps a hidden block of content and still drops hidden inline
decoration and navigation.

``html-text/4`` (the default for new collections) puts the page's own heading first when the
template keeps it outside the main region and the text would otherwise never name its subject.

Nothing in ``html-text/2`` or later rewrites page wording: it only removes non-content
and joins table cells that the page lays out side by side.
"""

import html
import re
from html.parser import HTMLParser

# Subtrees whose text is never page content.
SUBTREES_DROPPED = frozenset(
    {
        "audio",
        "button",
        "canvas",
        "embed",
        "form",
        "head",
        "iframe",
        "math",
        "noscript",
        "object",
        "option",
        "script",
        "select",
        "style",
        "svg",
        "template",
        "textarea",
        "video",
    }
)

# Site furniture that surrounds the content.
CHROME = frozenset({"aside", "footer", "header", "nav"})

BLOCK = frozenset(
    {
        "address",
        "article",
        "blockquote",
        "br",
        "caption",
        "dd",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)

MAIN = frozenset({"article", "main"})

PARSER_V1 = "html-text/1"
PARSER_V2 = "html-text/2"
PARSER_V3 = "html-text/3"
PARSER_V4 = "html-text/4"
PARSER_VERSIONS = (PARSER_V1, PARSER_V2, PARSER_V3, PARSER_V4)

# html-text/2: component configuration slots (not page content).
CONFIG_SLOT = re.compile(
    r"(?i)(css|class|srcset|^img$|^image|icon|^alt$|^pos[xy]$|target|type$|"
    r"invisible|^is[A-Z]|priority|width|height|^id$|url$|href)"
)
DEBUG_TOKEN = re.compile(r"\bispopup:\s*(?:true|false)?", re.I)
ASSET_PATH = r"/(?:content|etc|assets|sites|media|dam)/\S+\.(?:svg|png|jpe?g|gif|webp)"
NOISE_LINE = re.compile(
    r"^(?:" + ASSET_PATH + r"|Icon:(?:\s*" + ASSET_PATH + r")?|Link URL:|true|false)$", re.I
)
INLINE_ASSET = re.compile(r"\s*(?:\b(?:true|false)\s+)?" + ASSET_PATH, re.I)
TILE_LABEL = re.compile(r"^(?:Title|Description)\s+:\s+")
CELL = frozenset({"td", "th"})

EMBEDDED_TAG = re.compile(r"</?[a-zA-Z][^<>]{0,200}>")
HEADING = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.I | re.S)
SPACE = re.compile(r"[^\S\n]+")
BLANK_LINES = re.compile(r"\n{2,}")
ESCAPED_NEWLINE = re.compile(r"\\[rn]")


class _Renderer(HTMLParser):
    """Collect text, breaking on block elements and skipping chrome."""

    def __init__(self, *, only_main: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.only_main = only_main
        self.chunks: list[str] = []
        self._dropped: list[str] = []
        self._main: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SUBTREES_DROPPED:
            self._dropped.append(tag)
            return
        if tag in CHROME:
            self._dropped.append(tag)
            return
        if tag in MAIN or dict(attrs).get("role") == "main":
            self._main.append(tag)
        self._emit_break(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._emit_break(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._dropped and self._dropped[-1] == tag:
            self._dropped.pop()
            return
        if self._main and self._main[-1] == tag:
            self._main.pop()
        self._emit_break(tag)

    def handle_data(self, data: str) -> None:
        if self._dropped:
            return
        if self.only_main and not self._main:
            return
        self.chunks.append(data)

    def _emit_break(self, tag: str) -> None:
        if self._dropped or tag not in BLOCK:
            return
        if self.only_main and not self._main:
            return
        self.chunks.append("\n")


class _RendererV2(_Renderer):
    """html-text/2: hidden and configuration elements dropped, table rows kept whole."""

    # Elements that never have an end tag, so they cannot open a dropped subtree.
    VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input",
                      "link", "meta", "source", "track", "wbr"})

    def __init__(self, *, only_main: bool) -> None:
        super().__init__(only_main=only_main)
        self._hidden: list[str] = []   # tags of open hidden/config subtrees
        self._rows: list[list[list[str]]] = []  # open rows -> cells -> chunks
        self._cell_depth: list[int] = []

    def _is_hidden(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        values = dict(attrs)
        if values.get("aria-hidden") == "true" or "hidden" in values:
            return True
        slot = values.get("data-slot")
        return bool(slot and CONFIG_SLOT.search(slot))

    def handle_starttag(self, tag, attrs):
        if self._hidden:
            if tag not in self.VOID:
                self._hidden.append(tag)
            return
        if tag not in self.VOID and self._is_hidden(tag, attrs) and not self._dropped:
            self._hidden.append(tag)
            return
        if not self._dropped and self._rows is not None:
            if tag == "tr":
                self._rows.append([])
                return
            if tag in CELL and self._rows:
                self._rows[-1].append([])
                return
        super().handle_starttag(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        if self._hidden:
            return
        super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag):
        if self._hidden:
            if self._hidden[-1] == tag:
                self._hidden.pop()
            elif tag in self._hidden:  # unclosed children: unwind to the match
                while self._hidden and self._hidden.pop() != tag:
                    pass
            return
        if not self._dropped and tag in CELL and self._rows:
            return
        if not self._dropped and tag == "tr" and self._rows:
            cells = [" ".join("".join(chunks).split()) for chunks in self._rows.pop()]
            line = " | ".join(cell for cell in cells if cell)
            self._write("\n" + line + "\n" if line else "\n")
            return
        super().handle_endtag(tag)

    def handle_data(self, data):
        if self._hidden or self._dropped:
            return
        if self.only_main and not self._main:
            return
        self._write(data)

    def _emit_break(self, tag):
        if self._dropped or tag not in BLOCK:
            return
        if self.only_main and not self._main:
            return
        # Inside a table cell a block break is only a space.
        self._write(" " if self._rows and self._rows[-1] else "\n")

    def _write(self, text):
        if self._rows and self._rows[-1]:
            self._rows[-1][-1].append(text)
        else:
            self.chunks.append(text)


class _RendererV3(_RendererV2):
    """html-text/3: a collapsed panel is page content; hidden decoration is not."""

    PANELS = frozenset({"article", "dd", "div", "dl", "li", "ol", "p", "section",
                        "table", "tbody", "td", "tr", "ul"})

    def _is_hidden(self, tag, attrs):
        slot = dict(attrs).get("data-slot")
        if slot and CONFIG_SLOT.search(slot):
            return True
        return tag not in self.PANELS and super()._is_hidden(tag, attrs)


_RENDERERS = {PARSER_V1: _Renderer, PARSER_V2: _RendererV2, PARSER_V3: _RendererV3, PARSER_V4: _RendererV3}


def extract_text(markup: str, parser_version: str = PARSER_V4) -> str:
    """Return the readable text of ``markup``, or ``""`` when there is none."""

    if parser_version not in PARSER_VERSIONS:
        raise ValueError(f"unknown parser version {parser_version!r}")
    preferred = _render(markup, only_main=True, version=parser_version)
    text = preferred if len(preferred) >= 400 else _render(markup, only_main=False, version=parser_version)
    if parser_version != PARSER_V4 or not text:
        return text
    heading = next((h for m in HEADING.finditer(markup) if (h := " ".join(html.unescape(EMBEDDED_TAG.sub(" ", m[1])).split()))), "")
    named = heading.casefold() in " ".join(text.split()).casefold()
    return text if not heading or named or len(heading) > 300 else f"{heading}\n{text}"


def _render(markup: str, *, only_main: bool, version: str = PARSER_V1) -> str:
    renderer = _RENDERERS[version](only_main=only_main)
    renderer.feed(markup)
    renderer.close()

    text = "".join(renderer.chunks)
    for _ in range(2):
        text = ESCAPED_NEWLINE.sub("\n", text)
        text = EMBEDDED_TAG.sub("\n", text)
        text = html.unescape(text)

    text = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\r", "\n")
    lines = (SPACE.sub(" ", line).strip() for line in text.split("\n"))
    if version != PARSER_V1:
        lines = (_clean_line(line) for line in lines)
    return BLANK_LINES.sub("\n", "\n".join(line for line in lines if line)).strip()


def _clean_line(line: str) -> str:
    """html-text/2 line cleanup: template residue only, never page wording."""

    line = DEBUG_TOKEN.sub(" ", line)
    line = INLINE_ASSET.sub("", line)
    line = SPACE.sub(" ", line).strip()
    if NOISE_LINE.match(line):
        return ""
    return TILE_LABEL.sub("", line)


__all__ = ["PARSER_V1", "PARSER_V2", "PARSER_V3", "PARSER_V4", "PARSER_VERSIONS", "extract_text"]
