"""Render a scripted widget with the story 1.11 service from PR #24.

Set SANDBOX_TEST_URL to the running service. The scripted LLM isolates the
HTTP and rendering contract from the quality of a live generator or judge.
"""

import base64
import os
from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.llm.image_part import ImagePart
from src.app.core.settings.sandbox import SandboxSettings
from src.app.services.solver.codegen.schemas import GeneratedWidget, JudgeVerdict
from tests.support.fakes.codegen import create_sample_request
from tests.support.fakes.llm.llm_client import FakeLLMClient

pytestmark = pytest.mark.integration


def _score_widget() -> GeneratedWidget:
    return GeneratedWidget(
        source_tsx="""
import type { WidgetProps } from "@grasp/primitives/ui";

type Params = { score: number };

export default function Widget({ params, mode, labels }: WidgetProps<Params>) {
    return (
        <figure style={{ margin: 0 }}>
            <div
                role="meter"
                aria-label={labels[mode]}
                aria-valuenow={params.score}
                style={{
                    width: params.score + "%",
                    height: "var(--g-space-6)",
                    background: "var(--g-viz-active)",
                }}
            />
            <figcaption>{labels[mode]}: {params.score}</figcaption>
        </figure>
    );
}
""",
        params_schema_json=(
            '{"type":"object","properties":{"score":{"type":"integer","minimum":0,"maximum":100}},"required":["score"]}'
        ),
        usage_params_json='{"score":25}',
        extra_param_sets_json='[{"score":75}]',
        labels_json='{"watch":"Quiz score"}',
    )


async def test_codegen_accepts_an_example_rendered_by_the_live_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("SANDBOX_TEST_URL")
    if not url:
        pytest.skip("Set SANDBOX_TEST_URL to the running story 1.11 service from PR #24.")

    draft = _score_widget()
    request = replace(
        create_sample_request(),
        intent="Show a quiz score as a percentage bar",
        source_fragment="The quiz score is 25 percent.",
        params_hint_json='{"score":"integer percentage"}',
    )
    llm = FakeLLMClient(structured=[draft, JudgeVerdict(accept=True)])
    settings = SandboxSettings(url=url)
    monkeypatch.setattr("src.app.bootstrap.container.get_sandbox_settings", lambda: settings)
    container = ApplicationContainer()
    monkeypatch.setitem(container.__dict__, "main_llm", llm)
    try:
        result = await container.code_generator.generate(request)
    finally:
        await container.close()

    assert result is not None and result.compiled_js
    assert result.attempts == 1
    judge_request = llm.requests[1]
    assert judge_request.purpose == "judge"
    content = judge_request.messages[0].content
    assert isinstance(content, tuple)
    screenshots = [part for part in content if isinstance(part, ImagePart)]
    assert len(screenshots) == len(draft.param_sets()) + 1

    samples = []
    for screenshot in screenshots:
        png = base64.b64decode(screenshot.data_base64, validate=True)
        with Image.open(BytesIO(png)) as image:
            assert image.format == "PNG"
            assert image.size == (800, 500)
            rgb = image.convert("RGB")
            # Sample inside the bar row, away from its edges and the caption.
            samples.append(tuple(rgb.getpixel((x, 16)) for x in (100, 400, 700)))

    light_short, light_long, _dark_short = samples
    bar, _, background = light_short
    assert bar != background
    assert light_short == (bar, background, background)
    assert light_long == (bar, bar, background)
