"""按游戏身份查询玩家公开头像及其安全媒体变体。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MediaAsset, MediaVariant, Player, User


class PlayerAvatarRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def asset_url(self, asset_id: str | None) -> str | None:
        if not asset_id:
            return None
        key = self.db.scalar(
            select(MediaVariant.storage_key)
            .join(MediaAsset, MediaAsset.id == MediaVariant.asset_id)
            .where(
                MediaAsset.id == asset_id, MediaAsset.processing_status == "ready",
                MediaVariant.name != "placeholder",
                MediaVariant.storage_key.startswith("variants/"),
            )
            .order_by(MediaVariant.width, MediaVariant.name).limit(1)
        )
        return f"/media/{key.removeprefix('variants/')}" if key else None

    def public_urls(self, names: list[str]) -> dict[str, str]:
        """登记的游戏名优先，旧档案在缺少游戏名时沿用公开名称匹配。"""

        if not names:
            return {}
        game_name = func.coalesce(User.minecraft_name, Player.name)
        rows = self.db.execute(
            select(game_name, MediaVariant.storage_key)
            .select_from(Player)
            .outerjoin(User, User.player_id == Player.id)
            .join(MediaAsset, MediaAsset.id == Player.avatar_asset_id)
            .join(MediaVariant, MediaVariant.asset_id == MediaAsset.id)
            .where(
                Player.status.in_(["resident", "historical"]),
                MediaAsset.processing_status == "ready",
                MediaVariant.name != "placeholder",
                MediaVariant.storage_key.startswith("variants/"),
                func.lower(game_name).in_([name.lower() for name in names]),
            )
            .order_by(
                User.minecraft_name.is_(None), Player.id, MediaVariant.width, MediaVariant.name,
            )
        )
        by_name: dict[str, str] = {}
        for name, key in rows:
            by_name.setdefault(name.lower(), f"/media/{key.removeprefix('variants/')}")
        return {name: by_name[name.lower()] for name in names if name.lower() in by_name}
