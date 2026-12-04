# 运维手册

> 目标：**接手的人不看代码也能部署、升级、回滚、排障。**

## 1. 首次部署（Docker，推荐）

```bash
git clone https://github.com/19X19BTR/ops-workbench.git && cd ops-workbench
mkdir -p deploy/data/config
cp config/config.example.json deploy/data/config/config.json   # 按自己表结构改 file 与 whitelist

# 生成密钥（只此一次，别提交进 Git）
echo "WORKBENCH_SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')" > deploy/.env

# 把四份 Excel 放进 deploy/data/excel/，再起服务
docker compose -f deploy/docker-compose.yml up -d --build
curl -s http://127.0.0.1/readyz | jq
```

## 2. 首次部署（systemd，不装容器）

```bash
sudo useradd --system workbench
sudo mkdir -p /opt/ops-workbench /var/log/ops-workbench /etc/ops-workbench
sudo rsync -a --exclude .git ./ /opt/ops-workbench/
cd /opt/ops-workbench && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# /etc/ops-workbench/env 里只放三行（权限 600）
#   WORKBENCH_SECRET=替换成随机串
#   WORKBENCH_PORT=8765
#   WORKBENCH_AUDIT_DIR=/var/log/ops-workbench

sudo cp deploy/workbench.service /etc/systemd/system/
sudo systemctl enable --now workbench
systemctl status workbench --no-pager
```

## 3. 发一条只读链接给业务方

```bash
export WORKBENCH_SECRET=$(sudo grep -oP '(?<=WORKBENCH_SECRET=).*' /etc/ops-workbench/env)
python3 bin/issue-token.py --subject 运营-张三 --role viewer --views live,orders --days 7 \
  --host https://workbench.internal
```

把输出的链接发过去即可。**到期自动失效**；要立刻全员失效就换 `WORKBENCH_SECRET` 并重启。

## 4. 日常巡检（每天 1 分钟）

```bash
curl -s http://127.0.0.1/readyz            # 三个 checks 必须都是 true
curl -s http://127.0.0.1/metrics | grep -E 'requests_total|duration_seconds_count'
tail -n 20 /var/log/ops-workbench/audit-$(date +%Y%m%d).jsonl
```

## 5. 升级

```bash
cd /opt/ops-workbench
sudo git fetch origin && sudo git log --oneline HEAD..origin/main   # 先看改了什么
sudo cp -a /opt/ops-workbench /opt/ops-workbench.bak-$(date +%F)    # 回滚点
sudo git pull
sudo .venv/bin/pip install -r requirements.txt
sudo systemctl restart workbench
curl -sf http://127.0.0.1/readyz || echo "升级失败，准备回滚"
```

## 6. 回滚

```bash
sudo systemctl stop workbench
sudo rsync -a --delete /opt/ops-workbench.bak-2026-12-04/ /opt/ops-workbench/
sudo systemctl start workbench
```

## 7. 排障对照表

| 现象 | 先看 | 常见原因 |
|---|---|---|
| 页面打不开 | `curl -s /healthz` | 进程没起 / 端口被占（`ss -ltnp` 查 8765） |
| 打开是 503 | `curl -s /readyz` | 数据源 Excel 没导出 / 大小为 0 / 缓存目录不可写 |
| 某张表报「源文件缺失」 | 配置里的 `file` 路径 | 文件被改名或挪走，路径相对项目根 |
| 全公司变慢 | `/metrics` 里的耗时与 429 比例 | 某个脚本高频拉取，或被限流 |
| 提示需要令牌但其实没配 | 启动日志第一行「令牌 未配置」 | 环境变量没进到进程（systemd 要 `daemon-reload`） |
| 令牌刚发就提示过期 | 服务器时间 | 虚机时钟漂移，`timedatectl` 看 ntp 同步 |
| 审计目录没文件 | `ls -l /var/log/ops-workbench` | 权限不对；丢弃数在指标 `audit_dropped_total` |

## 8. 备份与保留

| 对象 | 频率 | 保留 | 说明 |
|---|---|---|---|
| `config/config.json` | 改动即备份 | 永久 | 字段白名单是合规资产 |
| `logs/audit-*.jsonl` | 自动 | 90 天 | 由 AuditLog.cleanup() 清理，挂 cron |
| `image_cache/` | 不备份 | — | 可按需重建 |
| `sql/workbench.db` | 每天 | 7 天 | 由 pipeline.py 重建，丢了能重跑 |

审计清理（cron，每天凌晨 3:10）：

```cron
10 3 * * * cd /opt/ops-workbench && .venv/bin/python -c "from workbench.audit import AuditLog; from pathlib import Path; AuditLog(Path('/var/log/ops-workbench'), retain_days=90).cleanup()"
```

## 9. 安全基线

- 服务只监听内网；对外只暴露 nginx 的 443
- `/metrics` 在 nginx 里只允许内网网段
- 密钥只存在于环境变量与 systemd EnvironmentFile，不进 Git、不进镜像
- 审计文件权限归 `workbench` 用户，其他账号不可读
