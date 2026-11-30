"""Widget resolver components of the story 2.4 (mixin of the composition root).

The resolver of the widgets is built from the search, the reranker, the
config assembler, the config validator and the library of the widgets. The
wiring lives in its own module, so the composition root keeps one place per
story instead of one long list of properties.

The dependencies are declared as abstract properties: the composition root
(:class:`src.app.bootstrap.container.ApplicationContainer`) provides them.
"""

from abc import abstractmethod
from functools import cached_property

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.settings_components import SettingsComponents
from src.app.core.settings.codegen import get_codegen_settings
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.sandbox.sandbox import Sandbox
from src.app.observability.decision_log import DecisionLog
from src.app.observability.prometheus_metrics_collector import PrometheusMetricsCollector
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_search_repository import WidgetSearchRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.schemas import load_design_catalog
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.pipeline.widget_resolver_adapter import DeferredUsageWidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.instrumented_resolver import InstrumentedResolver
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.synthesis import CodegenSynthesizer
from src.app.services.solver.search.widget_search import WidgetSearch


class WidgetResolverComponents(SettingsComponents):
    """Story 2.4 resolver parts of the composition root."""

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
    def cheap_llm(self) -> LLMClient:
        """Cheap model client of the solver."""

    @property
    @abstractmethod
    def embedding_service(self) -> EmbeddingServiceInterface:
        """Embedding service of the widget search."""

    @property
    @abstractmethod
    def sandbox(self) -> Sandbox:
        """Execution sandbox used by the generator."""

    @property
    @abstractmethod
    def code_description_llm(self) -> LLMClient | None:
        """Optional multimodal model for generated widget descriptions."""

    @cached_property
    def widget_search(self) -> WidgetSearch:
        """Widget search by intent."""
        return WidgetSearch(
            session_factory=self.session_factory,
            embeddings=self.embedding_service,
            settings=self.solver_settings,
            metrics=self.metrics_collector,
            search_repo=WidgetSearchRepository,
            widget_repo=WidgetRepository,
            primitive_repo=PrimitiveRepository,
        )

    @cached_property
    def primitive_catalog_loader(self) -> PrimitiveCatalogLoader:
        """Loader of the primitive catalog (story 2.4).

        The snapshot is read from the ``primitives`` table on first use and
        then reused by the config assembler and the config validator.
        """
        return PrimitiveCatalogLoader(
            session_factory=self.session_factory,
            primitive_repo=PrimitiveRepository,
        )

    @cached_property
    def reranker(self) -> Reranker:
        """Cheap model reranker for widget candidates (story 2.4.1)."""
        return Reranker(cheap_llm=self.cheap_llm)

    @cached_property
    def config_assembler(self) -> ConfigAssembler:
        """Builds and fixes widget configurations (story 2.4.2, 2.4.3)."""
        return ConfigAssembler(
            main_llm=self.main_llm,
            catalog=self.primitive_catalog_loader,
        )

    @cached_property
    def config_validator(self) -> ConfigValidator:
        """Validates configurations against schema and intent (story 2.4.4)."""
        return ConfigValidator(
            cheap_llm=self.cheap_llm,
            catalog=self.primitive_catalog_loader,
        )

    @cached_property
    def widget_library(self) -> WidgetLibrary:
        """Facade for widget library operations (story 2.4)."""
        return WidgetLibrary(
            session_factory=self.session_factory,
            widget_repo=WidgetRepository,
            widget_desc_repo=WidgetDescriptionRepository,
            widget_usage_repo=WidgetUsageRepository,
            primitive_repo=PrimitiveRepository,
        )

    @cached_property
    def describer(self) -> Describer:
        """Generates descriptions for new widgets (story 2.4.6)."""
        return Describer(cheap_llm=self.cheap_llm, code_llm=self.code_description_llm)

    @cached_property
    def widget_resolver(self) -> InstrumentedResolver:
        """Resolver for callers that persist usage immediately."""
        return self._build_resolver(self.widget_library)

    @cached_property
    def deferred_widget_library(self) -> DeferredUsageWidgetLibrary:
        """Library whose usage rows are written by the part publisher."""
        return DeferredUsageWidgetLibrary(
            session_factory=self.session_factory,
            widget_repo=WidgetRepository,
            widget_desc_repo=WidgetDescriptionRepository,
            widget_usage_repo=WidgetUsageRepository,
            primitive_repo=PrimitiveRepository,
        )

    @cached_property
    def widget_resolver_for_pipeline(self) -> InstrumentedResolver:
        return self._build_resolver(self.deferred_widget_library)

    @cached_property
    def decision_log(self) -> DecisionLog:
        """Decision log for resolver observability (story 1.8)."""
        return DecisionLog(metrics=self.metrics_collector)

    @cached_property
    def metrics_collector(self) -> MetricsCollector:
        return PrometheusMetricsCollector()

    @cached_property
    def code_generator(self) -> CodeGenerator:
        catalog = load_design_catalog()
        return CodeGenerator(
            llm=self.main_llm,
            sandbox=self.sandbox,
            judge=Judge(llm=self.main_llm, catalog=catalog),
            catalog=catalog,
            settings=get_codegen_settings(),
            decisions=self.decision_log,
        )

    @cached_property
    def codegen_synthesizer(self) -> CodegenSynthesizer:
        return CodegenSynthesizer(generator=self.code_generator, library=self.widget_library)

    def _build_resolver(self, library: WidgetLibrary) -> InstrumentedResolver:
        synthesizer = None
        if self.solver_settings.synth_enabled:
            if library is self.widget_library:
                synthesizer = self.codegen_synthesizer
            else:
                synthesizer = CodegenSynthesizer(generator=self.code_generator, library=library)
        return InstrumentedResolver(
            search=self.widget_search,
            reranker=self.reranker,
            assembler=self.config_assembler,
            validator=self.config_validator,
            library=library,
            describer=self.describer,
            embeddings=self.embedding_service,
            code_generator=synthesizer,
            decision_log=self.decision_log,
        )
