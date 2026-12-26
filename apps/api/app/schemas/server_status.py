"""首页监控的公开字段，禁止直接转发上游响应。"""

from pydantic import BaseModel, Field


class PublicServerStatus(BaseModel):
    available: bool = False
    stale: bool = False
    players_available: bool = False
    checked_at: str | None = None
    minecraft_version: str | None = None
    fabric_version: str | None = None
    latency_ms: float | None = None
    mspt: float | None = None
    online_players: int | None = None
    players: list[str] = []
    player_avatars: dict[str, str] = Field(default_factory=dict)
    player_uploaded_avatars: dict[str, str] = Field(default_factory=dict)
