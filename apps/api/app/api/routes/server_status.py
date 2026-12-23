"""首页服务器信息的公开只读入口。"""

from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import get_settings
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
) -> PublicServerStatus:
    return service.snapshot()
