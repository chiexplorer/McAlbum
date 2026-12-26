"""首页服务器信息的公开只读入口。"""

from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import Db
from app.core.config import get_settings
from app.repositories.player_avatars import PlayerAvatarRepository
from app.repositories.server_monitor import ServerMonitorRepository
from app.schemas.server_status import PublicServerStatus
from app.services.server_monitor import ServerMonitorService

router = APIRouter()


@lru_cache
def monitor_service() -> ServerMonitorService:
    return ServerMonitorService(ServerMonitorRepository(get_settings()))


@router.get("/public/server-status", response_model=PublicServerStatus)
def server_status(
    service: Annotated[ServerMonitorService, Depends(monitor_service)],
    db: Db,
) -> PublicServerStatus:
    result = service.snapshot()
    try:
        result.player_uploaded_avatars = PlayerAvatarRepository(db).public_urls(result.players)
    except SQLAlchemyError:
        # 头像数据库暂不可用时，仍返回监控信息供后续头像来源兜底。
        db.rollback()
    return result
