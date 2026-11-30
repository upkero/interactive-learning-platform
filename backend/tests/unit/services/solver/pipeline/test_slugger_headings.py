"""Unit tests for slugger and heading extraction (story 2.7.2)."""

import pytest

from src.app.services.solver.pipeline.page_assembler import _iter_headings, _Slugger

pytestmark = pytest.mark.unit


class TestSlugger:
    def test_nfkc_normalization(self) -> None:
        slugger = _Slugger()
        # NFKC: fullwidth chars -> normal
        assert slugger.slug("Ｈｅｌｌｏ") == "hello"  # noqa: RUF001

    def test_unicode_letters_digits_kept(self) -> None:
        slugger = _Slugger()
        assert slugger.slug("Привет123") == "привет123"  # noqa: RUF001

    def test_spaces_to_hyphens(self) -> None:
        slugger = _Slugger()
        assert slugger.slug("Hello World") == "hello-world"

    def test_hyphens_not_collapsed(self) -> None:
        slugger = _Slugger()
        # Multiple hyphens should NOT be collapsed
        assert slugger.slug("a--b") == "a--b"
        assert slugger.slug("a - b") == "a---b"  # space becomes hyphen

    def test_underscores_preserved(self) -> None:
        slugger = _Slugger()
        assert slugger.slug("hello_world") == "hello_world"
        assert slugger.slug("hello world") == "hello-world"

    def test_hyphens_not_trimmed(self) -> None:
        slugger = _Slugger()
        # Leading/trailing hyphens should NOT be trimmed
        assert slugger.slug("-hello") == "-hello"
        assert slugger.slug("hello-") == "hello-"
        assert slugger.slug("-hello-") == "-hello-"

    def test_duplicate_headings_suffix(self) -> None:
        slugger = _Slugger()
        assert slugger.slug("Heading") == "heading"
        assert slugger.slug("Heading") == "heading-1"
        assert slugger.slug("Heading") == "heading-2"

    def test_punctuation_removed(self) -> None:
        slugger = _Slugger()
        assert slugger.slug("Hello, World!") == "hello-world"
        assert slugger.slug("What's up?") == "whats-up"
        # Symbols at end become hyphens (not trimmed per spec)
        assert slugger.slug("Test @#$%") == "test-"


class TestIterHeadings:
    def test_extracts_h2_and_h3(self) -> None:
        md = "## H2\n\n### H3\n\n## Another H2"
        headings = _iter_headings(md)
        assert len(headings) == 3
        assert headings[0].level == 2
        assert headings[0].title == "H2"
        assert headings[1].level == 3
        assert headings[1].title == "H3"
        assert headings[2].level == 2
        assert headings[2].title == "Another H2"

    def test_skips_h1(self) -> None:
        md = "# H1\n\n## H2"
        headings = _iter_headings(md)
        assert len(headings) == 1
        assert headings[0].title == "H2"

    def test_skips_inside_code_fence(self) -> None:
        md = "## Real\n\n```\n## Fake\n```\n\n## Also Real"
        headings = _iter_headings(md)
        assert len(headings) == 2
        assert headings[0].title == "Real"
        assert headings[1].title == "Also Real"

    def test_skips_indented_code(self) -> None:
        md = "## Real\n\n    ## Indented Code\n\n## Also Real"
        headings = _iter_headings(md)
        assert len(headings) == 2

    def test_preserves_exact_title_text(self) -> None:
        md = "##  Spaces  \n\n### Special: chars!"
        headings = _iter_headings(md)
        assert headings[0].title == "Spaces"
        assert headings[1].title == "Special: chars!"

    def test_returns_byte_offsets(self) -> None:
        md = "## Heading\n"
        headings = _iter_headings(md)
        assert headings[0].start == 0
        assert headings[0].end == 10
