import hashlib
import json
import os
import platform
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson

from app.config import Settings
from app.ingestion.cpsc_client import CpscClient, CpscSourceError

MANIFEST_SCHEMA_VERSION = 1
COVERAGE_NOTE = "Coverage is limited to the listed windows; it is not a claim of completeness for the CPSC corpus."


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_bytes(path, orjson.dumps(payload, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS))


def month_windows(start: date, end: date) -> list[tuple[date, date]]:
    windows: list[tuple[date, date]] = []
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        next_month = date(cursor.year + (cursor.month // 12), cursor.month % 12 + 1, 1)
        window_start = max(cursor, start)
        window_end = min(next_month - timedelta(days=1), end)
        windows.append((window_start, window_end))
        cursor = next_month
    return windows


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    record: dict[str, Any]
    window_file: str
    index_in_window: int


@dataclass(frozen=True, slots=True)
class LoadedSnapshot:
    snapshot_id: str
    manifest_path: Path
    manifest: dict[str, Any]
    records: list[SnapshotRecord]


class SnapshotIntegrityError(RuntimeError):
    pass


class SnapshotStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def manifest_path(self, snapshot_id: str) -> Path:
        return self._settings.manifest_dir / f"{snapshot_id}.json"

    def snapshot_dir(self, snapshot_id: str) -> Path:
        return self._settings.raw_dir / snapshot_id

    def list_manifests(self) -> list[Path]:
        return sorted(self._settings.manifest_dir.glob("cpsc-*.json"))

    async def acquire(
        self,
        client: CpscClient,
        start: date,
        end: date,
        snapshot_id: str | None = None,
        date_field: str = "RecallDate",
    ) -> Path:
        acquired_at = datetime.now(UTC)
        prefix = "cpsc" if date_field == "RecallDate" else "cpsc-published"
        snapshot_id = snapshot_id or f"{prefix}-{start:%Y%m%d}-{end:%Y%m%d}-{acquired_at:%Y%m%dT%H%M%SZ}"
        if self.manifest_path(snapshot_id).exists():
            raise SnapshotIntegrityError(f"Snapshot {snapshot_id} already exists and is immutable")
        target_dir = self.snapshot_dir(snapshot_id)
        window_entries: list[dict[str, Any]] = []
        for window_start, window_end in month_windows(start, end):
            file_name = f"recalls_{window_start:%Y%m%d}_{window_end:%Y%m%d}.json"
            entry: dict[str, Any] = {
                "start": window_start.isoformat(),
                "end": window_end.isoformat(),
                "file": file_name,
            }
            try:
                response = await client.fetch_window(window_start, window_end, date_field)
            except CpscSourceError as error:
                entry.update({"status": "failed", "url": error.url, "error": str(error), "http_status": error.status})
                window_entries.append(entry)
                continue
            atomic_write_bytes(target_dir / file_name, response.raw_bytes)
            entry.update(
                {
                    "status": "ok",
                    "url": response.url,
                    "sha256": sha256_bytes(response.raw_bytes),
                    "bytes": len(response.raw_bytes),
                    "count": len(response.records),
                }
            )
            window_entries.append(entry)
        manifest = self._build_manifest(snapshot_id, start, end, acquired_at, window_entries)
        manifest["coverage"]["date_field"] = date_field
        if date_field != "RecallDate":
            manifest["query_strategy"] = f"monthly {date_field}Start/{date_field}End windows"
            manifest["coverage"]["scope"] = "last_publish_date_range"
        atomic_write_json(self.manifest_path(snapshot_id), manifest)
        return self.manifest_path(snapshot_id)

    async def acquire_recall_ids(self, client: CpscClient, recall_ids: list[str], snapshot_id: str) -> Path:
        acquired_at = datetime.now(UTC)
        target_dir = self.snapshot_dir(snapshot_id)
        window_entries: list[dict[str, Any]] = []
        for recall_id in recall_ids:
            file_name = f"recall_{recall_id}.json"
            entry: dict[str, Any] = {"recall_id": recall_id, "file": file_name}
            try:
                url, raw, records = await client.fetch_recall_id(recall_id)
            except CpscSourceError as error:
                entry.update({"status": "failed", "url": error.url, "error": str(error)})
                window_entries.append(entry)
                continue
            atomic_write_bytes(target_dir / file_name, raw)
            entry.update(
                {
                    "status": "ok",
                    "url": url,
                    "sha256": sha256_bytes(raw),
                    "bytes": len(raw),
                    "count": len(records),
                }
            )
            window_entries.append(entry)
        manifest = self._build_manifest(snapshot_id, None, None, acquired_at, window_entries)
        manifest["coverage"]["scope"] = "explicit_recall_ids"
        atomic_write_json(self.manifest_path(snapshot_id), manifest)
        return self.manifest_path(snapshot_id)

    def _build_manifest(
        self,
        snapshot_id: str,
        start: date | None,
        end: date | None,
        acquired_at: datetime,
        windows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        ok = [window for window in windows if window["status"] == "ok"]
        failed = [window for window in windows if window["status"] != "ok"]
        snapshot_hash = hashlib.sha256(
            "\n".join(f"{window['file']}:{window['sha256']}" for window in sorted(ok, key=lambda w: w["file"])).encode()
        ).hexdigest()
        return {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "snapshot_id": snapshot_id,
            "source": "cpsc",
            "source_api": self._settings.cpsc_api_base,
            "query_strategy": "monthly RecallDateStart/RecallDateEnd windows" if start else "explicit RecallID queries",
            "acquired_at_utc": acquired_at.isoformat(),
            "acquired_by": {"python": platform.python_version(), "platform": platform.platform()},
            "coverage": {
                "scope": "recall_date_range",
                "recall_date_start": start.isoformat() if start else None,
                "recall_date_end": end.isoformat() if end else None,
                "windows_total": len(windows),
                "windows_ok": len(ok),
                "windows_failed": len(failed),
                "complete": not failed,
                "note": COVERAGE_NOTE,
            },
            "record_count": sum(window.get("count", 0) for window in ok),
            "snapshot_hash": snapshot_hash,
            "windows": windows,
            "download_failures": failed,
        }

    def load(self, snapshot_id: str) -> LoadedSnapshot:
        manifest_path = self.manifest_path(snapshot_id)
        if not manifest_path.exists():
            raise SnapshotIntegrityError(f"Manifest not found: {manifest_path}")
        manifest = json.loads(manifest_path.read_text())
        records: list[SnapshotRecord] = []
        for window in manifest["windows"]:
            if window["status"] != "ok":
                continue
            path = self.snapshot_dir(snapshot_id) / window["file"]
            if not path.exists():
                raise SnapshotIntegrityError(f"Snapshot file missing: {path}")
            actual = sha256_file(path)
            if actual != window["sha256"]:
                raise SnapshotIntegrityError(f"Checksum mismatch for {path}: {actual} != {window['sha256']}")
            payload = orjson.loads(path.read_bytes())
            if not isinstance(payload, list):
                raise SnapshotIntegrityError(f"Snapshot file is not a JSON array: {path}")
            records.extend(
                SnapshotRecord(record=record, window_file=window["file"], index_in_window=index)
                for index, record in enumerate(payload)
            )
        return LoadedSnapshot(snapshot_id=snapshot_id, manifest_path=manifest_path, manifest=manifest, records=records)

    def latest_snapshot_id(self) -> str | None:
        manifests = self.list_manifests()
        if not manifests:
            return None
        return max(manifests, key=lambda path: json.loads(path.read_text())["acquired_at_utc"]).stem
