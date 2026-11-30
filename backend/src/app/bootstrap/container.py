import inspect
from functools import cached_property, lru_cache
from logging import getLogger

import httpx
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.app.core.clock import SystemClock
from src.app.core.settings.app import get_app_settings
from src.app.core.settings.auth import AuthSettings, get_auth_settings
from src.app.core.settings.celery import get_celery_settings
from src.app.core.settings.codegen import get_codegen_settings
from src.app.core.settings.embeddings import EmbeddingsSettings, get_embeddings_settings
from src.app.core.settings.ingest import IngestSettings, get_ingest_settings
from src.app.core.settings.llm import (
    CheapLLMSettings,
    LLMSettings,
    get_cheap_llm_settings,
    get_code_description_llm_settings,
    get_llm_settings,
)
from src.app.core.settings.normalizer import get_normalizer_settings
from src.app.core.settings.processing import ProcessingSettings, get_processing_settings
from src.app.core.settings.progress import get_progress_settings
from src.app.core.settings.quota import QuotaSettings, get_quota_settings
from src.app.core.settings.redis_utils import create_embeddings_redis_pool
from src.app.core.settings.reports import ReportsSettings, get_reports_settings
from src.app.core.settings.sandbox import get_sandbox_settings
from src.app.core.settings.smtp import get_smtp_settings
from src.app.core.settings.solver import SolverSettings, get_solver_settings
from src.app.core.settings.storage import get_storage_settings
from src.app.core.settings.upload import get_upload_settings
from src.app.db.parsing_lease import PostgresParsingLease
from src.app.db.session import build_engine, build_session_factory
from src.app.embeddings.base import Embedder
from src.app.embeddings.factory import LazyEmbedder
from src.app.ingest.images import ImageStore
from src.app.ingest.parsers.base import DocumentParser as IngestDocumentParser
from src.app.ingest.parsers.base import ParserRegistry
from src.app.ingest.parsers.gdocs_importer import GDocsImporter
from src.app.ingest.parsers.markdown_parser import MarkdownParser
from src.app.ingest.part_planner import DocumentPartPlanner
from src.app.ingest.splitting import SplitLimits
from src.app.ingest.tokens import get_token_counter
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.sandbox.sandbox import Sandbox
from src.app.interfaces.services.part_pipeline import PartPipeline
from src.app.interfaces.storage.object_storage_client import ObjectStorageClient
from src.app.llm.factory import create_llm_client
from src.app.llm.instrumented_llm_client import InstrumentedLLMClient
from src.app.observability.decision_log import DecisionLog
from src.app.observability.notification_claims import RedisNotificationClaims
from src.app.observability.progress_notifier import RedisProgressNotifier
from src.app.observability.prometheus_metrics_collector import PrometheusMetricsCollector
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_ledger_repository import GenerationLedgerRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.quiz_attempt_repository import QuizAttemptRepository
from src.app.repositories.report_repository import ReportRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_search_repository import WidgetSearchRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.sandbox.http_sandbox_client import HttpSandboxClient
from src.app.sandbox.instrumented_sandbox import InstrumentedSandbox
from src.app.services.auth.auth_service import AuthService
from src.app.services.documents.document_ingest_runner import DocumentIngestRunner
from src.app.services.documents.document_ingest_service import DocumentIngestService
from src.app.services.documents.document_query_service import DocumentQueryService
from src.app.services.documents.file_inspector import FileInspector
from src.app.services.documents.generation_service import GenerationService
from src.app.services.documents.image_describer import ImageDescriber
from src.app.services.documents.import_service import ImportService
from src.app.services.documents.material_query_service import MaterialQueryService
from src.app.services.documents.part_query_service import PartQueryService
from src.app.services.documents.quiz_check_service import QuizCheckService
from src.app.services.documents.topic_segmenter import TopicSegmenter
from src.app.services.documents.upload_service import UploadService
from src.app.services.notifications.email_sender import EmailSender
from src.app.services.notifications.notification_service import NotificationService
from src.app.services.progress.progress_reader import ProgressReader
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.quota.quota_service import QuotaService
from src.app.services.reports.report_service import ReportService
from src.app.services.sharing.sharing_service import SharingService
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.schemas import load_design_catalog
from src.app.services.solver.library.library_normalizer import LibraryNormalizer
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.pipeline.part_recovery import PartRecovery
from src.app.services.solver.pipeline.stub_pipeline import StubPipeline
from src.app.services.solver.pipeline.watchdog import Watchdog
from src.app.services.solver.quizzes.quiz_generator import QuizGenerator
from src.app.services.solver.quizzes.quiz_verifier import QuizVerifier
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.instrumented_resolver import InstrumentedResolver
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.synthesis import CodegenSynthesizer
from src.app.services.solver.search.embedding_service import EmbeddingService
from src.app.services.solver.search.instrumented_embedding_service import InstrumentedEmbeddingService
from src.app.services.solver.search.widget_search import WidgetSearch
from src.app.services.users.profile_service import ProfileService
from src.app.storage.s3_object_storage_client import S3ObjectStorageClient, build_ping_client, build_s3_client
from src.app.tasks.dispatcher import CeleryTaskDispatcher


@lru_cache(maxsize=1)
def _build_docling_parser() -> IngestDocumentParser:
    from src.app.ingest.parsers.docling_parser import DoclingParser

    return DoclingParser(artifacts_path=get_ingest_settings().docling_artifacts_path)


class ApplicationContainer:
    """Composition root: the only place concrete classes are constructed."""

    # -- settings -----------------------------------------------------------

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

    # -- services -----------------------------------------------------------

    @cached_property
    def document_ingest_runner(self) -> DocumentIngestRunner:
        return DocumentIngestRunner(
            lease=PostgresParsingLease(self._db_engine),
            build=lambda: self.document_ingest,
            session_factory=self.session_factory,
            documents=DocumentRepository,
            notifier=self.progress_notifier,
        )

    @cached_property
    def document_ingest(self) -> DocumentIngestService:
        return DocumentIngestService(
            session_factory=self.session_factory,
            documents=DocumentRepository,
            images=ImageRepository,
            storage=self.object_storage,
            registry=ParserRegistry((_build_docling_parser(), MarkdownParser())),
            gdocs=GDocsImporter(max_bytes=get_upload_settings().max_bytes),
            parsing_lease=PostgresParsingLease(self._db_engine),
            image_store=ImageStore(self.object_storage),
            inspector=FileInspector(get_upload_settings()),
            counter=get_token_counter(),
            ingest_settings=get_ingest_settings(),
            upload_settings=get_upload_settings(),
            notifier=self.progress_notifier,
            image_describer=ImageDescriber(
                self.cheap_llm,
                max_images=get_ingest_settings().max_images,
                concurrency=get_ingest_settings().image_concurrency,
            ),
            topic_segmenter=TopicSegmenter(
                self.cheap_llm, counter=get_token_counter(), max_tokens=get_ingest_settings().segment_max_tokens
            ),
        )

    @cached_property
    def part_recovery(self) -> PartRecovery:
        return PartRecovery(
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            documents=DocumentRepository,
            ledger=self.quota_ledger,
            dispatcher=self.task_dispatcher,
            notifier=self.progress_notifier,
            users=UserRepository,
            notifications=self.notification_service,
        )

    @cached_property
    def watchdog(self) -> Watchdog:
        return Watchdog(
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            documents=DocumentRepository,
            recovery=self.part_recovery,
            dispatcher=self.task_dispatcher,
            metrics=self.metrics_collector,
            parsing_lease=PostgresParsingLease(self._db_engine),
            notifier=self.progress_notifier,
        )

    @cached_property
    def processing_pipeline(self) -> PartPipeline:
        return StubPipeline(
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
    def library_normalizer(self) -> LibraryNormalizer:
        return LibraryNormalizer(
            session_factory=self.session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=self.cheap_llm,
            settings=get_normalizer_settings(),
            metrics=self.metrics_collector,
            decisions=DecisionLog(metrics=self.metrics_collector),
        )

    @cached_property
    def auth_service(self) -> AuthService:
        return AuthService(
            session_factory=self.session_factory,
            users=UserRepository,
            settings=self.auth_settings,
            quota_settings=self.quota_settings,
        )

    @cached_property
    def profile_service(self) -> ProfileService:
        return ProfileService(session_factory=self.session_factory, users=UserRepository)

    @cached_property
    def sharing_service(self) -> SharingService:
        return SharingService(
            session_factory=self.session_factory,
            materials=UserMaterialRepository,
            users=UserRepository,
        )

    @cached_property
    def material_query_service(self) -> MaterialQueryService:
        return MaterialQueryService(session_factory=self.session_factory, materials=UserMaterialRepository)

    @cached_property
    def quota_ledger(self) -> QuotaLedger:
        return QuotaLedger(
            users_factory=UserRepository,
            ledger_factory=GenerationLedgerRepository,
            parts_factory=DocumentPartRepository,
            clock=SystemClock(),
        )

    @cached_property
    def quota_service(self) -> QuotaService:
        return QuotaService(session_factory=self.session_factory, ledger=self.quota_ledger)

    @cached_property
    def upload_service(self) -> UploadService:
        return UploadService(
            session_factory=self.session_factory,
            inspector=FileInspector(get_upload_settings()),
            storage=self.object_storage,
            dispatcher=self.task_dispatcher,
            documents=DocumentRepository,
            materials=UserMaterialRepository,
            users=UserRepository,
            settings=self.processing_settings,
        )

    @cached_property
    def import_service(self) -> ImportService:
        return ImportService(
            session_factory=self.session_factory,
            dispatcher=self.task_dispatcher,
            documents=DocumentRepository,
            materials=UserMaterialRepository,
            users=UserRepository,
            settings=self.processing_settings,
        )

    @cached_property
    def document_query_service(self) -> DocumentQueryService:
        return DocumentQueryService(
            session_factory=self.session_factory,
            documents=DocumentRepository,
            materials=UserMaterialRepository,
            parts=DocumentPartRepository,
            storage=self.object_storage,
            users=UserRepository,
        )

    @cached_property
    def generation_service(self) -> GenerationService:
        return GenerationService(
            session_factory=self.session_factory,
            documents=DocumentRepository,
            materials=UserMaterialRepository,
            parts=DocumentPartRepository,
            users=UserRepository,
            planner=DocumentPartPlanner(
                get_token_counter(),
                SplitLimits(self.ingest_settings.split_target_tokens, self.ingest_settings.split_max_tokens),
            ),
            storage=self.object_storage,
            ledger=self.quota_ledger,
            dispatcher=self.task_dispatcher,
            settings=self.processing_settings,
            notification_claims=self.notification_claims,
            progress_notifier=self.progress_notifier,
        )

    @cached_property
    def part_query_service(self) -> PartQueryService:
        return PartQueryService(
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            materials=UserMaterialRepository,
            images=ImageRepository,
            widgets=WidgetRepository,
            usages=WidgetUsageRepository,
            storage=self.object_storage,
        )

    @cached_property
    def quiz_check_service(self) -> QuizCheckService:
        return QuizCheckService(
            session_factory=self.session_factory,
            parts=DocumentPartRepository,
            materials=UserMaterialRepository,
            attempts=QuizAttemptRepository,
        )

    @cached_property
    def report_service(self) -> ReportService:
        return ReportService(
            session_factory=self.session_factory,
            reports=ReportRepository,
            usages=WidgetUsageRepository,
            widgets=WidgetRepository,
            decision_log=DecisionLog(metrics=self.metrics_collector),
            settings=self.reports_settings,
        )

    @cached_property
    def quiz_verifier(self) -> QuizVerifier:
        """Independent solver for story 2.6: the cheap model answers without the key."""
        return QuizVerifier(llm=self.cheap_llm)

    @cached_property
    def quiz_generator(self) -> QuizGenerator:
        """Quiz generator for story 2.6: the main model writes, the cheap model verifies."""
        return QuizGenerator(
            llm=self.main_llm,
            verifier=self.quiz_verifier,
            decision_log=self.decision_log,
        )

    # -- infrastructure -----------------------------------------------------

    @cached_property
    def llm_settings(self) -> LLMSettings:
        return get_llm_settings()

    @cached_property
    def cheap_llm_overrides(self) -> CheapLLMSettings:
        return get_cheap_llm_settings()

    @cached_property
    def embeddings_settings(self) -> EmbeddingsSettings:
        return get_embeddings_settings()

    @cached_property
    def solver_settings(self) -> SolverSettings:
        return get_solver_settings()

    @cached_property
    def embeddings_redis(self) -> aioredis.Redis:
        """Dedicated cache DB: flushing it must not touch broker, progress, or rate limits.

        Timeouts:
        - socket_connect_timeout: 3.0 s default (DNS + IPv6 fallback on localhost).
        - socket_timeout: 1.0 s default (catches silent server; TCP accepted, no reply).
        Retry: Retry(NoBackoff(), 0) = fail fast, no retries.
        Total wait per op ~ connect + read (no retries).

        The Redis URL is parsed with redis-py's own parser. All timeout and retry
        parameters from the URL (socket_timeout, socket_connect_timeout, timeout,
        retry_on_timeout, retry_on_error) are ignored; only the values from
        EmbeddingsSettings are used. On first access, the pool validates the URL
        and rejects malformed parameter names before connecting to Redis.
        """
        settings = self.embeddings_settings
        pool = create_embeddings_redis_pool(settings)
        # from_pool() transfers ownership of the pool to the client: aclose()
        # then disconnects every pooled connection. Redis(connection_pool=...)
        # would leave the pool open (auto_close_connection_pool=False) and leak
        # sockets as ResourceWarning.
        client: aioredis.Redis = aioredis.Redis.from_pool(pool)
        return client

    @cached_property
    def embedder(self) -> Embedder:
        return LazyEmbedder(self.embeddings_settings)

    @cached_property
    def embedding_service(self) -> EmbeddingServiceInterface:
        settings = self.embeddings_settings
        return InstrumentedEmbeddingService(
            service=EmbeddingService(
                embedder=self.embedder,
                redis=self.embeddings_redis,
                metrics=self.metrics_collector,
                revision=settings.revision,
                batch_size=settings.batch_size,
                ttl_seconds=settings.cache_ttl_seconds,
            ),
            metrics=self.metrics_collector,
        )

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
        """Full resolver with degradation and instrumentation (story 2.4)."""
        return InstrumentedResolver(
            search=self.widget_search,
            reranker=self.reranker,
            assembler=self.config_assembler,
            validator=self.config_validator,
            library=self.widget_library,
            describer=self.describer,
            embeddings=self.embedding_service,
            code_generator=self.codegen_synthesizer if self.solver_settings.synth_enabled else None,
            decision_log=self.decision_log,
        )

    @cached_property
    def codegen_synthesizer(self) -> CodegenSynthesizer:
        return CodegenSynthesizer(generator=self.code_generator, library=self.widget_library)

    @cached_property
    def decision_log(self) -> DecisionLog:
        """Decision log for resolver observability (story 1.8)."""
        from src.app.observability.decision_log import DecisionLog

        return DecisionLog(metrics=self.metrics_collector)

    @cached_property
    def metrics_collector(self) -> MetricsCollector:
        return PrometheusMetricsCollector()

    @cached_property
    def sandbox(self) -> Sandbox:
        settings = get_sandbox_settings()
        return InstrumentedSandbox(
            client=HttpSandboxClient(client=httpx.AsyncClient(base_url=settings.url, timeout=settings.timeout_seconds)),
            logger=getLogger("grasp.sandbox"),
            metrics=self.metrics_collector,
        )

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
    def main_llm(self) -> LLMClient:
        return InstrumentedLLMClient(
            client=create_llm_client(self.llm_settings),
            logger=getLogger("grasp.llm"),
            metrics=self.metrics_collector,
        )

    @cached_property
    def cheap_llm(self) -> LLMClient:
        return InstrumentedLLMClient(
            client=create_llm_client(self.cheap_llm_overrides.resolve(self.llm_settings)),
            logger=getLogger("grasp.llm.cheap"),
            metrics=self.metrics_collector,
        )

    @cached_property
    def code_description_llm(self) -> LLMClient | None:
        """Configure the optional vision model through the normal LLM client factory."""
        settings = get_code_description_llm_settings().resolve(self.cheap_llm_overrides.resolve(self.llm_settings))
        if settings is None:
            return None
        return InstrumentedLLMClient(
            client=create_llm_client(settings),
            logger=getLogger("grasp.llm.code_description"),
            metrics=self.metrics_collector,
        )

    @cached_property
    def object_storage(self) -> ObjectStorageClient:
        """S3 client over MinIO; boto3 stays hidden inside src/app/storage/.

        Three boto3 clients: the working one on the internal
        address, the signer on the public one, and a fail-fast client
        for the readiness probe whose retries cannot outlive the 5 s
        readiness budget.
        """
        settings = get_storage_settings()
        return S3ObjectStorageClient(
            settings=settings,
            client=build_s3_client(settings, endpoint_url=settings.endpoint_url),
            presign_client=build_s3_client(settings, endpoint_url=settings.public_endpoint_url),
            ping_client=build_ping_client(settings),
        )

    @cached_property
    def redis_client(self) -> aioredis.Redis:
        # Async Redis client for readiness probes.
        redis_client: aioredis.Redis = aioredis.Redis.from_url(get_celery_settings().broker_url)
        return redis_client

    @cached_property
    def progress_redis(self) -> aioredis.Redis:
        client: aioredis.Redis = aioredis.Redis.from_url(
            str(get_progress_settings().url), socket_timeout=get_progress_settings().socket_timeout
        )
        return client

    @cached_property
    def progress_reader(self) -> ProgressReader:
        return ProgressReader(self.progress_redis)

    @cached_property
    def notification_claims(self) -> RedisNotificationClaims:
        return RedisNotificationClaims(self.progress_redis)

    @cached_property
    def progress_notifier(self) -> RedisProgressNotifier:
        return RedisProgressNotifier(self.progress_redis, get_progress_settings())

    @cached_property
    def notification_service(self) -> NotificationService:
        return NotificationService(
            session_factory=self.session_factory,
            users=UserRepository,
            documents=DocumentRepository,
            parts=DocumentPartRepository,
            claims=self.notification_claims,
            sender=EmailSender(get_smtp_settings()),
            app_settings=get_app_settings(),
            smtp_settings=get_smtp_settings(),
        )

    @cached_property
    def task_dispatcher(self) -> CeleryTaskDispatcher:
        """Celery-backed queue entry point; tests replace it with a fake.

        Task names are addressed through ``send_task``, so the API stays
        decoupled from the worker's task registrations (story 1.5).
        """
        return CeleryTaskDispatcher(get_celery_settings())

    @cached_property
    def _db_engine(self) -> AsyncEngine:
        settings = get_app_settings()
        return build_engine(
            str(settings.db_url),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            null_pool=settings.db_use_null_pool,
        )

    @cached_property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return build_session_factory(self._db_engine)

    async def close(self) -> None:
        closed_dependency_ids: set[int] = set()
        for dependency in tuple(self.__dict__.values()):
            dependency_id = id(dependency)
            if dependency_id in closed_dependency_ids:
                continue
            close = getattr(dependency, "aclose", None) or getattr(dependency, "close", None)
            if callable(close):
                result = close()
                if inspect.isawaitable(result):
                    await result
            closed_dependency_ids.add(dependency_id)

        if "_db_engine" in self.__dict__:
            await self._db_engine.dispose()
