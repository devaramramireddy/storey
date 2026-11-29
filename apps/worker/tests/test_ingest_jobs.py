import hashlib
import uuid
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from storey_api.models import (
    AuditEvent,
    Dataset,
    Snapshot,
    SnapshotColumn,
    Upload,
    User,
    Workspace,
)
from storey_api.storage import LocalStorage
from storey_ingest.scan import BuiltinScanner
from storey_worker.jobs import build_snapshot, ingest_upload

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"
EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode()


@pytest.fixture
def ctx(sessionmaker: async_sessionmaker[AsyncSession], tmp_path: Path) -> dict[str, Any]:
    return {
        "sessionmaker": sessionmaker,
        "storage": LocalStorage(tmp_path / "data"),
        "scanner": BuiltinScanner(),
    }


async def make_upload(
    ctx: dict[str, Any],
    session: AsyncSession,
    data: bytes,
    filename: str = "sales.csv",
    like: Dataset | None = None,
) -> Upload:
    if like is None:
        user = User(oidc_sub=f"u-{uuid.uuid4()}", email="u@example.com")
        session.add(user)
        await session.flush()
        ws = Workspace(name="Acme", created_by=user.id)
        session.add(ws)
        await session.flush()
    else:
        user = await session.get_one(User, like.created_by)
        ws = await session.get_one(Workspace, like.workspace_id)
    ext = Path(filename).suffix
    upload = Upload(
        workspace_id=ws.id,
        created_by=user.id,
        filename=filename,
        extension=ext,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        status="pending",
    )
    session.add(upload)
    await session.flush()
    path = ctx["storage"].upload_path(ws.id, upload.id, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return upload


async def reload(session: AsyncSession, upload: Upload) -> Upload:
    await session.refresh(upload)
    return upload


async def confirm(session: AsyncSession, upload: Upload, dataset: Dataset | None = None) -> Dataset:
    if dataset is None:
        dataset = Dataset(
            workspace_id=upload.workspace_id,
            name=f"ds-{uuid.uuid4()}",
            created_by=upload.created_by,
        )
        session.add(dataset)
        await session.flush()
    table = upload.proposal["tables"][0]  # type: ignore[index]
    upload.confirmation = {
        "table_key": table["key"],
        "dataset_id": str(dataset.id),
        "columns": [
            {
                "source": c["name"],
                "name": c["name"],
                "type": c["type"],
                "include": True,
                "format": c["format"],
            }
            for c in table["columns"]
        ],
    }
    upload.status = "building"
    upload.dataset_id = dataset.id
    await session.flush()
    return dataset


async def test_csv_upload_gets_a_proposal(ctx: dict[str, Any], session: AsyncSession) -> None:
    upload = await make_upload(ctx, session, b"city,units\nDubai,5\nAbu Dhabi,7\n")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "awaiting_confirmation"
    assert upload.format == "csv"
    assert upload.proposal is not None
    [table] = upload.proposal["tables"]
    assert [(c["name"], c["type"]) for c in table["columns"]] == [
        ("city", "string"),
        ("units", "integer"),
    ]


@pytest.mark.parametrize(
    ("data", "filename", "message"),
    [
        (b"", "a.csv", "The file is empty"),
        (EICAR, "a.csv", "blocked by the virus and safety scan"),
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 20, "a.csv", "does not match"),
        (b"just text", "a.pdf", "not supported"),
    ],
    ids=["empty", "eicar", "png-as-csv", "pdf"],
)
async def test_bad_files_fail_with_plain_message(
    ctx: dict[str, Any], session: AsyncSession, data: bytes, filename: str, message: str
) -> None:
    upload = await make_upload(ctx, session, data, filename)
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "failed"
    assert upload.error is not None and message in upload.error


async def test_unexpected_error_fails_gracefully(
    ctx: dict[str, Any], session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import storey_worker.jobs as jobs

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(jobs, "run_isolated", boom)
    upload = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "failed"
    assert upload.error == "We could not read this file. Please check it and try again."


async def test_build_creates_immutable_snapshot(ctx: dict[str, Any], session: AsyncSession) -> None:
    data = (SAMPLES / "transactions.csv").read_bytes()
    upload = await make_upload(ctx, session, data, "transactions.csv")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    dataset = await confirm(session, upload)
    await build_snapshot(ctx, str(upload.id))

    upload = await reload(session, upload)
    assert upload.status == "ready", upload.error
    await session.refresh(dataset)
    snapshot = await session.get_one(Snapshot, dataset.current_snapshot_id)
    assert snapshot.row_count == 20000
    assert snapshot.source_sha256 == hashlib.sha256(data).hexdigest()
    assert pl.read_parquet(snapshot.path).height == 20000
    columns = (
        await session.scalars(
            select(SnapshotColumn)
            .where(SnapshotColumn.snapshot_id == snapshot.id)
            .order_by(SnapshotColumn.position)
        )
    ).all()
    assert [c.name for c in columns][:2] == ["txn_id", "project_id"]
    assert (
        await session.scalars(
            select(AuditEvent).where(AuditEvent.action == "dataset.snapshot.create")
        )
    ).one()


async def test_new_version_moves_current_unless_pinned(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    first = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(first.id))
    first = await reload(session, first)
    dataset = await confirm(session, first)
    await build_snapshot(ctx, str(first.id))
    await session.refresh(dataset)
    v1 = dataset.current_snapshot_id

    async def new_version(data: bytes) -> None:
        upload = await make_upload(ctx, session, data, like=dataset)
        await ingest_upload(ctx, str(upload.id))
        upload = await reload(session, upload)
        await confirm(session, upload, dataset)
        await build_snapshot(ctx, str(upload.id))

    await new_version(b"a\n1\n2\n")
    await session.refresh(dataset)
    v2 = dataset.current_snapshot_id
    assert v2 != v1

    dataset.pinned_snapshot_id = v2
    await session.flush()
    await new_version(b"a\n1\n2\n3\n")
    await session.refresh(dataset)
    assert dataset.current_snapshot_id == v2
    count = len(
        (await session.scalars(select(Snapshot).where(Snapshot.dataset_id == dataset.id))).all()
    )
    assert count == 3


async def test_snapshot_rows_cannot_be_changed(ctx: dict[str, Any], session: AsyncSession) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    upload = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    await confirm(session, upload)
    await build_snapshot(ctx, str(upload.id))
    with pytest.raises(DBAPIError, match="immutable"):
        async with session.begin_nested():
            await session.execute(text("UPDATE snapshot SET row_count = 0"))


async def test_build_with_unknown_column_fails(ctx: dict[str, Any], session: AsyncSession) -> None:
    upload = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    await confirm(session, upload)
    assert upload.confirmation is not None
    upload.confirmation = {
        **upload.confirmation,
        "columns": [
            {"source": "zzz", "name": "z", "type": "string", "include": True, "format": None}
        ],
    }
    await session.flush()
    await build_snapshot(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "failed"


@pytest.mark.slow
async def test_50mb_csv_ready_within_60_seconds(ctx: dict[str, Any], session: AsyncSession) -> None:
    """PROJECT_PLAN §8.4: a 50 MB CSV becomes ready to use in under 60 seconds."""
    import time

    lines = (SAMPLES / "transactions.csv").read_bytes().splitlines(keepends=True)
    header, body = lines[0], b"".join(lines[1:])
    data = header + body * (50 * 1024 * 1024 // len(body) + 1)
    assert len(data) >= 50 * 1024 * 1024

    started = time.monotonic()
    upload = await make_upload(ctx, session, data, "big.csv")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    await confirm(session, upload)
    await build_snapshot(ctx, str(upload.id))
    elapsed = time.monotonic() - started

    upload = await reload(session, upload)
    assert upload.status == "ready", upload.error
    dataset = await session.get_one(Dataset, upload.dataset_id)
    snapshot = await session.get_one(Snapshot, dataset.current_snapshot_id)
    expected_rows = data.count(b"\n") - 1
    assert snapshot.row_count == expected_rows
    print(f"50 MB CSV ({expected_rows} rows) ready in {elapsed:.1f}s")
    assert elapsed < 60, f"took {elapsed:.1f}s"


async def build(
    ctx: dict[str, Any], session: AsyncSession, data: bytes, like: Dataset | None = None
) -> Dataset:
    upload = await make_upload(ctx, session, data, "leads.csv", like=like)
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    dataset = await confirm(session, upload, like)
    await build_snapshot(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "ready", upload.error
    await session.refresh(dataset)
    return dataset


async def dataset_columns(session: AsyncSession, dataset: Dataset) -> dict[str, Any]:
    from storey_api.models import DatasetColumn

    rows = (
        await session.scalars(select(DatasetColumn).where(DatasetColumn.dataset_id == dataset.id))
    ).all()
    for row in rows:
        await session.refresh(row)
    return {r.name: r for r in rows}


LEADS = (
    b"lead_id,full_name,email\n"
    b"LD1,Aisha Rahman,aisha@example.com\n"
    b"LD2,Omar Haddad,omar@example.com\n"
)


async def test_build_records_detected_classifications(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    dataset = await build(ctx, session, LEADS)
    cols = await dataset_columns(session, dataset)
    assert (cols["email"].classification, cols["email"].pii_type, cols["email"].reviewed) == (
        "confidential",
        "email",
        False,
    )
    assert (cols["lead_id"].classification, cols["lead_id"].reviewed) == ("internal", True)
    assert cols["email"].source == "detected"
    assert cols["email"].detected_classification == "confidential"


async def test_user_override_survives_new_version(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    dataset = await build(ctx, session, LEADS)
    cols = await dataset_columns(session, dataset)
    cols["full_name"].classification = "internal"
    cols["full_name"].pii_type = None
    cols["full_name"].source = "user"
    cols["full_name"].reviewed = True
    await session.flush()

    await build(ctx, session, LEADS + b"LD3,Sara Lee,sara@example.com\n", like=dataset)
    cols = await dataset_columns(session, dataset)
    assert (cols["full_name"].classification, cols["full_name"].source) == ("internal", "user")
    assert cols["full_name"].detected_pii_type == "name"


async def test_removed_column_is_redetected_when_it_returns(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    dataset = await build(ctx, session, LEADS)
    cols = await dataset_columns(session, dataset)
    cols["email"].classification = "public"
    cols["email"].source = "user"
    await session.flush()

    await build(ctx, session, b"lead_id,full_name\nLD1,Aisha Rahman\n", like=dataset)
    assert "email" not in await dataset_columns(session, dataset)

    await build(ctx, session, LEADS, like=dataset)
    cols = await dataset_columns(session, dataset)
    assert (cols["email"].classification, cols["email"].source) == ("confidential", "detected")


# --- robustness (M1.1 review) ----------------------------------------------


async def test_ingest_is_a_no_op_unless_pending(ctx: dict[str, Any], session: AsyncSession) -> None:
    upload = await make_upload(ctx, session, b"a\n1\n")
    upload.status = "failed"
    await session.flush()
    await ingest_upload(ctx, str(upload.id))
    assert (await reload(session, upload)).status == "failed"


async def test_missing_upload_is_retried(ctx: dict[str, Any]) -> None:
    from arq.worker import Retry

    with pytest.raises(Retry):
        await ingest_upload({**ctx, "job_try": 1}, str(uuid.uuid4()))


async def test_cancelled_job_marks_failed_and_reraises(
    ctx: dict[str, Any], session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    import storey_worker.jobs as jobs

    def cancelled(*args: Any, **kwargs: Any) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(jobs, "run_isolated", cancelled)
    upload = await make_upload(ctx, session, b"a\n1\n")
    with pytest.raises(asyncio.CancelledError):
        await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "failed"


async def test_failure_after_parquet_cleans_up(
    ctx: dict[str, Any], session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import storey_api.audit as audit_module

    upload = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(upload.id))
    upload = await reload(session, upload)
    dataset = await confirm(session, upload)
    dataset_id = dataset.id

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("db write failed")

    monkeypatch.setattr(audit_module, "record", broken)
    await build_snapshot(ctx, str(upload.id))
    upload = await reload(session, upload)
    assert upload.status == "failed"
    assert list(Path(ctx["storage"].root).rglob("*.parquet")) == []
    session.expunge_all()
    assert await session.get(Dataset, dataset_id) is None  # empty dataset frees its name


async def test_build_is_a_no_op_unless_building(ctx: dict[str, Any], session: AsyncSession) -> None:
    upload = await make_upload(ctx, session, b"a\n1\n")
    await ingest_upload(ctx, str(upload.id))
    await build_snapshot(ctx, str(upload.id))
    assert (await reload(session, upload)).status == "awaiting_confirmation"


async def test_sweep_fails_stuck_uploads(ctx: dict[str, Any], session: AsyncSession) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from storey_worker.jobs import sweep_stuck_uploads

    stuck = await make_upload(ctx, session, b"a\n1\n")
    fresh = await make_upload(ctx, session, b"a\n1\n")
    old = datetime.now(UTC) - timedelta(hours=1)
    await session.execute(
        update(Upload).where(Upload.id == stuck.id).values(status="processing", updated_at=old)
    )
    await session.execute(update(Upload).where(Upload.id == fresh.id).values(status="processing"))
    await session.flush()
    await sweep_stuck_uploads(ctx)
    assert (await reload(session, stuck)).status == "failed"
    assert (await reload(session, fresh)).status == "processing"


async def test_new_pii_under_a_user_override_goes_back_to_review(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    dataset = await build(ctx, session, b"lead_id,notes\nLD1,hello\nLD2,world\n")
    cols = await dataset_columns(session, dataset)
    cols["notes"].classification = "public"
    cols["notes"].source = "user"
    cols["notes"].reviewed = True
    await session.flush()

    await build(
        ctx, session, b"lead_id,notes\nLD1,a@example.com\nLD2,b@example.com\n", like=dataset
    )
    cols = await dataset_columns(session, dataset)
    assert cols["notes"].classification == "public"  # the user's choice is kept...
    assert cols["notes"].detected_pii_type == "email"
    assert cols["notes"].reviewed is False  # ...but someone must look again


async def test_pinned_dataset_keeps_classifications_of_the_live_snapshot(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    dataset = await build(ctx, session, LEADS)
    dataset.pinned_snapshot_id = dataset.current_snapshot_id
    await session.flush()
    await build(ctx, session, b"lead_id\nLD1\n", like=dataset)
    cols = await dataset_columns(session, dataset)
    assert "email" in cols  # still live in the pinned snapshot


async def test_new_snapshot_with_duplicate_keys_breaks_relationship(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    """M1.3 review I7: uniqueness is re-checked when the 'one' side changes."""
    from storey_api.models import Relationship

    projects = await build(ctx, session, b"project_id,community\nP1,Marina\nP2,JVC\n")
    sales = await build(ctx, session, b"txn_id,project_id\nT1,P1\n", like=projects)
    rel = Relationship(
        workspace_id=projects.workspace_id,
        from_dataset_id=sales.id,
        from_column="project_id",
        to_dataset_id=projects.id,
        to_column="project_id",
        cardinality="many_to_one",
    )
    session.add(rel)
    await session.flush()

    await build(ctx, session, b"project_id,community\nP1,Marina\nP1,Again\n", like=projects)
    await session.refresh(rel)
    assert rel.error is not None and "only once" in rel.error

    await build(ctx, session, b"project_id,community\nP1,Marina\nP2,JVC\n", like=projects)
    await session.refresh(rel)
    assert rel.error is None


async def test_build_publication_writes_a_k_suppressed_extract(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    import json as _json

    from storey_api.models import Dashboard, Measure, Publication
    from storey_worker.jobs import build_publication

    # Apartment (2) is under k; Townhouse (5) is hidden too so the remainder is ≥ k.
    rows = b"unit_type,price\n" + b"Villa,100\n" * 6 + b"Apartment,10\n" * 2 + b"Townhouse,50\n" * 5
    dataset = await build(ctx, session, rows)
    session.add(
        Measure(
            workspace_id=dataset.workspace_id,
            dataset_id=dataset.id,
            name="Deals",
            formula="COUNT([price])",
            created_by=dataset.created_by,
        )
    )
    spec = {
        "version": 1,
        "title": "S",
        "theme": {"palette": "storey", "mode": "light", "font": "inter"},
        "pages": [
            {
                "id": "p1",
                "title": "P",
                "layout": {"desktop": []},
                "widgets": [
                    {
                        "id": "b1",
                        "type": "bar",
                        "dataset_id": str(dataset.id),
                        "measures": ["Deals"],
                        "dimension": "unit_type",
                    }
                ],
            }
        ],
    }
    dash = Dashboard(
        workspace_id=dataset.workspace_id,
        name="S",
        spec=spec,
        revision=1,
        created_by=dataset.created_by,
    )
    session.add(dash)
    await session.flush()
    pub = Publication(
        workspace_id=dataset.workspace_id,
        dashboard_id=dash.id,
        slug="s" * 22,
        visibility="public",
        status="building",
        k_threshold=5,
        spec=spec,
        published_by=dataset.created_by,
        build_id=uuid.uuid4(),
    )
    session.add(pub)
    await session.flush()
    await build_publication(ctx, str(pub.id), str(pub.build_id))
    await session.refresh(pub)
    assert pub.status == "live", pub.error
    assert pub.suppressed_rows == 2
    extract = _json.loads(Path(pub.extract_path or "").read_text())
    assert extract["pages"]["p1"]["results"]["all"]["b1"]["rows"] == [["Villa", 6]]
    import hashlib

    assert (
        pub.extract_sha256 == hashlib.sha256(Path(pub.extract_path or "").read_bytes()).hexdigest()
    )


# --- build_publication: races, re-checks and stuck builds (M1.5 review C1, I4, I7) ---

from datetime import UTC as _UTC  # noqa: E402
from datetime import datetime as _datetime  # noqa: E402
from datetime import timedelta as _timedelta  # noqa: E402

from sqlalchemy import update as _update  # noqa: E402

from storey_api.models import Dashboard, Measure, Publication  # noqa: E402
from storey_worker import jobs as _jobs  # noqa: E402
from storey_worker.jobs import build_publication, fail_stale_publications  # noqa: E402

PUB_ROWS = b"unit_type,price,email\n" + b"".join(
    f"Villa,100,v{i}@example.com\n".encode() for i in range(6)
)


async def make_pub(
    ctx: dict[str, Any], session: AsyncSession, dimension: str = "unit_type"
) -> Publication:
    dataset = await build(ctx, session, PUB_ROWS)
    session.add(
        Measure(
            workspace_id=dataset.workspace_id,
            dataset_id=dataset.id,
            name="Deals",
            formula="COUNT([price])",
            created_by=dataset.created_by,
        )
    )
    spec = {
        "version": 1,
        "title": "S",
        "theme": {"palette": "storey", "mode": "light", "font": "inter"},
        "pages": [
            {
                "id": "p1",
                "title": "P",
                "layout": {"desktop": []},
                "widgets": [
                    {
                        "id": "b1",
                        "type": "bar",
                        "dataset_id": str(dataset.id),
                        "measures": ["Deals"],
                        "dimension": dimension,
                    }
                ],
            }
        ],
    }
    dash = Dashboard(
        workspace_id=dataset.workspace_id,
        name="S",
        spec=spec,
        revision=1,
        created_by=dataset.created_by,
    )
    session.add(dash)
    await session.flush()
    pub = Publication(
        workspace_id=dataset.workspace_id,
        dashboard_id=dash.id,
        slug=uuid.uuid4().hex[:22],
        visibility="public",
        status="building",
        k_threshold=5,
        spec=spec,
        published_by=dataset.created_by,
        build_id=uuid.uuid4(),
    )
    session.add(pub)
    await session.flush()
    return pub


async def test_a_superseded_build_changes_nothing(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    pub = await make_pub(ctx, session)
    await build_publication(ctx, str(pub.id), str(uuid.uuid4()))  # an older publish's job
    await session.refresh(pub)
    assert pub.status == "building" and pub.extract_path is None
    await build_publication(ctx, str(pub.id), str(pub.build_id))
    await session.refresh(pub)
    assert pub.status == "live", pub.error


async def test_unpublishing_during_a_build_wins(
    ctx: dict[str, Any], session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    pub = await make_pub(ctx, session)
    real = _jobs._in_thread

    async def unpublish_mid_build(fn: Any, *args: Any, **kwargs: Any) -> Any:
        result = await real(fn, *args, **kwargs)
        if getattr(fn, "__name__", "") == "build_extract":
            async with _jobs._sessionmaker(ctx)() as s, s.begin():
                await s.execute(
                    _update(Publication)
                    .where(Publication.id == pub.id)
                    .values(status="unpublished", build_id=None)
                )
        return result

    monkeypatch.setattr(_jobs, "_in_thread", unpublish_mid_build)
    await build_publication(ctx, str(pub.id), str(pub.build_id))
    await session.refresh(pub)
    assert pub.status == "unpublished" and pub.extract_path is None
    files = list(Path(ctx["storage"].extract_path(pub.workspace_id, pub.id)).parent.glob("*"))
    assert files == []


async def test_the_build_rechecks_privacy_on_the_model_it_uses(
    ctx: dict[str, Any], session: AsyncSession
) -> None:
    pub = await make_pub(ctx, session, dimension="email")
    await build_publication(ctx, str(pub.id), str(pub.build_id))
    await session.refresh(pub)
    assert pub.status == "failed" and pub.extract_path is None
    assert "personal data" in (pub.error or "") or "Review" in (pub.error or "")


async def test_stuck_builds_are_marked_failed(ctx: dict[str, Any], session: AsyncSession) -> None:
    pub = await make_pub(ctx, session)
    await session.execute(
        _update(Publication)
        .where(Publication.id == pub.id)
        .values(updated_at=_datetime.now(_UTC) - _timedelta(hours=1))
    )
    assert await fail_stale_publications(ctx) == 1
    await session.refresh(pub)
    assert pub.status == "failed" and "try again" in (pub.error or "").lower()
