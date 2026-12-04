# 运营数据工作台（ops-workbench）

`Python 3.9+` · `50 个测试` · `MIT` · `零前端构建` · `只读`

把几份**每天要维护的 Excel**（直播场次、订单、库存、商品货盘）变成**一个只读网页**：左边切视图，右边查数据，图片直接显示，分类自动补全。

![直播场次复盘](docs/screenshots/live.png)

给电商运营/直播团队用的。它解决的不是"分析"，而是**"今天这张表到底什么情况"**——四张表来回导、来回对照，一天要花一两个小时的事。

> 这个项目是从一个真实在用的内部工作台去敏而来的：**逻辑保留，业务内容全部抽成配置**。
> 仓库里没有任何真实业务数据、公司标识或原表结构，示例数据由 `demo/generate_demo.py` 合成。
> 内部版的迁移脚本（含原路径）不随仓库发布。

## 长什么样

| 商品库：分类自动补全 + 图片 | 商品库存：图片缺失就写“源表无图片” |
|---|---|
| ![商品库](docs/screenshots/catalog.png) | ![商品库存](docs/screenshots/stock.png) |

| 订单查询 | 源字段浏览（只看字段名，不看数据） |
|---|---|
| ![订单](docs/screenshots/orders.png) | ![源字段](docs/screenshots/fields.png) |

## 五个设计决策（每个都对应一个真实踩过的坑）

| 决策 | 为什么 |
|---|---|
| **字段白名单** | 配置里逐视图列出**允许外发**的字段，其余列（成本价、手机号、内部备注）服务端根本不读。数据外发风险从"记得别传"变成"结构上不可能传" |
| **只绑 127.0.0.1 + 校验 Host/Origin/Sec-Fetch-Site** | 本机服务最容易被忽略的两个坑：DNS rebinding（恶意域名解析到 127.0.0.1）和跨站 POST。三项校验不过直接 403 |
| **防脏读** | 读前读后各取一次 `stat`，文件在读取期间被改过就报错。宁可让你刷新，也不返回半新半旧的快照（运营看错数字的代价很高） |
| **图片内容寻址** | 图片按 URL 的 SHA-256 存成 `.img`，天然去重；缺图明确标 `missing`/`unavailable`，**不拿相似商品凑图** |
| **分类分级兜底** | 顺序是：源表已有值 → 名称明示词 → 商业别名 → 材料常见色范围 → 未分类。每一级都能说出依据，且从不声称"鉴定" |

## 依赖

```bash
pip install -r requirements.txt   # openpyxl、Pillow（Excel 数据源必需）；pandas（仅 SQL 数据层需要）
```

## 5 分钟上手

需要：Python 3.9+（macOS / Windows / Linux 都行），**不需要数据库、不需要 Node、不需要联网**。

```bash
git clone https://github.com/19X19BTR/ops-workbench.git
cd ops-workbench

pip install -r requirements.txt          # 只有 openpyxl + Pillow
cp config/config.example.json config/config.json
python demo/generate_demo.py             # 生成合成示例数据（4 个 xlsx + 4 张图）
python server.py                         # 终端会打印地址
```

然后浏览器打开 **http://127.0.0.1:8765**。看完按 `Ctrl+C` 停掉。

> 想直接跳到某个视图：`http://127.0.0.1:8765/?tab=catalog`（可选 `live` / `orders` / `stock` / `fields`）
>
> 失败排查：`python -c "import openpyxl, PIL"` —— 报 `ModuleNotFoundError` 就是依赖没装上；端口被占用就 `python server.py --port 8770`。

**不想敲命令？** macOS 双击 `start.command`，Windows 双击 `start.bat`：会自动装依赖、生成演示数据、打开浏览器。

## 配置：唯一需要你改的地方

```json
{
  "views": {
    "catalog": {
      "title": "商品分类货盘",
      "file": "demo/catalog.xlsx",        // 你的 Excel
      "sheet": "商品分类明细",             // 可选：指定工作表
      "whitelist": ["商品编码", "优先商品名称", "类型候选"],   // 能外发的字段
      "imageFields": ["图片链接"]          // 哪一列是图片 URL
    }
  },
  "stockViews": [{"sheet": "商品库存", "label": "商品库存"}],
  "classify": { "type": [...], "material": [...], "colorAliases": [...] }
}
```

- `file` 支持相对项目根或绝对路径；`config/config.json` 已在 `.gitignore` 里，**你的真实表结构和路径不会进仓库**
- **分类词库**：`config/knowledge.shared.json` 是经运营团队授权提供的去敏词库（52 个材质、9 个类型、颜色别名与材料色范围规则），已合并进示例配置，复制即可用；它只含品类/材质/颜色检索词，不含商品编码、价格、库存或客户信息
- `whitelist` 是硬边界：不在列表里的列，接口里不会出现
- `classify` 是检索/分类词库，每项是 `[标签, 正则]`；正则不分大小写（`S925` 这种英文才匹配得到）

## 能做什么

| 视图 | 内容 |
|---|---|
| 直播数据 | 场次、时长、消耗、ROI、GMV、GPM、观看/点击/转化，含趋势图 |
| 订单列表 | 主/子订单、商品、金额、状态、售后 |
| 商品库存 | 实际库存/订单占有/可用数、仓位、分仓；支持多个仓位视图切换 |
| 商品分类货盘 | 从源行出发查商品，类型/材质/颜色三维筛选，含"未识别字段"筛选与列表/卡片两种视图 |

分类词库规模（`config/knowledge.shared.json`，经授权去敏）：**9 类类型词 / 52 类材质词 / 9 条颜色别名 / 7 条材料色规则 / 4 条材料色范围**。

分类规则示例（来自 `config.example.json`）：

```
紫水晶手串 8mm      → 类型:手串  材质:水晶  颜色:紫
茶晶单圈 10mm       → 颜色:茶棕灰（按颜色名称推定）
藕粉 单圈 10mm      → 颜色:粉（按名称推定）
碧玺圆珠 4mm        → 颜色:多色系（碧玺为多色材料，不硬判单色）
多宝手串 MB20260001 → 颜色:多宝（命中明确商品编码）
未知商品 X-001      → 类型:不适用（原料名称线索） / 材质未分类 / 颜色未分类
仿水晶手串          → 颜色未分类（仿制/处理品不做颜色推定）
莫粉圆珠 6mm        → 材质:莫粉（名称分类）
绿松石桶珠 5mm      → 颜色:蓝绿范围（按松石名称推定）
```

## 测试

```bash
python -m pytest -q                         # 67 项，全绿
node tests/classify.test.cjs                # 分类逻辑 24 项
```

服务端测试覆盖：配置校验（缺 views / 未知视图 / 空白名单）、字段白名单过滤（成本价/手机号/内部备注不外发）、图片三态、**防脏读**、403 边界（错误 Host、跨站 Origin、非 JSON 的 POST）、404、响应头。

企业化能力的用例单独一组（`tests/test_enterprise.py`，28 项）：令牌签发/验签/篡改/过期/越权、审计写入与读取与清理、指标分桶单调性、探针在数据缺失时必须 not-ready、限流补满恢复、环境变量覆盖与非法端口。

分类测试用 `vm` 把页面脚本跑起来，不依赖浏览器，改词库后重启测试就能验证规则。


## 企业化改造：从「本机能跑」到「公司能用」

最初这只是一个绑死 `127.0.0.1` 的本地只读服务。真正放进一家 200 人公司之后，问题都不在页面上：

| 现实问题 | 做法 | 代码 |
|---|---|---|
| 业务方要在家看数，又不能把整库放出去 | 按人签发**限时令牌**，绑定角色（viewer/analyst/admin）与视图范围，到期自动失效；换密钥即全员失效 | [`workbench/auth.py`](workbench/auth.py)、[`bin/issue-token.py`](bin/issue-token.py) |
| 出了泄漏要能回答「谁看了哪张表」 | **审计日志**：时间/账号/角色/动作/视图/行数/IP/状态码，JSONL 按天轮转，保留 90 天；写失败不影响业务 | [`workbench/audit.py`](workbench/audit.py) |
| 早上九点有人喊「打不开了」 | `/healthz` 判存活（给 systemd）、`/readyz` 判就绪（给 nginx，数据没导出就 503）、`/metrics` 给 Prometheus | [`workbench/health.py`](workbench/health.py)、[`workbench/metrics.py`](workbench/metrics.py) |
| 一个脚本把机器拖死 | 按 IP 的**令牌桶限流**，429 + `Retry-After`；探针与指标不受限流影响 | [`workbench/security.py`](workbench/security.py) |
| 客户环境和本机永远不一样 | 敏感项只认环境变量（`WORKBENCH_*` 白名单覆盖），启动打印**脱敏摘要**，不泄露密钥 | [`workbench/settings.py`](workbench/settings.py) |
| 换台机器就装不上 | Docker / compose / systemd 三套部署资产；镜像非 root、多阶段构建、带 HEALTHCHECK | [`deploy/`](deploy/) |
| 没人敢改这份代码 | GitHub Actions：3.11/3.12 双版本、ruff、覆盖率门槛、镜像构建 + 容器健康检查 | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

**没有设置 `WORKBENCH_SECRET` 时，服务行为与旧版完全一致**（本机匿名只读）——升级不改任何启动方式。

配套文档：[场景设定](docs/SCENARIO.md) · [架构与设计取舍](docs/ARCHITECTURE.md) · [运维手册](docs/RUNBOOK.md) · [API](docs/API.md) · [ADR-0001 令牌选型](docs/adr/0001-token-auth.md)

## 和"BI 工具"的区别

- **不汇总跨来源**：直播、订单、库存各自独立展示，不合并成"总 GMV"——来源口径不同，加起来就是错的
- **只读**：除了"在访达里定位源文件"，不改任何表
- **承认不确定**：`待核` 不当成已分类，缺图不补图，分类不叫鉴定

## 已知限制

1. 默认仅本机（`127.0.0.1`）、无令牌；需要内网多人用时设 `WORKBENCH_SECRET` 并走 nginx 反代（见 [RUNBOOK](docs/RUNBOOK.md)）
2. 令牌无吊销列表：撤销单人只能换密钥（连带全员失效），取舍见 [ADR-0001](docs/adr/0001-token-auth.md)
3. 单进程 + `openpyxl` 读整表，几十 MB 的表首次读取要几秒
4. 「在访达里定位文件」是 macOS 实现，其他平台返回 `platform` 字段供前端提示
5. 分类词库需要业务自己维护，代码不联网、不猜矿物成分
6. 只支持 `.xlsx`（老式 `.xls` 需先转格式）

## 目录

```
ops-workbench/
├── server.py                 # 本机只读服务（标准库 http.server）
├── workbench/index.html      # 单文件前端（无构建、无 CDN）
├── config/config.example.json  # 配置模板：字段白名单 + 分类词库
├── demo/generate_demo.py     # 合成演示数据
├── config/knowledge.shared.json  # 授权去敏的分类词库
├── docs/screenshots/         # 界面截图（真实渲染，非示意图）
├── start.command / start.bat # 双击启动（macOS/Linux、Windows）
├── workbench/{auth,audit,metrics,health,security,settings}.py  # 运行时：令牌/审计/指标/探针/安全/配置
├── bin/issue-token.py        # 运维：签发访问令牌
├── deploy/                   # Dockerfile / compose / nginx.conf / systemd unit
├── docs/                     # 场景、架构、运维手册、API、ADR
└── tests/                    # 服务端 + 企业化能力 + 分类逻辑测试
```

## License

MIT

---

## SQL 版：数据层怎么做完整

Excel 直读适合小数据量，但一旦要"定时出报表 + 多人查口径 + 做数据质量检查"，就该落库。
这一版把数据做成三层，代码在 `sql/` 和 `datasource_sql.py`：

```
原始层 raw_*      ← Excel 白名单字段原样进库（全部 TEXT，不做加工）
   ↓
建模层 dim_/fact_ ← 按业务粒度拆表：商品维表、库存事实、订单明细、直播场次
   ↓
应用层 v_*        ← 给页面用的视图，字段名和 Excel 完全一致，前端不用改
```

### 四张建模表

| 表 | 粒度 | 说明 |
|---|---|---|
| `dim_sku` | 一行一个 SKU | 商品名、成本价、规格、图片 |
| `fact_stock` | 一行一个 SKU×仓库 | 实际库存、订单占有、可用数 |
| `fact_order_item` | **一行一个子订单** | 最小成交粒度；金额用 `REAL` 保留两位 |
| `fact_live` | 一行一场直播 | 消耗、GMV、ROI、GPM、观看人数 |

**为什么订单要拆到子订单粒度**：一笔主订单可能买多个 SKU，按主订单存会把商品维度压扁，
后面想按 SKU 算退货率就算不出来。

**为什么 `fact_order_item` 故意不加外键**：
订单可能引用已下架或还没建档的 SKU，硬加外键会让整批导入失败。
改成允许存在、用 `LEFT JOIN` 查缺失 —— 导入不挂，还顺带做了数据质量检查。
（第一次就是被这个外键坑到导入失败，见下面"踩坑记录"。）

### 三个命令跑完整流程

```bash
cd sql
python3 etl_to_sqlite.py     # Excel 落库（建模层 + 原始层）
python3 quality_check.py     # 六项数据质量检查 → quality_report.md
python3 report.py            # 经营日报 → 终端 / Markdown / CSV
```

或者一键：

```bash
python3 pipeline.py          # 落库 → 质检 → 日报
python3 pipeline.py --serve  # 跑完直接起网页（SQL 数据源）
```

### 网页切 SQL 数据源

```bash
python3 server.py --source sql --config config/config.example.json
```

`datasource_sql.py` 返回的结构和 Excel 版完全一致，所以前端一行都不用改。

### 数据质量检查（六项）

| 维度 | 检查项 |
|---|---|
| 唯一性 | 订单主键重复 |
| 完整性 | 订单时间缺失 / 订单金额缺失 |
| 一致性 | 订单引用了商品维表里没有的 SKU |
| 准确性 | 库存可用数为负 / 成交金额为负或为零 |

实测在 demo 数据上跑出两个真问题：**60 条订单引用了维表缺失的 SKU**、**7 条成交金额为零或负**。

### 测试

```bash
python3 -m pytest tests/ -q      # 39 passed
```

覆盖：表与视图是否建对、视图行数与原始层是否一致、视图字段是否等于白名单、
订单主键唯一、日 GMV 是否等于成交金额之和、客单价公式、退货率边界、
窗口函数是否一 SKU 一行、SQL 数据源与 Excel 数据源结构一致、质检与日报能否跑通。

### 踩坑记录

1. **外键把导入搞挂了**：给 `fact_order_item.sku_code` 加外键指向 `dim_sku`，
   结果 demo 里订单引用了 SKU0000~0002，商品表里没有，`IntegrityError` 全批失败。
   后来去掉外键，改 `LEFT JOIN` 查缺失。
2. **视图建表顺序**：`PRAGMA foreign_keys=ON` 时先 DROP 父表会失败，
   建表脚本里改成先关外键检查。
3. **中文列名**：原始层直接用中文列名（和 Excel 一致），建模层用英文列名（工程习惯），
   应用层再 alias 回中文 —— 三层各用各的，职责清楚。
