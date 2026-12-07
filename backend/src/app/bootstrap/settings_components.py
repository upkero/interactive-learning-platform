"""Settings of the application (mixin of the composition root).

Every setting of the application is read from the environment through its
own getter. The wiring of the settings lives in this module, so the
composition root keeps one place per concern instead of one long list of
properties.

The dependencies are declared as abstract properties: the composition root
(:class:`src.app.bootstrap.container.ApplicationContainer`) provides them.
"""

from abc import ABC
from functools import cached_property

from src.app.core.settings.auth import AuthSettings, get_auth_settings
from src.app.core.settings.ingest import IngestSettings, get_ingest_settings
from src.app.core.settings.pipeline import PipelineSettings, get_pipeline_settings
from src.app.core.settings.processing import ProcessingSettings, get_processing_settings
from src.app.core.settings.quota import QuotaSettings, get_quota_settings
from src.app.core.settings.reports import ReportsSettings, get_reports_settings
from src.app.core.settings.solver import SolverSettings, get_solver_settings


class SettingsComponents(ABC):  # noqa: B024
    """Settings of the application."""

    @cached_property
    def auth_settings(self) -> AuthSettings:
        return get_auth_settings()

    @cached_property
    def processing_settings(self) -> ProcessingSettings:
        return get_processing_settings()

    @cached_property
    def ingest_settings(self) -> IngestSettings:
        return get_ingest_settings()

    @cached_property
    def reports_settings(self) -> ReportsSettings:
        return get_reports_settings()

    @cached_property
    def quota_settings(self) -> QuotaSettings:
        return get_quota_settings()

    @cached_property
    def pipeline_settings(self) -> PipelineSettings:
        return get_pipeline_settings()

    @cached_property
    def solver_settings(self) -> SolverSettings:
        return get_solver_settings()
