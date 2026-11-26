"""SQLAlchemy models and engine setup.

Without DATABASE_URL the app uses a local SQLite file, so it can be explored without Docker. When
DATABASE_URL points at PostgreSQL (+ pgvector) the app connects to it and fails fast with a clear
error if it cannot: silently falling back would give every process its own empty database.
"""

import time

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.core.config import settings
from backend.core.logger import logger


def normalise_database_url(url: str) -> str:
    """Use the psycopg (v3) driver for plain PostgreSQL URLs.

    SQLAlchemy picks a default driver for ``postgresql://`` that differs between versions (psycopg2 in 2.0,
    psycopg in 2.1); naming it explicitly keeps the URL working with the dependency we actually install.
    """
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def get_engine(retries: int = 5, delay: float = 2.0) -> Engine:
    url = normalise_database_url(settings.database_url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})

    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    safe_url = make_url(url).render_as_string(hide_password=True)
    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
            logger.info("Connected to database: %s", safe_url)
            return engine
        except Exception as exc:  # noqa: BLE001 - retried, then re-raised with context
            if attempt == retries:
                reason = str(getattr(exc, "orig", exc)).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
                raise RuntimeError(
                    f"Cannot connect to the database at {safe_url} ({type(exc).__name__}: {reason}). "
                    "Check DATABASE_URL, or unset it to use the local SQLite database."
                ) from exc
            logger.warning("Database not reachable yet (attempt %d/%d), retrying in %.0fs...", attempt, retries, delay)
            time.sleep(delay)
    raise AssertionError("unreachable")


engine = get_engine()
IS_POSTGRES = engine.dialect.name == "postgresql"
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

if IS_POSTGRES:
    from pgvector.sqlalchemy import Vector

    EmbeddingType = Vector(settings.embedding_dim)
else:
    EmbeddingType = JSON


class DocumentModel(Base):
    __tablename__ = "documents"
    document_id = Column(String, primary_key=True)
    filename = Column(String, index=True)
    document_type = Column(String, index=True)
    service_name = Column(String, index=True)
    chunk_id = Column(Integer, primary_key=True)
    content = Column(Text)
    embedding = Column(EmbeddingType)
    metadata_json = Column(JSON)


class IncidentModel(Base):
    __tablename__ = "incidents"
    incident_id = Column(String, primary_key=True)
    title = Column(String)
    severity = Column(String, index=True)
    service_name = Column(String, index=True)
    status = Column(String)
    category = Column(String, index=True)
    symptoms = Column(Text)
    root_cause = Column(Text)
    resolution = Column(Text)
    created_at = Column(DateTime)
    resolved_at = Column(DateTime)


class ServiceModel(Base):
    __tablename__ = "services"
    service_id = Column(String, primary_key=True)
    name = Column(String, unique=True, index=True)
    tier = Column(String)
    owner = Column(String)
    dependencies = Column(JSON)


class DeploymentModel(Base):
    __tablename__ = "deployments"
    deployment_id = Column(String, primary_key=True)
    service_name = Column(String, index=True)
    service_id = Column(String)
    version = Column(String)
    deployed_at = Column(DateTime)
    author = Column(String)
    status = Column(String)
    changes_summary = Column(Text)


class EvalDatasetModel(Base):
    __tablename__ = "eval_dataset"
    question_id = Column(String, primary_key=True)
    category = Column(String, index=True)
    query = Column(Text)
    expected_answer = Column(Text)
    expected_route = Column(String)
    ground_truth_docs = Column(JSON)
    expected_tools = Column(JSON)


def create_schema() -> None:
    """Create the pgvector extension (PostgreSQL only) and all tables."""
    if IS_POSTGRES:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
    Base.metadata.create_all(bind=engine)


def init_db() -> None:
    create_schema()
    logger.info("Database tables created successfully.")


if __name__ == "__main__":
    init_db()
