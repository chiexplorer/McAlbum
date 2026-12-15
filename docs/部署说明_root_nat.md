# McAlbum：root 用户与 NAT 端口部署

适用于 Ubuntu 24.04、使用 root 部署、云平台提供共享公网入口和 NAT 端口映射的单机服务器。本文从已完成 [常规部署说明](部署说明.md) 第 4 节（Node.js、Python、npm 依赖安装完毕）继续；数据库、FastAPI 和 Nginx 仍需配置。

本文采用 **公网 `域名或IP:公网端口` → 本机 TCP `80`** 的映射。公网端口只在第 0 节填写一次，后续命令引用 `MCALBUM_PUBLIC_PORT`。Nginx 仍监听本机 `80`，FastAPI 只监听 `127.0.0.1:8000`，MySQL 只供本机连接。整个临时流程使用 HTTP，仅用于验证网页和只读 API；真实账号登录、注册和投稿应等 HTTPS 配置完成后再使用。

> 以下命令均在服务器的 root Bash 中运行。`<<EOF`、`<<SQL`、`<<'PY'` 代码块需要整块粘贴，结束标记独占一行。每步失败就停止排查，不要继续生成发布清单或启动服务。

## 0. 确认路径和公网入口

项目若不在 `/root/McAlbum`，先进入实际项目根目录：

```bash
whoami
cd /root/McAlbum
export PROJECT_ROOT="$(pwd -P)"
test -f "$PROJECT_ROOT/package.json"
test -f "$PROJECT_ROOT/apps/api/pyproject.toml"
printf '项目根目录：%s\n' "$PROJECT_ROOT"
```

确认 `whoami` 为 `root`，两条 `test` 均正常退出。重新登录 SSH 后，需重设本节的变量。不要把云服务器的**出口 IP** 当成 NAT 的**公网入口 IP**：服务器上 `curl -4 https://ifconfig.me` 只能用于查询出口地址，入站地址和分配端口以云平台控制台为准。

### 选择域名或 IP

如果云平台给出了可访问的公网域名和映射端口，优先用该地址测试。若要使用 IP，也必须是控制台注明的公网入口 IP；共享入口可能依赖域名识别请求，不能只凭 DNS 解析结果判断 `IP:端口` 一定可用。自己的域名需要按云平台说明解析到其入口，境内服务还可能受备案和白名单限制。

以下两组只选一组，填入控制台的**实际**域名或 IP。公网地址不带 `http://`、路径或末尾斜杠：

```bash
# 方案 A：云平台提供的域名
export MCALBUM_PUBLIC_HOST='替换为云平台提供的域名'
```

```bash
# 方案 B：云平台明确提供的公网入口 IP
export MCALBUM_PUBLIC_HOST='替换为公网入口IP'
```

再将公网端口填写一次，并检查它是有效的 TCP 端口：

```bash
export MCALBUM_PUBLIC_PORT='替换为云平台分配的公网端口'
[[ "$MCALBUM_PUBLIC_PORT" =~ ^[0-9]+$ ]]
(( 10#$MCALBUM_PUBLIC_PORT >= 1 && 10#$MCALBUM_PUBLIC_PORT <= 65535 ))
```

检查无报错后生成完整访问地址：

```bash
export MCALBUM_PUBLIC_ORIGIN="http://${MCALBUM_PUBLIC_HOST}:${MCALBUM_PUBLIC_PORT}"
printf '临时访问地址：%s\n' "$MCALBUM_PUBLIC_ORIGIN"
```

`MCALBUM_PUBLIC_ORIGIN` 必须是浏览器实际输入的完整来源，包括公网端口。Nginx 的内网监听端口 `80` 不写入这个地址。若云平台另外提供了 HTTPS 反向代理和域名，应以用户实际访问的 HTTPS 来源重新规划配置，不直接套用下文的 HTTP 设置。

## 5. 准备媒体目录

项目和媒体由 root 管理；Nginx 工作进程是 `www-data`，第 10 节单独授予公开文件的读取权限。

```bash
install -d -o root -g www-data -m 0750 \
  "$PROJECT_ROOT/storage" \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants" \
  "$PROJECT_ROOT/storage/temporary" \
  "$PROJECT_ROOT/storage/quarantine"
```

`originals` 是公开可下载原图，`variants` 是网页图片；`temporary` 和 `quarantine` 不对外映射。如果已有站点或已有媒体文件，不要借此覆盖或清空存储目录。

## 6. 配置 MySQL 与 API

### 6.1 首次创建数据库账号

仅在全新数据库部署时执行。已有数据库和应用账号时，先检查现有配置，不要重新生成密码：

```bash
export MCALBUM_DB_PASSWORD="$(openssl rand -hex 24)"
test "${#MCALBUM_DB_PASSWORD}" -eq 48
```

整块执行 SQL：

```bash
mysql <<SQL
CREATE DATABASE IF NOT EXISTS mcalbum
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER IF NOT EXISTS 'mcalbum'@'127.0.0.1'
  IDENTIFIED BY '${MCALBUM_DB_PASSWORD}';
ALTER USER 'mcalbum'@'127.0.0.1'
  IDENTIFIED BY '${MCALBUM_DB_PASSWORD}';
GRANT ALL PRIVILEGES ON mcalbum.* TO 'mcalbum'@'127.0.0.1';
SQL
```

若 root Shell 中的 `mysql` 无法登录，先检查 MySQL 管理员认证，而不要改用应用账号建库。数据库 URL 继续连接本机 `127.0.0.1:3306`，无需将 MySQL 的 `3306` 映射到公网。

### 6.2 写入应用环境文件

root 运行的服务可读取仅 root 可见的配置。写入前先确认 `PROJECT_ROOT`、公网地址和刚生成的数据库密码仍在当前 Shell 中：

```bash
test -n "$PROJECT_ROOT"
test -n "$MCALBUM_PUBLIC_ORIGIN"
test "${#MCALBUM_DB_PASSWORD}" -eq 48
install -d -o root -g root -m 0700 /etc/mcalbum
```

将临时来源写入 API 配置；整块执行，输出会被丢弃以免打印密码：

```bash
tee /etc/mcalbum/api.env > /dev/null <<EOF
MCALBUM_DATABASE_URL=mysql+pymysql://mcalbum:${MCALBUM_DB_PASSWORD}@127.0.0.1:3306/mcalbum?charset=utf8mb4
MCALBUM_MEDIA_ROOT=${PROJECT_ROOT}/storage
MCALBUM_CORS_ORIGINS='["${MCALBUM_PUBLIC_ORIGIN}"]'
MCALBUM_TRUSTED_ORIGINS='["${MCALBUM_PUBLIC_ORIGIN}"]'
MCALBUM_COOKIE_SECURE=false
MCALBUM_ENABLE_BUILD_TRIGGER=false
EOF
```

```bash
chown root:root /etc/mcalbum/api.env
chmod 0600 /etc/mcalbum/api.env
unset MCALBUM_DB_PASSWORD
```

配置文件不会自动被普通 Shell 加载，管理命令之前需执行：

```bash
source "$PROJECT_ROOT/apps/api/.venv/bin/activate"
set -a
source /etc/mcalbum/api.env
set +a
```

验证数据库 URL 可用，不回显密码：

```bash
python - <<'PY'
import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ['MCALBUM_DATABASE_URL'])
with engine.connect() as connection:
    print(connection.execute(text('SELECT VERSION()')).scalar())
PY
```

预期输出 MySQL 版本号。应用的数据库账号仍为 `mcalbum`，不要使用 MySQL 管理员账号作为应用连接账号。

## 7. 初始化数据库和管理员

保持第 6 节的虚拟环境和配置已加载：

```bash
cd "$PROJECT_ROOT/apps/api"
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
```

仅在尚无管理员的全新站点创建首个管理员，按提示输入密码：

```bash
python -m app.cli create-admin \
  --username admin \
  --display-name 管理员
```

新站点不执行 `import-content`。如果计划恢复已有数据，应先按备份恢复流程处理数据库、媒体和账号，再构建网站；不要将本节当作恢复步骤。

## 8. 生成静态前端

### 8.1 导出公开快照

仓库的示例照片可能没有对应媒体。全新数据库应先将数据库公开内容投影到静态内容源。**此操作会替换或删除 `content/media-assets`、`content/photos`、`content/stories` 中旧的动态快照 JSON**；已有数据先备份。

```bash
cd "$PROJECT_ROOT"
source apps/api/.venv/bin/activate
set -a
source /etc/mcalbum/api.env
set +a
```

```bash
python - <<'PY'
from app.core.database import SessionLocal
from app.services.publication import PublicationService

with SessionLocal() as db:
    print(PublicationService(db).export_published())
PY
```

### 8.2 按公网来源构建

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
cd "$PROJECT_ROOT"
nvm use
export NUXT_PUBLIC_SITE_URL="$MCALBUM_PUBLIC_ORIGIN"
export NUXT_PUBLIC_API_BASE='/api'
npm run validate:content:release
npm run generate:web
```

只有 `generate:web` 成功结束，才运行后续校验和发布清单：

```bash
rm -f "$PROJECT_ROOT/apps/web/.output/public/media/.gitkeep"
npm run validate:static
python scripts/validate_static_output.py --release
npm run snapshot:release
ls -l apps/web/.output/public/index.html
ls -l apps/web/.output/release-manifest.json
```

如果出现 `EACCES`，检查 `storage/variants` 和项目父目录的权限；不要在构建失败后继续使用可能不完整的 `.output` 或发布清单。正式发布仍需在开发机或 CI 设置正式站点 URL，运行 `npm run check:release`。

## 9. 配置 FastAPI systemd 服务

整块执行下面的命令。该方案按当前 root 部署方式运行 API；Nginx 仍由 `www-data` 工作进程提供静态文件：

```bash
tee /etc/systemd/system/mcalbum-api.service > /dev/null <<EOF
[Unit]
Description=McAlbum FastAPI
After=network-online.target mysql.service
Wants=network-online.target
Requires=mysql.service

[Service]
Type=simple
User=root
Group=www-data
WorkingDirectory=${PROJECT_ROOT}/apps/api
EnvironmentFile=/etc/mcalbum/api.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=${PROJECT_ROOT}/apps/api/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=3
TimeoutStopSec=20
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=${PROJECT_ROOT}/storage

[Install]
WantedBy=multi-user.target
EOF
```

```bash
systemctl daemon-reload
systemctl enable --now mcalbum-api
systemctl is-active mcalbum-api
curl --fail --silent --show-error http://127.0.0.1:8000/api/health
```

预期状态为 `active`，API 返回健康检查 JSON。修改 `/etc/mcalbum/api.env` 后需 `systemctl restart mcalbum-api`。root 运行网络服务权限较高，稳定上线后建议迁移到专用非 root 服务账号；本文保持与你当前部署方式一致。

## 10. 配置 Nginx

### 10.1 准备站点

仓库模板中的域名、`/srv/mcalbum` 是其他部署场景的值。复制后将路径替换为当前项目，并将此独立站点设为本机 `80` 的默认站点。**公网端口不写入 `listen` 或 `server_name`**。下面的配置会覆盖同名站点文件；已有配置先自行备份。

```bash
cp "$PROJECT_ROOT/deploy/nginx/mcalbum.conf.example" \
  /etc/nginx/sites-available/mcalbum
sed -i "s|/srv/mcalbum|${PROJECT_ROOT}|g" \
  /etc/nginx/sites-available/mcalbum
sed -i 's|listen 80;|listen 80 default_server;|' \
  /etc/nginx/sites-available/mcalbum
sed -i 's|server_name .*;|server_name _;|' \
  /etc/nginx/sites-available/mcalbum
sed -i '/server_name/a\    client_max_body_size 52m;' \
  /etc/nginx/sites-available/mcalbum
```

`server_name _;` 在此是占位名称；真正接收未匹配 Host 请求的是 `default_server`。模板还会把 `/media/`、`/originals/` 映射到项目持久化目录，并代理 `/api/` 到本机 FastAPI。

### 10.2 授予 Nginx 读取权限

项目在 `/root` 下时，`www-data` 默认无法穿过 `/root`。仅授予访问公开文件所需的权限：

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

若项目不在 `/root/McAlbum`，先用 `namei -l "$PROJECT_ROOT/apps/web/.output/public/index.html"` 检查实际路径，给其他受限父目录授予 `www-data` 的 `x` 权限。每次重新生成 `.output` 后重新执行本节授权。

### 10.3 启用站点

这台机器仅部署 McAlbum 时，停用 Nginx 默认欢迎页：

```bash
ln -sfn /etc/nginx/sites-available/mcalbum \
  /etc/nginx/sites-enabled/mcalbum
rm -f /etc/nginx/sites-enabled/default
nginx -t
```

确认输出 `syntax is ok` 和 `test is successful`，再执行：

```bash
systemctl enable --now nginx
systemctl reload nginx
```

如有其他站点占用 `default_server`，`nginx -t` 会报冲突；应先检查 `/etc/nginx/sites-enabled/`，不要盲目删除其他站点配置。

## 11. 配置 NAT 并验收

### 11.1 服务器本机检查

```bash
systemctl is-active mysql mcalbum-api nginx
ss -lntp | grep -E ':(80|8000|3306)\b'
curl --fail --silent --show-error --head http://127.0.0.1/
curl --fail --silent --show-error http://127.0.0.1/api/health
curl --fail --silent --show-error http://127.0.0.1/api/public/photos
```

预期三个服务为 `active`，首页和 API 返回 `200`；新站点照片列表可以是 `[]`。Nginx 监听本机 `80`，FastAPI 的 `8000` 和 MySQL 的 `3306` 应只监听本机地址。若 3306 已对公网监听，应另外收紧 MySQL 配置和云平台入站规则。

### 11.2 云平台 NAT 和防火墙

在云平台控制台确认映射：

```text
公网入口：云平台分配的域名或 IP，TCP ${MCALBUM_PUBLIC_PORT}
映射目标：当前服务器的内网 IP，TCP 80
```

上方是映射关系示意，`${MCALBUM_PUBLIC_PORT}` 表示第 0 节填写的值，不是在云控制台输入的字面文本。内网 IP 以控制台实际值为准。云平台防火墙放行**公网入口端口**；如果平台另有服务器实例防火墙，也要允许目标 TCP `80`。保留实际 SSH 映射端口，不要把 FastAPI `8000` 或 MySQL `3306` 作为网页映射目标。

在服务器查看 UFW：

```bash
ufw status
```

若为 `active`，按目标端口放行：

```bash
ufw allow 80/tcp
```

不要为了本次测试直接启用尚未配置 SSH 规则的 UFW，以免断开 SSH。

### 11.3 从 Windows 11 检查

Windows PowerShell 不会自动继承服务器 Bash 的变量。输入第 0 节选定的公网域名或 IP、实际端口；使用 `curl.exe`，不要使用 `curl` 别名：

```powershell
$PublicHost = '替换为云平台域名或公网入口IP'
$PublicPort = [int](Read-Host '输入云平台分配的公网端口')
Test-NetConnection $PublicHost -Port $PublicPort
curl.exe --noproxy '*' -I "http://${PublicHost}:${PublicPort}/"
curl.exe --noproxy '*' "http://${PublicHost}:${PublicPort}/api/health"
```

预期 `TcpTestSucceeded : True`、首页返回 `200` 且 `Server: nginx`、API 返回健康检查 JSON。域名可用以下命令检查解析，但解析 IP 不一定能替代域名访问：

```powershell
Resolve-DnsName $PublicHost -Type A
```

若本机检查成功而外部失败，依次核对公网端口、NAT 目标实例和内网 IP、目标端口 `80`、云平台入站规则；若外部得到其他站点或提示页，查看 Nginx `access.log` 是否出现该请求，并确认云平台是否按域名转发或受备案/白名单限制。

## 后续切换正式域名和 HTTPS

备案和证书就绪后，统一确定最终访问来源，例如 `https://www.vanilla-survival.cn`。将其写入 `/etc/mcalbum/api.env` 中的 `MCALBUM_CORS_ORIGINS`、`MCALBUM_TRUSTED_ORIGINS`，设置 `MCALBUM_COOKIE_SECURE=true`；用同一来源设置 `NUXT_PUBLIC_SITE_URL`，重新执行第 8 节构建与第 10.2 节权限配置，然后重启 API。Nginx 的 `server_name`、证书、监听端口及云平台映射也需同步调整，先运行 `nginx -t` 再重载。若云平台负责 TLS 终止，需要确认转发给 Nginx 的协议头和可信代理设置，再开放登录功能。

当前 HTTP 临时地址不要用于真实账号密码、注册或投稿。发布时归档 `apps/web/.output/release-manifest.json` 和原图备份。
