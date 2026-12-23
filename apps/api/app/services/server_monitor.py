"""转换监控信息为公开投影，以进程内短缓存限制上游请求。"""

import math
import re
from datetime import UTC, datetime
from threading import Lock
from time import monotonic, perf_counter
from urllib.parse import urlsplit

from app.repositories.server_monitor import ServerMonitorRepository
from app.schemas.server_status import PublicServerStatus


def unwrap(value: object) -> object:
    """兼容直接响应和 data 包裹的响应。"""
    return value.get("data", value) if isinstance(value, dict) else value


def number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def version(value: object) -> str | None:
    # 仅允许版本字符，避免上游错误消息或其他文本进入公开投影。
    if isinstance(value, str) and re.fullmatch(r"[0-9][0-9A-Za-z.+_-]{0,39}", value):
        return value
    return None


def project_status(server: object, players: object) -> PublicServerStatus:
    """显式提取允许公开的字段，不公布 UUID、IP、位置和其他玩家资料。"""
    data = unwrap(server)
    data = data if isinstance(data, dict) else {}
    raw_players = unwrap(players)
    if isinstance(raw_players, dict):
        raw_players = raw_players.get("players")
    names = []
    avatars = {}
    if isinstance(raw_players, list):
        for item in raw_players[:200]:
            name = item.get("name", item.get("username")) if isinstance(item, dict) else item
            if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_]{1,16}", name):
                names.append(name)
                avatar = item.get("skin_head_url") if isinstance(item, dict) else None
                if isinstance(avatar, str):
                    try:
                        url = urlsplit(avatar)
                        if (
                            url.scheme == "https" and url.netloc == "mc-heads.net"
                            and re.fullmatch(r"/avatar/[A-Za-z0-9_-]{1,64}/64", url.path)
                            and not url.query and not url.fragment
                        ):
                            avatars[name] = avatar
                    except ValueError:
                        pass
    count = number(data.get("online_players", data.get("onlinePlayers")))
    nested_players = data.get("players")
    if count is None and isinstance(nested_players, dict):
        count = number(nested_players.get("online"))
    public_names = list(dict.fromkeys(names))[:12]
    return PublicServerStatus(
        available=bool(data),
        players_available=isinstance(raw_players, list),
        minecraft_version=version(data.get("minecraft_version", data.get("version"))),
        fabric_version=version(data.get("fabric_version", data.get("fabricVersion"))),
        mspt=number(data.get("mspt")),
        online_players=int(count) if count is not None else None,
        players=public_names,
        player_avatars={name: avatars[name] for name in public_names if name in avatars},
    )


class ServerMonitorService:
    def __init__(self, repository: ServerMonitorRepository) -> None:
        self.repository = repository
        self.lock = Lock()
        self.expires_at = 0.0
        self.cached = PublicServerStatus()
        self.last_success = PublicServerStatus()
        self.last_success_at = float("-inf")

    def snapshot(self) -> PublicServerStatus:
        """缓存 20 秒，短暂失败可保留两分钟内的成功快照并标记过期。"""
        with self.lock:
            if monotonic() < self.expires_at:
                return self.cached.model_copy(deep=True)
            server: object = None
            players: object = None
            latency = None
            if self.repository.configured():
                try:
                    start = perf_counter()
                    server = self.repository.fetch("server")
                    latency = round((perf_counter() - start) * 1000, 1)
                except Exception:
                    # 上游异常可能带有内部地址，公开接口和日志均不透传。
                    pass
                try:
                    players = self.repository.fetch("players")
                except Exception:
                    pass
            result = project_status(server, players)
            result.latency_ms = latency if result.available else None
            result.checked_at = datetime.now(UTC).isoformat()
            if result.available:
                self.last_success = result.model_copy(deep=True)
                self.last_success_at = monotonic()
            elif monotonic() - self.last_success_at < 120:
                result = self.last_success.model_copy(deep=True)
                result.stale = True
            self.cached = result
            self.expires_at = monotonic() + 20
            return result.model_copy(deep=True)
