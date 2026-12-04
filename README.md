# 拾句 · 私人英语学习推送

拾句把自己的英语、数学、AI 和工作笔记整理成可以在网页和邮件中学习的词句。界面默认中文，推送按上海时区运行，听读优先使用设备的美式英语语音。

## 本地第一次跑通

需要 Python 3.11 至 3.13。以下命令在项目目录运行。本地开发保留默认配置，应用使用 SQLite，发信进入仅本机可见的测试收件箱。

Windows PowerShell

~~~powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.lock
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py create_account reader
~~~

分别开三个终端。

~~~powershell
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8000
.\.venv\Scripts\python manage.py dev_inbox
.\.venv\Scripts\python manage.py run_scheduler
~~~

Linux 和 macOS 把 Python 路径换成 `.venv/bin/python`。已有 Docker Compose 时，也可以直接使用 PostgreSQL、Redis、Celery 和 Mailpit 的本地组合。

~~~bash
docker compose --profile dev up -d --build
docker compose exec web python manage.py create_account reader
~~~

1. 打开 [学习工作台](http://127.0.0.1:8000/) 并登录。点击「导入我的笔记」，上传文件，然后核对类别和原文证据，勾选要采纳的内容。也可以用「试用示例」体验这段流程。

   核对时可先筛选类别，再全选当前结果，包含其他页。可以取消个别条目，也可以跨页勾选部分条目。批量采纳后会分别显示新增和重复合并数量。新增条目进入新学队列，重复项沿用原卡片的阶段和到期日。
2. 在「推送偏好」填写 `reader@example.test` 或其他测试地址并保存。发送验证邮件，打开 [本地收件箱](http://127.0.0.1:8025/) 中的链接并确认。保存启用状态后，点击「发送测试邮件」检查实际 HTML 和纯文本。
3. 想立即运行一次调度，可将发送时间保存为当地当天已过的时刻，并选「每天」。运行 `python manage.py run_scheduler --once`。在 Compose 模式中，scheduler 每 30 秒检查一次。每个账号在当地日最多创建一条正式摘要记录。
4. 在收件箱打开「开始今日复习」，登录后回到该计划。揭晓答案或作答后评价。在资料详情查看新的下次日期。在「学习统计」查看正式事件、自由练习和错题。

开发收件箱在原生 Python 模式缓存最近 200 封，停止后清空。Compose 模式的 Mailpit 使用独立卷。网页账户、原文与复习记录另行持久化。网页版文件导入上限默认 20 MB。Excel 和 CSV 缺少标准表头时，可以从导入结果展开列映射并重新解析。

### 导入内置语法课

仓库包含小学、初中、高中和大学／六级的 92 章语法课程。创建学习账号后导入课程和配套练习，即可在侧栏「语法」开始学习。导入内置内容无需配置 AI 密钥，重复运行会保留已有复习进度。

~~~powershell
.\.venv\Scripts\python manage.py install_grammar_course --username reader --input examples/grammar/course.json
.\.venv\Scripts\python manage.py install_grammar_course --expanded --username reader --input examples/grammar/expanded.json
~~~

如果使用其他用户名，将命令中的 `reader` 改成对应的学习账号。用 Docker Compose 运行时，在容器中执行相同的管理命令，例如 `docker compose exec web python manage.py install_grammar_course --username reader --input examples/grammar/course.json`。

### Windows 后台运行

安装依赖后，可以用脚本在本机启动网站、收件箱和调度器。初次添加 `-SeedExample` 会创建 `reader` 试用账号、显示一次随机密码、收录带「示例」标记的五项资料并发送一封本地测试邮件。已有 `reader` 账号会保留原密码和资料。

~~~powershell
.\scripts\windows-local.ps1 -Action Start -SeedExample
.\scripts\windows-local.ps1 -Action Status
.\scripts\windows-local.ps1 -Action Stop
~~~

服务停止后用 `-Action Start` 恢复。修改配置后用 `-Action Restart`。网站和收件箱分别使用本机的 8000 和 8025 端口，日志保存在 `.local/windows/`。

### 在 Windows 上测试真实邮箱

第一次启动后，编辑本机私有配置 `.local/windows/local.env`。脚本会从 [Windows 配置模板](deploy/windows.local.env.example) 创建该文件。发件所用的 SMTP 账号和授权码填入文件，收件地址在网页中保存。

~~~dotenv
MAIL_PROFILE=live
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_MODE=starttls
SMTP_USER=your-account@gmail.com
SMTP_PASSWORD=your-provider-app-password
MAIL_FROM=your-account@gmail.com
~~~

根据你的发件邮箱调整主机、端口和授权方式。若服务商要求 465 端口的隐式 TLS，填 `SMTP_PORT=465` 与 `SMTP_MODE=ssl`。Gmail 的启用条件请参考服务商文档。 [Gmail SMTP](https://support.google.com/mail/answer/7104828) · [Google 应用专用密码](https://support.google.com/accounts/answer/185833)

~~~powershell
.\scripts\windows-local.ps1 -Action Restart
~~~

1. 到「推送偏好」确认显示「真实发信」，先点「测试 SMTP 连接」，检查 TLS 和账号认证。
2. 保存你的实际收件地址，点「发送验证邮件」，在收件箱或垃圾箱找到邮件。在运行拾句的这台电脑上打开验证链接并确认。切换发信通道后，需要在当前通道验证收件地址。
3. 点「发送测试邮件」。页面记录 SMTP 服务商是否接受，实际收件由你的邮箱确认。即使暂停每日摘要，也能单独发送验证和测试邮件。

把 `MAIL_PROFILE` 改回 `local` 并重启，可以恢复到本机收件箱。

### 配置 DeepSeek、Kimi 和 OpenAI

在同一个私有配置文件里填入要启用的 API Key，其他项可留空。

| 提供商 | 密钥字段 | 默认模型 |
| --- | --- | --- |
| DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-flash` |
| Kimi | `KIMI_API_KEY` | `kimi-k3` |
| OpenAI | `OPENAI_API_KEY` | `gpt-4.1-mini` |

Kimi 默认接入中国区开放平台。国际区账号将 `KIMI_API_REGION` 设为 `global`。三个模型名都可以分别覆盖。 [DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) · [Kimi Chat Completions](https://platform.kimi.com/docs/api/chat) · [OpenAI GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

保存并重启，在「推送偏好」分别点「测试连接」。测试使用固定短请求。需要生成建议时，选择提供商并启用片段提交，在资料详情点「生成建议」。建议卡会显示服务商、模型和原文证据。

### 验收命令

~~~bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python scripts/browser_acceptance.py
~~~

浏览器验收使用已有 Chrome，在临时数据目录启动网站和真实 SMTP 收件箱。可用 `PLAYWRIGHT_CHANNEL=msedge` 指定 Edge。截图写入 `docs/screenshots/`，也可传 `--no-screenshots` 只跑流程。验收账号、邮件地址和笔记均为测试数据。详见[交付验收](docs/acceptance.md)。

## 云服务器上线

准备一台 Ubuntu 服务器、一条固定公网 IPv4、Docker Engine 与 Compose v2、宿主机 Nginx 和可从服务器访问的 SMTP 提交服务。云安全组向外开放 TCP 80 和 443，SSH 保留你现有的管理访问范围。云端必须能向外访问所选 SMTP 提交端口。数据库、Redis、应用反代端口和开发收件箱无需公网入站。可按 [Docker Ubuntu 安装指南](https://docs.docker.com/engine/install/ubuntu/) 检查 Docker 和 Compose 安装。

### 1. 写入生产配置

~~~bash
umask 077
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
~~~

在服务器上编辑 `.env`，将两次生成的值分别用于 `SECRET_KEY`、`POSTGRES_PASSWORD`。保持 `APP_MODE=production`。唯一需要填写公网地址的位置是 `PUBLIC_BASE_URL`。配置文件内的示例 IP 为文档保留地址，生产启动会拒绝它。Nginx 主机名、证书申请的 IP 和邮件中的所有链接从此值推导。

可用的 SMTP 认证方式为用户名和专用应用密码，支持 587 STARTTLS 和 465 隐式 TLS。下面是一份支持应用专用密码的 Gmail 配置示例。工作或学校账号的可用性由管理员决定。收件地址可以与发件地址相同。

~~~dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_MODE=starttls
SMTP_USER=your-account@gmail.com
SMTP_PASSWORD=your-provider-app-password
MAIL_FROM=your-account@gmail.com
OPS_ALERT_EMAIL=your-ops-inbox@example.com
~~~

`OPS_ALERT_EMAIL` 填写你能及时看到的运维邮箱。应用密码的申请要求和提交参数见官方说明。 [Gmail SMTP 配置](https://support.google.com/mail/answer/7104828) · [Google 应用专用密码](https://support.google.com/accounts/answer/185833)

验证公网配置和服务器到 SMTP 的 TLS 连通性。

~~~bash
python3 deploy/public_ip.py
openssl s_client -starttls smtp -connect smtp.gmail.com:587 -servername smtp.gmail.com \
  -verify_return_error </dev/null
~~~

如果选择隐式 TLS，使用服务商的 465 端口并省去 `-starttls smtp`。服务器的网络、DNS、SMTP TLS、授权或收件人问题可在「投递排查」和脱敏投递记录中定位。

### 2. 先启动 80 端口的证书挑战

~~~bash
sudo apt update
sudo apt install nginx snapd
sudo bash deploy/nginx.sh bootstrap
sudo snap install --classic certbot
sudo /snap/bin/certbot --version
PUBLIC_IP=$(python3 deploy/public_ip.py)
printf 'shiju-acme-ok\n' | sudo tee /var/www/shiju-acme/.well-known/acme-challenge/shiju-probe
~~~

Certbot 需要 5.4 或更新版本。已装其他 Certbot 的服务器请确认实际调用的二进制与对应定时器。通过手机移动网络或另一台机器检查下方挑战 URL，预期响应 `shiju-acme-ok`。同一个 IP 的 `/login/` 在引导配置下返回 404。

~~~bash
curl --fail "http://$PUBLIC_IP/.well-known/acme-challenge/shiju-probe"
~~~

若外网不通，检查固定 IP 已绑定、云安全组和宿主防火墙，以及机房对公网 Web 流量的限制。Ubuntu 默认站点若占用该入口，应先检查其用途和当前 Nginx 的 `server_name` 匹配。

### 3. 分开验证 staging 和正式证书

在 Certbot 提示时使用自己的运维邮箱并阅读服务条款。staging 使用独立目录。测试成功后，申请正式证书 `shiju-ip`。Ubuntu 上的受信任链校验通过后，部署脚本才会切换 HTTPS。

~~~bash
PUBLIC_IP=$(python3 deploy/public_ip.py)
sudo /snap/bin/certbot certonly --staging --preferred-profile shortlived --webroot \
  --webroot-path /var/www/shiju-acme --ip-address "$PUBLIC_IP" --cert-name shiju-ip-staging \
  --config-dir /etc/letsencrypt-shiju-staging --work-dir /var/lib/letsencrypt-shiju-staging \
  --logs-dir /var/log/letsencrypt-shiju-staging

sudo /snap/bin/certbot certonly --preferred-profile shortlived --webroot \
  --webroot-path /var/www/shiju-acme --ip-address "$PUBLIC_IP" --cert-name shiju-ip
sudo bash deploy/nginx.sh https
~~~

Let's Encrypt 为 IP 证书使用约六天有效期的 `shortlived` 配置。上线后 80 端口继续提供挑战路径，其他请求跳到 HTTPS。 [Let's Encrypt IP 证书指南](https://letsencrypt.org/2026/03/11/shorter-certs-certbot)

公网 IP 直接访问需要由 443 默认站点提供正确证书。部署脚本会将拾句设为该默认站点。若同一监听地址已有 HTTPS 默认站点，先协调站点配置，再运行 HTTPS 切换。

### 4. 启动应用、调度器和续期巡检

~~~bash
docker compose config -q
docker compose up -d --build
docker compose ps
docker compose exec web python manage.py create_account reader
docker compose exec web python manage.py delivery_status
sudo bash deploy/install-cert-monitor.sh
systemctl list-timers --all 'snap.certbot.renew.timer' 'shiju-certificate.timer'
sudo systemctl enable --now snap.certbot.renew.timer
sudo /snap/bin/certbot renew --cert-name shiju-ip --dry-run --run-deploy-hooks
sudo systemctl start shiju-certificate.service
~~~

证书续期成功后，部署钩子先检查 Nginx 配置，再平滑重载。另一个巡检定时器每六小时从公网 IP 读取实际生效的证书，校验 IP、信任链及剩余有效期。少于 48 小时或检查失败时，会记录到 systemd，并尝试用 `OPS_ALERT_EMAIL` 发送提醒。需要跟进时运行以下命令。

~~~bash
sudo journalctl -u snap.certbot.renew.service -u shiju-certificate.service -n 60
PUBLIC_IP=$(python3 deploy/public_ip.py)
openssl s_client -connect "$PUBLIC_IP:443" -verify_ip "$PUBLIC_IP" -verify_return_error </dev/null \
  | openssl x509 -noout -dates -ext subjectAltName
curl --fail "https://$PUBLIC_IP/health/"
~~~

若服务器无法通过自己的公网 IP 回连，需要在外部监控实际证书，并查看 ACME 定时器日志。通过手机移动网络打开 `https://实际公网IPv4`，确认没有信任错误，再启用推送。登录后在「推送偏好」验证地址、发送真实测试邮件，并从手机邮箱点回工作台。正式投递测试须同时核对服务商已接受和手机真实收件。

### 5. 可选 AI

服务器 `.env` 可使用与 Windows 相同的提供商密钥和模型字段。可选自定义兼容接口用 `AI_ENDPOINT`、`AI_KEY` 和 `AI_MODEL`，端点填写完整的 HTTPS Chat Completions URL。重新创建应用容器后，在「推送偏好」按提供商测试连接。启用片段提交后，可从资料详情生成建议、核对原文、采纳或撤回。最近错误作答需要单独勾选。

~~~bash
docker compose up -d --force-recreate web worker scheduler
~~~

### 6. 投递检查、升级、备份与恢复

~~~bash
docker compose logs --tail=80 worker scheduler
docker compose exec web python manage.py delivery_status --limit 20
bash deploy/backup.sh
~~~

备份期间停止写入服务，数据库和私有文件一起复制，完成后重启服务。备份目录包含数据库、原文压缩包、校验清单和当时的配置。配置包含密钥，应以受限权限保留和转存。恢复命令使用全新的 Compose 项目，启动数据库并校验每个原文件的 SHA-256。隔离演练期间无需启动发信 worker 或调度器。

~~~bash
bash deploy/restore.sh backups/20261204T000000Z shiju-restore-drill
docker compose -p shiju-restore-drill ps
~~~

升级前备份并记录当前源码版本和镜像标签。保持原来的数据库与私有文件卷。使用版本化镜像标签，下面用发布号示意。

~~~bash
APP_VERSION=v1.1 docker compose build web
APP_VERSION=v1.1 docker compose up -d
docker compose exec web python manage.py check --deploy
~~~

回滚时切回上一版源码和对应镜像标签。数据库 schema 兼容时可直接重建旧版容器。若迁移不兼容，恢复升级前备份到新项目，核对条目、原文和学习进度后，再停旧项目并切换到恢复项目，避免两个 scheduler 同时发送。实际切换需使用该备份的配置和原先的固定公网 IP。带有明文凭据的恢复配置留在服务器。

### 明早应该看到什么

到「推送偏好」确认地址显示「已验证」、当地计划时间和日期正确、调度器最后心跳在三分钟内，并且选定范围有到期或可新学内容。先发一次测试邮件，核对「SMTP 已接受」并在目标邮箱找到它。暂停订阅可从邮件打开确认页提交，复习进度照常保存。
