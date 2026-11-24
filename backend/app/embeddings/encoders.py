import math
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np
from PIL import Image

from app.config import DENSE_DIMENSION, PREPROCESSING_VERSION, VISION_DIMENSION, Settings


class EncoderError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SparseVector:
    indices: list[int]
    values: list[float]

    @property
    def is_empty(self) -> bool:
        return not self.indices


@dataclass(frozen=True, slots=True)
class EncoderInfo:
    name: str
    revision: str
    dimension: int | None
    preprocessing: str


class DenseEncoder(Protocol):
    info: EncoderInfo

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray: ...


class SparseEncoder(Protocol):
    info: EncoderInfo

    def encode_documents(self, texts: Sequence[str]) -> list[SparseVector]: ...

    def encode_queries(self, texts: Sequence[str]) -> list[SparseVector]: ...


class VisionEncoder(Protocol):
    info: EncoderInfo

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray: ...

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray: ...


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    matrix = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(norms == 0) or not np.all(np.isfinite(matrix)):
        raise EncoderError("Encoder produced a zero or non-finite vector")
    return matrix / norms


def validate_dense(matrix: np.ndarray, dimension: int) -> np.ndarray:
    if matrix.ndim != 2 or matrix.shape[1] != dimension:
        raise EncoderError(f"Expected vectors of dimension {dimension}, got shape {matrix.shape}")
    if not np.all(np.isfinite(matrix)) or np.any(np.linalg.norm(matrix, axis=1) == 0):
        raise EncoderError("Vectors must be finite and nonzero")
    return matrix


def to_sparse(indices: Sequence[int], values: Sequence[float]) -> SparseVector:
    merged: dict[int, float] = {}
    for index, value in zip(indices, values, strict=True):
        weight = float(value)
        if not math.isfinite(weight) or weight == 0.0:
            continue
        merged[int(index)] = merged.get(int(index), 0.0) + weight
    ordered = sorted(merged.items())
    return SparseVector(indices=[i for i, _ in ordered], values=[v for _, v in ordered])


class BgeDenseEncoder:
    def __init__(self, settings: Settings) -> None:
        from sentence_transformers import SentenceTransformer

        self._query_instruction = settings.dense_query_instruction
        self._model = SentenceTransformer(
            settings.dense_model,
            revision=settings.dense_model_revision,
            device=settings.encoder_device,
            cache_folder=str(settings.model_cache_dir / "sentence-transformers"),
        )
        self._model.max_seq_length = 512
        self.info = EncoderInfo(
            name=settings.dense_model,
            revision=settings.dense_model_revision,
            dimension=DENSE_DIMENSION,
            preprocessing=f"max_seq_512;query_instruction={bool(self._query_instruction)}",
        )

    def _encode(self, texts: Sequence[str]) -> np.ndarray:
        vectors = self._model.encode(
            list(texts),
            batch_size=32,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return validate_dense(np.asarray(vectors, dtype=np.float32), DENSE_DIMENSION)

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode(texts)

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode([f"{self._query_instruction}{text}" for text in texts])


class Bm25SparseEncoder:
    def __init__(self, settings: Settings) -> None:
        from fastembed import SparseTextEmbedding

        cache_dir = settings.model_cache_dir / "fastembed"
        self._model = SparseTextEmbedding(model_name=settings.sparse_model, cache_dir=str(cache_dir))
        snapshots = cache_dir / f"models--{settings.sparse_model.replace('/', '--')}" / "snapshots"
        available = {path.name for path in snapshots.iterdir()} if snapshots.exists() else set()
        if settings.sparse_model_revision not in available:
            raise EncoderError(
                f"Sparse model revision {settings.sparse_model_revision} not found in cache; found {sorted(available)}"
            )
        self.info = EncoderInfo(
            name=settings.sparse_model,
            revision=settings.sparse_model_revision,
            dimension=None,
            preprocessing="fastembed-bm25-default;qdrant-idf-modifier",
        )

    def encode_documents(self, texts: Sequence[str]) -> list[SparseVector]:
        return [to_sparse(e.indices.tolist(), e.values.tolist()) for e in self._model.embed(list(texts))]

    def encode_queries(self, texts: Sequence[str]) -> list[SparseVector]:
        return [to_sparse(e.indices.tolist(), e.values.tolist()) for e in self._model.query_embed(list(texts))]


class ClipVisionEncoder:
    def __init__(self, settings: Settings) -> None:
        import torch
        from transformers import CLIPModel, CLIPProcessor

        cache = str(settings.model_cache_dir / "hf")
        self._torch = torch
        loaded = CLIPModel.from_pretrained(
            settings.vision_model, revision=settings.vision_model_revision, cache_dir=cache
        )
        self._model = cast(Any, loaded)
        self._model.eval()
        self._model.to(settings.encoder_device)
        self._processor = CLIPProcessor.from_pretrained(
            settings.vision_model, revision=settings.vision_model_revision, cache_dir=cache
        )
        self._device = settings.encoder_device
        self.info = EncoderInfo(
            name=settings.vision_model,
            revision=settings.vision_model_revision,
            dimension=VISION_DIMENSION,
            preprocessing=PREPROCESSING_VERSION,
        )

    @staticmethod
    def _features(output: Any) -> Any:
        return getattr(output, "pooler_output", output)

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        rgb = [image.convert("RGB") for image in images]
        with self._torch.inference_mode():
            inputs = self._processor(images=rgb, return_tensors="pt").to(self._device)
            features = self._features(self._model.get_image_features(**inputs))
        return validate_dense(l2_normalize(features.cpu().numpy()), VISION_DIMENSION)

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray:
        with self._torch.inference_mode():
            inputs = self._processor(text=list(texts), return_tensors="pt", padding=True, truncation=True).to(
                self._device
            )
            features = self._features(self._model.get_text_features(**inputs))
        return validate_dense(l2_normalize(features.cpu().numpy()), VISION_DIMENSION)


def configure_model_cache(settings: Settings) -> None:
    cache_root = Path(settings.model_cache_dir)
    cache_root.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(cache_root / "hf"))
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(cache_root / "fastembed"))
