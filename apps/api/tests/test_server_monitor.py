"""监控公开投影、故障隔离与缓存测试，不访问真实监控或数据库。"""

from fastapi.testclient import TestClient

from app.api.routes.server_status import monitor_service
from app.main import app
from app.services.server_monitor import ServerMonitorService, project_status


def test_projection_excludes_private_fields_and_rejects_invalid_values() -> None:
    result = project_status(
        {"data": {"version": "1.21.4", "mspt": float("nan"), "onlinePlayers": 2,
                  "token": "private", "ip": "private"}},
        {"data": [{"name": "Player_1", "ip": "private", "uuid": "private"},
                  {"name": "<script>"}, {"name": "Player_1"}]},
    )
    assert result.minecraft_version == "1.21.4"
    assert result.mspt is None
    assert result.players == ["Player_1"]
    assert result.online_players == 2
    assert "private" not in result.model_dump_json()
    assert project_status({"version": "secret text"}, None).minecraft_version is None


def test_players_list_does_not_imply_online_count() -> None:
    assert project_status({}, ["Player_1"]).online_players is None


def test_player_avatars_only_accept_known_public_image_urls() -> None:
    result = project_status({}, {"players": [
        {"name": "Steve", "skin_head_url": "https://mc-heads.net/avatar/Steve/64"},
        {"name": "Alex", "skin_head_url": "https://example.com/private?token=secret"},
        {"name": "Other", "skin_head_url": "https://mc-heads.net/avatar/Other/64?secret=1"},
        {"name": "Local", "skin_head_url": "http://127.0.0.1/private"},
    ]})
    assert result.players == ["Steve", "Alex", "Other", "Local"]
    assert result.player_avatars == {"Steve": "https://mc-heads.net/avatar/Steve/64"}
    assert "secret" not in result.model_dump_json()


class FakeRepository:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def configured(self) -> bool:
        return True

    def fetch(self, resource: str) -> object:
        self.calls += 1
        if self.fail:
            raise RuntimeError("private upstream details")
        return {"version": "1.21.4", "mspt": 12} if resource == "server" else ["Steve"]


def test_cache_and_failure_are_safe_for_public_endpoint() -> None:
    repository = FakeRepository()
    service = ServerMonitorService(repository)  # type: ignore[arg-type]
    first = service.snapshot()
    first.players.clear()
    assert service.snapshot().players == ["Steve"]
    assert repository.calls == 2

    failed = FakeRepository(fail=True)
    failure_service = ServerMonitorService(failed)  # type: ignore[arg-type]
    app.dependency_overrides[monitor_service] = lambda: failure_service
    try:
        response = TestClient(app).get("/api/public/server-status")
        assert response.status_code == 200
        assert response.json()["available"] is False
        assert response.json()["latency_ms"] is None
        assert "private" not in response.text
        failure_service.snapshot()
        assert failed.calls == 2
    finally:
        app.dependency_overrides.pop(monitor_service, None)


def test_transient_failure_uses_bounded_stale_snapshot(monkeypatch) -> None:
    clock = [100.0]
    monkeypatch.setattr("app.services.server_monitor.monotonic", lambda: clock[0])
    repository = FakeRepository()
    service = ServerMonitorService(repository)  # type: ignore[arg-type]
    first = service.snapshot()
    repository.fail = True
    clock[0] = 121.0
    stale = service.snapshot()
    assert stale.available and stale.stale
    assert stale.checked_at == first.checked_at
    assert stale.minecraft_version == first.minecraft_version
    clock[0] = 221.0
    expired = service.snapshot()
    assert not expired.available and not expired.stale
    assert expired.minecraft_version is None


def test_avatar_database_failure_keeps_monitor_available(monkeypatch) -> None:
    from types import SimpleNamespace

    from sqlalchemy.exc import SQLAlchemyError

    from app.api.routes.server_status import server_status
    from app.repositories.player_avatars import PlayerAvatarRepository

    def unavailable(_repo, _names):
        raise SQLAlchemyError("private database error")

    monkeypatch.setattr(PlayerAvatarRepository, "public_urls", unavailable)
    service = ServerMonitorService(FakeRepository())  # type: ignore[arg-type]
    db = SimpleNamespace(rollback=lambda: None)
    result = server_status(service, db)  # type: ignore[arg-type]
    assert result.available
    assert result.players == ["Steve"]
    assert result.player_uploaded_avatars == {}
    assert "private" not in result.model_dump_json()
