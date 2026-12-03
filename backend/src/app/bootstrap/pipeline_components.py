"""Pipeline components of the story 2.7 (mixin of the composition root).

The pipeline of one part is composed from many small services. Keeping the
wiring in a dedicated module leaves the container readable and gives one
place that describes which component belongs to which story.

The dependencies are declared as abstract properties: the composition root
(:class:`src.app.bootstrap.container.ApplicationContainer`) provides them.
"""

from abc import abstractmethod
from functools import cached_property

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.settings_components import SettingsComponents
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.services.part_pipeline import PartPipeline
from src.app.interfaces.services.pipeline_stages import (
    MainPassPort,
    PageAssemblerPort,
    PartContextLoaderPort,
    PartPublisherPort,
    QuizGeneratorPort,
    WidgetResolverPort,
)
from src.app.observability.progress_notifier import RedisProgressNotifier
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_progress_repository import GenerationProgressRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.notifications.notification_service import NotificationService
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.main_pass.main_pass import MainPassService
from src.app.services.solver.pipeline.context_loader import create_part_context_loader
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.pending_widgets import PendingWidgetFinisher
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.app.services.solver.pipeline.stub_pipeline import StubPipeline
from src.app.services.solver.pipeline.widget_resolver_adapter import WidgetResolverAdapter
from src.app.services.solver.quizzes.quiz_generator import QuizGenerator
from src.app.services.solver.quizzes.quiz_generator_adapter import create_quiz_generator_port
from src.app.services.solver.resolver.instrumented_resolver import InstrumentedResolver
from src.app.tasks.dispatcher import CeleryTaskDispatcher


class PipelineComponents(SettingsComponents):
    """Story 2.7 pipeline parts of the composition root."""

    # -- dependencies of the composition root --------------------------------

    @property
    @abstractmethod
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Session factory of the application."""

    @property
    @abstractmethod
    def main_llm(self) -> LLMClient:
        """Main model client of the solver."""

    @property
    @abstractmethod
    def metrics_collector(self) -> MetricsCollector:
        """Collector of the application metrics."""

    @property
    @abstractmethod
    def quota_ledger(self) -> QuotaLedger:
        """Ledger of the generation quota."""

    @property
    @abstractmethod
    def progress_notifier(self) -> RedisProgressNotifier:
        """Notifier of the progress events."""

    @property
    @abstractmethod
    def notification_service(self) -> NotificationService:
        """Service of the user notifications."""

    @property
    @abstractmethod
    def task_dispatcher(self) -> CeleryTaskDispatcher:
        """Entry point of the background tasks."""

    @property
    @abstractmethod
    def quiz_generator(self) -> QuizGenerator:
        """Generator of the quizzes (story 2.6)."""

    @property
    @abstractmethod
    def widget_resolver_for_pipeline(self) -> InstrumentedResolver:
        """Resolver of story 2.4 that the pipeline adapter talks to."""

    # -- components of the pipeline -------------------------------------------

    @cached_property
    def main_pass_service(self) -> MainPassPort:
        return MainPassService(
            llm=self.main_llm,
            session_factory=self.session_factory,
            primitives=lambda session: PrimitiveRepository(session),
            settings=self.solver_settings,
            metrics=self.metrics_collector,
        )

    @cached_property
    def page_assembler(self) -> PageAssemblerPort:
        return PageAssembler()

    @cached_property
    def quiz_generator_port(self) -> QuizGeneratorPort:
        return create_quiz_generator_port(self.quiz_generator)

    @cached_property
    def context_loader(self) -> PartContextLoaderPort:
        return create_part_context_loader(
            session_factory=self.session_factory,
            parts_factory=DocumentPartRepository,
            documents_factory=DocumentRepository,
            images_factory=ImageRepository,
            users_factory=UserRepository,
        )

    @cached_property
    def publisher(self) -> PartPublisherPort:
        return PartPublisher(
            outbox=GenerationProgressRepository,
            documents_factory=DocumentRepository,
            session_factory=self.session_factory,
            parts_factory=DocumentPartRepository,
            usages_factory=WidgetUsageRepository,
            ledger=self.quota_ledger,
        )

    @cached_property
    def pending_widget_finisher(self) -> PendingWidgetFinisher:
        """Finisher of the widget slots that missed the first deadline (2.7.4)."""
        return PendingWidgetFinisher(
            session_factory=self.session_factory,
            parts_factory=DocumentPartRepository,
            usages_factory=WidgetUsageRepository,
            context_loader=self.context_loader,
            widget_resolver=self.widget_resolver_port,
            notifier=self.progress_notifier,
            settings=self.pipeline_settings,
        )

    @cached_property
    def widget_resolver_port(self) -> WidgetResolverPort:
        """Resolver port of story 2.7, backed by the resolver of story 2.4.

        The resolver of story 2.4 answers with its own contract, so the
        adapter translates it into the outcome of story 2.7. The usage rows
        are left to the publisher: they belong to the transaction that
        publishes the part.
        """
        return WidgetResolverAdapter(
            resolver=self.widget_resolver_for_pipeline,
            session_factory=self.session_factory,
            widgets_factory=WidgetRepository,
        )

    @cached_property
    def processing_pipeline(self) -> PartPipeline:
        """The pipeline of the parts: the real one or the stub of 1.5.2.

        The switch ``SOLVER_PIPELINE`` decides: the real pipeline of story
        2.7 needs the resolver of story 2.4, and the stub publishes the
        sample page while the resolver is not there.
        """
        if self.solver_settings.pipeline == "real":
            return self.real_processing_pipeline
        return StubPipeline(
            outbox=GenerationProgressRepository,
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            documents=DocumentRepository,
            ledger=self.quota_ledger,
            notifier=self.progress_notifier,
            users=UserRepository,
            notifications=self.notification_service,
            metrics=self.metrics_collector,
        )

    @cached_property
    def real_processing_pipeline(self) -> PartPipeline:
        """Pipeline of story 2.7 with the stages of stories 2.4 and 2.6."""
        return ProcessingPipeline(
            outbox=GenerationProgressRepository,
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            documents=DocumentRepository,
            notifier=self.progress_notifier,
            notifications=self.notification_service,
            dispatcher=self.task_dispatcher,
            metrics=self.metrics_collector,
            main_pass=self.main_pass_service,
            widget_resolver=self.widget_resolver_port,
            quiz_generator=self.quiz_generator_port,
            page_assembler=self.page_assembler,
            publisher=self.publisher,
            context_loader=self.context_loader,
            settings=self.pipeline_settings,
        )

    @cached_property
    def processing_pipeline_candidate(self) -> PartPipeline:
        """The real pipeline of story 2.7 (kept for compatibility)."""
        return self.real_processing_pipeline
