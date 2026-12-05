import asyncio
import io
import uuid
from datetime import date

import httpx
import pytest
from PIL import Image
from qdrant_client import models
from sqlalchemy import func, select, update

import app.jobs.handlers as handlers_module
from app.api.security import hash_password
from app.cli import DEMO_NAMESPACE
from app.container import Container
from app.db.models import (
    IndexVersion,
    Job,
    Match,
    Notification,
    Recall,
    RecallImage,
    RecallProduct,
    User,
)
from app.embeddings.image_input import prepare_image
from app.indexing.collections import INVENTORY, RECALL_IMAGES, RECALL_PRODUCTS
from app.indexing.rebuild import rebuild_collection
from app.ingestion.cpsc_client import CpscClient, CpscSourceError
from app.ingestion.identity import recall_uuid
from app.inventory.service import ItemFields, create_item, delete_item, update_item
from app.jobs.queue import JobStatus, JobType, claim_batch, enqueue, mark_failed
from app.jobs.worker import Worker
from app.main import create_app
from app.models.domain import MatchStatus
from app.retrieval.service import AllChannelsFailed, SearchQuery
from tests.integration.conftest import SNAPSHOT_ID, mutate, write_snapshot

pytestmark = pytest.mark.integration


async def ingest(container: Container, records: list[dict], snapshot_id: str = SNAPSHOT_ID, **kwargs: object):
    write_snapshot(container.settings, records, snapshot_id)
    _run_id, counts = await container.ingestion.ingest_snapshot(
        container.snapshots.load(snapshot_id), mode="test", **kwargs
    )
    await Worker(container).run(drain=True, max_idle_cycles=2)
    return counts


async def count(container: Container, statement) -> int:
    async with container.database.session() as session:
        return int((await session.execute(statement)).scalar_one())


async def test_ingestion_is_idempotent_and_indexes_every_product(container, fixture_records):
    first = await ingest(container, fixture_records)
    assert first.new == len(fixture_records)
    assert first.quarantined == 0
    jobs_before = await count(container, select(func.count()).select_from(Job))
    second = await ingest(container, fixture_records, "cpsc-fixture-repeat")
    assert second.new == 0 and second.updated == 0 and second.unchanged == len(fixture_records)
    assert await count(container, select(func.count()).select_from(Job)) == jobs_before
    assert await count(container, select(func.count()).select_from(Recall)) == len(fixture_records)
    info = await container.qdrant.get_collection(RECALL_PRODUCTS)
    assert info.points_count == len(fixture_records)
    assert await count(container, select(func.count()).where(Job.status == JobStatus.DEAD.value)) == 0


async def test_changed_record_creates_revision_and_keeps_product_identity(container, fixture_records):
    await ingest(container, fixture_records)
    recall_id = recall_uuid("cpsc", "9663", None)
    async with container.database.session() as session:
        before = (
            await session.execute(select(RecallProduct.id).where(RecallProduct.recall_id == recall_id))
        ).scalar_one()
    changed = mutate(fixture_records, 9663, Title="VRURC Portable Chargers Recalled (revised)")
    counts = await ingest(container, changed, "cpsc-fixture-revised")
    assert counts.updated == 1
    async with container.database.session() as session:
        recall = await session.get(Recall, recall_id)
        after = (
            await session.execute(select(RecallProduct.id).where(RecallProduct.recall_id == recall_id))
        ).scalar_one()
    assert recall.revision == 2
    assert after == before
    point = (await container.qdrant.retrieve(RECALL_PRODUCTS, ids=[str(before)], with_payload=True))[0]
    assert point.payload["source_revision"] == 2


async def test_changed_product_list_deactivates_and_removes_stale_point(container, fixture_records):
    await ingest(container, fixture_records)
    recall_id = recall_uuid("cpsc", "10115", None)
    async with container.database.session() as session:
        old_product = (
            await session.execute(select(RecallProduct.id).where(RecallProduct.recall_id == recall_id))
        ).scalar_one()
    renamed = mutate(
        fixture_records,
        10115,
        Products=[
            {
                "Name": "Charmast power bank W1056 (renamed)",
                "Description": "",
                "Model": "",
                "Type": "",
                "CategoryID": "",
            }
        ],
    )
    await ingest(container, renamed, "cpsc-fixture-products")
    async with container.database.session() as session:
        products = (
            (await session.execute(select(RecallProduct).where(RecallProduct.recall_id == recall_id))).scalars().all()
        )
    assert {p.active for p in products if p.id == old_product} == {False}
    assert any(p.active for p in products)
    assert await container.qdrant.retrieve(RECALL_PRODUCTS, ids=[str(old_product)]) == []


async def test_missing_products_null_arrays_duplicates_and_invalid_records(container, fixture_records):
    base = fixture_records[0]
    edge = [
        {**base, "RecallID": 990001, "Products": [], "Images": None, "ProductUPCs": None, "URL": None},
        {**base, "RecallID": 990002, "Products": "not-an-array"},
        {**base, "RecallID": None, "RecallNumber": None},
        {**base, "RecallID": 990003, "LastPublishDate": "2020-01-01T00:00:00"},
        {**base, "RecallID": 990003, "LastPublishDate": "2021-01-01T00:00:00", "Title": "Later duplicate wins"},
    ]
    counts = await ingest(container, edge, "cpsc-fixture-edge")
    assert counts.quarantined == 2
    assert counts.duplicates_collapsed == 1
    async with container.database.session() as session:
        fallback = (
            await session.execute(
                select(RecallProduct).where(RecallProduct.recall_id == recall_uuid("cpsc", "990001", None))
            )
        ).scalar_one()
        duplicate = await session.get(Recall, recall_uuid("cpsc", "990003", None))
        missing_url = await session.get(Recall, recall_uuid("cpsc", "990001", None))
    assert fallback.is_notice_fallback
    assert duplicate.title == "Later duplicate wins"
    assert missing_url.source_url is None


async def test_exact_identifier_outranks_similar_items_and_reports_serial_requirement(container, fixture_records):
    await ingest(container, fixture_records)
    outcome = await container.search.search(SearchQuery(query_text="portable charger power bank", model="A1263"))
    top = outcome.ranked[0]
    assert top.hydrated.recall.source_id == "10311"
    assert top.candidate.exact_kind == "strict"
    assert top.verification.status == MatchStatus.NEEDS_VERIFICATION
    assert "serial_verification" in top.verification.missing_fields
    statuses = {r.hydrated.recall.source_id: r.verification.status for r in outcome.ranked}
    assert statuses.get("9557") in (MatchStatus.IDENTIFIER_CONFLICT, MatchStatus.INSUFFICIENT_EVIDENCE, None)


async def test_confirmed_different_model_conflicts_and_ranks_last(container, fixture_records):
    await ingest(container, fixture_records)
    outcome = await container.search.search(SearchQuery(query_text="Anker power bank", brand="Anker", model="A1366"))
    by_source = {r.hydrated.recall.source_id: r for r in outcome.ranked}
    assert by_source["9557"].verification.status == MatchStatus.CRITERIA_MATCHED
    assert by_source["10311"].verification.status == MatchStatus.IDENTIFIER_CONFLICT
    assert outcome.ranked.index(by_source["9557"]) < outcome.ranked.index(by_source["10311"])


async def test_valid_upc_matches_and_invalid_upc_is_text_only(container, fixture_records):
    await ingest(container, fixture_records)
    valid = await container.search.search(SearchQuery(upc="840147407689"))
    assert valid.ranked[0].hydrated.recall.source_id == "9271"
    assert valid.ranked[0].verification.status == MatchStatus.CRITERIA_MATCHED
    invalid = await container.search.search(SearchQuery(upc="19107481113"))
    assert "upc_invalid_used_as_text_only" in invalid.warnings
    assert not invalid.exact.matches


async def test_photo_search_with_and_without_indexed_images(container, fixture_records):
    await ingest(container, fixture_records)
    image = Image.new("RGB", (40, 30), (20, 20, 20))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    prepared = prepare_image(buffer.getvalue(), max_bytes=10_000_000, max_megapixels=25)
    empty = await container.search.search(SearchQuery(image=prepared))
    assert empty.ranked == []
    assert "no_results_is_not_a_safety_determination" in empty.warnings
    recall_id = recall_uuid("cpsc", "10311", None)
    relative = "aa/fixture.png"
    path = container.settings.image_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    async with container.database.transaction() as session:
        target = (
            (await session.execute(select(RecallImage).where(RecallImage.recall_id == recall_id))).scalars().first()
        )
        await session.execute(
            update(RecallImage)
            .where(RecallImage.id == target.id)
            .values(fetch_status="fetched", local_ref=relative, sha256="f" * 64)
        )
        revision = (await session.get(Recall, recall_id)).revision
    await container.indexer.index_recall_images(recall_id, revision)
    found = await container.search.search(SearchQuery(image=prepared))
    assert found.ranked[0].hydrated.recall.source_id == "10311"
    assert found.channels[0].name == "vision"


async def test_job_lease_expiry_retry_and_dead_letter(container):
    async with container.database.transaction() as session:
        await enqueue(session, JobType.INDEX_RECALL, uuid.uuid4(), 1)
    async with container.database.transaction() as session:
        claimed = await claim_batch(session, "worker-a", 5, lease_seconds=1)
    assert len(claimed) == 1
    await asyncio.sleep(1.2)
    async with container.database.transaction() as session:
        reclaimed = await claim_batch(session, "worker-b", 5, lease_seconds=30)
    assert [j.id for j in reclaimed] == [claimed[0].id]
    assert reclaimed[0].attempts == 2
    async with container.database.transaction() as session:
        status = await mark_failed(
            session,
            reclaimed[0].id,
            "worker-b",
            attempts=2,
            max_attempts=5,
            error_code="x",
            error_message="boom",
            transient=True,
        )
    assert status == JobStatus.PENDING
    async with container.database.transaction() as session:
        status = await mark_failed(
            session,
            reclaimed[0].id,
            "worker-b",
            attempts=5,
            max_attempts=5,
            error_code="x",
            error_message="boom",
            transient=True,
        )
    async with container.database.session() as session:
        job = await session.get(Job, reclaimed[0].id)
    assert status == JobStatus.DEAD
    assert job.status == JobStatus.DEAD.value


async def test_alias_switch_rebuild_validates_counts(container, fixture_records):
    await ingest(container, fixture_records)
    result = await rebuild_collection(container, RECALL_PRODUCTS, "v2test", switch=True)
    assert result["valid"] and result["switched"]
    assert await container.collections.alias_target(RECALL_PRODUCTS) == "recall_products_v2test"
    assert result["previous_retained_for_rollback"] == "recall_products_v1"
    outcome = await container.search.search(SearchQuery(model="A1263"))
    assert outcome.ranked[0].hydrated.recall.source_id == "10311"


async def test_revision_mismatch_is_detected(container):
    async with container.database.transaction() as session:
        await session.execute(
            update(IndexVersion)
            .where(IndexVersion.logical_name == RECALL_PRODUCTS)
            .values(encoders={"dense": {"revision": "stale"}})
        )
    problems = await container.collections.revision_mismatches()
    assert any("dense revision stale" in p for p in problems)


async def seed_users(container: Container) -> tuple[uuid.UUID, uuid.UUID]:
    ids = []
    async with container.database.transaction() as session:
        for email, password in (("a@test.local", "test-password-one"), ("b@test.local", "test-password-two")):
            user = User(id=uuid.uuid5(DEMO_NAMESPACE, email), email=email, password_hash=hash_password(password))
            session.add(user)
            ids.append(user.id)
    return ids[0], ids[1]


async def test_reverse_replay_alerts_once_and_honours_opt_out(container, fixture_records):
    withheld = [r for r in fixture_records if r["RecallID"] != 10067]
    await ingest(container, withheld)
    user_a, user_b = await seed_users(container)
    async with container.database.transaction() as session:
        matching = await create_item(
            session,
            container.settings,
            user_a,
            ItemFields(name="Anker 20W power bank", brand="Anker", model="A1652", opt_in=True),
        )
        opted_out = await create_item(
            session,
            container.settings,
            user_a,
            ItemFields(name="Anker 15W power bank", brand="Anker", model="A1647", opt_in=False),
        )
        other = await create_item(
            session,
            container.settings,
            user_b,
            ItemFields(name="Anker 12W power bank", brand="Anker", model="A1642", opt_in=True),
        )
    await Worker(container).run(drain=True, max_idle_cycles=2)
    replay = [r for r in fixture_records if r["RecallID"] == 10067]
    write_snapshot(container.settings, replay, "cpsc-fixture-replay")
    for _ in range(2):
        await container.ingestion.ingest_snapshot(
            container.snapshots.load("cpsc-fixture-replay"), mode="historical_replay"
        )
        await Worker(container).run(drain=True, max_idle_cycles=2)
    async with container.database.session() as session:
        notes = (await session.execute(select(Notification.item_id, Notification.user_id))).all()
    assert sorted((str(i), str(u)) for i, u in notes) == sorted(
        [(str(matching.id), str(user_a)), (str(other.id), str(user_b))]
    )
    assert opted_out.id not in {i for i, _ in notes}
    async with container.database.transaction() as session:
        await delete_item(session, user_a, matching.id)
    async with container.database.session() as session:
        assert (
            await session.execute(select(func.count()).where(Notification.item_id == matching.id))
        ).scalar_one() == 0
        assert (await session.execute(select(func.count()).where(Match.item_id == matching.id))).scalar_one() == 0
    await Worker(container).run(drain=True, max_idle_cycles=2)
    assert await container.qdrant.retrieve(INVENTORY, ids=[str(matching.id)]) == []


async def test_opt_out_removes_item_from_reverse_index(container, fixture_records):
    await ingest(container, fixture_records)
    user_a, _ = await seed_users(container)
    async with container.database.transaction() as session:
        item = await create_item(
            session,
            container.settings,
            user_a,
            ItemFields(name="Fitbit Ionic", brand="Fitbit", model="FB503", opt_in=True),
        )
    await Worker(container).run(drain=True, max_idle_cycles=2)
    assert len(await container.qdrant.retrieve(INVENTORY, ids=[str(item.id)])) == 1
    async with container.database.transaction() as session:
        await update_item(session, container.settings, user_a, item.id, {"opt_in": False}, expected_revision=1)
    await Worker(container).run(drain=True, max_idle_cycles=2)
    assert await container.qdrant.retrieve(INVENTORY, ids=[str(item.id)]) == []


async def test_api_enforces_ownership_revisions_and_csrf(container, fixture_records, test_settings):
    await ingest(container, fixture_records)
    await seed_users(container)
    app = create_app(test_settings, runtime=container.runtime, load_encoders=False)
    headers = {"X-RecallShield-Client": "1"}
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as alice,
            httpx.AsyncClient(transport=transport, base_url="http://test") as bob,
        ):
            assert (
                await alice.post(
                    "/api/v1/auth/login", json={"email": "a@test.local", "password": "wrong"}, headers=headers
                )
            ).status_code == 401
            assert (
                await alice.post(
                    "/api/v1/auth/login",
                    json={"email": "a@test.local", "password": "test-password-one"},
                    headers=headers,
                )
            ).status_code == 200
            assert (
                await bob.post(
                    "/api/v1/auth/login",
                    json={"email": "b@test.local", "password": "test-password-two"},
                    headers=headers,
                )
            ).status_code == 200
            created = await alice.post(
                "/api/v1/inventory",
                data={"item": '{"name": "Kettle", "model": "K-1", "serial": "SECRET-1234"}'},
                headers=headers,
            )
            assert created.status_code == 201
            body = created.json()
            assert body["serial_masked"].endswith("1234") and "SECRET" not in created.text
            item_id = body["id"]
            assert (await bob.get(f"/api/v1/inventory/{item_id}")).status_code == 404
            assert (await bob.delete(f"/api/v1/inventory/{item_id}", headers=headers)).status_code == 404
            conflict = await alice.patch(
                f"/api/v1/inventory/{item_id}", json={"expected_revision": 7, "name": "x"}, headers=headers
            )
            assert conflict.status_code == 409 and conflict.json()["error"]["details"]["current_revision"] == 1
            unknown = await alice.patch(
                f"/api/v1/inventory/{item_id}", json={"expected_revision": 1, "user_id": "x"}, headers=headers
            )
            assert unknown.status_code == 422
            cross_site = await alice.post(
                "/api/v1/inventory", data={"item": '{"name": "x"}'}, headers={"Origin": "https://evil.example"}
            )
            assert cross_site.status_code == 403
            search = await alice.post(
                "/api/v1/search",
                data={"metadata": '{"query_text": "power bank", "confirmed_model": "A1263"}'},
                headers=headers,
            )
            assert search.status_code == 200
            payload = search.json()
            assert payload["results"][0]["source_url"].startswith("https://www.cpsc.gov/")
            assert not any({"user_id", "serial", "item_id"} & set(result) for result in payload["results"])
            assert (await alice.delete(f"/api/v1/inventory/{item_id}", headers=headers)).status_code == 204
            assert (await alice.get(f"/api/v1/inventory/{item_id}")).status_code == 404


async def test_qdrant_outage_returns_503_not_empty_results(container, fixture_records):
    await ingest(container, fixture_records)
    await container.qdrant.update_collection_aliases(
        change_aliases_operations=[
            models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=RECALL_PRODUCTS))
        ]
    )
    with pytest.raises(AllChannelsFailed):
        await container.search.search(SearchQuery(query_text="power bank"))
    partial = await container.search.search(SearchQuery(query_text="power bank", model="A1263"))
    assert partial.partial
    assert partial.ranked[0].hydrated.recall.source_id == "10311"


async def test_encoder_failure_drops_channel_with_partial_flag(container, fixture_records):
    await ingest(container, fixture_records)
    container.runtime.sparse.loaded = False
    container.runtime.sparse.error = "simulated failure"
    outcome = await container.search.search(SearchQuery(query_text="Anker power bank"))
    assert outcome.partial
    assert {c.name: c.status for c in outcome.channels}["sparse"] == "encoder_failed"
    assert outcome.ranked


async def test_cpsc_client_retries_and_rejects_malformed_responses(test_settings):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if "RecallID=1" in str(request.url):
            return httpx.Response(200, json=[{"RecallID": 1}], headers={"content-type": "application/json"})
        return httpx.Response(200, text="<html>", headers={"content-type": "text/html"})

    settings = test_settings.model_copy(update={"cpsc_min_request_interval_s": 0.0})
    async with CpscClient(settings, transport=httpx.MockTransport(handler)) as client:
        _, _, records = await client.fetch_recall_id("1")
        assert records == [{"RecallID": 1}] and calls["n"] == 2
        with pytest.raises(CpscSourceError):
            await client.fetch_window(date(2024, 1, 1), date(2024, 1, 31))


async def test_failed_image_fetch_does_not_block_text_indexing(container, fixture_records):
    settings = container.settings.model_copy(update={"image_max_per_notice": 1})
    container.settings = settings

    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    write_snapshot(settings, fixture_records[:1], "cpsc-fixture-image")
    await container.ingestion.ingest_snapshot(container.snapshots.load("cpsc-fixture-image"), mode="test")
    original = handlers_module.OfficialImageFetcher

    class FailingFetcher(original):
        def __init__(self, s):
            super().__init__(s, transport=httpx.MockTransport(refuse))

    handlers_module.OfficialImageFetcher = FailingFetcher
    try:
        await Worker(container).run(drain=True, max_idle_cycles=2)
    finally:
        handlers_module.OfficialImageFetcher = original
    async with container.database.session() as session:
        statuses = set((await session.execute(select(RecallImage.fetch_status))).scalars())
        indexed = (
            await session.execute(select(func.count()).where(RecallProduct.indexed_revision.is_not(None)))
        ).scalar_one()
    assert "failed" in statuses
    assert indexed == 1
    assert (await container.qdrant.get_collection(RECALL_IMAGES)).points_count == 0


async def test_recall_feed_is_newest_first_and_pages(container, fixture_records, test_settings):
    await ingest(container, fixture_records)
    app = create_app(test_settings, runtime=container.runtime, load_encoders=False)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = (await client.get("/api/v1/recalls", params={"limit": 5})).json()
            assert first["total"] == len({record["RecallID"] for record in fixture_records})
            dates = [item["recall_date"] for item in first["items"]]
            assert dates == sorted(dates, reverse=True)
            assert all(item["product_count"] >= 1 for item in first["items"])
            assert first["next_offset"] == 5
            rest = (await client.get("/api/v1/recalls", params={"limit": 50, "offset": 5})).json()
            assert rest["next_offset"] is None
            ids = [item["id"] for item in first["items"] + rest["items"]]
            assert len(ids) == len(set(ids)) == first["total"]
            assert (await client.get("/api/v1/recalls", params={"limit": 0})).status_code == 422
