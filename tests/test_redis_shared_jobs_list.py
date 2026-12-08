"""GET /jobs must not open a Redis connection per job (errno 99 / EADDRNOTAVAIL)."""

from app.api.routes.jobs import _build_job_dicts
from app.services.job_store import JobInfo
from app.services.redis_client import get_shared_redis, reset_shared_redis
from app.services.tile_build_queue import TILE_BUILD_LATEST_PREFIX, latest_tile_build_job_ids


class _FakeRedis:
    def __init__(self):
        self.mget_calls = 0
        self.store = {
            f"{TILE_BUILD_LATEST_PREFIX}mg": "job-mg",
            f"{TILE_BUILD_LATEST_PREFIX}sp": "job-sp",
        }

    def mget(self, keys):
        self.mget_calls += 1
        return [self.store.get(k) for k in keys]


def test_shared_redis_is_one_client(monkeypatch):
    reset_shared_redis()
    client = object()
    monkeypatch.setattr(
        "app.services.redis_client.make_redis_client",
        lambda **_k: client,
    )
    assert get_shared_redis() is client
    assert get_shared_redis() is client
    reset_shared_redis()


def test_latest_tile_ids_one_mget(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr("app.services.tile_build_queue._redis", lambda: fake)
    found = latest_tile_build_job_ids(["mg", "sp", "mg", ""])
    assert found == {"mg": "job-mg", "sp": "job-sp"}
    assert fake.mget_calls == 1


def test_build_job_dicts_batches_latest_lookup(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr("app.services.tile_build_queue._redis", lambda: fake)
    monkeypatch.setattr(
        "app.api.routes.jobs.get_process_job_metas",
        lambda _ids: {},
    )
    monkeypatch.setattr(
        "app.api.routes.jobs.latest_tile_build_job_ids",
        latest_tile_build_job_ids,
    )
    jobs = [
        JobInfo(job_id="job-mg", collection_id="mg", status="completed"),
        JobInfo(job_id="other", collection_id="mg", status="completed"),
        JobInfo(job_id="job-sp", collection_id="sp", status="running"),
    ]
    rows = _build_job_dicts(jobs)
    assert fake.mget_calls == 1
    by_id = {row["job_id"]: row["job_category"] for row in rows}
    assert by_id == {
        "job-mg": "tile_build",
        "other": "bulk_import",
        "job-sp": "tile_build",
    }
