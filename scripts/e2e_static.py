"""使用 Chromium 验收 McAlbum 静态站的核心浏览路径与体验边界。"""

from __future__ import annotations

import contextlib
import json
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "apps" / "web" / ".output" / "public"
SCREENSHOT = ROOT / "test-results" / "e2e-failure.png"


class StaticHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def log_message(self, format: str, *args: object) -> None:
        return

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code == 404 and (PUBLIC / "404.html").is_file():
            body = (PUBLIC / "404.html").read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().send_error(code, message, explain)


class StaticServer(ThreadingHTTPServer):
    """提高 Windows 下并发加载 Nuxt 分块时的连接队列容量。"""

    request_queue_size = 128
    daemon_threads = True


def open_page(page: Page, base_url: str, path: str) -> None:
    response = page.goto(f"{base_url}{path}")
    page.wait_for_load_state("networkidle")
    assert response is not None and response.ok, f"{path} 返回 {response.status if response else '无响应'}"
    assert page.locator("h1").count() == 1, f"{path} 应有且仅有一个 h1"


def stub_public_api(page: Page) -> None:
    """静态验收显式模拟 API 不可用，确认页面会保留离线快照。"""

    page.route(
        re.compile(
            r"^http://(?:localhost|127\.0\.0\.1):8000/api/public/(?:photos|stories|home-carousel)(?:/.*)?$"
        ),
        lambda route: route.fulfill(status=200, content_type="application/json", body="{}"),
    )
    page.route(
        re.compile(r"^http://(?:localhost|127\.0\.0\.1):8000/api/auth/session$"),
        lambda route: route.fulfill(status=204),
    )
    page.route(
        re.compile(r"^http://(?:localhost|127\.0\.0\.1):8000/api/public/tags$"),
        lambda route: route.fulfill(status=200, content_type="application/json", body="[]"),
    )
    page.route(
        re.compile(r"^http://(?:localhost|127\.0\.0\.1):8000/api/public/server-status$"),
        lambda route: route.fulfill(
            status=200, content_type="application/json",
            body='{"available":false,"players_available":false,"checked_at":null,'
                 '"minecraft_version":null,"fabric_version":null,"latency_ms":null,'
                 '"mspt":null,"online_players":null,"players":[]}',
        ),
    )


def main() -> int:
    if not PUBLIC.is_dir():
        print("静态产物不存在，请先运行 npm run generate:web")
        return 1

    server = StaticServer(("127.0.0.1", 0), StaticHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    errors: list[str] = []
    requests: list[str] = []
    page: Page | None = None

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            stub_public_api(page)
            page.on(
                "console",
                lambda message: errors.append(f"{page.url}: {message.text}")
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: errors.append(f"{page.url}: {error}"))
            page.on(
                "requestfailed",
                lambda request: errors.append(
                    f"{page.url}: 请求失败 {request.url} · {request.failure}"
                ),
            )
            page.on("request", lambda request: requests.append(request.url))

            for path in ("/", "/album", "/stories", "/players"):
                open_page(page, base_url, path)

            for path in ("/rules", "/history", "/facilities", "/violations", "/creations"):
                open_page(page, base_url, path)
                assert page.get_by_role("heading", name="暂无内容，敬请期待").count() == 1

            navigation = page.get_by_role("navigation", name="主导航", exact=True)
            for label, destination in [("服务器", "/history"), ("风貌", "/album"), ("个人", "/manage")]:
                entry = navigation.get_by_role("link", name=label, exact=True)
                assert entry.get_attribute("href") == destination
                entry.click()
                page.wait_for_url("**/manage/login*" if destination == "/manage" else f"**{destination}*")
            server_menu = navigation.get_by_role("link", name="服务器", exact=True)
            navigation.get_by_role("link", name="服务器", exact=True).hover()
            navigation.get_by_role("link", name="违规处理记录").hover()
            page.locator(".site-header .site-mark").hover()
            page.wait_for_function("document.querySelector('#nav-label-server').getAttribute('aria-expanded') === 'false'")
            server_menu.focus()
            page.keyboard.press("ArrowDown")
            assert navigation.get_by_role("link", name="违规处理记录").is_visible()
            page.keyboard.press("Escape")
            assert server_menu.get_attribute("aria-expanded") == "false"
            assert server_menu.evaluate("element => element === document.activeElement")
            navigation.get_by_role("link", name="风貌", exact=True).hover()
            navigation.get_by_role("link", name="作品集", exact=True).click()
            page.wait_for_url("**/stories*")
            assert navigation.get_by_role("link", name="风貌", exact=True).get_attribute("aria-expanded") == "false"
            navigation.get_by_role("link", name="个人", exact=True).hover()
            navigation.get_by_role("link", name="申请账号", exact=True).click()
            page.wait_for_url("**/manage/login?mode=register")
            assert page.get_by_label("Minecraft 名称", exact=True).is_visible()

            open_page(page, base_url, "/")
            assert page.locator(".server-feature-grid li").count() == 4
            assert page.get_by_role("heading", name=re.compile(r"轻规则，\s*长相处。")).count() == 1
            carousel = page.get_by_role("region", name="服务器代表性截图")
            carousel.get_by_role("button", name="下一张截图").click()
            assert carousel.locator(".server-carousel__count").inner_text().startswith("02")
            assert carousel.get_by_role("button", name="播放轮播").count() == 1
            initial_transfer_bytes = page.evaluate(
                "performance.getEntriesByType('resource')"
                ".reduce((total, entry) => total + entry.encodedBodySize, 0)"
            )
            assert initial_transfer_bytes <= 2 * 1024 * 1024, (
                f"首页初始资源超过 2 MiB：{initial_transfer_bytes} bytes"
            )
            page.reload()
            page.wait_for_load_state("networkidle")
            page.keyboard.press("Home")
            page.keyboard.press("Tab")
            assert page.locator(":focus").get_attribute("class") == "skip-link"

            open_page(page, base_url, "/album")
            page.get_by_role("button", name="夜景", exact=True).click()
            page.wait_for_url("**/album?tag=**")
            assert "tag=" in page.url
            page.reload()
            page.wait_for_load_state("networkidle")
            assert page.get_by_role("button", name="夜景", exact=True).get_attribute("aria-pressed") == "true"
            page.go_back()
            page.wait_for_load_state("networkidle")
            assert "tag=" not in page.url

            first_photo_button = page.locator(".justified-photo__media").first
            first_photo_button.focus()
            first_photo_button.click()
            assert page.locator("dialog[open]").count() == 1
            page.keyboard.press("Escape")
            assert page.locator("dialog[open]").count() == 0
            assert page.locator(":focus").evaluate(
                "element => element === document.querySelector('.justified-photo__media')"
            )

            open_page(page, base_url, "/photos/mid-autumn-fireworks-03")
            download = page.get_by_role("link", name="下载原图", exact=True)
            assert download.count() == 1
            assert download.get_attribute("href").startswith("/originals/")
            assert download.get_attribute("download") is not None

            open_page(page, base_url, "/players")
            assert page.get_by_text("玩家档案等待本人确认").count() == 1

            reduced = browser.new_page(reduced_motion="reduce")
            stub_public_api(reduced)
            open_page(reduced, base_url, "/")
            assert reduced.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto"
            reduced.close()

            mobile = browser.new_page(viewport={"width": 390, "height": 844})
            stub_public_api(mobile)
            for path in ("/", "/album", "/stories", "/players"):
                open_page(mobile, base_url, path)
                assert mobile.evaluate(
                    "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                ), f"{path} 在 390px 下出现横向溢出"
            mobile.goto(f"{base_url}/")
            mobile.wait_for_load_state("networkidle")
            mobile.get_by_role("button", name="导航", exact=True).click()
            mobile.get_by_role("button", name="服务器子菜单", exact=True).click()
            assert mobile.get_by_role("link", name="历史", exact=True).count() == 1
            mobile.get_by_role("link", name="历史", exact=True).click()
            mobile.wait_for_url("**/history*")
            assert mobile.get_by_role("button", name="导航", exact=True).get_attribute("aria-expanded") == "false"
            mobile.close()

            authenticated = browser.new_page(viewport={"width": 1440, "height": 960})
            stub_public_api(authenticated)
            session_requests = []
            logged_in = [True]

            def restore_session(route):
                session_requests.append(route.request.url)
                if not logged_in[0]:
                    route.fulfill(status=401, json={"detail": "请先登录"})
                    return
                route.fulfill(json={
                    "user": {
                        "id": "usr_test", "username": "test-user", "display_name": "测试用户",
                        "role": "user", "role_name": "普通用户", "status": "active",
                        "player_id": None, "permissions": [
                            "profile.manage.own", "photo.create", "photo.delete.own",
                            "story.delete.own",
                        ],
                    },
                    "csrf_token": "test", "expires_at": "2099-01-01T00:00:00Z",
                })

            authenticated.route("**/api/auth/session", restore_session)
            profile_state = {
                "name": "测试用户", "bio": "", "status": "private", "joined_at": None,
                "avatar_asset_id": None,
            }
            profile_saves = []
            fail_profile_save = [True]

            def profile_request(route):
                if route.request.method == "PUT":
                    profile_saves.append(route.request.post_data_json)
                    if fail_profile_save[0]:
                        fail_profile_save[0] = False
                        route.fulfill(status=503, json={"detail": "模拟暂时失败"})
                        return
                    profile_state.update(route.request.post_data_json)
                route.fulfill(json=profile_state)

            authenticated.route("**/api/manage/profile", profile_request)
            authenticated.route("**/api/manage/media", lambda route: route.fulfill(json=[]))
            def logout_session(route):
                logged_in[0] = False
                route.fulfill(status=204)

            authenticated.route("**/api/auth/logout", logout_session)
            open_page(authenticated, base_url, "/manage/profile")
            assert len(session_requests) == 1, "页头与个人页面应共享会话恢复请求"
            preview_file = next(PUBLIC.glob("media/**/w960.webp"))
            avatar_uploads = []
            avatar_media = {
                "id": "media-profile-avatar", "alt_text": "玩家头像", "processing_status": "ready",
                "variants": [{"name": "w480", "url": "/" + preview_file.relative_to(PUBLIC).as_posix()}],
            }

            def upload_profile_avatar(route):
                avatar_uploads.append(route.request.post_data_buffer)
                route.fulfill(json=avatar_media)

            authenticated.route("**/api/manage/media/avatar", upload_profile_avatar)
            authenticated.get_by_role("combobox", name=re.compile("^公开范围")).select_option("resident")
            authenticated.get_by_label("上传头像图片", exact=False).set_input_files(preview_file)
            assert authenticated.get_by_role("img", name="所选玩家头像预览").get_attribute("src").startswith("blob:")
            authenticated.get_by_role("button", name="保存玩家档案", exact=True).click()
            authenticated.get_by_text("头像已安全入库，但档案保存失败", exact=False).wait_for()
            authenticated.get_by_role("button", name="保存玩家档案", exact=True).click()
            authenticated.get_by_text("玩家档案已保存", exact=False).wait_for()
            assert len(avatar_uploads) == 1, "重试保存档案应复用已入库头像"
            assert profile_saves[-1]["avatar_asset_id"] == "media-profile-avatar"
            assert profile_saves[-1]["status"] == "resident"
            library_media = {
                "id": "media-preview", "alt_text": "媒体库预览", "captured_at": "2026-12-01T12:00:00+08:00",
                "focal_x": .2, "focal_y": .7, "width": 960, "height": 540, "processing_status": "ready",
                "variants": [{"name": "w960", "url": "/" + preview_file.relative_to(PUBLIC).as_posix(), "width": 960, "height": 540}],
            }
            uploaded_forms = []
            saved_photos = []

            def photo_request(route):
                if route.request.method == "POST":
                    saved_photos.append(route.request.post_data_json)
                    route.fulfill(json={**saved_photos[-1], "id": "photo-preview", "status": "draft", "author_user_id": "usr_test", "rejection_reason": None})
                else:
                    route.fulfill(json=[])

            def media_request(route):
                if route.request.method == "POST":
                    uploaded_forms.append(route.request.post_data_buffer)
                    route.fulfill(json={**library_media, "id": "media-uploaded", "focal_x": .8, "focal_y": .3})
                else:
                    route.fulfill(json=[library_media])

            authenticated.route("**/api/manage/photos", photo_request)
            authenticated.route("**/api/manage/media", media_request)
            authenticated.route("**/api/manage/tags", lambda route: route.fulfill(json=[]))
            open_page(authenticated, base_url, "/manage/photos")
            authenticated.get_by_label("或者使用媒体库中的图片", exact=False).select_option("media-preview")
            assert authenticated.locator("#photo-focal-x").is_disabled()
            assert authenticated.locator("#photo-focal-x").input_value() == "0.2"
            preview_image = authenticated.locator(".manage-photo-preview img")
            assert preview_image.evaluate("element => element.style.objectPosition") == "20% 70%"
            authenticated.locator('input[type="file"]').set_input_files(preview_file)
            authenticated.get_by_label("画面替代文本", exact=False).fill("上传预览测试")
            local_url = preview_image.get_attribute("src")
            assert local_url.startswith("blob:")
            authenticated.get_by_role("combobox", name=re.compile("^版式")).select_option("portrait")
            crop = authenticated.locator(".manage-photo-preview__crop")
            dimensions = crop.bounding_box()
            assert abs(dimensions["width"] / dimensions["height"] - .75) < .01
            for selector, value in [("#photo-focal-x", "0.8"), ("#photo-focal-y", "0.3")]:
                authenticated.locator(selector).fill(value)
            assert preview_image.evaluate("element => element.style.objectPosition") == "80% 30%"
            authenticated.get_by_role("button", name="上传并保存草稿", exact=True).click()
            authenticated.get_by_text("草稿已保存", exact=False).wait_for()
            assert saved_photos[-1]["display_variant"] == "portrait"
            assert b'name="focal_x"\r\n\r\n0.8' in uploaded_forms[-1]
            assert b'name="focal_y"\r\n\r\n0.3' in uploaded_forms[-1]
            assert authenticated.locator(".manage-photo-preview img").count() == 0
            assert authenticated.locator("#photo-focal-x").input_value() == "0.5"
            own_photo = {
                **saved_photos[-1], "id": "photo-preview", "status": "draft",
                "author_user_id": "usr_test", "rejection_reason": None,
            }
            authenticated.route(
                "**/api/manage/photos/photo-preview",
                lambda route: route.fulfill(json={**own_photo, "status": "deleted"}),
            )
            authenticated.once("dialog", lambda dialog: dialog.accept())
            authenticated.locator(".manage-records").get_by_role("button", name="删除", exact=True).click()
            authenticated.locator('.manage-records [data-status="deleted"]').wait_for()
            assert authenticated.locator(".manage-records").get_by_role("button", name="删除", exact=True).count() == 0
            assert authenticated.get_by_role("navigation", name="内容管理", exact=True).get_by_role("link", name="内容管理", exact=True).count() == 0

            own_story = {
                "id": "story-preview", "title": "本人作品集", "summary": "测试作品集",
                "cover_asset_id": "media-uploaded", "sections": [], "player_ids": [],
                "status": "draft", "author_user_id": "usr_test", "rejection_reason": None,
            }
            authenticated.route("**/api/manage/stories", lambda route: route.fulfill(json=[own_story]))
            authenticated.route(
                "**/api/manage/stories/story-preview",
                lambda route: route.fulfill(json={**own_story, "status": "deleted"}),
            )
            open_page(authenticated, base_url, "/manage/stories")
            authenticated.once("dialog", lambda dialog: dialog.accept())
            authenticated.locator(".manage-records").get_by_role("button", name="删除", exact=True).click()
            authenticated.locator('.manage-records [data-status="deleted"]').wait_for()
            authenticated.goto(f"{base_url}/manage/content")
            authenticated.wait_for_url(f"{base_url}/manage")
            authenticated.goto(f"{base_url}/manage/carousel")
            authenticated.wait_for_url(f"{base_url}/manage")
            authenticated.get_by_role("navigation", name="主导航", exact=True).get_by_role("link", name="个人", exact=True).hover()
            assert authenticated.get_by_role("link", name="我的资料", exact=True).is_visible()
            assert authenticated.get_by_role("link", name="编目室", exact=True).is_visible()
            authenticated.get_by_role("navigation", name="主导航", exact=True).get_by_role(
                "button", name="退出登录", exact=True,
            ).click()
            authenticated.wait_for_url("**/manage/login*")
            authenticated.get_by_role("navigation", name="主导航", exact=True).get_by_role("link", name="个人", exact=True).hover()
            assert authenticated.get_by_role("link", name="申请账号", exact=True).is_visible()
            authenticated.close()

            admin = browser.new_page(viewport={"width": 1440, "height": 960})
            stub_public_api(admin)
            admin.route("**/api/auth/session", lambda route: route.fulfill(json={
                "user": {
                    "id": "usr_admin", "username": "test-admin", "display_name": "管理员",
                    "role": "admin", "role_name": "管理员", "status": "active", "player_id": None,
                    "permissions": ["photo.create", "photo.update.own", "photo.delete.any", "story.delete.any", "home.carousel.manage"],
                }, "csrf_token": "test", "expires_at": "2099-01-01T00:00:00Z",
            }))
            admin_photo = {**own_photo, "id": "photo-admin", "title": "管理员本人照片", "author_user_id": "usr_admin"}
            admin.route("**/api/manage/photos", lambda route: route.fulfill(json=[admin_photo]))
            admin.route("**/api/manage/media", lambda route: route.fulfill(json=[]))
            admin.route("**/api/manage/tags", lambda route: route.fulfill(json=[]))
            admin.route("**/api/admin/photos", lambda route: route.fulfill(json=[admin_photo, own_photo]))
            admin.route("**/api/admin/stories", lambda route: route.fulfill(json=[own_story]))
            open_page(admin, base_url, "/manage/photos")
            assert admin.locator(".manage-records article").count() == 1
            admin.get_by_role("navigation", name="内容管理", exact=True).get_by_role("link", name="内容管理", exact=True).click()
            admin.wait_for_url("**/manage/content")
            records = admin.get_by_role("region", name="全站内容记录")
            records.get_by_role("heading", name=own_photo["title"], exact=True).wait_for()
            assert records.locator("article").count() == 2
            assert records.get_by_role("button", name="编辑", exact=True).count() == 0
            admin.route("**/api/manage/photos/photo-preview", lambda route: route.fulfill(json={**own_photo, "status": "deleted"}))
            target = records.locator("article").filter(has=admin.get_by_role("heading", name=own_photo["title"], exact=True))
            admin.once("dialog", lambda dialog: dialog.accept())
            target.get_by_role("button", name="删除", exact=True).click()
            target.locator('[data-status="deleted"]').wait_for()
            admin.get_by_role("combobox").select_option("stories")
            records.get_by_role("heading", name=own_story["title"], exact=True).wait_for()
            assert records.get_by_role("button", name="删除", exact=True).count() == 1
            assert records.get_by_role("button", name="编辑", exact=True).count() == 0

            source_content = json.loads((ROOT / "apps/web/app/generated/content.json").read_text(encoding="utf-8"))
            source_assets = json.loads((ROOT / "apps/web/app/generated/media-assets.json").read_text(encoding="utf-8"))
            source_photo = source_content["photos"][0]
            source_asset = next(asset for asset in source_assets if asset["id"] == source_photo["assetId"])
            carousel_entries = [{
                "photo": {**source_photo, "id": f"photo-carousel-{index}", "title": f"轮播候选 {index}", "status": "published"},
                "asset": source_asset,
            } for index in range(1, 7)]
            carousel_by_id = {entry["photo"]["id"]: entry for entry in carousel_entries}
            carousel_settings = {"mode": "auto", "photo_ids": [], "selections": []}
            carousel_saves = []

            def carousel_request(route):
                if route.request.method == "PUT":
                    payload = route.request.post_data_json
                    carousel_saves.append(payload)
                    carousel_settings.update(payload)
                    carousel_settings["selections"] = [{
                        "photo_id": photo_id, "title": carousel_by_id[photo_id]["photo"]["title"], "available": True,
                    } for photo_id in payload["photo_ids"]]
                route.fulfill(json=carousel_settings)

            def public_carousel_request(route):
                items = carousel_entries[:5] if carousel_settings["mode"] == "auto" else [
                    carousel_by_id[photo_id] for photo_id in carousel_settings["photo_ids"]
                ]
                route.fulfill(json={"mode": carousel_settings["mode"], "items": items})

            admin.route("**/api/admin/home-carousel", carousel_request)
            admin.route("**/api/public/photos", lambda route: route.fulfill(json=carousel_entries))
            admin.route("**/api/public/home-carousel", public_carousel_request)
            open_page(admin, base_url, "/manage/carousel")
            admin.get_by_role("combobox", name=re.compile("^选图方式")).select_option("manual")
            for index in range(1, 6):
                admin.get_by_role("button", name=f"添加 轮播候选 {index}", exact=True).click()
            assert admin.get_by_role("button", name="添加 轮播候选 6", exact=True).is_disabled()
            admin.get_by_role("button", name="上移 轮播候选 2", exact=True).click()
            for index in range(3, 6):
                admin.get_by_role("button", name=f"移除 轮播候选 {index}", exact=True).click()
            admin.get_by_role("button", name="保存轮播设置", exact=True).click()
            admin.get_by_text("轮播设置已保存", exact=False).wait_for()
            assert carousel_saves[-1] == {"mode": "manual", "photo_ids": ["photo-carousel-2", "photo-carousel-1"]}
            admin.locator(".manage-sheet").screenshot(path=str(ROOT / "test-results/home-carousel-management.png"))
            admin.set_viewport_size({"width": 390, "height": 844})
            assert admin.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            admin.set_viewport_size({"width": 1440, "height": 960})
            open_page(admin, base_url, "/")
            live_carousel = admin.get_by_role("region", name="服务器代表性截图")
            live_carousel.get_by_role("link", name="查看照片：轮播候选 2", exact=True).wait_for()
            assert live_carousel.get_by_role("button", name=re.compile("^第 .* 张截图$")).count() == 2
            live_carousel.get_by_role("button", name="下一张截图", exact=True).click()
            live_carousel.get_by_role("link", name="查看照片：轮播候选 1", exact=True).wait_for()
            live_carousel.locator('img[data-photo-id="photo-carousel-1"]').dispatch_event("error")
            live_carousel.get_by_role("link", name="查看照片：轮播候选 2", exact=True).wait_for()
            live_carousel.locator('img[data-photo-id="photo-carousel-2"]').dispatch_event("error")
            live_carousel.locator("img[data-photo-id]").wait_for(state="detached")
            admin.route("**/api/public/home-carousel", lambda route: route.fulfill(json={"mode": "manual", "items": []}))
            open_page(admin, base_url, "/")
            assert live_carousel.get_by_role("link", name=re.compile("^查看照片：")).count() == 0
            assert live_carousel.get_by_role("img").count() == 1
            admin.close()

            avatars = browser.new_page(viewport={"width": 1440, "height": 960})
            stub_public_api(avatars)
            avatar_requests = []
            avatars.on("request", lambda request: avatar_requests.append(request.url))
            avatar_names = ["UploadOk", "OnlineOk", "LittleOk", "LetterOnly"]
            uploaded_urls = {name: f"/media/avatar-{name}.webp" for name in avatar_names}
            online_urls = {name: f"https://mc-heads.net/avatar/{name}/64" for name in avatar_names}
            avatars.route("**/api/public/server-status", lambda route: route.fulfill(json={
                "available": True, "players_available": True, "checked_at": None,
                "minecraft_version": None, "fabric_version": None, "latency_ms": 10,
                "mspt": 12, "online_players": 4, "players": avatar_names,
                "player_avatars": online_urls, "player_uploaded_avatars": uploaded_urls,
            }))
            image_bytes = preview_file.read_bytes()
            avatars.route("**/media/avatar-*.webp", lambda route: route.fulfill(
                content_type="image/webp", body=image_bytes if "UploadOk" in route.request.url else b"invalid-image",
            ))
            avatars.route("https://mc-heads.net/avatar/**", lambda route: route.fulfill(
                content_type="image/webp", body=image_bytes if "OnlineOk" in route.request.url else b"invalid-image",
            ))
            avatars.route("https://littleskin.cn/avatar/player/**", lambda route: route.fulfill(
                content_type="image/webp", body=image_bytes if "LittleOk" in route.request.url else b"invalid-image",
            ))
            open_page(avatars, base_url, "/")
            avatars.locator("#home-players-title").scroll_into_view_if_needed()
            for name, source in [
                ("UploadOk", uploaded_urls["UploadOk"]),
                ("OnlineOk", online_urls["OnlineOk"]),
                ("LittleOk", "https://littleskin.cn/avatar/player/LittleOk?size=64"),
            ]:
                card = avatars.locator(".server-player-grid li").filter(has=avatars.get_by_role("heading", name=name, exact=True))
                card.locator(f'img[src="{source}"]').wait_for()
            letter = avatars.locator(".server-player-grid li").filter(has=avatars.get_by_role("heading", name="LetterOnly", exact=True))
            letter.locator(".server-player-avatar").get_by_text("L", exact=True).wait_for()
            assert not any("mc-heads.net/avatar/UploadOk/" in url for url in avatar_requests)
            assert not any("littleskin.cn/avatar/player/OnlineOk" in url for url in avatar_requests)
            avatars.close()

            assert not errors, f"浏览器控制台错误：{errors}"
            assert not any("originals" in request or "yang/files" in request for request in requests)
            assert not any(
                request.lower().endswith((".png", ".jpg", ".jpeg"))
                and not request.endswith("/compliance/public-security.png")
                for request in requests
            )

            response = page.goto(f"{base_url}/missing-archive")
            page.wait_for_load_state("networkidle")
            assert response is not None and response.status == 404
            assert page.get_by_text("这位迷路的玩家没有找到档案").count() == 1
            browser.close()
    except Exception:
        SCREENSHOT.parent.mkdir(parents=True, exist_ok=True)
        if page is not None:
            with contextlib.suppress(Exception):
                page.screenshot(path=str(SCREENSHOT), full_page=True)
        raise
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    print("静态站浏览器验收通过：核心路径、键盘、移动端、减少动效与媒体请求边界均符合预期。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
