# McAlbum Ubuntu 部署说明（root 用户）

适用于 Ubuntu 24.04、具有独立公网 IP 的云服务器。本文统一使用 root 部署并运行 FastAPI，项目放在 root 家目录下的 `/root/McAlbum`；Nginx 工作进程仍使用 `www-data`。网站由 Nginx 提供，FastAPI 通过 systemd 常驻运行，业务数据保存在 MySQL 中。

本文参考 [常规部署说明](部署说明.md)，首次部署按第 0～11 节顺序执行，使用 `http://公网IP` 完成 HTTP 服务部署和验收，不依赖可用域名。域名和证书配置另行处理；真实账号登录、注册和投稿应在可信 HTTPS 配置完成后开放。

## 0. 操作约定

- 使用 root 登录 SSH，下文命令不需要加 `sudo`。
- 以下命令在服务器的 Bash 中执行，不是在本地 PowerShell 中执行。
- 本文使用 `/root/McAlbum`，即 root 家目录 `~` 下的 `McAlbum`；已有项目可进入实际目录，并在第 1 节设置 `PROJECT_ROOT`，无需为套用示例而移动项目。路径不要包含空格。这里的 `/root` 是 root 用户的家目录，不是文件系统根目录 `/`。
- 下文项目代码和依赖均由 root 管理；不要复用旧服务器的虚拟环境或 `node_modules`，应在本机重新安装。
- 普通代码块逐行执行，某行失败后先处理错误。包含 `<<EOF`、`<<'PY'` 的代码块需要整块粘贴，结束标记必须独占一行。
- 本文按新数据库、后续通过网页上传内容的方式部署。迁移已有站点请先阅读 [数据备份与恢复](数据备份与恢复.md)，不要直接初始化或覆盖旧配置。
- 正式发布的代码应先在开发机或 CI 设置正式 `NUXT_PUBLIC_SITE_URL` 并通过 `npm run check:release`。服务器上的构建检查不能替代完整发布检查。

首次下载项目（需要已有 git；若未安装，先执行 `apt update` 和 `apt install -y git ca-certificates`）：

```bash
whoami
cd /root
git clone https://github.com/chiexplorer/McAlbum.git
cd /root/McAlbum
pwd -P
```

预期用户为 `root`，路径为 `/root/McAlbum`。已有项目时跳过 `git clone`，直接进入实际项目根目录。

## 1. 设置部署地址

在云厂商控制台查看这台服务器的独立公网 IPv4，将下面的占位文字替换为实际 IP。本文使用默认 HTTP 80 端口，浏览器访问形式为 `http://公网IP/`，无需域名或 DNS 配置，也不要填写旧服务器地址或内网 IP。

```bash
export PROJECT_ROOT="$(pwd -P)"
export MCALBUM_SERVER_NAME='替换为本机独立公网IPv4'
export MCALBUM_PUBLIC_ORIGIN="http://${MCALBUM_SERVER_NAME}"
export MCALBUM_COOKIE_SECURE='false'
```

| 变量 | 含义 |
| --- | --- |
| `PROJECT_ROOT` | 项目实际绝对路径，本文为 `/root/McAlbum` |
| `MCALBUM_SERVER_NAME` | 本次访问的独立公网 IPv4，不带协议、端口和路径；保留此变量名以写入 Nginx 的 `server_name` |
| `MCALBUM_PUBLIC_ORIGIN` | 浏览器实际访问的完整来源，本文使用 HTTP 默认 80 端口，不加末尾 `/` |
| `MCALBUM_COOKIE_SECURE` | 本文 HTTP 验收阶段为 `false` |

检查项目位置：

```bash
test -f "$PROJECT_ROOT/.nvmrc"
test -f "$PROJECT_ROOT/package.json"
test -f "$PROJECT_ROOT/apps/api/pyproject.toml"
```

三条命令应无报错。重新登录 SSH 后，变量会消失，需要先进入项目目录，再重新执行本节的四条 `export`。

## 2. 安装系统软件

```bash
apt update
apt install -y \
  git curl ca-certificates build-essential \
  python3 python3-venv python3-dev \
  nginx mysql-server openssl acl
```

`acl` 提供后续使用的 `setfacl`。APT 优先使用云厂商预配置的软件源；如果下载慢，可在云控制台查看其 Ubuntu 24.04 国内源配置。不要混用其他 Ubuntu 版本的软件源。

安装成功后再启动服务：

```bash
systemctl enable --now mysql nginx
systemctl is-active mysql nginx
```

预期连续输出两个 `active`。若提示 `mysql.service does not exist`，先检查上一条安装命令是否成功；启动命令本身不会安装缺失的软件。

## 3. 安装 Node.js

NVM 和 Node.js 安装在 root 的用户目录 `/root/.nvm`，npm 项目依赖安装在项目内。每次新开 SSH 后，先加载 NVM 再执行 Node.js 命令。

### 3.1 安装 NVM

如果 `$HOME/.nvm/nvm.sh` 已存在，直接跳到 3.2。首次安装优先尝试 Gitee 镜像：

```bash
git clone https://gitee.com/mirrors/nvm.git "$HOME/.nvm"
git -C "$HOME/.nvm" checkout v0.40.8
```

镜像可能需要登录或尚未同步该标签。克隆失败且没有生成 `.nvm` 目录时，可以改用官方仓库：

```bash
git clone https://github.com/nvm-sh/nvm.git "$HOME/.nvm"
git -C "$HOME/.nvm" checkout v0.40.8
```

如果已经克隆成功、只有标签检出失败，在现有仓库中获取官方标签后再检出：

```bash
git -C "$HOME/.nvm" fetch https://github.com/nvm-sh/nvm.git tag v0.40.8
git -C "$HOME/.nvm" checkout v0.40.8
```

### 3.2 使用国内 Node.js 下载镜像

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
export NVM_NODEJS_ORG_MIRROR='https://npmmirror.com/mirrors/node'
cd "$PROJECT_ROOT"
nvm install
nvm alias default "$(cat .nvmrc)"
nvm use
node --version
npm --version
```

`nvm install` 自动读取 `.nvmrc`。Node.js 版本应与该文件一致。如果镜像尚未同步所需版本，可执行 `unset NVM_NODEJS_ORG_MIRROR` 后重试官方源。

## 4. 安装项目依赖

Python 使用独立虚拟环境，下载使用清华 PyPI 镜像：

```bash
python3 -m venv "$PROJECT_ROOT/apps/api/.venv"
source "$PROJECT_ROOT/apps/api/.venv/bin/activate"
export PIP_INDEX_URL='https://pypi.tuna.tsinghua.edu.cn/simple'
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e "$PROJECT_ROOT/apps/api[dev]"
```

前端使用 npm 国内镜像，按锁文件安装：

```bash
cd "$PROJECT_ROOT"
nvm use
npm ci --registry=https://registry.npmmirror.com
```

镜像不可用时，Python 可改为 `https://pypi.org/simple`，npm 可改为 `https://registry.npmjs.org`。这些设置不会修改项目依赖版本或锁文件。

`deprecated` 和 `npm audit` 提示不等于安装失败；出现 `added ... packages` 且命令正常退出表示安装完成。依赖安全更新应在开发环境处理并验证，不要在服务器直接执行 `npm audit fix --force`。

## 5. 准备媒体目录

目录归 root 所有，组设为 Nginx 使用的 `www-data`，第 10.2 节授予公开文件的读取权限：

```bash
install -d -o root -g www-data -m 0750 \
  "$PROJECT_ROOT/storage" \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants" \
  "$PROJECT_ROOT/storage/temporary" \
  "$PROJECT_ROOT/storage/quarantine"
```

`originals` 保存原图，`variants` 保存公开图片变体；`temporary`、`quarantine` 分别用于临时处理和隔离，不对外公开。

## 6. 配置 MySQL 和应用环境

### 6.1 创建数据库和业务账号

只在首次部署时生成密码。不要单独重复生成密码，否则数据库与配置文件中的密码可能不一致。

```bash
export MCALBUM_DB_PASSWORD="$(openssl rand -hex 24)"
test "${#MCALBUM_DB_PASSWORD}" -eq 48
```

第二条命令应正常退出且无报错。接着整块执行以下 SQL，不需要手工复制密码：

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

Ubuntu 默认安装的 MySQL 通常允许系统 root 通过 Unix socket 执行 `mysql` 管理。如果修改过数据库 root 的认证方式，请按实际方式登录。应用仍使用独立的 `mcalbum` 数据库账号，系统 root 与数据库 root 是不同身份。

### 6.2 写入应用配置

配置目录和文件仅允许 root 访问，用于服务启动、迁移和管理命令：

```bash
install -d -o root -g root -m 0700 /etc/mcalbum
```

先创建权限受限的配置文件。以下操作会覆盖文件，仅用于首次部署；已有配置先备份并核对。

```bash
install -o root -g root -m 0600 /dev/null /etc/mcalbum/api.env
```

然后整块写入配置，`> /dev/null` 避免将密码打印到终端：

```bash
tee /etc/mcalbum/api.env > /dev/null <<EOF
MCALBUM_DATABASE_URL=mysql+pymysql://mcalbum:${MCALBUM_DB_PASSWORD}@127.0.0.1:3306/mcalbum?charset=utf8mb4
MCALBUM_MEDIA_ROOT=${PROJECT_ROOT}/storage
MCALBUM_CORS_ORIGINS='["${MCALBUM_PUBLIC_ORIGIN}"]'
MCALBUM_TRUSTED_ORIGINS='["${MCALBUM_PUBLIC_ORIGIN}"]'
MCALBUM_COOKIE_SECURE=${MCALBUM_COOKIE_SECURE}
MCALBUM_ENABLE_BUILD_TRIGGER=false
EOF
```

限制配置文件权限，然后清除临时密码变量：

```bash
chown root:root /etc/mcalbum/api.env
chmod 0600 /etc/mcalbum/api.env
unset MCALBUM_DB_PASSWORD
```

其他参数使用应用默认值：会话有效期 168 小时、注册限流窗口 3600 秒、普通用户和管理员上传额度分别为 20 和 100。

后续修改可使用 `nano /etc/mcalbum/api.env` 或 `vi /etc/mcalbum/api.env`，不要分享或提交真实配置到 Git。

### 6.3 验证数据库连接

`set -a` 会将配置导出为子进程可读取的环境变量。每次新开 SSH，需要执行管理命令时都先加载一次：

```bash
source "$PROJECT_ROOT/apps/api/.venv/bin/activate"
set -a
source /etc/mcalbum/api.env
set +a
```

整块执行连接检查：

```bash
python - <<'PY'
import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["MCALBUM_DATABASE_URL"])
with engine.connect() as connection:
    print(connection.execute(text("SELECT VERSION()")).scalar())
PY
```

预期输出 MySQL 版本号。

## 7. 初始化数据库和管理员

保持上一节的虚拟环境和应用配置已加载：

```bash
cd "$PROJECT_ROOT/apps/api"
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
```

创建首个管理员，按提示输入两次密码：

```bash
python -m app.cli create-admin \
  --username admin \
  --display-name 管理员
```

新站点不执行 `import-content`，之后通过网页上传照片和维护内容。

## 8. 生成静态前端

### 8.1 从数据库生成公开快照

仓库中的示例照片不一定附带服务器所需的媒体文件。先将当前数据库的公开内容同步为构建快照，避免构建引用不存在的图片。

此操作会替换或删除 `content/media-assets`、`content/photos`、`content/stories` 下的旧快照 JSON。新数据库会得到空的照片和历史作品集列表，首页内置作品集仍保留。已有站点须先备份，媒体文件也必须同步恢复。

```bash
cd "$PROJECT_ROOT"
source apps/api/.venv/bin/activate
set -a
source /etc/mcalbum/api.env
set +a
```

整块执行快照导出：

```bash
python - <<'PY'
from app.core.database import SessionLocal
from app.services.publication import PublicationService

with SessionLocal() as db:
    print(PublicationService(db).export_published())
PY
```

部署目录中产生的内容快照属于服务器数据，不要作为代码改动提交。

### 8.2 构建和校验

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
nvm use
export NUXT_PUBLIC_SITE_URL="$MCALBUM_PUBLIC_ORIGIN"
export NUXT_PUBLIC_API_BASE='/api'
npm run validate:content:release
npm run generate:web
```

只有上述校验和 `generate:web` 均成功后，才清理空目录占位文件、校验产物并生成发布清单。任何一步失败都应先处理错误：

```bash
rm -f "$PROJECT_ROOT/apps/web/.output/public/media/.gitkeep"
npm run validate:static
python scripts/validate_static_output.py --release
npm run snapshot:release
```

确认首页、路由回退文件和发布清单均已生成：

```bash
ls -l apps/web/.output/public/index.html
ls -l apps/web/.output/public/200.html
ls -l apps/web/.output/release-manifest.json
```

发布时归档 `release-manifest.json` 和原图备份。日常发布照片通过公开 API 同步，静态重建用于更新首屏快照和 SEO，不是每次投稿的前置条件。

## 9. 启动 FastAPI 服务

整块执行以下命令，创建 systemd 配置。FastAPI 由 `User=root` 指定为 root 运行，保留文件系统保护，业务写入仅开放媒体目录：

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

加载配置并启动：

```bash
systemctl daemon-reload
systemctl enable --now mcalbum-api
systemctl is-active mcalbum-api
curl --fail --silent --show-error \
  --retry 10 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/api/health
```

预期状态为 `active`，并返回健康检查 JSON。应用刚启动时可能尚在初始化，健康检查会短暂重试；若最终仍失败，执行 `journalctl -u mcalbum-api -n 100 --no-pager` 查看原因。之后修改应用配置，需要执行 `systemctl restart mcalbum-api` 才会生效。

## 10. 配置 Nginx

### 10.1 生成站点配置

复用仓库模板，将模板中的 `/srv/mcalbum` 替换为实际项目路径 `/root/McAlbum`，并将第 1 节的公网 IP 写入 `server_name`：

```bash
cp "$PROJECT_ROOT/deploy/nginx/mcalbum.conf.example" \
  /etc/nginx/sites-available/mcalbum
sed -i "s|/srv/mcalbum|${PROJECT_ROOT}|g" \
  /etc/nginx/sites-available/mcalbum
sed -i "s|server_name .*;|server_name ${MCALBUM_SERVER_NAME};|" \
  /etc/nginx/sites-available/mcalbum
sed -i '/server_name/a\    client_max_body_size 52m;' \
  /etc/nginx/sites-available/mcalbum
```

模板提供静态页面、公开图片变体、原图下载，以及 `/api/` 代理；动态详情路由回退到 `200.html`。临时目录和隔离目录不会映射到公网。

### 10.2 允许 Nginx 读取网站文件

Nginx 的工作进程使用 `www-data`，需要穿过项目的各级父目录：

```bash
setfacl -m u:www-data:x \
  /root \
  "$PROJECT_ROOT" \
  "$PROJECT_ROOT/apps" \
  "$PROJECT_ROOT/apps/web" \
  "$PROJECT_ROOT/apps/web/.output" \
  "$PROJECT_ROOT/storage"
```

上面的 `/root` 授权是本部署方式的必要步骤：仅允许 `www-data` 穿过目录，不授予列出 root 家目录内容的权限。漏掉它，即使 HTML 存在，Nginx 也可能因权限不足返回 500。

其他自定义路径可用以下命令检查，各级受限父目录需要分别授予 `www-data` 的 `x` 权限：

```bash
namei -l "$PROJECT_ROOT/apps/web/.output/public/index.html"
```

授予静态网页和公开图片的读取权限：

```bash
setfacl -R -m u:www-data:rX \
  "$PROJECT_ROOT/apps/web/.output/public" \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants"
setfacl -R -d -m u:www-data:rX \
  "$PROJECT_ROOT/storage/originals" \
  "$PROJECT_ROOT/storage/variants"
```

第二条命令为未来创建的媒体文件设置继承权限。每次重新生成静态前端后，都重新执行本节的权限命令，因为构建可能替换 `.output` 目录。

授权后，以 Nginx 用户验证关键文件可读：

```bash
runuser -u www-data -- test -r "$PROJECT_ROOT/apps/web/.output/public/index.html" && echo '首页可读'
runuser -u www-data -- test -r "$PROJECT_ROOT/apps/web/.output/public/200.html" && echo '回退页面可读'
```

### 10.3 启用网站

以下操作会停用 Nginx 默认欢迎页；若服务器已经托管其他网站，应保留其配置：

```bash
ln -sfn /etc/nginx/sites-available/mcalbum \
  /etc/nginx/sites-enabled/mcalbum
rm -f /etc/nginx/sites-enabled/default
nginx -t
```

只有检查输出 `syntax is ok` 和 `test is successful` 后，再执行：

```bash
systemctl reload nginx
```

## 11. 验收和公网访问

### 11.1 服务器本机检查

```bash
systemctl is-active mysql mcalbum-api nginx
```

预期三个 `active`。检查 Nginx 是否能代理 API 并访问数据库：

```bash
curl --fail --silent --show-error \
  -H "Host: ${MCALBUM_SERVER_NAME}" \
  http://127.0.0.1/api/health
curl --fail --silent --show-error \
  -H "Host: ${MCALBUM_SERVER_NAME}" \
  http://127.0.0.1/api/public/photos
```

新站点照片接口应返回空列表。健康检查只说明应用在运行，照片接口还可验证数据库访问。

检查首页：

```bash
curl --fail --silent --show-error --head \
  -H "Host: ${MCALBUM_SERVER_NAME}" \
  http://127.0.0.1/
```

预期返回 `200 OK`。检查端口：

```bash
ss -lntp
```

Nginx 监听 80，FastAPI 的 8000 和 MySQL 的 3306 应仅监听本机地址。

### 11.2 开放云服务器端口

在云厂商控制台的安全组或防火墙中，允许入站 **TCP 80**，保留当前使用的 SSH 端口。独立公网 IP 通常不需要额外配置端口映射，不要对公网开放 8000 或 3306。

检查 Ubuntu 防火墙：

```bash
ufw status
```

如果显示 `active`，再放行 HTTP：

```bash
ufw allow 80/tcp
```

若显示 `inactive`，此处无需启用 UFW。启用防火墙之前必须先确认实际 SSH 端口已放行，避免断开远程连接。

从自己的电脑浏览器访问 `http://公网IP/`（将“公网IP”替换为第 1 节填写的实际值），检查首页、相册、历史和玩家页面。该地址与 `MCALBUM_PUBLIC_ORIGIN` 一致。独立公网 IP 无需配置 NAT 端口映射。若本机验收正常而公网 IP 显示云平台拦截页，应向云厂商确认 IP 直接访问限制。

本文到此完成 HTTP 服务部署与验收。真实账号登录、注册和投稿应在另行完成可信 HTTPS 配置后开放。

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| `setfacl: command not found` | 执行 `apt install -y acl` |
| `/etc/mcalbum/api.env: Permission denied` | 确认当前为 root；目录应为 `root:root 0700`，文件为 `root:root 0600` |
| `cannot change owner ... Operation not permitted` | 确认当前为 root，并检查文件系统是否限制属主修改 |
| `mysql.service does not exist` | 先确认 `apt install -y mysql-server` 成功 |
| MySQL 管理登录失败 | 检查数据库 root 的实际认证方式；应用使用配置中的 `mcalbum` 账号 |
| `nvm: command not found` | 重新执行第 3.2 节前两行加载 NVM |
| Python 模块不存在或找不到 `python` | 重新执行 `source "$PROJECT_ROOT/apps/api/.venv/bin/activate"` |
| Nginx 返回 403 | 检查生成产物是否存在，并重新执行第 10.2 节 |
| Nginx 返回 500，日志含权限错误或回退循环 | 检查父目录权限和 `200.html`，重新执行第 10.2 节，尤其注意 `/root` 权限 |
| Nginx 返回 502 | 检查 `mcalbum-api` 状态和日志 |
| 本机访问正常，公网无法打开 | 检查公网 IP、云安全组 TCP 80、UFW 和云厂商访问要求 |

查看应用日志：

```bash
journalctl -u mcalbum-api -n 100 --no-pager
```

查看 Nginx 配置及错误：

```bash
nginx -t
tail -n 100 /var/log/nginx/error.log
```

查看 MySQL 状态：

```bash
systemctl --no-pager --full status mysql
```

## 可选：处理迁移后缺失的媒体

只在恢复已有数据库、但媒体文件不完整时使用。优先从备份恢复原图；新站点无需执行。

加载配置并只读扫描：

```bash
cd "$PROJECT_ROOT/apps/api"
source .venv/bin/activate
set -a
source /etc/mcalbum/api.env
set +a
python -m app.cli cleanup-missing-media
```

确认报告中的内容确实不再需要，且已有备份后，才执行清理；`admin` 应替换为实际管理员账号：

```bash
python -m app.cli cleanup-missing-media --apply --actor admin
```

该命令会将缺失媒体标记为 `failed`，相关照片和作品集置为 `deleted`，解绑失效头像并清理公开快照，不会硬删除数据库记录或现存文件。执行后重新进行第 8 节构建和第 10.2 节权限设置。

数据库、原图和发布快照的日常备份与恢复见 [数据备份与恢复](数据备份与恢复.md)。
