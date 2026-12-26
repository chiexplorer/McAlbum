"""使用 MySQL 验证个人编目、本人删除与全站管理的权限边界。"""

from collections.abc import Generator
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import engine
from app.core.security import utc_now
from app.models import AuditLog, MediaAsset, MediaVariant, Photo, Story, User
from app.repositories.users import UserRepository
from app.schemas.content import PhotoWrite, StoryWrite
from app.schemas.home_carousel import HomeCarouselWrite
from app.services.auth import ALLOWED_PERMISSIONS, USER_PERMISSIONS, Principal
from app.services.content import ContentKind, ContentService
from app.services.home_carousel import HomeCarouselService


@pytest.fixture
def content_accounts() -> Generator[tuple[Session, Principal, Principal], None, None]:
    """将测试账号和业务写入置于外层事务中，结束后完整回滚。"""

    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, expire_on_commit=False)
        try:
            now = utc_now()
            marker = uuid4().hex
            owner = User(
                id=f"usr_{marker}", username=f"owner-{marker}", display_name="投稿者",
                password_hash="unused", role_id="role-user", status="active",
                created_at=now, updated_at=now,
            )
            admin = User(
                id=f"adm_{marker}", username=f"admin-{marker}", display_name="管理员",
                password_hash="unused", role_id="role-admin", status="active",
                created_at=now, updated_at=now,
            )
            session.add_all([owner, admin])
            session.flush()
            yield (
                session,
                Principal(owner, None, "user", "普通用户", set(USER_PERMISSIONS)),
                Principal(admin, None, "admin", "管理员", set(ALLOWED_PERMISSIONS)),
            )
        finally:
            session.close()
            transaction.rollback()


def create_content(
    service: ContentService, principal: Principal, kind: ContentKind,
) -> dict:
    """通过业务入口建立带本人媒体的照片或作品集。"""

    now = utc_now()
    marker = uuid4().hex
    asset = MediaAsset(
        id=f"media-{marker}", owner_user_id=principal.user.id,
        original_filename="test.png", storage_key=f"originals/test/{marker}.png",
        mime_type="image/png", extension="png", byte_size=100, width=1600, height=900,
        sha256=marker * 2, captured_at=now, alt_text="测试图片",
        focal_x=.5, focal_y=.5, processing_status="ready", editorial_status="draft",
        created_at=now, updated_at=now,
    )
    service.db.add(asset)
    service.db.flush()
    if kind == "photo":
        payload = PhotoWrite(
            title="本人照片", asset_id=asset.id,
            captured_at=datetime.fromisoformat("2026-12-01T12:00:00+08:00"),
        )
    else:
        payload = StoryWrite(
            title="本人作品集", summary="测试作品集", cover_asset_id=asset.id,
            sections=[{"type": "text", "body": "正文"}],
        )
    return service.create(kind, principal, payload.model_dump())


@pytest.mark.parametrize("kind", ["photo", "story"])
def test_catalog_is_owned_and_global_list_requires_management(content_accounts, kind):
    session, owner, admin = content_accounts
    service = ContentService(session)
    own = create_content(service, owner, kind)
    managed = create_content(service, admin, kind)

    assert [item["id"] for item in service.list_for(kind, owner)] == [own["id"]]
    assert [item["id"] for item in service.list_for(kind, admin)] == [managed["id"]]
    with pytest.raises(HTTPException) as denied:
        service.list_all(kind, owner)
    assert denied.value.status_code == 403
    assert {own["id"], managed["id"]} <= {
        item["id"] for item in service.list_all(kind, admin)
    }


@pytest.mark.parametrize("kind", ["photo", "story"])
def test_owner_can_soft_delete_and_admin_cannot_edit_others(content_accounts, kind):
    session, owner, admin = content_accounts
    service = ContentService(session)
    item = create_content(service, owner, kind)
    other = create_content(service, admin, kind)

    for principal, target in [(owner, other), (admin, item)]:
        with pytest.raises(HTTPException) as denied:
            service.update(kind, target["id"], principal, {})
        assert denied.value.status_code == 403
        with pytest.raises(HTTPException) as denied:
            service.transition(kind, target["id"], principal, "published", None)
        assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        service.delete(kind, other["id"], owner)
    assert denied.value.status_code == 403

    # 没有删除权限的作者也不能仅凭归属删除。
    owner.permissions.remove(f"{kind}.delete.own")
    with pytest.raises(HTTPException) as denied:
        service.delete(kind, item["id"], owner)
    assert denied.value.status_code == 403
    owner.permissions.add(f"{kind}.delete.own")

    result = service.delete(kind, item["id"], owner)
    assert result["status"] == "deleted"
    asset_id = item["asset_id"] if kind == "photo" else item["cover_asset_id"]
    assert session.get(MediaAsset, asset_id).processing_status == "ready"
    with pytest.raises(HTTPException) as repeated:
        service.delete(kind, item["id"], owner)
    assert repeated.value.status_code == 409
    with pytest.raises(HTTPException) as deleted_edit:
        service.update(kind, item["id"], owner, {})
    assert deleted_edit.value.status_code == 409

    logs = list(session.scalars(select(AuditLog).where(
        AuditLog.target_id == item["id"], AuditLog.action == f"{kind}.delete",
    )))
    assert len(logs) == 1
    assert logs[0].actor_user_id == owner.user.id
    assert logs[0].metadata_json["from"] == "draft"


@pytest.mark.parametrize("kind", ["photo", "story"])
def test_admin_can_delete_other_published_content(content_accounts, kind):
    session, owner, admin = content_accounts
    service = ContentService(session)
    item = create_content(service, owner, kind)
    service.transition(kind, item["id"], owner, "published", None)
    with pytest.raises(HTTPException) as denied:
        service.transition(kind, item["id"], admin, "archived", None)
    assert denied.value.status_code == 403
    assert service.delete(kind, item["id"], admin)["status"] == "deleted"
    model = Photo if kind == "photo" else Story
    assert session.get(model, item["id"]).author_user_id == owner.user.id
    log = session.scalar(select(AuditLog).where(
        AuditLog.target_id == item["id"], AuditLog.action == f"{kind}.delete",
    ))
    assert log.actor_user_id == admin.user.id


def test_existing_roles_receive_own_deletion_permissions(content_accounts):
    session, owner, admin = content_accounts
    repo = UserRepository(session)
    for principal in (owner, admin):
        assert {"photo.delete.own", "story.delete.own"} <= repo.permissions(principal.user.id)
    assert "photo.delete.any" not in repo.permissions(owner.user.id)
    assert "story.delete.any" not in repo.permissions(owner.user.id)


def carousel_photo(session: Session, principal: Principal, day: int, *, featured: bool = True):
    """创建带公开变体的已发布照片，使用远期日期隔离已有内容的排序影响。"""

    service = ContentService(session)
    item = create_content(service, principal, "photo")
    photo = session.get(Photo, item["id"])
    photo.featured = featured
    photo.captured_at = datetime(2099, 1, day)
    session.add(MediaVariant(
        asset_id=item["asset_id"], name="w960",
        storage_key=f"variants/test/{item['asset_id']}/w960.webp",
        mime_type="image/webp", byte_size=50, width=960, height=540,
        sha256=uuid4().hex * 2,
    ))
    session.flush()
    service.transition("photo", item["id"], principal, "published", None)
    return photo


def test_carousel_management_is_an_independent_admin_permission(content_accounts):
    session, owner, admin = content_accounts
    service = HomeCarouselService(session)
    assert "home.carousel.manage" not in USER_PERMISSIONS
    repo = UserRepository(session)
    assert "home.carousel.manage" not in repo.permissions(owner.user.id)
    assert "home.carousel.manage" in repo.permissions(admin.user.id)
    with pytest.raises(HTTPException) as denied:
        service.read(owner)
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        service.save(owner, HomeCarouselWrite(mode="auto", photo_ids=[]))
    assert denied.value.status_code == 403


def test_automatic_carousel_prioritizes_featured_and_limits_to_five(content_accounts):
    session, owner, admin = content_accounts
    photos = [carousel_photo(session, owner, day) for day in range(1, 7)]
    carousel_photo(session, owner, 20, featured=False)
    unavailable = carousel_photo(session, owner, 25)
    session.get(MediaAsset, unavailable.asset_id).processing_status = "failed"
    session.flush()
    service = HomeCarouselService(session)
    service.save(admin, HomeCarouselWrite(mode="auto", photo_ids=[]))
    result = service.public()
    assert result.mode == "auto"
    assert [entry.photo.id for entry in result.items] == [photo.id for photo in photos[::-1]][:5]


def test_manual_carousel_preserves_order_and_skips_unavailable_without_filling(content_accounts):
    session, owner, admin = content_accounts
    first = carousel_photo(session, owner, 1)
    second = carousel_photo(session, admin, 2)
    service = HomeCarouselService(session)
    ids = [first.id, second.id]
    service.save(admin, HomeCarouselWrite(mode="manual", photo_ids=ids))
    assert [entry.photo.id for entry in service.public().items] == ids
    service.save(admin, HomeCarouselWrite(mode="manual", photo_ids=ids[::-1]))
    assert service.read(admin).photo_ids == ids[::-1]
    assert [entry.photo.id for entry in service.public().items] == ids[::-1]

    ContentService(session).transition("photo", first.id, owner, "archived", None)
    assert [entry.photo.id for entry in service.public().items] == [second.id]
    assert [(item.photo_id, item.available) for item in service.read(admin).selections] == [
        (second.id, True), (first.id, False),
    ]
    ContentService(session).delete("photo", second.id, admin)
    assert service.public().mode == "manual"
    assert service.public().items == []
    # 全部失效后仍可切回自动模式，自动清理失效的手动候选引用。
    assert service.save(admin, HomeCarouselWrite(mode="auto", photo_ids=ids)).photo_ids == []
    logs = list(session.scalars(select(AuditLog).where(
        AuditLog.actor_user_id == admin.user.id, AuditLog.action == "home.carousel.update",
    )))
    assert len(logs) == 3
    assert any(log.metadata_json["photoIds"] == ids[::-1] for log in logs)


def test_manual_carousel_rejects_invalid_selection_and_preserves_saved_settings(content_accounts):
    from pydantic import ValidationError

    session, owner, admin = content_accounts
    first = carousel_photo(session, owner, 1)
    service = HomeCarouselService(session)
    service.save(admin, HomeCarouselWrite(mode="manual", photo_ids=[first.id]))
    for ids in ([], [first.id, first.id], [f"photo-{index}" for index in range(6)]):
        with pytest.raises(ValidationError):
            HomeCarouselWrite(mode="manual", photo_ids=ids)
    draft = create_content(ContentService(session), owner, "photo")
    for photo_id in ("photo-missing", draft["id"]):
        with pytest.raises(HTTPException) as denied:
            service.save(admin, HomeCarouselWrite(mode="manual", photo_ids=[photo_id]))
        assert denied.value.status_code == 422
        assert service.read(admin).photo_ids == [first.id]
    payload = service.public().model_dump(by_alias=True)
    assert "selections" not in payload
    assert "author_user_id" not in payload["items"][0]["photo"]


def test_carousel_snapshot_keeps_manual_order_and_only_public_photos(
    content_accounts, monkeypatch, tmp_path,
):
    import json

    from app.services import publication

    session, owner, admin = content_accounts
    first = carousel_photo(session, owner, 1)
    second = carousel_photo(session, owner, 2)
    HomeCarouselService(session).save(
        admin, HomeCarouselWrite(mode="manual", photo_ids=[second.id, first.id]),
    )
    ContentService(session).transition("photo", first.id, owner, "archived", None)
    monkeypatch.setattr(publication, "CONTENT_ROOT", tmp_path)
    publication.PublicationService(session).export_published()
    snapshot = json.loads((tmp_path / "home-carousel.json").read_text(encoding="utf-8"))
    assert snapshot["mode"] == "manual"
    assert snapshot["photoIds"] == [second.id]


def test_uploaded_avatars_follow_game_identity_and_public_visibility(content_accounts):
    from app.api.routes.profiles import update_profile
    from app.repositories.player_avatars import PlayerAvatarRepository
    from app.schemas.content import PlayerProfileUpdate

    session, owner, _admin = content_accounts
    photo = carousel_photo(session, owner, 1)
    game_name = f"Skin{uuid4().hex[:8]}"
    owner.user.minecraft_name = game_name
    profile = update_profile(PlayerProfileUpdate(
        name="PublicAlias", bio="", status="resident", avatar_asset_id=photo.asset_id,
    ), owner, session)
    repo = PlayerAvatarRepository(session)
    url = profile["avatar_url"]
    assert url.startswith("/media/")
    assert repo.public_urls([game_name.lower(), "PublicAlias"]) == {game_name.lower(): url}

    update_profile(PlayerProfileUpdate(
        name="PublicAlias", bio="", status="private", avatar_asset_id=photo.asset_id,
    ), owner, session)
    assert repo.public_urls([game_name]) == {}
    update_profile(PlayerProfileUpdate(
        name="PublicAlias", bio="", status="resident", avatar_asset_id=photo.asset_id,
    ), owner, session)
    # 旧账号没有登记游戏名时，继续支持按已有公开档案名称匹配。
    owner.user.minecraft_name = None
    session.flush()
    assert repo.public_urls(["PublicAlias"]) == {"PublicAlias": url}
    session.get(MediaAsset, photo.asset_id).processing_status = "failed"
    session.flush()
    assert repo.public_urls(["PublicAlias"]) == {}
    assert repo.asset_url(photo.asset_id) is None


def test_profile_rejects_another_users_avatar_and_unready_media(content_accounts):
    from app.api.routes.profiles import update_profile
    from app.schemas.content import PlayerProfileUpdate

    session, owner, admin = content_accounts
    photo = carousel_photo(session, admin, 1)
    with pytest.raises(HTTPException) as denied:
        update_profile(PlayerProfileUpdate(
            name="User", bio="", status="resident", avatar_asset_id=photo.asset_id,
        ), owner, session)
    assert denied.value.status_code == 422
    photo = carousel_photo(session, owner, 2)
    session.get(MediaAsset, photo.asset_id).processing_status = "failed"
    with pytest.raises(HTTPException) as denied:
        update_profile(PlayerProfileUpdate(
            name="User", bio="", status="resident", avatar_asset_id=photo.asset_id,
        ), owner, session)
    assert denied.value.status_code == 422


def test_profile_avatar_upload_works_without_photo_permission_and_retries_safely(
    content_accounts, monkeypatch, tmp_path,
):
    from io import BytesIO

    from fastapi import UploadFile
    from PIL import Image

    from app.core.config import get_settings
    from app.services.player_avatars import PlayerAvatarService

    session, owner, admin = content_accounts
    monkeypatch.setattr(get_settings(), "media_root", tmp_path)
    owner.permissions.discard("photo.create")
    source = BytesIO()
    Image.new("RGB", (64, 64), color=(60, 100, 160)).save(source, format="PNG")
    content = source.getvalue()
    service = PlayerAvatarService(session)
    first = service.upload(owner, UploadFile(filename="avatar.png", file=BytesIO(content)))
    assert first.processing_status == "ready"
    assert first.variants
    assert all(variant.url.startswith("/media/") for variant in first.variants)
    assert service.upload(
        owner, UploadFile(filename="avatar.png", file=BytesIO(content)),
    ).id == first.id
    # 相同文件已属于他人时，不通过去重信息暴露或绑定对方的媒体 ID。
    with pytest.raises(HTTPException) as duplicate:
        service.upload(admin, UploadFile(filename="avatar.png", file=BytesIO(content)))
    assert duplicate.value.status_code == 409
    assert first.id not in str(duplicate.value.detail)
    owner.permissions.discard("profile.manage.own")
    with pytest.raises(HTTPException) as denied:
        service.upload(owner, UploadFile(filename="avatar.png", file=BytesIO(content)))
    assert denied.value.status_code == 403


def test_status_endpoint_publishes_only_visible_avatar_urls(content_accounts):
    from fastapi.testclient import TestClient

    from app.api.routes.profiles import update_profile
    from app.api.routes.server_status import monitor_service
    from app.core.database import get_db
    from app.main import app
    from app.schemas.content import PlayerProfileUpdate
    from app.schemas.server_status import PublicServerStatus

    session, owner, _admin = content_accounts
    photo = carousel_photo(session, owner, 1)
    game_name = f"Skin{uuid4().hex[:8]}"
    owner.user.minecraft_name = game_name
    update_profile(PlayerProfileUpdate(
        name="PublicAlias", bio="private biography", status="resident",
        avatar_asset_id=photo.asset_id,
    ), owner, session)

    class Monitor:
        def snapshot(self):
            return PublicServerStatus(
                available=True, players_available=True, players=[game_name],
                player_avatars={game_name: f"https://mc-heads.net/avatar/{game_name}/64"},
            )

    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[monitor_service] = lambda: Monitor()
    try:
        client = TestClient(app)
        response = client.get("/api/public/server-status")
        assert response.status_code == 200
        assert response.json()["player_uploaded_avatars"][game_name].startswith("/media/")
        assert response.json()["player_avatars"][game_name].startswith("https://mc-heads.net/")
        assert "private biography" not in response.text
        assert owner.user.id not in response.text
        update_profile(PlayerProfileUpdate(
            name="PublicAlias", bio="private biography", status="private",
            avatar_asset_id=photo.asset_id,
        ), owner, session)
        assert client.get("/api/public/server-status").json()["player_uploaded_avatars"] == {}
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(monitor_service, None)
