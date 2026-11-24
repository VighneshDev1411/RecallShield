import asyncio
import copy
import hashlib
import json
import os
import re
import shutil
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import DENSE_DIMENSION, VISION_DIMENSION, Settings, get_settings
from app.container import Container, build_container
from app.embeddings.encoders import EncoderInfo, SparseVector, l2_normalize, to_sparse
from app.embeddings.runtime import EncoderRuntime
from app.ingestion.snapshot import atomic_write_bytes, atomic_write_json, sha256_bytes

BACKEND = Path(__file__).resolve().parents[2]
FIXTURE = BACKEND / "tests" / "fixtures" / "cpsc_fixture.json"
CURATED = BACKEND.parent / "data" / "curated"
TOKEN = re.compile(r"[a-z0-9]+")
SNAPSHOT_ID = "cpsc-fixture-baseline"


def token_hash(token: str, modulo: int) -> int:
    return int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % modulo


class HashingDense:
    info = EncoderInfo("test-hashing-dense", "test", DENSE_DIMENSION, "test")

    def _encode(self, texts: Sequence[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), DENSE_DIMENSION), dtype=np.float32)
        for row, value in enumerate(texts):
            for token in TOKEN.findall(value.casefold()):
                matrix[row, token_hash(token, DENSE_DIMENSION)] += 1.0
            matrix[row, DENSE_DIMENSION - 1] += 0.01
        return l2_normalize(matrix)

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode(texts)

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode(texts)


class HashingSparse:
    info = EncoderInfo("test-hashing-sparse", "test", None, "test")

    def _encode(self, texts: Sequence[str]) -> list[SparseVector]:
        vectors = []
        for value in texts:
            tokens = TOKEN.findall(value.casefold())
            vectors.append(to_sparse([token_hash(t, 2**31) for t in tokens], [1.0] * len(tokens)))
        return vectors

    def encode_documents(self, texts: Sequence[str]) -> list[SparseVector]:
        return self._encode(texts)

    def encode_queries(self, texts: Sequence[str]) -> list[SparseVector]:
        return self._encode(texts)


class PixelVision:
    info = EncoderInfo("test-pixel-vision", "test", VISION_DIMENSION, "test")

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        rows = []
        for image in images:
            small = np.asarray(image.convert("RGB").resize((16, 11)), dtype=np.float32).ravel()[:VISION_DIMENSION]
            rows.append(np.pad(small + 1.0, (0, VISION_DIMENSION - small.size)))
        return l2_normalize(np.vstack(rows))

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray:
        return HashingDense()._encode(texts)[:, :VISION_DIMENSION].copy() + 0.001


def base_settings(tmp_root: Path) -> Settings:
    database = os.environ.get("TEST_DATABASE", "recallshield_test")
    url = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + f"/{database}"
    data_dir = tmp_root / "data"
    (data_dir / "curated").parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(CURATED, data_dir / "curated", dirs_exist_ok=True)
    return Settings(
        database_url=url,
        qdrant_url=os.environ.get("QDRANT_TEST_URL", os.environ.get("QDRANT_URL", "http://localhost:6335")),
        data_dir=data_dir,
        artifact_dir=tmp_root / "artifacts",
        model_cache_dir=tmp_root / "models",
        image_max_per_notice=0,
        demo_user_password="test-password-one",
        demo_second_user_password="test-password-two",
        job_lease_seconds=30,
        worker_poll_seconds=0.05,
        rate_limit_auth_per_minute=1000,
        rate_limit_search_per_minute=1000,
    )


def write_snapshot(settings: Settings, records: list[dict], snapshot_id: str = SNAPSHOT_ID) -> str:
    raw = json.dumps(records).encode()
    atomic_write_bytes(settings.raw_dir / snapshot_id / "records.json", raw)
    digest = sha256_bytes(raw)
    atomic_write_json(
        settings.manifest_dir / f"{snapshot_id}.json",
        {
            "schema_version": 1,
            "snapshot_id": snapshot_id,
            "source": "cpsc",
            "acquired_at_utc": "2026-11-24T00:00:00+00:00",
            "coverage": {"scope": "test_fixture", "complete": True, "windows_failed": 0},
            "record_count": len(records),
            "snapshot_hash": hashlib.sha256(f"records.json:{digest}".encode()).hexdigest(),
            "windows": [{"file": "records.json", "status": "ok", "sha256": digest, "count": len(records)}],
        },
    )
    return snapshot_id


@pytest.fixture(scope="session")
def fixture_records() -> list[dict]:
    return json.loads(FIXTURE.read_text())["records"]


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return base_settings(tmp_path_factory.mktemp("recallshield"))


async def reset_database(settings: Settings) -> None:
    admin_url = str(settings.database_url).rsplit("/", 1)[0] + "/postgres"
    database = str(settings.database_url).rsplit("/", 1)[1]
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
        await connection.execute(text(f'CREATE DATABASE "{database}"'))
    await engine.dispose()


def migrate(settings: Settings) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["DATABASE_URL"] = str(settings.database_url)
    get_settings.cache_clear()
    command.upgrade(config, "head")


@pytest.fixture
async def container(test_settings: Settings) -> AsyncIterator[Container]:
    await reset_database(test_settings)
    await asyncio.to_thread(migrate, test_settings)
    runtime = EncoderRuntime.with_encoders(test_settings, HashingDense(), HashingSparse(), PixelVision())
    built = build_container(test_settings, runtime)
    for collection in (await built.qdrant.get_collections()).collections:
        await built.qdrant.delete_collection(collection.name)
    await built.collections.ensure_collections(runtime)
    yield built
    await built.close()


def mutate(records: list[dict], recall_id: int, **changes: object) -> list[dict]:
    updated = copy.deepcopy(records)
    for record in updated:
        if record["RecallID"] == recall_id:
            record.update(changes)
    return updated
