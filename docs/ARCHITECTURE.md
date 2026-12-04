# 架构

```mermaid
flowchart LR
  subgraph 使用者
    A[运营/仓库/售后/财务]
  end
  A -->|HTTPS + 令牌| N[nginx<br/>TLS / 限流 / 就绪判断]
  N -->|最多 20 r/s| S[server.py<br/>ThreadingHTTPServer]
  S --> M[workbench.metrics<br/>计数与耗时]
  S --> AU[workbench.audit<br/>JSONL 审计]
  S --> SEC[workbench.security<br/>安全头 / 令牌桶]
  S --> AUTH[workbench.auth<br/>HMAC 令牌]
  S --> H[workbench.health<br/>healthz / readyz]
  S --> DS[数据源]
  DS --> X[(Excel 工作簿<br/>只读)]
  DS --> Q[(SQLite workbench.db<br/>只读)]
  S --> I[image_cache<br/>内容寻址图片]
  P[Prometheus] -.->|抓 /metrics| S
  SY[systemd] -.->|探 /healthz| S
```

## 分层与职责

| 模块 | 职责 | 不做什么 |
|---|---|---|
| `server.py` | HTTP 路由、同源校验、把各模块接起来 | 不写业务规则，不做鉴权算法 |
| `workbench/settings.py` | 配置 + 环境变量覆盖、边界校验、脱敏摘要 | 不碰数据、不发请求 |
| `workbench/auth.py` | 签发与验证令牌、角色到动作的映射 | 不存储用户，进程内无状态 |
| `workbench/audit.py` | 审计落盘、按天轮转、过期清理 | 不阻塞请求，失败只计数 |
| `workbench/metrics.py` | 计数与直方图、Prometheus 文本输出 | 不做告警判断 |
| `workbench/health.py` | 存活与就绪两类探针 | 不修数据、不重试 |
| `workbench/security.py` | 安全响应头、按 IP 令牌桶 | 不做 WAF |
| `datasource_sql.py` | SQLite 数据源适配 | 不校验权限 |
| `sql/*.py` | 建视图、落库、质检、日报 | 不对外提供 HTTP |

## 请求生命周期

1. nginx 收到请求 → 命中 `/healthz`、`/readyz`、`/metrics` 直接反代，其余走限流
2. `server.py` 先判同源（Host / Origin / Sec-Fetch-Site；反代模式改判 `X-Forwarded-Host`）
3. 解析令牌：`Authorization: Bearer` 或 `?t=`；没配密钥则退化为本机匿名只读
4. 校验角色与视图范围 → 越权直接 403 并写一条 `denied` 审计
5. 读数据源 → 返回 → 写 `read-view` 审计（含行数）
6. 结束前把 route / 状态码 / 耗时记进指标

## 关键设计决定

| 决定 | 理由 | 代价 |
|---|---|---|
| 令牌用 HMAC 自签，不引 JWT 库 | 少一个依赖；JWT 的 `alg` 混淆是历史高危点 | 没有吊销列表，撤销靠换密钥 |
| 审计写文件而非数据库 | 客户内网不一定有 DB；JSONL 能直接 grep、能进 ELK | 查询能力弱，只支持按天倒序读最近 N 条 |
| 探针分两个 | systemd 重启判据与流量判据语义不同，混用会导致数据源故障时进程被反复重启 | 多一个端点、多一段文档 |
| 限流放进程内 | 单实例部署，够用；引 Redis 反而是新故障点 | 多实例部署时需要挪到 nginx 或 Redis |
| 默认不开令牌 | 不破坏本机只读的老用法，升级无感 | 有安全默认值偏离（默认不验令牌）——所以启动摘要会明确打印当前模式 |

## 数据流边界

- **只读**：除「在文件管理器里定位源文件」外，服务不写任何源文件
- **字段白名单**：视图配置里没列的列，在读取阶段就不进内存，不是靠前端隐藏
- **图片内容寻址**：按 SHA-256 存，天然去重；缺失就返回不可用，不拿相似图顶替
- **审计不含字段值**：只记元数据，避免把敏感数据复制进日志

## 后续可演进项（明确没做）

- 多实例 + 共享限流（Redis）
- 令牌吊销列表 / 按人强制下线
- 审计写入集中式日志（Loki / ES）
- 数据文件变更事件触发缓存失效
