"""The offline documentation page the installers ship (scripts/make_readme_html.py).

The same file is kept in gfgLock, gfgRoyal Media Downloader, gfgShield, and CC-Gen-Ultimate.
"""
from __future__ import annotations

import base64
import html
import importlib.util
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("make_readme_html", ROOT / "scripts" / "make_readme_html.py")
assert _SPEC is not None and _SPEC.loader is not None
mrh = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = mrh
_SPEC.loader.exec_module(mrh)

REPO = "https://github.com/example/app"
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
THEME = """\
    readonly property color background:   dark ? "#15171c" : "#f3f4f6"
    readonly property color surface:      dark ? "#1d2027" : "#ffffff"
    readonly property color surfaceAlt:   dark ? "#242832" : "#f7f8fa"
    readonly property color surfaceHover: dark ? "#2b303b" : "#eceff3"
    readonly property color border:       dark ? "#343a46" : "#d6dae1"
    readonly property color borderStrong: dark ? "#4a5263" : "#b7bec9"
    readonly property color text:      dark ? "#e8eaee" : "#1a1d23"
    readonly property color textMuted: dark ? "#a6adba" : "#565f6c"
    readonly property color textOnAccent: "#ffffff"
    readonly property color accent:      dark ? "#fb7185" : "#be123c"
    readonly property color accentFill:  dark ? "#c81e4a" : "#be123c"
    readonly property color accentHover: dark ? "#a8173d" : "#9f1239"
    readonly property color accentSoft:  dark ? "#3b1620" : "#ffe4e6"
    readonly property color warning:     dark ? "#e0b341" : "#8a5a00"
    readonly property color warningSoft: dark ? "#332a16" : "#fbf2dd"
    readonly property color focusRing:   dark ? "#c3adff" : "#5a3ec8"
    readonly property color scrim:       dark ? "#8c000000" : "#4d000000"
"""
README = """\
<div align="center">

![App Logo](app/assets/logo.png)

# My App

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

---

Intro with **bold**, *em*, ~~old~~, `a <b> code`, snake_case_name, and https://example.com/page.

## Table of Contents

- [Usage](#usage)

---

## Usage

1. First
2. Second
   - nested *item*

| Name | Size |
|:---|---:|
| `a\\|b` | 1 |

```powershell
Write-Host "<hi>"
```

See [the notes](release_notes/), [the licence](LICENSE), [docs](docs/guide.md#start), [the changelog](docs/changelog.md),
[a script](scripts/tool.py), and [up](#usage).

### Usage

> A *quoted* line

## Changelog

### v2.0 - New

- Added

### v1.0 - Old

- First
"""


GUIDE = """\
# Guide

[Back to the README](../README.md)

## Start

The logo: ![App Logo](../app/assets/logo.png). The [changelog](changelog.md#v20---new) and [more](#start).
"""
CHANGELOG = """\
# Changelog

## v2.0 - New

- Added

## v1.0 - Old

- First
"""


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    """A small repository: a README, the docs pages it links to, a theme, and the files they link to."""
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    (tmp_path / "LICENSE").write_text("MIT", encoding="utf-8")
    (tmp_path / "release_notes").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "tool.py").write_text("", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(GUIDE, encoding="utf-8")
    (tmp_path / "docs" / "changelog.md").write_text(CHANGELOG, encoding="utf-8")
    package = tmp_path / "app"
    (package / "qml" / "components").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "qml" / "components" / "Theme.qml").write_text(THEME, encoding="utf-8")
    (package / "assets").mkdir()
    (package / "assets" / "logo.png").write_bytes(PNG_1X1)
    return tmp_path


def _site(repo: pathlib.Path) -> mrh.Site:
    return mrh.make_site(repo, REPO, {"LICENSE": "LICENSE.txt"})


def _page(repo: pathlib.Path) -> str:
    return _site(repo).pages["readme.html"]


def test_markdown_renders_as_github_shows_it(repo: pathlib.Path) -> None:
    page = _page(repo)
    assert "<strong>bold</strong>" in page and "<em>em</em>" in page and "<del>old</del>" in page
    assert "<code>a &lt;b&gt; code</code>" in page
    assert "snake_case_name" in page
    assert '<a href="https://example.com/page" target="_blank"' in page
    assert '<ol>\n<li>First</li>' in page and "<li>nested <em>item</em></li>" in page
    assert '<th class="align-left">Name</th><th class="align-right">Size</th>' in page
    assert "<td class=\"align-left\"><code>a|b</code></td>" in page
    assert '<code>Write-Host "&lt;hi&gt;"</code>' in page
    assert "<blockquote>\n<p>A <em>quoted</em> line</p>\n</blockquote>" in page


def test_headings_get_githubs_ids_and_the_contents_replace_the_readme_list(repo: pathlib.Path) -> None:
    page = _page(repo)
    assert 'id="usage"' in page and 'id="usage-1"' in page
    assert 'id="table-of-contents"' in page
    assert "<h2" not in page.split('id="table-of-contents"')[0]
    assert '<a href="#usage" data-target="usage">Usage</a>' in page
    assert page.count(">Table of Contents<") == 0


def test_links_point_at_the_pages_beside_it_or_at_github(repo: pathlib.Path) -> None:
    page = _page(repo)
    assert f'href="{REPO}/tree/main/release_notes"' in page
    assert f'href="{REPO}/blob/main/scripts/tool.py"' in page
    assert 'href="LICENSE.txt"' in page
    assert 'href="guide.html#start"' in page and 'href="changelog.html"' in page
    assert 'href="#usage"' in page


def test_every_linked_page_is_rendered_with_the_pages_list(repo: pathlib.Path) -> None:
    site = _site(repo)
    assert list(site.pages) == ["readme.html", "guide.html", "changelog.html"]
    guide = site.pages["guide.html"]
    assert 'href="readme.html"' in guide and 'href="changelog.html#v20---new"' in guide
    assert 'src="data:image/png;base64,' in guide  # an image path relative to docs/
    assert '<a href="guide.html" aria-current="page" class="active">Guide</a>' in guide
    assert '<a href="readme.html">Home</a>' in guide
    assert "<title>Guide - My App documentation</title>" in guide
    assert "<strong>My App</strong>" in guide and "made from <code>docs/guide.md</code>" in guide
    assert site.problems == []


def test_the_page_needs_nothing_from_the_web(repo: pathlib.Path) -> None:
    for page in _site(repo).pages.values():
        assert not re.search(r"""(?:src|srcset)=["']?(?:https?:)?//""", page)
        assert "<link" not in page and "url(http" not in page and "@import" not in page
    page = _page(repo)
    assert '<span class="badge">License: MIT</span>' in page
    assert 'src="data:image/png;base64,' in page and 'width="1" height="1"' in page


def test_colours_come_from_the_theme(repo: pathlib.Path) -> None:
    page = _page(repo)
    assert "--accent:#be123c;" in page and "--accent:#fb7185;" in page
    assert "--scrim:rgba(0, 0, 0, 0.549);" in page


def test_changelog_entries_fold_with_the_newest_open(repo: pathlib.Path) -> None:
    page = _page(repo)
    assert '<details class="doc-sub release" aria-labelledby="v20---new" open>' in page
    assert '<details class="doc-sub release" aria-labelledby="v10---old">' in page
    changelog = _site(repo).pages["changelog.html"]
    assert '<details class="doc-section release" aria-labelledby="v20---new" open>' in changelog
    assert '<details class="doc-section release" aria-labelledby="v10---old">' in changelog
    assert 'data-fold="open"' in changelog


def test_a_missing_image_stops_the_build(repo: pathlib.Path) -> None:
    (repo / "app" / "assets" / "logo.png").unlink()
    with pytest.raises(mrh.ReadmeError, match="logo.png"):
        _site(repo)


def test_a_broken_link_fails_the_command(repo: pathlib.Path, tmp_path: pathlib.Path,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    readme = repo / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "\n[gone](#nowhere) [file](missing.md)\n",
                      encoding="utf-8")
    guide = repo / "docs" / "guide.md"
    guide.write_text(guide.read_text(encoding="utf-8") + "\n[elsewhere](changelog.md#v9)\n", encoding="utf-8")
    out = tmp_path / "out"
    assert mrh.main(["--root", str(repo), "--repo-url", REPO, "--out-dir", str(out)]) == 1
    errors = capsys.readouterr().err
    assert "#nowhere" in errors and "missing.md" in errors and "docs/changelog.md#v9" in errors


def test_a_page_dropped_since_the_last_build_is_removed(repo: pathlib.Path, tmp_path: pathlib.Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "old-page.html").write_text("stale", encoding="utf-8")
    assert mrh.main(["--root", str(repo), "--repo-url", REPO, "--out-dir", str(out)]) == 0
    assert sorted(path.name for path in out.iterdir()) == ["changelog.html", "guide.html", "readme.html"]


def test_this_readme_makes_working_pages(tmp_path: pathlib.Path) -> None:
    assert mrh.main(["--repo-url", REPO, "--sibling", "LICENSE=LICENSE.txt", "--out-dir", str(tmp_path)]) == 0
    pages = {path.name: path.read_text(encoding="utf-8") for path in tmp_path.glob("*.html")}
    assert "readme.html" in pages
    ids = {name: re.findall(r'\sid="([^"]+)"', page) for name, page in pages.items()}
    for name, page in pages.items():
        assert len(ids[name]) == len(set(ids[name])), name
        for target in set(re.findall(r'href="#([^"]*)"', page)):
            assert html.unescape(target) in ids[name], (name, target)
        for other, target in set(re.findall(r'href="([a-z0-9-]+\.html)#([^"]*)"', page)):
            assert other in pages and html.unescape(target) in ids[other], (name, other, target)
        assert not re.search(r"""(?:src|srcset)=["']?(?:https?:)?//""", page)
