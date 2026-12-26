"""增加首页轮播单例配置、有序照片关系和管理员管理权限。"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0009"
down_revision: str | None = "20261225_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "home_carousel_settings",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    settings = sa.table(
        "home_carousel_settings", sa.column("id"), sa.column("mode"), sa.column("updated_at"),
    )
    op.bulk_insert(settings, [
        {"id": 1, "mode": "auto", "updated_at": datetime.now(UTC).replace(tzinfo=None)},
    ])
    op.create_table(
        "home_carousel_items",
        sa.Column("position", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("photo_id", sa.String(120), sa.ForeignKey("photos.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.execute(
        "INSERT INTO permissions (code, name_zh, group_name, description, sort_order) VALUES "
        "('home.carousel.manage', '管理首页轮播', '首页', '选择首页轮播照片并调整播放顺序', 150)"
    )
    op.execute(
        "INSERT INTO role_permissions (role_id, permission_code) "
        "SELECT id, 'home.carousel.manage' FROM roles WHERE code = 'admin'"
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_code = 'home.carousel.manage'")
    op.execute("DELETE FROM permissions WHERE code = 'home.carousel.manage'")
    op.drop_table("home_carousel_items")
    op.drop_table("home_carousel_settings")
