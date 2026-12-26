"""增加删除本人照片和作品集的权限，并赋予已有固定角色。"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0008"
down_revision: str | None = "20261109_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    permissions = sa.table(
        "permissions", sa.column("code"), sa.column("name_zh"), sa.column("group_name"),
        sa.column("description"), sa.column("sort_order"),
    )
    op.bulk_insert(permissions, [
        {"code": "photo.delete.own", "name_zh": "删除自己的照片", "group_name": "照片",
         "description": "以软删除方式处理本人照片", "sort_order": 75},
        {"code": "story.delete.own", "name_zh": "删除自己的作品集", "group_name": "作品集",
         "description": "以软删除方式处理本人作品集", "sort_order": 125},
    ])
    op.execute(
        "INSERT INTO role_permissions (role_id, permission_code) "
        "SELECT roles.id, permissions.code FROM roles CROSS JOIN permissions "
        "WHERE roles.code IN ('admin', 'user') "
        "AND permissions.code IN ('photo.delete.own', 'story.delete.own')"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions "
        "WHERE permission_code IN ('photo.delete.own', 'story.delete.own')"
    )
    op.execute("DELETE FROM permissions WHERE code IN ('photo.delete.own', 'story.delete.own')")
