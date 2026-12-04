# API

所有响应默认带安全头（CSP、X-Frame-Options、Referrer-Policy 等），`Cache-Control: no-store`。

## 认证

| 方式 | 写法 | 说明 |
|---|---|---|
| 请求头 | `Authorization: Bearer <token>` | 推荐 |
| 查询串 | `?t=<token>` | 方便直接发链接 |

令牌 = `v1.<base64(payload)>.<base64(HMAC-SHA256)>`，payload 含 `s`（对象）、`r`（角色）、`v`（视图范围）、`e`（过期时间戳）。
角色：`viewer` 只读 / `analyst` 可导出 / `admin` 额外可定位源文件、看审计。
**未设置 `WORKBENCH_SECRET` 时不需要令牌**，行为等同旧版本机只读模式。

## 端点

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/healthz` | 无 | 存活探针，返回 `{"status":"ok","uptimeSeconds":n}` |
| GET | `/readyz` | 无 | 就绪探针，配置/数据源/缓存任一不满足返回 503 |
| GET | `/metrics` | 无 | Prometheus 文本格式 |
| GET | `/` | 无 | 前端页面 |
| GET | `/api/config` | 有 | 返回当前令牌可见的视图列表 |
| GET | `/api/{live\|orders\|stock\|catalog}` | 有 | 读取视图数据 |
| GET | `/api/audit?limit=50` | admin | 最近的审计记录 |
| GET | `/images/<sha256>` | 有 | 内容寻址图片 |
| POST | `/api/reveal/{view}` | 有 | 在文件管理器里定位源文件（本机模式免鉴权） |

## 错误约定

| 状态 | 含义 | 响应体 |
|---|---|---|
| 401 | 没有令牌或令牌无效/过期 | `{"error":"..."}` + `WWW-Authenticate: Bearer` |
| 403 | 角色或视图范围不够 / 非同源 | `{"error":"..."}` |
| 404 | 视图不存在 / 源文件缺失 | `{"error":"源文件缺失，请在文件生成完成后刷新"}` |
| 429 | 触发限流 | `{"error":"请求太频繁"}` + `Retry-After: 10` |
| 500 | 读取失败 | `{"error":"读取失败：<异常类型>：<信息>"}`（含可操作信息，不含堆栈） |
| 503 | 就绪探针未通过 | `{"status":"not-ready","checks":{...}}` |

## 示例

```bash
# 1. 签发令牌（运维侧）
export WORKBENCH_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")
python3 bin/issue-token.py --subject 运营-张三 --role analyst --views live,orders --days 7

# 2. 带令牌读数据
curl -H "Authorization: Bearer $TOKEN" https://workbench.internal/api/live

# 3. 看健康与指标
curl -s https://workbench.internal/readyz | jq
curl -s https://workbench.internal/metrics | head
```
