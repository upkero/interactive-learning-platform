"""Unit tests for quiz key generation and directive removal (story 2.7.2)."""

import hashlib
from uuid import UUID

import pytest

from src.app.contracts.pipeline import quiz_key
from src.app.services.solver.pipeline.page_assembler import _remove_quiz_directives

pytestmark = pytest.mark.unit


class TestQuizKey:
    def test_stable_key(self) -> None:
        part_id = UUID("12345678-1234-5678-1234-567812345678")
        key1 = quiz_key(part_id, 0)
        key2 = quiz_key(part_id, 0)
        assert key1 == key2
        assert len(key1) == 12
        assert key1 == hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12]

    def test_different_index_different_key(self) -> None:
        part_id = UUID("12345678-1234-5678-1234-567812345678")
        key0 = quiz_key(part_id, 0)
        key1 = quiz_key(part_id, 1)
        assert key0 != key1

    def test_different_part_different_key(self) -> None:
        part_id1 = UUID("12345678-1234-5678-1234-567812345678")
        part_id2 = UUID("87654321-4321-8765-4321-876543214321")
        key1 = quiz_key(part_id1, 0)
        key2 = quiz_key(part_id2, 0)
        assert key1 != key2


class TestRemoveQuizDirectives:
    def test_removes_dropped_quiz(self) -> None:
        md = '## Title\n\n::quiz{ref="q1"}\n\nContent\n'
        result = _remove_quiz_directives(md, {"q1"})
        assert '::quiz{ref="q1"}' not in result
        assert "Content" in result

    def test_keeps_non_dropped_quiz(self) -> None:
        md = '## Title\n\n::quiz{ref="q1"}\n\nContent\n'
        result = _remove_quiz_directives(md, {"q2"})
        assert '::quiz{ref="q1"}' in result

    def test_preserves_line_endings(self) -> None:
        md = 'Line 1\r\n::quiz{ref="q1"}\r\nLine 3\r\n'
        result = _remove_quiz_directives(md, {"q1"})
        assert result == "Line 1\r\nLine 3\r\n"

    def test_does_not_remove_inside_code_fence(self) -> None:
        md = '```\n::quiz{ref="q1"}\n```\n\n::quiz{ref="q2"}\n'
        result = _remove_quiz_directives(md, {"q1", "q2"})
        assert '::quiz{ref="q1"}' in result  # Inside fence, preserved
        assert '::quiz{ref="q2"}' not in result  # Outside, removed

    def test_exact_ref_match_q1_not_q10(self) -> None:
        md = '::quiz{ref="q1"}\n::quiz{ref="q10"}\n'
        result = _remove_quiz_directives(md, {"q1"})
        assert '::quiz{ref="q1"}' not in result
        assert '::quiz{ref="q10"}' in result

    def test_only_standalone_lines(self) -> None:
        md = 'Text ::quiz{ref="q1"} more text\n::quiz{ref="q1"}\n'
        result = _remove_quiz_directives(md, {"q1"})
        assert 'Text ::quiz{ref="q1"} more text' in result  # Inline, not removed
        assert '::quiz{ref="q1"}\n' not in result  # Standalone, removed

    def test_single_quotes(self) -> None:
        md = "::quiz{ref='q1'}\n"
        result = _remove_quiz_directives(md, {"q1"})
        assert "::quiz{ref='q1'}" not in result

    def test_spaces_around_equals(self) -> None:
        md = '::quiz{ref = "q1"}\n'
        result = _remove_quiz_directives(md, {"q1"})
        assert '::quiz{ref = "q1"}' not in result
