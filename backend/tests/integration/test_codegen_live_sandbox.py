"""Run with SANDBOX_TEST_URL pointing to a sandbox from story 1.11."""

import base64
import os
from struct import unpack

import pytest

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.llm.image_part import ImagePart
from src.app.core.settings.sandbox import SandboxSettings
from src.app.services.solver.codegen.schemas import JudgeVerdict
from tests.support.fakes.codegen import create_sample_request, create_valid_widget
from tests.support.fakes.llm.llm_client import FakeLLMClient

pytestmark = pytest.mark.integration


async def test_codegen_accepts_an_example_rendered_by_the_live_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("SANDBOX_TEST_URL")
    if not url:
        pytest.skip("Set SANDBOX_TEST_URL to the story 1.11 sandbox.")

    draft = create_valid_widget()
    llm = FakeLLMClient(structured=[draft, JudgeVerdict(accept=True)])
    settings = SandboxSettings(url=url)
    monkeypatch.setattr("src.app.bootstrap.container.get_sandbox_settings", lambda: settings)
    container = ApplicationContainer()
    monkeypatch.setitem(container.__dict__, "main_llm", llm)
    try:
        result = await container.code_generator.generate(create_sample_request())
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
    for screenshot in screenshots:
        png = base64.b64decode(screenshot.data_base64)
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        assert unpack(">II", png[16:24]) == (800, 500)
