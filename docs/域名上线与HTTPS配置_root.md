# McAlbum：域名上线与 HTTPS 配置（root 用户）

适用于已按照 [部署说明_root](部署说明_root.md) 完成 Ubuntu 24.04 部署、数据迁移和公网 IP 验收，现在准备通过已备案域名上线的服务器。

本文以 `/root/McAlbum` 为项目路径、`https://vanilla-survival.cn` 为正式访问地址，只配置根域名。所有 Bash 命令在服务器的 root SSH 终端执行；标为 PowerShell 的命令在自己的 Windows 电脑执行。

逐步执行，某一步失败就先排查。不要重新初始化数据库、创建同名管理员或生成新的数据库密码。迁移恢复和首次安装不在本文范围内。

## 0. 确认前提和变量

- 域名 A 记录已经指向当前服务器独立公网 IPv4。
- 未配置 IPv6 服务时，不应保留指向错误服务器的 AAAA 记录。
- 数据库、原图和变体均已恢复，当前数据已有备份。
- 若更换云厂商，确认新厂商的接入备案或域名接入审核要求。

```bash
whoami
cd /root/McAlbum
export PROJECT_ROOT="$(pwd -P)"
export MCALBUM_SERVER_NAME='vanilla-survival.cn'
export MCALBUM_PUBLIC_ORIGIN="https://${MCALBUM_SERVER_NAME}"
test -f "$PROJECT_ROOT/package.json"
test -f /etc/mcalbum/api.env
```

`whoami` 应输出 `root`，两条 `test` 应成功。重新登录 SSH 后，先进入项目目录，再重新设置上述变量。

## 1. 启动并检查本机服务

```bash
systemctl daemon-reload
systemctl enable --now mysql mcalbum-api nginx
systemctl restart mcalbum-api
systemctl is-active mysql mcalbum-api nginx
```

预期三个 `active`。健康检查允许启动后短暂重试：

```bash
curl --fail --silent --show-error \
  --retry 10 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/api/health
```

应返回健康检查 JSON。如果最终仍失败，查看原因，不要继续申请证书：

```bash
journalctl -u mcalbum-api -n 80 --no-pager
```

## 2. 设置 Nginx 的域名

本节用于尚未配置 HTTPS 的既有 HTTP 站点。先备份配置，不要从模板覆盖已由 Certbot 修改过的 HTTPS 配置：

```bash
cp -a /etc/nginx/sites-available/mcalbum \
  "/etc/nginx/sites-available/mcalbum.bak.$(date +%Y%m%d-%H%M%S)"
sed -i "s|server_name .*;|server_name ${MCALBUM_SERVER_NAME};|" \
  /etc/nginx/sites-available/mcalbum
nginx -t
```

仅在输出 `syntax is ok` 和 `test is successful` 后重载：

```bash
systemctl reload nginx
```

使用 Host 请求头在服务器本机验证：

```bash
curl --fail --silent --show-error -I \
  -H "Host: ${MCALBUM_SERVER_NAME}" http://127.0.0.1/
curl --fail --silent --show-error \
  -H "Host: ${MCALBUM_SERVER_NAME}" http://127.0.0.1/api/public/photos
```

首页应为 `200 OK`，照片接口应返回 JSON；已有公开照片时，结果应与迁移数据相符。健康检查只验证应用运行，照片接口还能验证数据库访问。

首页若返回 500，先执行 `tail -n 50 /var/log/nginx/error.log`。出现 `Permission denied` 或 `/200.html` 回退循环时，检查生成文件和第 6 节权限。

## 3. 开放并验证公网 HTTP

云控制台安全组放行入站 TCP 80 和 443，保留实际 SSH 端口。独立公网 IP 无需 NAT 映射；FastAPI 8000 和 MySQL 3306 保持本机监听。

```bash
ufw status
ss -lntp
```

仅当 UFW 显示 `active` 时执行：

```bash
ufw allow 80/tcp
ufw allow 443/tcp
```

显示 `inactive` 时无需为本文启用 UFW。当前应有 Nginx 监听 80；443 监听将在证书配置成功后出现。

在 Windows PowerShell 执行：

```powershell
Resolve-DnsName vanilla-survival.cn -Type A
Test-NetConnection vanilla-survival.cn -Port 80
curl.exe --noproxy "*" -I http://vanilla-survival.cn/
```

确认域名解析为当前公网 IP、`TcpTestSucceeded` 为 `True`、首页返回 200。Windows 上使用 `curl.exe`，避免 `curl` 被解释成 PowerShell 的 `Invoke-WebRequest`。

若本机正常而公网超时，检查安全组、防火墙和解析；若出现云厂商拦截提示页，联系厂商确认域名接入要求。

## 4. 申请 HTTPS 证书

确认公网 HTTP 可访问后，在服务器执行：

```bash
apt update
apt install -y certbot python3-certbot-nginx
certbot --nginx -d vanilla-survival.cn --redirect
```

按提示填写邮箱并接受协议。Certbot 会申请证书、调整 Nginx 配置并设置 HTTP 跳转 HTTPS。这里只申请根域名，不要求 `www` 解析可用。

```bash
nginx -t
curl --fail --show-error -I https://vanilla-survival.cn/
certbot renew --dry-run
systemctl list-timers --all | grep certbot
```

确认 HTTPS 返回 200，续期演练成功且存在自动续期定时器。验证失败时检查 DNS、80 端口、AAAA 记录和云平台接入限制；不要跳过证书校验来验收。

## 5. 同步 API 来源和前端快照

### 5.1 修改 API 配置

编辑文件，保留数据库连接、媒体路径等其他配置：

```bash
nano /etc/mcalbum/api.env
```

将以下三项修改为正式来源，不要在地址末尾加 `/`：

```dotenv
MCALBUM_CORS_ORIGINS='["https://vanilla-survival.cn"]'
MCALBUM_TRUSTED_ORIGINS='["https://vanilla-survival.cn"]'
MCALBUM_COOKIE_SECURE=true
```

加载配置：

```bash
cd "$PROJECT_ROOT"
source apps/api/.venv/bin/activate
set -a
source /etc/mcalbum/api.env
set +a
```

### 5.2 导出迁移后数据库的公开快照

此操作会更新 `content/media-assets`、`content/photos`、`content/stories` 下的构建快照。先确认连接的是正确的迁移数据库，数据库与媒体均已恢复；不要把服务器快照作为代码改动提交。

整块执行：

```bash
python - <<'PY'
from app.core.database import SessionLocal
from app.services.publication import PublicationService

with SessionLocal() as db:
    print(PublicationService(db).export_published())
PY
```

### 5.3 重新生成前端

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
nvm use
export NUXT_PUBLIC_SITE_URL="$MCALBUM_PUBLIC_ORIGIN"
export NUXT_PUBLIC_API_BASE='/api'
npm run validate:content:release
npm run generate:web
```

只有以上命令全部成功，才继续逐条执行：

```bash
rm -f "$PROJECT_ROOT/apps/web/.output/public/media/.gitkeep"
npm run validate:static
python scripts/validate_static_output.py --release
npm run snapshot:release
```

任何一步失败都停止，不能以“发布清单已生成”代替构建和校验成功。正式发布前，还需在开发机或 CI 使用正式站点地址通过 `npm run check:release`；归档发布清单和原图备份。

## 6. 重新授权并使配置生效

构建会替换 `.output`，必须重新授予 Nginx 权限。尤其不能漏掉 `/root` 的穿越权限：

```bash
setfacl -m u:www-data:x \
  /root \
  "$PROJECT_ROOT" \
  "$PROJECT_ROOT/apps" \
  "$PROJECT_ROOT/apps/web" \
  "$PROJECT_ROOT/apps/web/.output" \
  "$PROJECT_ROOT/storage"
setfacl -R -m u:www-data:rX \
  "$PROJECT_ROOT/apps/web/.output/public" \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants"
setfacl -R -d -m u:www-data:rX \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants"
```

不对临时目录、隔离目录或整个 root 家目录递归授权。

```bash
runuser -u www-data -- test -r "$PROJECT_ROOT/apps/web/.output/public/index.html" && echo '首页可读'
runuser -u www-data -- test -r "$PROJECT_ROOT/apps/web/.output/public/200.html" && echo '回退页面可读'
systemctl restart mcalbum-api
nginx -t
```

Nginx 检查成功后执行：

```bash
systemctl reload nginx
```

以后修改 `/etc/mcalbum/api.env` 需要重启 API；修改 Nginx 配置需要先 `nginx -t` 再重载。

## 7. 从外部完成验收

在 Windows PowerShell 执行：

```powershell
Test-NetConnection vanilla-survival.cn -Port 443
curl.exe --noproxy "*" -I http://vanilla-survival.cn/
curl.exe --noproxy "*" -I https://vanilla-survival.cn/
curl.exe --noproxy "*" https://vanilla-survival.cn/api/health
curl.exe --noproxy "*" https://vanilla-survival.cn/api/public/photos
```

预期 443 连通，HTTP 跳转到 HTTPS，HTTPS 首页返回 200，两个 API 返回正常 JSON。

用浏览器打开 `https://vanilla-survival.cn/`，逐项确认：

- 首页、相册、历史和玩家页面正常。
- 照片和原图下载可用，动态详情页直接刷新正常。
- 管理员可登录，刷新后会话正常。
- 测试上传和发布后，公开页面能读取新内容。

如果页面正常但登录失败，优先检查来源地址、Cookie 的 Secure 配置和浏览器是否确实使用 HTTPS。

## 附录：忘记管理员密码

部署说明中的 `admin` 是示例用户名，不保证与你迁移的数据库一致。项目通过隐藏输入创建管理员，数据库只保存 Argon2id 哈希，不能从哈希还原原密码。应用没有预设的通用管理员密码；SSH root 密码、MySQL 密码与网站密码是不同凭据。

当前 CLI 只有 `create-admin` 等命令，没有现成的 `reset-password` 子命令。不要重复创建同名管理员。以下应急操作仅在服务器 root 交互式 SSH 终端执行，先备份数据库，并确认加载了正确的 `/etc/mcalbum/api.env`。

### A. 加载生产配置，查询管理员用户名

```bash
cd /root/McAlbum
source apps/api/.venv/bin/activate
set -a
source /etc/mcalbum/api.env
set +a
```

整块执行，只输出管理员的用户名、显示名和状态，不输出密码哈希：

```bash
python - <<'PY'
from sqlalchemy import select
from app.core.database import SessionLocal
from app.models import Role, User

with SessionLocal() as db:
    admins = db.scalars(
        select(User).join(Role, User.role_id == Role.id)
        .where(Role.code == "admin").order_by(User.username)
    ).all()
    for user in admins:
        print(user.username, user.display_name, user.status)
    if not admins:
        print("未找到管理员，请先核对当前数据库和迁移是否完整。")
PY
```

### B. 为现有管理员设置新密码

将 `admin` 替换为上一步查询到的实际用户名。此变量只保存用户名，不保存密码：

```bash
export MCALBUM_RESET_ADMIN='admin'
```

下面整块执行，按提示输入两次新密码，输入不会显示。代码只处理状态为 `active` 的现有管理员；保留角色、内容归属和其他资料，撤销旧会话并记录应急重置审计：

```bash
python - <<'PY'
import getpass
import os
import warnings

from app.core.database import SessionLocal
from app.core.security import hash_password, utc_now
from app.repositories.users import UserRepository
from app.services.auth import AuthService

# 禁止隐藏输入失败后回退为明文输入。
warnings.simplefilter("error", getpass.GetPassWarning)
username = os.environ["MCALBUM_RESET_ADMIN"].strip().lower()
with SessionLocal() as db:
    repo = UserRepository(db)
    user = repo.by_username(username)
    if user is None or repo.role(user).code != "admin":
        raise SystemExit("账号不存在或不是管理员，未修改。")
    if user.status != "active":
        raise SystemExit("账号未启用，请先核对状态，未修改。")
    password = getpass.getpass("新密码（至少 12 位，包含字母和数字）：")
    confirmation = getpass.getpass("再次输入新密码：")
    if (
        password != confirmation
        or len(password) < 12
        or not any(c.isalpha() for c in password)
        or not any(c.isdigit() for c in password)
    ):
        raise SystemExit("密码不一致或不符合要求，未修改。")
    user.password_hash = hash_password(password)
    user.updated_at = utc_now()
    service = AuthService(db)
    service.revoke_sessions(user.id)
    service.audit(
        user.id, "user.password.reset", "user", user.id,
        {"method": "root_ssh_recovery"},
    )
    db.commit()
print("密码已重设，旧会话已撤销，请通过 HTTPS 重新登录。")
PY
```

```bash
unset MCALBUM_RESET_ADMIN
```

密码修改直接写入数据库，不需要重建前端或重启服务。请将新密码保存到密码管理器，不要写进部署文档、Shell 命令参数或 Git。
