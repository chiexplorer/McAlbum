"""固定访问监控 API；令牌仅用于后端请求，不跟随重定向。"""

import json
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.core.config import Settings


class NoRedirect(HTTPRedirectHandler):
    """避免携带认证头跳转到其他服务。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ServerMonitorRepository:
    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.monitor_base_url.rstrip("/")
        self.token = settings.monitor_token.get_secret_value()

    def configured(self) -> bool:
        try:
            parts = urlsplit(self.base_url)
        except ValueError:
            return False
        return (
            parts.scheme in {"http", "https"} and bool(parts.hostname)
            and not parts.username and not parts.password and bool(self.token)
        )

    def fetch(self, resource: str) -> object:
        """只允许固定资源，限制超时与响应大小，不记录响应或认证信息。"""
        if resource not in {"server", "players"} or not self.configured():
            raise ValueError("监控服务尚未配置")
        request = Request(
            f"{self.base_url}/api/{resource}",
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
        )
        with build_opener(NoRedirect()).open(request, timeout=5) as response:
            raw = response.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("监控响应过大")
        return json.loads(raw)
