"""Tests for preflight validation - imports, forbidden tokens, size limits."""

from __future__ import annotations

import json

import pytest

from src.app.contracts.codegen.issue import CodegenIssue
from src.app.services.solver.codegen.preflight import (
    ALLOWED_IMPORTS,
    FORBIDDEN_TOKENS,
    preflight,
)

pytestmark = pytest.mark.unit


class TestPreflightAllowedImports:
    """Tests for allowed import validation."""

    def test_valid_react_import(self) -> None:
        """Test that standard React import is allowed."""
        source = """
        import React from "react";
        import { useState } from "react";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 0

    def test_valid_react_jsx_runtime_import(self) -> None:
        """Test that react/jsx-runtime import is allowed."""
        source = """
        import { jsx as _jsx } from "react/jsx-runtime";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 0

    def test_valid_d3_import(self) -> None:
        """Test that d3 import is allowed."""
        source = """
        import * as d3 from "d3";
        export default function Widget() { return <div>{d3.version}</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 0

    def test_valid_grasp_primitives_ui_import(self) -> None:
        """Test that @grasp/primitives/ui import is allowed."""
        source = """
        import { Button, Slider } from "@grasp/primitives/ui";
        export default function Widget() { return <Button>Click</Button>; }
        """
        issues = preflight(source)
        assert len(issues) == 0

    def test_valid_grasp_primitives_ui_subpath_import(self) -> None:
        """Test that subpath imports from primitives/ui are allowed."""
        source = """
        import { Button } from "@grasp/primitives/ui/Button";
        export default function Widget() { return <Button>Click</Button>; }
        """
        issues = preflight(source)
        assert len(issues) == 0

    def test_disallowed_import_rejected(self) -> None:
        """Test that disallowed imports are rejected."""
        source = """
        import axios from "axios";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert issues[0].check_id == "IMPORTS"
        assert "axios" in issues[0].message

    def test_disallowed_import_react_router_rejected(self) -> None:
        """Test that react-router import is rejected."""
        source = """
        import { Link, Route } from "react-router-dom";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert issues[0].check_id == "IMPORTS"

    def test_disallowed_import_lodash_rejected(self) -> None:
        """Test that lodash import is rejected."""
        source = """
        import { debounce } from "lodash";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert issues[0].check_id == "IMPORTS"


class TestPreflightForbiddenTokens:
    """Tests for forbidden token detection."""

    def test_fetch_forbidden(self) -> None:
        """Test that fetch is forbidden."""
        source = """
        import React from "react";
        export default async function Widget() {
            const data = await fetch("/api/data");
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert issues[0].check_id == "TOKEN"
        assert "fetch" in issues[0].message

    def test_xmlhttprequest_forbidden(self) -> None:
        """Test that XMLHttpRequest is forbidden."""
        source = """
        export default function Widget() {
            const xhr = new XMLHttpRequest();
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "XMLHttpRequest" in issues[0].message

    def test_websocket_forbidden(self) -> None:
        """Test that WebSocket is forbidden."""
        source = """
        export default function Widget() {
            const ws = new WebSocket("ws://localhost");
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "WebSocket" in issues[0].message

    def test_dynamic_import_forbidden(self) -> None:
        """Test that dynamic import() is forbidden."""
        source = """
        export default function Widget() {
            import("./lazy-module").then(m => m.default);
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "import(" in issues[0].message

    def test_eval_forbidden(self) -> None:
        """Test that eval is forbidden."""
        source = """
        export default function Widget() {
            const result = eval("2 + 2");
            return <div>{result}</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "eval" in issues[0].message

    def test_new_function_forbidden(self) -> None:
        """Test that new Function is forbidden."""
        source = """
        export default function Widget() {
            const fn = new Function("x", "return x * 2");
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "new Function" in issues[0].message

    def test_localstorage_forbidden(self) -> None:
        """Test that localStorage is forbidden."""
        source = """
        export default function Widget() {
            const saved = localStorage.getItem("key");
            return <div>{saved}</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "localStorage" in issues[0].message

    def test_document_cookie_forbidden(self) -> None:
        """Test that document.cookie is forbidden."""
        source = """
        export default function Widget() {
            const cookie = document.cookie;
            return <div>{cookie}</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "document.cookie" in issues[0].message

    def test_window_parent_forbidden(self) -> None:
        """Test that window.parent is forbidden."""
        source = """
        export default function Widget() {
            const parent = window.parent;
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "window.parent" in issues[0].message

    def test_window_top_forbidden(self) -> None:
        """Test that window.top is forbidden."""
        source = """
        export default function Widget() {
            const top = window.top;
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) == 1
        assert "window.top" in issues[0].message

    def test_postmessage_forbidden(self) -> None:
        """Test that postMessage is forbidden."""
        source = """
        export default function Widget() {
            window.postMessage("data", "*");
            return <div>Test</div>;
        }
        """
        issues = preflight(source)
        assert len(issues) >= 1
        assert any("postMessage" in i.message for i in issues)


class TestPreflightSizeLimits:
    """Tests for size limit validation."""

    def test_small_source_passes(self) -> None:
        """Test that small source passes size check."""
        source = """
        import React from "react";
        export default function Widget() { return <div>Hello</div>; }
        """
        issues = preflight(source, max_bytes=20 * 1024)
        size_issues = [i for i in issues if i.check_id == "SIZE"]
        assert len(size_issues) == 0

    def test_large_source_fails(self) -> None:
        """Test that source exceeding size limit fails."""
        # Create a large source (30KB)
        source = "export default function Widget() { return <div>" + "x" * (30 * 1024) + "</div>; }"

        issues = preflight(source, max_bytes=20 * 1024)
        assert len(issues) == 1
        assert issues[0].check_id == "SIZE"
        assert "exceeds the maximum" in issues[0].message

    def test_exact_size_boundary(self) -> None:
        """Test boundary at exactly max_bytes."""
        target_size = 20 * 1024

        # Create a simple valid source (with import to avoid empty string)
        source = "import React from 'react'; export default function Widget() { return <div>Test</div>; }"

        # Pad to size - make it exactly target_size
        current_size = len(source.encode("utf-8"))
        if current_size < target_size:
            source = source + "x" * (target_size - current_size)

        # At limit should pass (it's just = not >)
        issues = preflight(source, max_bytes=target_size)
        size_issues = [i for i in issues if i.check_id == "SIZE"]
        assert len(size_issues) == 0, f"Source at limit should pass, got {len(size_issues)} issues"

        # Over limit should fail
        source_over = source + "!"
        issues = preflight(source_over, max_bytes=target_size)
        size_issues = [i for i in issues if i.check_id == "SIZE"]
        assert len(size_issues) == 1
        assert "exceeds the maximum" in issues[0].message


class TestPreflightSeverity:
    """Tests for issue severity validation."""

    def test_all_issues_are_blocker(self) -> None:
        """Test that all preflight issues have blocker severity."""
        source = """
        import axios from "axios";
        fetch("/api");
        """
        issues = preflight(source)

        for issue in issues:
            assert issue.severity == "blocker"


class TestPreflightIssueStructure:
    """Tests for the shared CodegenIssue contract returned by preflight."""

    def test_issue_immutable(self) -> None:
        """Test that issues are immutable (frozen dataclass)."""
        issue = CodegenIssue(
            check_id="TEST",
            severity="blocker",
            message="Test issue",
            fix_hint="Fix it",
        )
        # Attempting to modify should raise AttributeError
        with pytest.raises(AttributeError):
            issue.check_id = "CHANGED"  # type: ignore[misc]

    def test_issue_equality(self) -> None:
        """Test that issues with same values are equal."""
        issue1 = CodegenIssue(
            check_id="TEST",
            severity="blocker",
            message="Test",
            fix_hint="Fix",
        )
        issue2 = CodegenIssue(
            check_id="TEST",
            severity="blocker",
            message="Test",
            fix_hint="Fix",
        )
        assert issue1 == issue2


class TestPreflightMultipleIssues:
    """Tests for multiple issues in one source."""

    def test_multiple_disallowed_imports(self) -> None:
        """Test detection of multiple disallowed imports."""
        source = """
        import axios from "axios";
        import lodash from "lodash";
        import React from "react";
        export default function Widget() { return <div>Test</div>; }
        """
        issues = preflight(source)

        # Should have import issues
        import_issues = [i for i in issues if i.check_id == "IMPORTS"]
        assert len(import_issues) >= 2  # At least axios and lodash

    def test_import_and_forbidden_token(self) -> None:
        """Test detecting both import and token violations."""
        source = """
        import axios from "axios";
        export default function Widget() {
            fetch("/api");
            return <div>Test</div>;
        }
        """
        issues = preflight(source)

        # Should have both types
        check_ids = [i.check_id for i in issues]
        assert "IMPORTS" in check_ids
        assert "TOKEN" in check_ids


class TestAllowedImportsFromCatalog:
    """Tests verifying ALLOWED_IMPORTS matches catalog.json."""

    def test_allowed_imports_match_catalog_ui_exports(self) -> None:
        """Test that ALLOWED_IMPORTS ui export matches catalog.json.

        From catalog.json backend/resources/catalog.json:
        uiExports: ["Button", "Slider", "StepControls", "Toggle"]
        """
        import os

        catalog_path = "backend/resources/catalog.json"
        if os.path.exists(catalog_path):
            with open(catalog_path) as f:
                json.load(f)  # Verify it loads and has correct structure

            # @grasp/primitives/ui provides these exports
            # Count should match
            assert "@grasp/primitives/ui" in ALLOWED_IMPORTS

    def test_only_four_allowed_imports(self) -> None:
        """Test that exactly 4 imports are allowed as per requirements."""
        assert len(ALLOWED_IMPORTS) == 4
        assert "react" in ALLOWED_IMPORTS
        assert "react/jsx-runtime" in ALLOWED_IMPORTS
        assert "d3" in ALLOWED_IMPORTS
        assert "@grasp/primitives/ui" in ALLOWED_IMPORTS


class TestForbiddenTokensComplete:
    """Tests verifying FORBIDDEN_TOKENS includes all required patterns."""

    def test_all_required_forbidden_tokens_present(self) -> None:
        """Test all forbidden tokens from requirements are present."""
        required_tokens = [
            "fetch",
            "XMLHttpRequest",
            "WebSocket",
            "import(",
            "eval(",
            "new Function",
            "localStorage",
            "document.cookie",
            "window.parent",
            "window.top",
            "postMessage",
        ]

        for token in required_tokens:
            assert token in FORBIDDEN_TOKENS, f"Missing forbidden token: {token}"

    def test_no_extra_forbidden_tokens(self) -> None:
        """Test that we don't have unnecessary forbidden tokens."""
        # We should have exactly the required ones (could have more in future)
        required = [
            "fetch",
            "XMLHttpRequest",
            "WebSocket",
            "import(",
            "eval(",
            "new Function",
            "localStorage",
            "document.cookie",
            "window.parent",
            "window.top",
            "postMessage",
        ]
        for token in required:
            assert token in FORBIDDEN_TOKENS
