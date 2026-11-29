"""Factories for the codegen test doubles."""

from __future__ import annotations

import json
import logging

from src.app.contracts.codegen.request import CodegenRequest
from src.app.core.settings.codegen import CodegenSettings
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.codegen.schemas import (
    DEFAULT_DESIGN_CATALOG_PATH,
    DesignCatalog,
    GeneratedWidget,
    load_design_catalog,
)
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector


def create_sample_catalog() -> DesignCatalog:
    """Create a sample design catalog for tests."""
    return load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)


def create_sample_request() -> CodegenRequest:
    """Create a sample codegen request."""
    return CodegenRequest(
        part_id="550e8400-e29b-41d4-a716-446655440000",
        directive_ref="directive-1",
        intent="Visualize a simple bar chart",
        source_fragment="Category A: 10, Category B: 20, Category C: 15",
        mode="watch",
        locale="en",
        params_hint_json=json.dumps({"categories": "string", "values": "number"}),
    )


def sample_request_factory() -> CodegenRequest:
    """Create a sample codegen request (fixture-friendly name)."""
    return create_sample_request()


def create_valid_widget() -> GeneratedWidget:
    """Create a valid GeneratedWidget for testing."""
    return GeneratedWidget(
        source_tsx=(
            'import React from "react";\n'
            'import { Button } from "@grasp/primitives/ui";\n'
            "\n"
            "export default function Widget(\n"
            "    { params, mode, labels }:\n"
            '    { params: { categories: string; values: number }; mode: "watch"; labels: Record<string, string> }\n'
            ") {\n"
            '    return <div style={{ width: "100%", height: "300px" }}>'
            "<h1>{labels.title}</h1><Button onClick={() => {}}>Test</Button></div>;\n"
            "}"
        ),
        params_schema_json=json.dumps(
            {
                "type": "object",
                "properties": {"categories": {"type": "string"}, "values": {"type": "number"}},
            }
        ),
        usage_params_json=json.dumps({"categories": "A,B,C", "values": 10}),
        extra_param_sets_json=json.dumps([{"categories": "X,Y,Z", "values": 20}]),
        labels_json=json.dumps({"title": "Test Chart"}),
    )


def create_settings() -> CodegenSettings:
    """Create CodegenSettings for testing."""
    return CodegenSettings(max_attempts=3, max_source_bytes=20480)


def create_decision_log(metrics: RecordingMetricsCollector) -> DecisionLog:
    """Create DecisionLog with recording metrics."""
    return DecisionLog(metrics=metrics, logger=logging.getLogger("grasp.decisions"))
