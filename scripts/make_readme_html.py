"""Render the README, and the pages it links to, as the installer's offline documentation.

    python scripts/make_readme_html.py --repo-url URL [--sibling SRC[=DEST]]... [--out-dir DIR]

It writes readme.html, plus one page for every Markdown file of the repository the README links to
(docs/settings.md becomes settings.html), and for the files those pages link to in turn. Each page
is one self-contained HTML file: a sidebar listing the pages and the sections of the page in view,
search over the page's sections, light and dark themes that follow Windows (with a toggle), copy
buttons on code, collapsible changelog entries, and heading links. Its colours come from the app's
qml/components/Theme.qml, the local images are embedded, and its CSS and JavaScript are inline, so
the pages work from file:// with nothing fetched at build or view time. Web images (the badges)
become text.

A link to another rendered page goes to its HTML file beside it, so the .md links GitHub shows
work offline too. Other files in the repository link to the repository on GitHub, except the files
the installer copies beside the pages: --sibling LICENSE=LICENSE.txt links LICENSE to the local
LICENSE.txt.

The Markdown it reads is what the READMEs use, as GitHub renders it: ATX headings, paragraphs,
emphasis, strikethrough, code spans and fenced code, links and images (inline, not reference
style), bare URLs, bullet and ordered lists with nesting, block quotes, tables, rules, and raw
HTML blocks. A line of dashes is always a rule (setext headings aren't supported). A page whose
title is "Changelog" folds each of its h2 sections (one per version), newest open.

The same file is kept in gfgLock, gfgRoyal Media Downloader, gfgShield, and CC-Gen-Ultimate;
keep the copies identical. It needs only the standard library.
"""
from __future__ import annotations

import argparse
import base64
import html
import mimetypes
import pathlib
import posixpath
import re
import sys
import tomllib
import urllib.parse
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Theme.qml colours the page needs; every one is read from the app's theme.
THEME_COLORS = (
    "background", "surface", "surfaceAlt", "surfaceHover", "border", "borderStrong", "text",
    "textMuted", "textOnAccent", "accent", "accentFill", "accentHover", "accentSoft",
    "focusRing", "warning", "warningSoft", "scrim",
)
# The h2 section the sidebar replaces, and the one whose entries fold.
TOC_TITLE = "table of contents"
CHANGELOG_TITLE = "changelog"
CODE_LABELS = {
    "powershell": "PowerShell", "ps1": "PowerShell", "pwsh": "PowerShell", "bash": "Bash",
    "sh": "Shell", "shell": "Shell", "console": "Terminal", "cmd": "Command Prompt",
    "bat": "Command Prompt", "python": "Python", "py": "Python", "json": "JSON", "jsonc": "JSON",
    "toml": "TOML", "yaml": "YAML", "yml": "YAML", "ini": "INI", "xml": "XML", "html": "HTML",
    "css": "CSS", "js": "JavaScript", "javascript": "JavaScript", "ts": "TypeScript",
    "typescript": "TypeScript", "qml": "QML", "c": "C", "cpp": "C++", "markdown": "Markdown",
    "md": "Markdown", "diff": "Diff",
}
INLINE_TAGS = (
    "a|abbr|b|br|code|del|em|i|img|ins|kbd|mark|s|samp|small|span|strong|sub|sup|u|var"
)
BLOCK_TAGS = (
    "address|article|aside|blockquote|center|details|dialog|dd|div|dl|dt|figcaption|figure|"
    "footer|h[1-6]|header|hr|li|main|nav|ol|p|pre|section|summary|table|tbody|td|tfoot|th|"
    "thead|tr|ul"
)

FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})[ \t]*([^`]*?)[ \t]*$")
ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
QUOTE_RE = re.compile(r"^ {0,3}> ?")
LIST_RE = re.compile(r"^( {0,3})([-*+]|\d{1,9}[.)])([ \t]+|$)(.*)$")
HTML_BLOCK_RE = re.compile(rf"^ {{0,3}}(?:<!--|</?(?:{BLOCK_TAGS})(?:[\s/>]|$))", re.IGNORECASE)
HTML_LINE_RE = re.compile(r"^ {0,3}</?[A-Za-z][\w-]*(?:\s[^<>]*)?/?>\s*$")
TABLE_DELIM_RE = re.compile(r"^ {0,3}\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
INLINE_TAG_RE = re.compile(rf"</?(?:{INLINE_TAGS})(?:\s[^<>]*)?/?>", re.IGNORECASE)
AUTOLINK_RE = re.compile(r"<((?:https?|mailto):[^\s<>]+)>", re.IGNORECASE)
BARE_URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
ENTITY_RE = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
ATTR_RE = re.compile(r"""([A-Za-z_:][\w:.-]*)\s*=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+)""")
QML_COLOR_RE = re.compile(
    r'readonly\s+property\s+color\s+(\w+)\s*:\s*'
    r'(?:dark\s*\?\s*"(#[0-9a-fA-F]{6,8})"\s*:\s*"(#[0-9a-fA-F]{6,8})"|"(#[0-9a-fA-F]{6,8})")'
)
EMPHASIS = (
    (re.compile(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*"), r"<strong><em>\1</em></strong>"),
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w\x00])__(?=\S)(.+?)(?<=\S)__(?![\w\x00])"), r"<strong>\1</strong>"),
    (re.compile(r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*"), r"<em>\1</em>"),
    (re.compile(r"(?<![\w\x00])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w\x00])"), r"<em>\1</em>"),
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"), r"<del>\1</del>"),
)
PLACEHOLDER_RE = re.compile("\x00(\\d+)\x00")


class ReadmeError(Exception):
    """The README or the theme can't be turned into a page."""


# ── Markdown blocks ──────────────────────────────────────────────────────────────────────────


@dataclass
class Block:
    """One block of the README: kind is heading, paragraph, code, rule, quote, list, table, or html."""
    kind: str
    text: str = ""
    level: int = 0
    info: str = ""
    children: list[Block] = field(default_factory=list)
    items: list[list[Block]] = field(default_factory=list)
    ordered: bool = False
    start: int = 1
    tight: bool = True
    aligns: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_blank(line: str) -> bool:
    return not line.strip()


def _starts_block(line: str) -> bool:
    """Whether the line opens a block that ends a paragraph."""
    if FENCE_RE.match(line) or ATX_RE.match(line) or RULE_RE.match(line) or QUOTE_RE.match(line):
        return True
    if HTML_BLOCK_RE.match(line):
        return True
    item = LIST_RE.match(line)
    if item and item.group(4).strip():
        marker = item.group(2)
        return not marker[0].isdigit() or int(marker[:-1]) == 1
    return False


def _is_table_start(lines: list[str], i: int) -> bool:
    return (
        i + 1 < len(lines) and "|" in lines[i] and not _is_blank(lines[i])
        and bool(TABLE_DELIM_RE.match(lines[i + 1])) and "-" in lines[i + 1]
    )


def _split_row(line: str) -> list[str]:
    """A table row's cells, split on pipes that aren't escaped or inside a code span."""
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells: list[str] = []
    current: list[str] = []
    i = 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and i + 1 < len(row) and row[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if ch == "`":
            run = len(row[i:]) - len(row[i:].lstrip("`"))
            close = row.find("`" * run, i + run)
            if close != -1:
                current.append(row[i:close + run].replace("\\|", "|"))
                i = close + run
                continue
        if ch == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    cells.append("".join(current).strip())
    return cells


def _table_align(cell: str) -> str:
    left, right = cell.startswith(":"), cell.endswith(":")
    return "center" if left and right else "right" if right else "left" if left else ""


def parse_blocks(lines: list[str]) -> list[Block]:
    """Parse Markdown lines into blocks."""
    blocks: list[Block] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if _is_blank(line):
            i += 1
            continue
        fence = FENCE_RE.match(line)
        if fence:
            i = _parse_fence(lines, i, fence, blocks)
            continue
        heading = ATX_RE.match(line)
        if heading:
            blocks.append(Block("heading", text=(heading.group(2) or "").strip(),
                                level=len(heading.group(1))))
            i += 1
            continue
        if RULE_RE.match(line):
            blocks.append(Block("rule"))
            i += 1
            continue
        if HTML_BLOCK_RE.match(line) or HTML_LINE_RE.match(line):
            i = _parse_html(lines, i, blocks)
            continue
        if QUOTE_RE.match(line):
            i = _parse_quote(lines, i, blocks)
            continue
        if LIST_RE.match(line):
            i = _parse_list(lines, i, blocks)
            continue
        if _is_table_start(lines, i):
            i = _parse_table(lines, i, blocks)
            continue
        i = _parse_paragraph(lines, i, blocks)
    return blocks


def _parse_fence(lines: list[str], i: int, fence: re.Match[str], blocks: list[Block]) -> int:
    indent, marker = len(fence.group(1)), fence.group(2)
    body: list[str] = []
    i += 1
    while i < len(lines):
        close = re.match(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$", lines[i])
        if close:
            i += 1
            break
        line = lines[i]
        body.append(line[min(indent, _indent(line)):])
        i += 1
    blocks.append(Block("code", text="\n".join(body), info=fence.group(3).split(" ")[0].lower()))
    return i


def _parse_html(lines: list[str], i: int, blocks: list[Block]) -> int:
    body: list[str] = []
    comment = lines[i].lstrip().startswith("<!--")
    while i < len(lines):
        if not comment and _is_blank(lines[i]):
            break
        body.append(lines[i])
        i += 1
        if comment and "-->" in body[-1]:
            break
    blocks.append(Block("html", text="\n".join(body)))
    return i


def _parse_quote(lines: list[str], i: int, blocks: list[Block]) -> int:
    body: list[str] = []
    while i < len(lines) and not _is_blank(lines[i]):
        quoted = QUOTE_RE.match(lines[i])
        if quoted:
            body.append(lines[i][quoted.end():])
        elif _starts_block(lines[i]):
            break
        else:
            body.append(lines[i])
        i += 1
    blocks.append(Block("quote", children=parse_blocks(body)))
    return i


def _list_kind(marker: str) -> str:
    return marker[-1] if marker[0].isdigit() else marker


def _parse_list(lines: list[str], i: int, blocks: list[Block]) -> int:
    first = LIST_RE.match(lines[i])
    assert first is not None
    kind = _list_kind(first.group(2))
    ordered = first.group(2)[0].isdigit()
    block = Block("list", ordered=ordered, start=int(first.group(2)[:-1]) if ordered else 1)
    n = len(lines)
    while i < n:
        item = LIST_RE.match(lines[i])
        if not item or _list_kind(item.group(2)) != kind:
            break
        gap = item.group(3)
        width = len(item.group(1)) + len(item.group(2))
        content = width + (len(gap) if 0 < len(gap) <= 4 else 1)
        body = [item.group(4) if len(gap) <= 4 else " " * (len(gap) - 1) + item.group(4)]
        i += 1
        while i < n:
            line = lines[i]
            if _is_blank(line):
                j = i
                while j < n and _is_blank(lines[j]):
                    j += 1
                if j < n and _indent(lines[j]) >= content:
                    body.extend([""] * (j - i))
                    block.tight = False
                    i = j
                    continue
                break
            if _indent(line) >= content:
                body.append(line[content:])
            elif LIST_RE.match(line) or _starts_block(line):
                break
            else:
                body.append(line.strip())
            i += 1
        block.items.append(parse_blocks(body))
        j = i
        while j < n and _is_blank(lines[j]):
            j += 1
        following = LIST_RE.match(lines[j]) if j < n else None
        if j > i and following and _list_kind(following.group(2)) == kind:
            block.tight = False
        if not following or _list_kind(following.group(2)) != kind:
            break
        i = j
    blocks.append(block)
    return i


def _parse_table(lines: list[str], i: int, blocks: list[Block]) -> int:
    header = _split_row(lines[i])
    aligns = [_table_align(cell) for cell in _split_row(lines[i + 1])]
    aligns = (aligns + [""] * len(header))[:len(header)]
    rows: list[list[str]] = [header]
    i += 2
    while i < len(lines) and not _is_blank(lines[i]) and "|" in lines[i] \
            and not _starts_block(lines[i]):
        cells = _split_row(lines[i])
        rows.append((cells + [""] * len(header))[:len(header)])
        i += 1
    blocks.append(Block("table", aligns=aligns, rows=rows))
    return i


def _parse_paragraph(lines: list[str], i: int, blocks: list[Block]) -> int:
    body = [lines[i].strip() if not lines[i].endswith("  ") else lines[i].lstrip()]
    i += 1
    while i < len(lines) and not _is_blank(lines[i]) and not _starts_block(lines[i]) \
            and not _is_table_start(lines, i):
        body.append(lines[i].lstrip())
        i += 1
    blocks.append(Block("paragraph", text="\n".join(body)))
    return i


# ── Links, images, and inline Markdown ───────────────────────────────────────────────────────


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def slugify(text: str) -> str:
    """The id GitHub gives a heading with this text."""
    slug = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return slug.replace(" ", "-")


def plain_text(rendered: str) -> str:
    """Rendered inline HTML as text: tags dropped, entities decoded."""
    return html.unescape(re.sub(r"<[^>]+>", "", rendered))


def repo_path(base: str, path: str) -> str:
    """`path`, written in a page in the repository folder `base`, as a path from the repository root
    ("" for the root itself; it may start with ".." when it points outside the repository)."""
    joined = posixpath.normpath(posixpath.join(base, path.replace("\\", "/").removeprefix("./")))
    return "" if joined == "." else joined


class Links:
    """Resolves link and image targets for one offline page."""

    def __init__(self, root: pathlib.Path, repo_url: str, ref: str, siblings: dict[str, str],
                 pages: dict[str, str] | None = None, page: str = "README.md"):
        self.root = root
        self.repo_url = repo_url.rstrip("/")
        self.ref = ref
        self.siblings = siblings
        # The rendered pages, as {path in the repository: file name beside this page}.
        self.pages = pages or {}
        self.page = page
        self.base = posixpath.dirname(page)
        # (page, id) for every link to a heading: this page's own ("#x") and other pages'.
        self.anchors: list[tuple[str, str]] = []
        self.missing: list[str] = []

    def href(self, dest: str) -> str:
        """A link target that works from the installed docs folder."""
        dest = dest.strip()
        if dest.startswith("#"):
            self.anchors.append((self.page, urllib.parse.unquote(dest[1:])))
            return dest
        if SCHEME_RE.match(dest) or dest.startswith("//"):
            return dest
        path, frag = (dest.split("#", 1) + [""])[:2]
        path = urllib.parse.unquote(path.split("?", 1)[0])
        clean = repo_path(self.base, path)
        anchor = urllib.parse.unquote(frag)
        frag = f"#{frag}" if frag else ""
        if clean == "":
            return f"{self.repo_url}{frag}"
        if clean in self.pages:
            if anchor:
                self.anchors.append((clean, anchor))
            return urllib.parse.quote(self.pages[clean]) + frag
        for src, local in self.siblings.items():
            if clean == src or clean.startswith(src + "/"):
                return urllib.parse.quote(local + clean[len(src):]) + frag
        target = self.root / clean
        if clean.startswith("..") or not target.exists():
            self.missing.append(dest)
        kind = "tree" if path.endswith("/") or target.is_dir() else "blob"
        return f"{self.repo_url}/{kind}/{self.ref}/{urllib.parse.quote(clean)}{frag}"

    def is_external(self, href: str) -> bool:
        return href.lower().startswith(("http://", "https://"))

    def image(self, src: str, alt: str, extra: str = "") -> str:
        """An embedded local image, or the alt text as a badge for a web image."""
        src = src.strip()
        if SCHEME_RE.match(src) or src.startswith("//"):
            if src.lower().startswith("data:"):
                return f'<img src="{_attr(src)}" alt="{_attr(alt)}"{extra}>'
            return f'<span class="badge">{html.escape(alt)}</span>' if alt else ""
        path = repo_path(self.base, urllib.parse.unquote(src.split("?", 1)[0].split("#", 1)[0]))
        file = self.root / path
        if path.startswith("..") or not file.is_file():
            raise ReadmeError(f"{self.page} shows an image that doesn't exist: {src}")
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        raw = file.read_bytes()
        size = image_size(raw)
        if size and " width=" not in extra and " height=" not in extra:
            extra += f' width="{size[0]}" height="{size[1]}"'
        data = base64.b64encode(raw).decode("ascii")
        return f'<img src="data:{mime};base64,{data}" alt="{_attr(alt)}"{extra} decoding="async">'


def image_size(data: bytes) -> tuple[int, int] | None:
    """A PNG's, GIF's, or JPEG's width and height, so the page doesn't shift as images decode."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            i += 2 + length
    return None


class Inline:
    """Renders a run of inline Markdown to HTML."""

    def __init__(self, links: Links):
        self.links = links

    def render(self, text: str) -> str:
        store: list[str] = []

        def keep(fragment: str) -> str:
            store.append(fragment)
            return f"\x00{len(store) - 1}\x00"

        out: list[str] = []
        plain: list[str] = []

        def flush() -> None:
            if plain:
                out.append(html.escape("".join(plain), quote=False))
                plain.clear()

        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch == "\\" and i + 1 < n:
                nxt = text[i + 1]
                if nxt == "\n":
                    flush()
                    out.append(keep("<br>\n"))
                    i += 2
                    continue
                if nxt in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~":
                    flush()
                    out.append(keep(html.escape(nxt)))
                    i += 2
                    continue
            if ch == "`":
                run = len(text[i:]) - len(text[i:].lstrip("`"))
                close = self._closing_ticks(text, i + run, run)
                if close != -1:
                    code = text[i + run:close].replace("\n", " ")
                    if code.startswith(" ") and code.endswith(" ") and code.strip():
                        code = code[1:-1]
                    flush()
                    out.append(keep(f"<code>{html.escape(code, quote=False)}</code>"))
                    i = close + run
                    continue
                plain.append("`" * run)
                i += run
                continue
            if ch == "!" and text.startswith("[", i + 1):
                link = _scan_link(text, i + 1)
                if link:
                    label, dest, title, end = link
                    extra = f' title="{_attr(title)}"' if title else ""
                    flush()
                    out.append(keep(self.links.image(dest, plain_text(self.render(label)), extra)))
                    i = end
                    continue
            if ch == "[":
                link = _scan_link(text, i)
                if link:
                    label, dest, title, end = link
                    flush()
                    out.append(keep(self._anchor(dest, self.render(label), title)))
                    i = end
                    continue
            if ch == "<":
                auto = AUTOLINK_RE.match(text, i)
                if auto:
                    flush()
                    out.append(keep(self._anchor(auto.group(1), html.escape(auto.group(1)), "")))
                    i = auto.end()
                    continue
                tag = INLINE_TAG_RE.match(text, i)
                if tag:
                    flush()
                    out.append(keep(rewrite_html(tag.group(0), self.links)))
                    i = tag.end()
                    continue
            if ch in "hH" and (i == 0 or text[i - 1] in " \t\n(*_~"):
                url = BARE_URL_RE.match(text, i)
                if url:
                    target = _trim_url(url.group(0))
                    flush()
                    out.append(keep(self._anchor(target, html.escape(target), "")))
                    i += len(target)
                    continue
            if ch == "&":
                entity = ENTITY_RE.match(text, i)
                if entity:
                    flush()
                    out.append(keep(entity.group(0)))
                    i = entity.end()
                    continue
            if ch == "\n":
                trailing = "".join(plain)
                if trailing.endswith("  "):
                    plain[:] = [trailing.rstrip(" ")]
                    flush()
                    out.append(keep("<br>\n"))
                    i += 1
                    continue
            plain.append(ch)
            i += 1
        flush()
        result = "".join(out)
        for pattern, replacement in EMPHASIS:
            result = pattern.sub(replacement, result)
        while PLACEHOLDER_RE.search(result):
            result = PLACEHOLDER_RE.sub(lambda m: store[int(m.group(1))], result)
        return result

    @staticmethod
    def _closing_ticks(text: str, start: int, run: int) -> int:
        j = start
        while True:
            j = text.find("`" * run, j)
            if j == -1:
                return -1
            end = j + run
            if (j == 0 or text[j - 1] != "`") and (end >= len(text) or text[end] != "`"):
                return j
            j = end + (len(text[end:]) - len(text[end:].lstrip("`")))

    def _anchor(self, dest: str, label: str, title: str) -> str:
        href = self.links.href(dest)
        extra = f' title="{_attr(title)}"' if title else ""
        if self.links.is_external(href):
            extra += ' target="_blank" rel="noopener noreferrer"'
        return f'<a href="{_attr(href)}"{extra}>{label}</a>'


def _trim_url(url: str) -> str:
    """A bare URL without the punctuation that ends its sentence, as GitHub links it."""
    while url and url[-1] in ".,:;!?*_~'\"":
        url = url[:-1]
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    return url


def _scan_link(text: str, i: int) -> tuple[str, str, str, int] | None:
    """Parses [label](dest "title") at text[i] == '['; returns its parts and end, or None."""
    depth = 0
    j = i
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "`":
            run = len(text[j:]) - len(text[j:].lstrip("`"))
            close = text.find("`" * run, j + run)
            j = close + run if close != -1 else j + run
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        j += 1
    if j >= n or not text.startswith("(", j + 1):
        return None
    label = text[i + 1:j]
    k = j + 2
    while k < n and text[k] in " \t\n":
        k += 1
    if k < n and text[k] == "<":
        close = text.find(">", k)
        if close == -1:
            return None
        dest, k = text[k + 1:close], close + 1
    else:
        start, parens = k, 0
        while k < n and text[k] not in " \t\n":
            if text[k] == "\\":
                k += 2
                continue
            if text[k] == "(":
                parens += 1
            elif text[k] == ")":
                if parens == 0:
                    break
                parens -= 1
            k += 1
        dest = text[start:k]
    while k < n and text[k] in " \t\n":
        k += 1
    title = ""
    if k < n and text[k] in "\"'(":
        closer = ")" if text[k] == "(" else text[k]
        close = text.find(closer, k + 1)
        if close == -1:
            return None
        title, k = text[k + 1:close], close + 1
        while k < n and text[k] in " \t\n":
            k += 1
    if k >= n or text[k] != ")":
        return None
    return label, re.sub(r"\\(.)", r"\1", dest), title, k + 1


def rewrite_html(fragment: str, links: Links) -> str:
    """Raw HTML with its images embedded and its links resolved like Markdown ones."""
    def image(match: re.Match[str]) -> str:
        attrs = {name.lower(): value.strip("\"'") for name, value in ATTR_RE.findall(match.group(1))}
        src = attrs.pop("src", "")
        alt = attrs.pop("alt", "")
        extra = "".join(f' {name}="{_attr(html.unescape(value))}"' for name, value in attrs.items()
                        if name in ("width", "height", "title", "align"))
        return links.image(html.unescape(src), html.unescape(alt), extra)

    def anchor(match: re.Match[str]) -> str:
        href = links.href(html.unescape(match.group(2)))
        external = ' target="_blank" rel="noopener noreferrer"' \
            if links.is_external(href) and "target=" not in match.group(0) else ""
        return f'{match.group(1)}"{_attr(href)}"{external}'

    fragment = re.sub(r"<img\b([^>]*?)\s*/?>", image, fragment, flags=re.IGNORECASE)
    return re.sub(r"""(<a\b[^>]*?\bhref=)["']([^"']*)["']""", anchor, fragment,
                  flags=re.IGNORECASE)


# ── The page ─────────────────────────────────────────────────────────────────────────────────


@dataclass
class Heading:
    """A section heading: its level, id, inline HTML, and text."""
    level: int
    slug: str
    html: str
    text: str


class Renderer:
    """Turns the README's blocks into the page body and its contents list."""

    def __init__(self, links: Links):
        self.links = links
        self.inline = Inline(links)
        self.slugs: dict[str, int] = {}
        self.ids: set[str] = set()

    def heading(self, block: Block) -> Heading:
        rendered = self.inline.render(block.text)
        text = plain_text(rendered).strip()
        base = slugify(text)
        count = self.slugs.get(base, 0)
        self.slugs[base] = count + 1
        slug = base if count == 0 else f"{base}-{count}"
        self.ids.add(slug)
        return Heading(block.level, slug, rendered, text)

    def blocks(self, blocks: list[Block], tight: bool = False) -> str:
        return "\n".join(self.block(block, tight) for block in blocks)

    def block(self, block: Block, tight: bool = False) -> str:
        kind = block.kind
        if kind == "paragraph":
            body = self.inline.render(block.text)
            return body if tight else f"<p>{body}</p>"
        if kind == "heading":
            return self.heading_html(self.heading(block))
        if kind == "rule":
            return "<hr>"
        if kind == "code":
            return self.code(block)
        if kind == "quote":
            return f"<blockquote>\n{self.blocks(block.children)}\n</blockquote>"
        if kind == "list":
            return self.list(block)
        if kind == "table":
            return self.table(block)
        if kind == "html":
            return rewrite_html(block.text, self.links)
        raise ReadmeError(f"Unknown block: {kind}")

    def heading_html(self, heading: Heading, anchor: bool = True) -> str:
        tag = f"h{heading.level}"
        link = (f' <a class="anchor" href="#{heading.slug}" aria-label="Link to '
                f'{_attr(heading.text)}">#</a>') if anchor and heading.level > 1 else ""
        return f'<{tag} id="{heading.slug}" tabindex="-1">{heading.html}{link}</{tag}>'

    def code(self, block: Block) -> str:
        label = CODE_LABELS.get(block.info, block.info.capitalize() if block.info else "")
        lang = f' data-lang="{_attr(block.info)}"' if block.info else ""
        return (
            f'<div class="codeblock"{lang}><div class="codebar"><span>{html.escape(label)}</span>'
            '<button type="button" class="copy">Copy</button></div>'
            f'<pre class="scroll-x"><code>{html.escape(block.text, quote=False)}</code></pre></div>'
        )

    def list(self, block: Block) -> str:
        tag = "ol" if block.ordered else "ul"
        start = f' start="{block.start}"' if block.ordered and block.start != 1 else ""
        items = "\n".join(f"<li>{self.blocks(item, block.tight)}</li>" for item in block.items)
        return f"<{tag}{start}>\n{items}\n</{tag}>"

    def table(self, block: Block) -> str:
        def cell(tag: str, text: str, align: str) -> str:
            style = f' class="align-{align}"' if align else ""
            return f"<{tag}{style}>{self.inline.render(text)}</{tag}>"

        head = "".join(cell("th", text, align) for text, align in zip(block.rows[0], block.aligns))
        body = "\n".join(
            "<tr>" + "".join(cell("td", text, align) for text, align in zip(row, block.aligns))
            + "</tr>" for row in block.rows[1:]
        )
        return (f'<div class="table-wrap scroll-x"><table>\n<thead><tr>{head}</tr></thead>\n'
                f"<tbody>\n{body}\n</tbody>\n</table></div>")


@dataclass
class Section:
    """An h2 or h3 section: its heading and the blocks under it, then its subsections."""
    heading: Heading
    blocks: list[Block] = field(default_factory=list)
    subs: list[Section] = field(default_factory=list)


@dataclass
class Page:
    """The README split into the part before the first h2 and its sections."""
    title: str
    hero: str
    sections: list[Section]
    body: str


def _drop_separators(blocks: list[Block]) -> list[Block]:
    """The blocks without the rules that only separate sections."""
    kept: list[Block] = []
    for index, block in enumerate(blocks):
        following = blocks[index + 1] if index + 1 < len(blocks) else None
        if block.kind == "rule" and (following is None or (
                following.kind == "heading" and following.level <= 3)):
            continue
        kept.append(block)
    return kept


def build_page(markdown: str, renderer: Renderer) -> Page:
    """The page body: the README's opening, then a section per h2 with its h3s inside."""
    lines = markdown.expandtabs(4).splitlines()
    if lines and lines[0].strip() == "---" and "---" in (line.strip() for line in lines[1:]):
        # YAML front matter (an Agent Skill's name and description) isn't part of the page.
        lines = lines[[line.strip() for line in lines].index("---", 1) + 1:]
    blocks = _drop_separators(parse_blocks(lines))
    hero: list[Block] = []
    sections: list[Section] = []
    title = ""
    skipping = False
    for block in blocks:
        if block.kind == "heading" and block.level in (2, 3):
            heading = renderer.heading(block)
            if block.level == 2:
                skipping = heading.text.lower() == TOC_TITLE
                if not skipping:
                    sections.append(Section(heading))
            elif not skipping:
                if not sections:
                    raise ReadmeError(f"The README has an h3 before any h2: {heading.text}")
                sections[-1].subs.append(Section(heading))
            continue
        if skipping:
            continue
        if not sections:
            hero.append(block)
            if block.kind == "heading" and block.level == 1 and not title:
                title = plain_text(renderer.inline.render(block.text)).strip()
        else:
            target = sections[-1].subs[-1] if sections[-1].subs else sections[-1]
            target.blocks.append(block)
    fold = title.lower() == CHANGELOG_TITLE and bool(sections)
    if fold:
        # A changelog page: each h2 is a version, folding like the README's changelog entries.
        hero.append(Block("html", text=_FOLD_TOOLS))
    hero_html = renderer.blocks(hero)
    body = "\n".join(_section_html(section, renderer, (index > 0) if fold else None)
                     for index, section in enumerate(sections))
    if not title:
        match = re.search(r"<h1[^>]*>(.*?)</h1>", hero_html, re.DOTALL)
        title = plain_text(match.group(1)).strip() if match else "Documentation"
    return Page(title, hero_html, sections, body)


_FOLD_TOOLS = ('<div class="fold-tools"><button type="button" class="tool-btn" data-fold="open">'
               'Expand all</button><button type="button" class="tool-btn" data-fold="close">'
               'Collapse all</button></div>')


def _section_html(section: Section, renderer: Renderer, folded: bool | None = None) -> str:
    """An h2 section with its h3s. With `folded` set, the whole section is one folding entry (a
    version on a changelog page), closed when True; None keeps it a plain section."""
    heading = section.heading
    if folded is not None:
        subs = "\n".join(f'<section class="doc-sub" aria-labelledby="{sub.heading.slug}">'
                         f"{renderer.heading_html(sub.heading)}\n{renderer.blocks(sub.blocks)}\n</section>"
                         for sub in section.subs)
        return (f'<details class="doc-section release" aria-labelledby="{heading.slug}"'
                f'{"" if folded else " open"}><summary>{renderer.heading_html(heading, anchor=False)}'
                f"</summary>\n{renderer.blocks(section.blocks)}\n{subs}\n</details>")
    changelog = heading.text.lower() == CHANGELOG_TITLE
    parts = [f'<section class="doc-section" aria-labelledby="{heading.slug}">',
             renderer.heading_html(heading)]
    if changelog and section.subs:
        parts.append(_FOLD_TOOLS)
    parts.append(renderer.blocks(section.blocks))
    for index, sub in enumerate(section.subs):
        body = renderer.blocks(sub.blocks)
        if changelog:
            is_open = " open" if index == 0 else ""
            parts.append(
                f'<details class="doc-sub release" aria-labelledby="{sub.heading.slug}"{is_open}>'
                f"<summary>{renderer.heading_html(sub.heading, anchor=False)}</summary>\n"
                f"{body}\n</details>"
            )
        else:
            parts.append(f'<section class="doc-sub" aria-labelledby="{sub.heading.slug}">'
                         f"{renderer.heading_html(sub.heading)}\n{body}\n</section>")
    parts.append("</section>")
    return "\n".join(parts)


def _toc_html(sections: list[Section]) -> str:
    def entry(section: Section) -> str:
        slug = section.heading.slug
        link = f'<a href="#{slug}" data-target="{slug}">{html.escape(section.heading.text)}</a>'
        if not section.subs:
            return f"<li>{link}</li>"
        subs = "".join(entry(sub) for sub in section.subs)
        return f"<li>{link}<ol>{subs}</ol></li>"

    return f'<ol class="toc">{"".join(entry(section) for section in sections)}</ol>'


# ── Theme ────────────────────────────────────────────────────────────────────────────────────


def _css_color(value: str) -> str:
    """A QML colour as CSS: QML's #AARRGGBB becomes rgba()."""
    if len(value) == 9:
        alpha = int(value[1:3], 16) / 255
        red, green, blue = (int(value[k:k + 2], 16) for k in (3, 5, 7))
        return f"rgba({red}, {green}, {blue}, {alpha:.3f})"
    return value.lower()


def read_theme(path: pathlib.Path) -> tuple[dict[str, str], dict[str, str]]:
    """The light and dark colours from Theme.qml, as CSS custom properties."""
    light: dict[str, str] = {}
    dark: dict[str, str] = {}
    for name, dark_value, light_value, single in QML_COLOR_RE.findall(path.read_text("utf-8")):
        var = "--" + re.sub(r"(?<!^)([A-Z])", r"-\1", name).lower()
        dark[var] = _css_color(dark_value or single)
        light[var] = _css_color(light_value or single)
    missing = [name for name in THEME_COLORS
               if "--" + re.sub(r"(?<!^)([A-Z])", r"-\1", name).lower() not in light]
    if missing:
        raise ReadmeError(f"{path} has no colour for {', '.join(missing)}")
    return light, dark


def find_theme(root: pathlib.Path) -> pathlib.Path:
    """The app's Theme.qml: <package>/qml/components/Theme.qml."""
    found = [path for path in root.glob("*/qml/components/Theme.qml")
             if (path.parents[2] / "__init__.py").is_file()]
    if len(found) != 1:
        raise ReadmeError(f"Expected one <package>/qml/components/Theme.qml in {root}, "
                          f"found {len(found)}")
    return found[0]


def find_readme(root: pathlib.Path) -> pathlib.Path:
    """README.md, in whichever case the repository spells it."""
    for path in sorted(root.iterdir()):
        if path.is_file() and path.name.lower() == "readme.md":
            return path
    raise ReadmeError(f"No README.md in {root}")


def read_version(root: pathlib.Path) -> str:
    """The project version from pyproject.toml, or an empty string."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return ""
    with pyproject.open("rb") as handle:
        return str(tomllib.load(handle).get("project", {}).get("version", ""))


# ── Output ───────────────────────────────────────────────────────────────────────────────────


def _vars(colors: dict[str, str]) -> str:
    return "".join(f"{name}:{value};" for name, value in colors.items())


ICON_MENU = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/>'
             "</svg>")
ICON_THEME = (
    '<svg class="i-system" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" '
    'height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>'
    '<svg class="i-light" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/>'
    '<path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4'
    'M17.7 6.3l1.4-1.4"/></svg>'
    '<svg class="i-dark" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 '
    '4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>'
)
ICON_UP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>'

CSS = r"""
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
body{margin:0;background:var(--surface);color:var(--text);
 font:15px/1.65 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
a{color:var(--accent);text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:2px solid var(--focus-ring);outline-offset:2px;border-radius:4px}
[hidden]{display:none!important}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.skip-link{position:absolute;left:12px;top:-48px;z-index:30;padding:8px 14px;border-radius:6px;background:var(--accent-fill);color:var(--text-on-accent)}
.skip-link:focus{top:10px}
svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
button{font:inherit;color:inherit}
.icon-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:40px;height:40px;padding:0 10px;border:1px solid transparent;border-radius:8px;background:none;cursor:pointer;color:var(--text-muted)}
.icon-btn:hover{background:var(--surface-hover);color:var(--text)}
.topbar{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:8px;height:var(--bar);padding:0 16px;background:var(--surface);border-bottom:1px solid var(--border)}
.brand{display:flex;align-items:center;gap:10px;min-width:0;color:var(--text);text-decoration:none}
.brand img{width:28px;height:28px;border-radius:6px}
.brand strong{font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.brand span{color:var(--text-muted);font-size:13px;white-space:nowrap}
.topbar .spacer{flex:1}
.topbar .web{font-size:14px;color:var(--text-muted);text-decoration:none;padding:8px 10px;border-radius:8px}
.topbar .web:hover{background:var(--surface-hover);color:var(--text)}
#doc-menu-btn{display:none}
#doc-theme-btn .label{font-size:14px}
#doc-theme-btn svg{display:none}
#doc-theme-btn[data-mode=system] .i-system,#doc-theme-btn[data-mode=light] .i-light,#doc-theme-btn[data-mode=dark] .i-dark{display:block}
.layout{display:grid;grid-template-columns:var(--side) minmax(0,1fr);max-width:1440px;margin:0 auto}
.sidebar{position:sticky;top:var(--bar);height:calc(100vh - var(--bar));display:flex;flex-direction:column;border-right:1px solid var(--border);background:var(--surface-alt)}
.search{padding:16px 16px 8px}
.search-box{position:relative}
.search-box svg{position:absolute;left:10px;top:10px;width:18px;height:18px;color:var(--text-muted);pointer-events:none}
#doc-search{width:100%;height:38px;padding:0 34px 0 34px;border:1px solid var(--border-strong);border-radius:8px;background:var(--surface);color:var(--text);font:inherit;font-size:14px}
#doc-search::placeholder{color:var(--text-muted)}
#doc-search::-webkit-search-cancel-button{display:none}
#doc-search-clear{position:absolute;right:4px;top:4px;width:30px;height:30px;border:0;border-radius:6px;background:none;color:var(--text-muted);cursor:pointer;font-size:18px;line-height:1}
#doc-search-clear:hover{background:var(--surface-hover);color:var(--text)}
.kbd-hint{position:absolute;right:8px;top:8px;padding:1px 7px;border:1px solid var(--border-strong);border-radius:5px;font-size:12px;color:var(--text-muted);pointer-events:none}
#doc-search-status{min-height:20px;margin:6px 2px 0;font-size:13px;color:var(--text-muted)}
.toc-wrap{flex:1;overflow-y:auto;overscroll-behavior:contain;padding:0 8px 24px}
.toc,.toc ol{list-style:none;margin:0;padding:0}
.toc ol{margin:2px 0 6px 12px;border-left:1px solid var(--border)}
.toc a{display:block;padding:5px 10px;border-radius:6px;color:var(--text-muted);text-decoration:none;font-size:14px;line-height:1.35}
.toc ol a{font-size:13px;padding:4px 10px}
.toc a:hover{background:var(--surface-hover);color:var(--text)}
.toc a.active{background:var(--accent-soft);color:var(--accent);font-weight:600}
.toc a.within{color:var(--text)}
.pages{margin:0 0 10px;padding:0 0 10px;border-bottom:1px solid var(--border)}
.pages-title{margin:4px 10px 6px;font-size:12px;font-weight:600;color:var(--text-muted)}
.pages ul{list-style:none;margin:0;padding:0}
.pages a{display:block;padding:5px 10px;border-radius:6px;color:var(--text);text-decoration:none;font-size:14px;line-height:1.35}
.pages a:hover{background:var(--surface-hover)}
.pages a.active{background:var(--accent-soft);color:var(--accent);font-weight:600}
main{min-width:0;padding:8px clamp(20px,4vw,56px) 64px;outline:none}
.content{max-width:860px;margin:0 auto}
.hero{padding:24px 0 8px}
.hero [align=center]{text-align:center}
.hero h1{margin:12px 0 4px;font-size:clamp(28px,4vw,38px);line-height:1.2;font-family:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif}
.hero [align=center] img{max-width:min(128px,40vw)}
.badge{display:inline-block;margin:3px 2px;padding:2px 10px;border:1px solid var(--border-strong);border-radius:999px;background:var(--surface-alt);color:var(--text-muted);font-size:12.5px;line-height:1.6;text-decoration:none}
a:hover .badge{border-color:var(--accent);color:var(--accent)}
h1,h2,h3,h4{scroll-margin-top:calc(var(--bar) + 16px);line-height:1.3}
h2{margin:48px 0 12px;padding-top:8px;font-size:26px;font-family:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif}
.doc-section:first-child h2{margin-top:24px}
h3{margin:32px 0 8px;font-size:19px}
h4{margin:24px 0 8px;font-size:16px}
.anchor{margin-left:8px;padding:0 4px;color:var(--text-muted);text-decoration:none;opacity:0;font-weight:400}
h2:hover .anchor,h3:hover .anchor,h4:hover .anchor,.anchor:focus-visible{opacity:1}
.anchor:hover{color:var(--accent)}
p,ul,ol,blockquote,.table-wrap,.codeblock,details{margin:0 0 16px}
ul,ol{padding-left:26px}
li{margin:4px 0}
li>ul,li>ol{margin:4px 0}
li>p{margin:0 0 8px}
img{max-width:100%;height:auto}
.content img{border-radius:8px}
hr{border:0;border-top:1px solid var(--border);margin:32px 0}
blockquote{margin-left:0;padding:10px 16px;border-left:4px solid var(--accent-fill);border-radius:0 8px 8px 0;background:var(--accent-soft)}
blockquote>:last-child{margin-bottom:0}
code{font-family:"Cascadia Code","Cascadia Mono",Consolas,ui-monospace,monospace;font-size:.88em}
:not(pre)>code{padding:2px 6px;border-radius:5px;background:var(--surface-hover);overflow-wrap:break-word}
.codeblock{border:1px solid var(--border);border-radius:10px;background:var(--surface-alt);overflow:hidden}
.codebar{display:flex;align-items:center;justify-content:space-between;min-height:38px;padding:0 6px 0 14px;border-bottom:1px solid var(--border);font-size:12.5px;color:var(--text-muted)}
.copy{height:30px;padding:0 12px;border:1px solid var(--border-strong);border-radius:6px;background:var(--surface);cursor:pointer;font-size:13px}
.copy:hover{border-color:var(--accent);color:var(--accent)}
.copy.done{border-color:var(--accent-fill);background:var(--accent-fill);color:var(--text-on-accent)}
pre{margin:0;padding:14px 16px;overflow-x:auto;line-height:1.55;font-size:14px}
.table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:9px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--border)}
thead th{background:var(--surface-alt);font-weight:600;white-space:nowrap}
tbody tr:last-child td{border-bottom:0}
tbody tr:nth-child(even){background:color-mix(in srgb,var(--surface-alt) 55%,transparent)}
.align-center{text-align:center}.align-right{text-align:right}
td img{display:block;margin:0 auto}
details{border:1px solid var(--border);border-radius:10px;background:var(--surface)}
details>summary{padding:10px 16px;cursor:pointer;font-weight:600;border-radius:10px}
details>summary:hover{background:var(--surface-hover)}
details[open]>summary{border-bottom:1px solid var(--border);border-radius:10px 10px 0 0}
details>:not(summary){margin-left:16px;margin-right:16px}
details>:last-child{margin-bottom:16px}
details>summary+*{margin-top:16px}
details>br:first-of-type{display:none}
.release{margin:0 0 10px}
.release>summary{display:flex;align-items:center;gap:10px;list-style:none}
.release>summary::-webkit-details-marker{display:none}
.release>summary::before{content:"";flex:none;width:8px;height:8px;margin:0 4px;border-right:2px solid var(--text-muted);border-bottom:2px solid var(--text-muted);transform:rotate(-45deg);transition:transform .15s}
.release[open]>summary::before{transform:rotate(45deg)}
.release h3{margin:0;font-size:16.5px}
.release.doc-section>summary h2{margin:0;padding:0;font-size:18px}
.fold-tools{display:flex;gap:8px;margin:0 0 14px}
.tool-btn{height:32px;padding:0 12px;border:1px solid var(--border-strong);border-radius:6px;background:var(--surface);cursor:pointer;font-size:13px}
.tool-btn:hover{border-color:var(--accent);color:var(--accent)}
mark{background:var(--warning-soft);color:var(--text);border-radius:3px;box-shadow:0 0 0 1px var(--warning)}
.zoom{display:block;width:100%;padding:0;border:0;background:none;cursor:zoom-in;border-radius:8px}
#doc-viewer{max-width:96vw;max-height:94vh;padding:0;border:1px solid var(--border-strong);border-radius:12px;background:var(--surface);color:var(--text)}
#doc-viewer::backdrop{background:var(--scrim)}
#doc-viewer img{display:block;max-width:94vw;max-height:calc(94vh - 56px);margin:0 auto}
#doc-viewer .viewer-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 8px 8px 16px;font-size:14px;color:var(--text-muted)}
#doc-to-top{position:fixed;right:20px;bottom:20px;z-index:15;width:44px;height:44px;border:1px solid var(--border-strong);border-radius:50%;background:var(--surface);color:var(--text);cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.18)}
#doc-to-top:hover{border-color:var(--accent);color:var(--accent)}
footer{margin-top:56px;padding-top:20px;border-top:1px solid var(--border);color:var(--text-muted);font-size:13.5px}
.scrim{display:none}
@media (max-width:959px){
 #doc-menu-btn{display:inline-flex}
 .layout{display:block}
 .sidebar{position:fixed;left:0;top:var(--bar);bottom:0;z-index:19;width:min(340px,88vw);height:auto;visibility:hidden;transform:translateX(-100%);transition:transform .2s,visibility 0s .2s;box-shadow:0 10px 40px rgba(0,0,0,.25)}
 .drawer-open .sidebar{visibility:visible;transform:none;transition:transform .2s}
 .drawer-open .scrim{display:block;position:fixed;inset:var(--bar) 0 0 0;z-index:18;background:var(--scrim)}
 .topbar .web{display:none}
 #doc-theme-btn .label{display:none}
}
@media (max-width:560px){
 body{font-size:15px}
 .brand span{display:none}
 main{padding:4px 16px 48px}
 h2{font-size:23px}
 th,td{padding:8px 10px}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
@media print{
 .topbar,.sidebar,#doc-to-top,.copy,.fold-tools,.anchor,.scrim{display:none!important}
 .layout{display:block}
 details>*{display:block}
}
"""

JS = r"""
(() => {
  const root = document.documentElement;
  const status = document.getElementById("doc-announce");
  const say = (text) => { status.textContent = ""; setTimeout(() => { status.textContent = text; }, 30); };

  // Theme: System follows Windows; Light and Dark are kept for the next visit.
  const themeBtn = document.getElementById("doc-theme-btn");
  const modes = ["system", "light", "dark"];
  const names = { system: "System", light: "Light", dark: "Dark" };
  const applyTheme = (mode) => {
    if (mode === "system") delete root.dataset.theme; else root.dataset.theme = mode;
    themeBtn.dataset.mode = mode;
    themeBtn.querySelector(".label").textContent = names[mode];
    themeBtn.setAttribute("aria-label", `Theme: ${names[mode]}. Change the theme`);
    themeBtn.title = `Theme: ${names[mode]}`;
  };
  let mode = root.dataset.theme || "system";
  applyTheme(mode);
  themeBtn.addEventListener("click", () => {
    mode = modes[(modes.indexOf(mode) + 1) % modes.length];
    applyTheme(mode);
    try { if (mode === "system") localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, mode); } catch (e) { /* storage off */ }
    say(`${names[mode]} theme`);
  });

  // Copy buttons on code blocks.
  const copyText = async (text) => {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fall back below */ }
    const area = document.createElement("textarea");
    area.value = text; area.setAttribute("readonly", ""); area.style.position = "fixed"; area.style.opacity = "0";
    document.body.appendChild(area); area.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    area.remove();
    return ok;
  };
  document.querySelectorAll(".codeblock").forEach((block) => {
    const button = block.querySelector(".copy");
    const lang = block.querySelector(".codebar span").textContent;
    button.setAttribute("aria-label", lang ? `Copy the ${lang} code` : "Copy the code");
    button.addEventListener("click", async () => {
      const ok = await copyText(block.querySelector("code").textContent);
      button.textContent = ok ? "Copied" : "Press Ctrl+C";
      button.classList.toggle("done", ok);
      if (!ok) { const range = document.createRange(); range.selectNodeContents(block.querySelector("code")); getSelection().removeAllRanges(); getSelection().addRange(range); }
      say(ok ? "Copied to the clipboard" : "Couldn't copy. The code is selected: press Ctrl+C");
      clearTimeout(button._timer);
      button._timer = setTimeout(() => { button.textContent = "Copy"; button.classList.remove("done"); }, 2000);
    });
  });

  // Wide tables and code scroll sideways; only those that do take keyboard focus.
  const scrollers = [...document.querySelectorAll(".scroll-x")];
  const markScrollers = () => scrollers.forEach((el) => {
    if (el.scrollWidth > el.clientWidth + 1) {
      el.tabIndex = 0; el.setAttribute("role", "region");
      if (!el.hasAttribute("aria-label")) el.setAttribute("aria-label", el.matches("pre") ? "Code, scrolls sideways" : "Table, scrolls sideways");
    } else { el.removeAttribute("tabindex"); el.removeAttribute("role"); el.removeAttribute("aria-label"); }
  });

  // Narrow windows: the contents open as a drawer.
  const menuBtn = document.getElementById("doc-menu-btn");
  const sidebar = document.getElementById("table-of-contents");
  const narrow = matchMedia("(max-width: 959px)");
  const drawerOpen = () => root.classList.contains("drawer-open");
  const setDrawer = (open, focusBack = true) => {
    root.classList.toggle("drawer-open", open);
    menuBtn.setAttribute("aria-expanded", String(open));
    if (open) document.getElementById("doc-search").focus();
    else if (focusBack) menuBtn.focus();
  };
  menuBtn.addEventListener("click", () => setDrawer(!drawerOpen()));
  document.querySelector(".scrim").addEventListener("click", () => setDrawer(false));
  narrow.addEventListener("change", () => { if (!narrow.matches && drawerOpen()) setDrawer(false, false); });

  // Opens the folded entries around an element, so a link or a match can show it.
  const reveal = (el) => {
    for (let d = el && el.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  };
  const goTo = (id, focus) => {
    const target = document.getElementById(id);
    if (!target) return;
    reveal(target);
    target.scrollIntoView({ block: "start" });
    if (focus) target.focus({ preventScroll: true });
  };
  window.addEventListener("hashchange", () => goTo(decodeURIComponent(location.hash.slice(1)), true));
  const opened = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (opened && opened.closest("details:not([open])")) goTo(opened.id, false);

  // The contents follow the section in view.
  const tocLinks = new Map([...sidebar.querySelectorAll("a[data-target]")].map((a) => [a.dataset.target, a]));
  const headings = [...document.querySelectorAll("main h2[id], main h3[id]")].filter((h) => tocLinks.has(h.id));
  let forced = null;
  let active = null;
  const setActive = (id) => {
    if (id === active) return;
    active = id;
    sidebar.querySelectorAll(".toc a.active, .toc a.within").forEach((a) => { a.classList.remove("active", "within"); a.removeAttribute("aria-current"); });
    const link = tocLinks.get(id);
    if (!link) return;
    link.classList.add("active");
    link.setAttribute("aria-current", "location");
    const parent = link.parentElement.parentElement.closest("li");
    if (parent) parent.querySelector(":scope > a").classList.add("within");
    const box = sidebar.querySelector(".toc-wrap");
    const top = link.offsetTop - box.offsetTop;
    if (top < box.scrollTop + 8 || top > box.scrollTop + box.clientHeight - 40) box.scrollTop = top - box.clientHeight / 3;
  };
  const spy = () => {
    if (forced) { setActive(forced); return; }
    const line = innerHeight * 0.3;
    let current = null;
    for (const h of headings) {
      if (!h.getClientRects().length) continue;
      if (h.getBoundingClientRect().top <= line) current = h; else break;
    }
    const first = headings.find((h) => h.getClientRects().length);
    setActive((current || first || {}).id || null);
  };
  const toTop = document.getElementById("doc-to-top");
  let ticking = false;
  const onScroll = () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { ticking = false; spy(); toTop.hidden = scrollY < 700; });
  };
  addEventListener("scroll", onScroll, { passive: true });
  addEventListener("resize", () => { onScroll(); markScrollers(); });
  ["wheel", "touchstart", "keydown", "mousedown"].forEach((type) => addEventListener(type, (event) => {
    if (forced && !(type === "mousedown" && event.target.closest && event.target.closest(".toc"))) forced = null;
  }, { passive: true }));
  sidebar.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-target]");
    if (!link) return;
    forced = link.dataset.target;
    reveal(document.getElementById(forced));
    setActive(forced);
    if (narrow.matches) setDrawer(false, false);
  });
  toTop.addEventListener("click", () => { scrollTo({ top: 0 }); document.getElementById("doc-content").focus({ preventScroll: true }); });

  // Changelog: expand or collapse every entry.
  document.querySelectorAll("[data-fold]").forEach((button) => button.addEventListener("click", () => {
    const open = button.dataset.fold === "open";
    (button.closest(".doc-section") || document).querySelectorAll("details.release").forEach((d) => { d.open = open; });
    say(open ? "Every entry expanded" : "Every entry collapsed");
  }));

  // Screenshots open larger.
  const viewer = document.getElementById("doc-viewer");
  document.querySelectorAll(".content img").forEach((img) => {
    if ((Number(img.getAttribute("width")) || 0) < 360 || img.closest("a")) return;
    const button = document.createElement("button");
    button.type = "button"; button.className = "zoom";
    button.setAttribute("aria-label", `Enlarge: ${img.alt || "picture"}`);
    img.replaceWith(button); button.appendChild(img);
    button.addEventListener("click", () => {
      viewer.querySelector("img").src = img.src;
      viewer.querySelector("img").alt = img.alt;
      viewer.querySelector(".caption").textContent = img.alt;
      viewer.showModal();
    });
  });
  viewer.addEventListener("click", (event) => { if (event.target === viewer) viewer.close(); });
  viewer.querySelector(".close").addEventListener("click", () => viewer.close());

  // Search: shows the sections that hold every word typed, with the words marked.
  const input = document.getElementById("doc-search");
  const clearBtn = document.getElementById("doc-search-clear");
  const hint = document.querySelector(".kbd-hint");
  const searchStatus = document.getElementById("doc-search-status");
  const content = document.querySelector(".content");
  const hero = content.querySelector(".hero");
  const sections = [...content.querySelectorAll(".doc-section")].map((section) => {
    const subs = [...section.querySelectorAll(":scope > .doc-sub")].map((el) => ({ el, text: el.textContent.toLowerCase() }));
    const own = [...section.children].filter((el) => !el.classList.contains("doc-sub")).map((el) => el.textContent).join(" ").toLowerCase();
    return { el: section, title: section.querySelector("h2").textContent.toLowerCase(), own, subs };
  });
  const clearMarks = () => {
    content.querySelectorAll("mark").forEach((mark) => {
      const parent = mark.parentNode;
      mark.replaceWith(document.createTextNode(mark.textContent));
      parent.normalize();
    });
    content.querySelectorAll("details[data-found]").forEach((d) => { d.open = false; delete d.dataset.found; });
  };
  const markTerms = (terms) => {
    const pattern = new RegExp(terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
    const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT, {
      acceptNode: (node) => (!node.nodeValue.trim() || node.parentElement.closest("[hidden], button, script, style")) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    let marks = 0;
    for (const node of nodes) {
      const text = node.nodeValue;
      pattern.lastIndex = 0;
      if (!pattern.test(text) || marks > 800) continue;
      pattern.lastIndex = 0;
      const frag = document.createDocumentFragment();
      let last = 0;
      for (const match of text.matchAll(pattern)) {
        frag.append(text.slice(last, match.index));
        const mark = document.createElement("mark");
        mark.textContent = match[0];
        frag.append(mark);
        last = match.index + match[0].length;
        marks++;
      }
      frag.append(text.slice(last));
      node.replaceWith(frag);
    }
    content.querySelectorAll("details:not([open])").forEach((d) => {
      if (d.querySelector("mark")) { d.open = true; d.dataset.found = ""; }
    });
  };
  const runSearch = () => {
    clearMarks();
    const query = input.value.trim();
    const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
    clearBtn.hidden = !query;
    hint.hidden = Boolean(query) || narrow.matches;
    const all = (text) => terms.every((t) => text.includes(t));
    let found = 0;
    for (const s of sections) {
      if (!terms.length) { s.el.hidden = false; s.subs.forEach((sub) => { sub.el.hidden = false; }); continue; }
      const whole = all(s.title);
      const ownMatch = all(s.own);
      let subFound = 0;
      s.subs.forEach((sub) => { const hit = whole || all(sub.text); sub.el.hidden = !hit; if (hit) subFound++; });
      s.el.hidden = !(whole || ownMatch || subFound);
      found += (whole || ownMatch ? 1 : 0) + (whole ? 0 : subFound);
    }
    hero.hidden = terms.length > 0;
    tocLinks.forEach((link, id) => {
      const target = document.getElementById(id);
      link.parentElement.hidden = Boolean(target && target.closest("[hidden]"));
    });
    if (!terms.length) { searchStatus.textContent = ""; onScroll(); return; }
    markTerms(terms);
    searchStatus.textContent = found ? `${found} matching section${found === 1 ? "" : "s"}. Press Enter to go to the first.` : `No section has “${query}”.`;
    forced = null;
    onScroll();
  };
  let timer;
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(runSearch, 120); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      clearTimeout(timer); runSearch();
      const mark = content.querySelector(".doc-section mark");
      if (!mark) return;
      if (narrow.matches) setDrawer(false, false);
      const heading = mark.closest(".doc-sub, .doc-section").querySelector("h2, h3");
      mark.scrollIntoView({ block: "center" });
      if (heading) heading.focus({ preventScroll: true });
    } else if (event.key === "Escape" && input.value) {
      event.preventDefault(); event.stopPropagation();
      input.value = ""; runSearch();
    }
  });
  clearBtn.addEventListener("click", () => { input.value = ""; runSearch(); input.focus(); });

  document.addEventListener("keydown", (event) => {
    const typing = event.target.closest && event.target.closest("input, textarea, [contenteditable]");
    if (event.key === "Escape" && drawerOpen()) { setDrawer(false); return; }
    if (typing || event.altKey || event.metaKey) return;
    if (event.key === "/" || (event.ctrlKey && event.key.toLowerCase() === "k")) {
      event.preventDefault();
      if (narrow.matches) setDrawer(true); else { input.focus(); input.select(); }
    }
  });

  hint.hidden = narrow.matches;
  narrow.addEventListener("change", () => { hint.hidden = Boolean(input.value) || narrow.matches; });
  markScrollers();
  onScroll();
})();
"""


def _pages_nav(nav: list[tuple[str, str]], current: str) -> str:
    """The list of the documentation's pages at the top of the sidebar (none for a single page)."""
    if len(nav) < 2:
        return ""
    here = ' aria-current="page" class="active"'
    items = "".join(
        f'<li><a href="{_attr(urllib.parse.quote(name))}"{here if name == current else ""}>'
        f"{html.escape(label)}</a></li>"
        for name, label in nav)
    return f'<div class="pages"><h2 class="pages-title">Pages</h2><ul>{items}</ul></div>'


def render_html(page: Page, light: dict[str, str], dark: dict[str, str], version: str,
                repo_url: str, source_name: str, icon: str, app_title: str = "",
                nav: list[tuple[str, str]] | None = None, current: str = "readme.html") -> str:
    """The finished page: `page` made from `source_name`, one of the `nav` pages of `app_title`'s
    documentation (the README's own title when it is the README)."""
    app = html.escape(app_title or page.title)
    title = app if not app_title or page.title == app_title else f"{html.escape(page.title)} - {app}"
    theme_key = f"readme-theme:{slugify(app_title or page.title)}"
    version_text = f"Version {html.escape(version)}" if version else "Documentation"
    home = "#doc-content" if current == "readme.html" else "readme.html"
    head_script = (
        f'try{{var t=localStorage.getItem("{theme_key}");'
        'if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}'
    )
    css = (
        f":root{{--bar:60px;--side:300px;color-scheme:light;{_vars(light)}}}"
        f':root[data-theme="dark"]{{color-scheme:dark;{_vars(dark)}}}'
        f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{color-scheme:dark;'
        f"{_vars(dark)}}}}}" + CSS
    )
    repo = _attr(repo_url.rstrip("/"))
    footer = (
        f"<footer><p>This is the offline copy of {app}'s documentation"
        f"{f' for version {html.escape(version)}' if version else ''}, made from "
        f'<code>{html.escape(source_name)}</code> when the app was built. The latest is on '
        f'<a href="{repo}" target="_blank" rel="noopener noreferrer">GitHub</a>.</p></footer>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title} documentation</title>
<meta name="doc-page" content="{_attr(current)}">
<script>{head_script}</script>
<style>{css}</style>
</head>
<body>
<a class="skip-link" href="#doc-content">Skip to the documentation</a>
<header class="topbar">
<button type="button" id="doc-menu-btn" class="icon-btn" aria-controls="table-of-contents" aria-expanded="false" aria-label="Contents">{ICON_MENU}</button>
<a class="brand" href="{home}">{icon}<strong>{app}</strong><span>{version_text}</span></a>
<div class="spacer"></div>
<a class="web" href="{repo}" target="_blank" rel="noopener noreferrer">View on GitHub</a>
<button type="button" id="doc-theme-btn" class="icon-btn" data-mode="system">{ICON_THEME}<span class="label">System</span></button>
</header>
<div class="layout">
<nav id="table-of-contents" class="sidebar" aria-label="Contents">
<div class="search" role="search">
<label for="doc-search" class="sr-only">Search the documentation</label>
<div class="search-box"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
<input id="doc-search" type="search" placeholder="Search" autocomplete="off" spellcheck="false" aria-describedby="doc-search-status" aria-keyshortcuts="/ Control+K">
<span class="kbd-hint" aria-hidden="true">/</span>
<button type="button" id="doc-search-clear" aria-label="Clear the search" hidden>&times;</button></div>
<p id="doc-search-status" aria-live="polite"></p>
</div>
<div class="toc-wrap">{_pages_nav(nav or [], current)}{_toc_html(page.sections)}</div>
</nav>
<div class="scrim"></div>
<main id="doc-content" tabindex="-1">
<div class="content">
<div class="hero">
{page.hero}
</div>
{page.body}
{footer}
</div>
</main>
</div>
<button type="button" id="doc-to-top" aria-label="Back to the top" hidden>{ICON_UP}</button>
<dialog id="doc-viewer" aria-label="Picture"><div class="viewer-bar"><span class="caption"></span><button type="button" class="icon-btn close" aria-label="Close">&times;</button></div><img alt=""></dialog>
<div id="doc-announce" class="sr-only" aria-live="polite"></div>
<script>const THEME_KEY = "{theme_key}";{JS}</script>
</body>
</html>
"""


def _app_icon(theme: pathlib.Path) -> str:
    """The app's 150 px tile icon for the top bar, embedded, or nothing."""
    icon = theme.parents[2] / "assets" / "icons" / "Square150x150Logo.scale-100.png"
    if not icon.is_file():
        return ""
    data = base64.b64encode(icon.read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" alt="">'


_MD_LINK_RE = re.compile(r"""\]\(\s*<?([^)\s>]+)|href=["']([^"']+)["']""")


def _linked_markdown(root: pathlib.Path, page: str, text: str) -> list[str]:
    """The repository's Markdown files a page links to, as paths from the repository root."""
    found: list[str] = []
    for match in _MD_LINK_RE.finditer(text):
        dest = (match.group(1) or match.group(2) or "").strip()
        if not dest or dest.startswith("#") or SCHEME_RE.match(dest) or dest.startswith("//"):
            continue
        path = urllib.parse.unquote(dest.split("#", 1)[0].split("?", 1)[0])
        if not path.lower().endswith(".md"):
            continue
        target = repo_path(posixpath.dirname(page), path)
        if target and not target.startswith("..") and (root / target).is_file() and target not in found:
            found.append(target)
    return found


def _page_names(paths: list[str]) -> dict[str, str]:
    """A file name for each page: readme.html for the README, else the file's own name in lower case
    (privacy.html, settings.html), or its whole path when two pages share a name."""
    names: dict[str, str] = {paths[0]: "readme.html"}
    taken = {"readme.html"}
    for path in paths[1:]:
        name = posixpath.basename(path)[:-3].lower() + ".html"
        if name in taken:
            name = path[:-3].lower().replace("/", "-") + ".html"
        names[path] = name
        taken.add(name)
    return names


def _first_heading(text: str, fallback: str) -> str:
    """A page's title for the Pages list: its first h1, as plain text."""
    for line in text.splitlines():
        match = ATX_RE.match(line)
        if match and len(match.group(1)) == 1 and match.group(2):
            return plain_text(Inline(Links(ROOT, "", "", {})).render(match.group(2).strip())).strip()
    return fallback


@dataclass
class Site:
    """The rendered documentation: each page's file name and HTML, and what its links point to."""
    pages: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def make_site(root: pathlib.Path, repo_url: str, siblings: dict[str, str], ref: str = "main") -> Site:
    """The README and every Markdown page of the repository it links to (and they link to), each as
    an offline page whose links to the others point at their HTML files."""
    readme = find_readme(root)
    theme = find_theme(root)
    light, dark = read_theme(theme)
    version = read_version(root)
    icon = _app_icon(theme)
    order = [readme.relative_to(root).as_posix()]
    texts: dict[str, str] = {}
    for path in order:
        texts[path] = (root / path).read_text("utf-8")
        for linked in _linked_markdown(root, path, texts[path]):
            if linked not in order:
                order.append(linked)
    names = _page_names(order)
    app_title = _first_heading(texts[order[0]], "Documentation")
    nav = [(names[path], "Home" if index == 0 else _first_heading(texts[path], path))
           for index, path in enumerate(order)]
    site = Site()
    ids: dict[str, set[str]] = {}
    anchors: list[tuple[str, str, str]] = []
    for path in order:
        links = Links(root, repo_url, ref, siblings, names, path)
        renderer = Renderer(links)
        page = build_page(texts[path], renderer)
        site.pages[names[path]] = render_html(page, light, dark, version, repo_url, path, icon,
                                              app_title, nav, names[path])
        ids[path] = renderer.ids | {"table-of-contents", "doc-content"}
        anchors += [(path, target, anchor) for target, anchor in links.anchors]
        site.problems += [f"{path} has a link to {dest}, which isn't in the repository"
                          for dest in dict.fromkeys(links.missing)]
    site.problems += [f"{path} has a link to {'' if target == path else target}#{anchor}, which has no "
                      f"heading" for path, target, anchor in dict.fromkeys(anchors)
                      if anchor not in ids[target]]
    return site


def _parse_siblings(values: list[str]) -> dict[str, str]:
    siblings: dict[str, str] = {}
    for value in values:
        src, _, dest = value.partition("=")
        src = src.strip().replace("\\", "/").strip("/")
        siblings[src] = (dest.strip() or src).replace("\\", "/")
    return siblings


def main(argv: list[str] | None = None) -> int:
    """Writes the pages; returns 1 when a page has a missing image or a broken link."""
    parser = argparse.ArgumentParser(
        description="Render the README and the pages it links to as the installer's offline documentation.")
    parser.add_argument("--repo-url", required=True, help="the repository on GitHub")
    parser.add_argument("--ref", default="main", help="the branch links to repository files use")
    parser.add_argument("--sibling", action="append", default=[], metavar="SRC[=DEST]",
                        help="a file the installer puts beside the pages (repeatable)")
    parser.add_argument("--root", type=pathlib.Path, default=ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--out-dir", type=pathlib.Path, default=None,
                        help="the folder to write the pages to (default: build/docs)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        site = make_site(root, args.repo_url, _parse_siblings(args.sibling), args.ref)
    except (ReadmeError, OSError) as exc:
        print(f"make_readme_html: {exc}", file=sys.stderr)
        return 1
    for problem in site.problems:
        print(f"make_readme_html: {problem}", file=sys.stderr)
    out = args.out_dir or root / "build" / "docs"
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("*.html"):  # a page renamed or removed since the last build
        stale.unlink()
    for name, document in site.pages.items():
        (out / name).write_bytes(document.encode("utf-8"))
    size = sum(len(document) for document in site.pages.values()) // 1024
    print(f"make_readme_html: wrote {len(site.pages)} pages to {out} ({size} KB)")
    return 1 if site.problems else 0


if __name__ == "__main__":
    sys.exit(main())
