-- 运营数据工作台 · SQLite 版表结构
-- 设计原则：按粒度拆表，一张表只存一种粒度，避免行膨胀

PRAGMA foreign_keys = OFF;  -- 建表阶段先关，避免删表顺序问题

-- 商品维表：一行一个 SKU
DROP TABLE IF EXISTS dim_sku;
CREATE TABLE dim_sku (
    sku_code    TEXT PRIMARY KEY,      -- 商家编码
    sku_name    TEXT NOT NULL,         -- 优先商品名称
    cost_price  REAL,                  -- 成本价（不出接口）
    spec        TEXT,                  -- 规格原文
    image_url   TEXT
);

-- 库存事实表：一行一个 SKU 的快照
DROP TABLE IF EXISTS fact_stock;
CREATE TABLE fact_stock (
    sku_code    TEXT NOT NULL,
    warehouse   TEXT,                  -- 分仓
    qty_real    INTEGER,               -- 实际库存
    qty_locked  INTEGER,               -- 订单占有
    qty_avail   INTEGER,               -- 可用数
    updated_at  TEXT,
    PRIMARY KEY (sku_code, warehouse),
    FOREIGN KEY (sku_code) REFERENCES dim_sku(sku_code)
);

-- 订单事实表：一行一个子订单（最小成交粒度）
DROP TABLE IF EXISTS fact_order_item;
CREATE TABLE fact_order_item (
    sub_order_no  TEXT PRIMARY KEY,    -- 子订单编号
    main_order_no TEXT NOT NULL,       -- 主订单编号
    sku_code      TEXT,
    sku_name      TEXT,                -- 冗余：保留下单时快照
    qty           INTEGER,
    item_amount   REAL,                -- 商品金额
    paid_amount   REAL,                -- 成交金额
    pay_time      TEXT,
    order_status  TEXT,
    after_sale    TEXT,
    buyer_phone   TEXT                 -- 敏感字段，只在内部表
    -- 注意：这里故意不加外键。
    -- 订单可能引用已下架/未建档的 SKU，硬加外键会导致整批导入失败。
    -- 用 LEFT JOIN 在视图里查"维表缺失"的异常数据，比让导入挂掉更实用。
);

-- 直播场次事实表：一行一场
DROP TABLE IF EXISTS fact_live;
CREATE TABLE fact_live (
    live_id     TEXT PRIMARY KEY,
    live_name   TEXT,
    start_at    TEXT,
    end_at      TEXT,
    cost        REAL,                  -- 整体消耗
    gmv         REAL,                  -- 整体成交金额
    order_cnt   INTEGER,
    roi         REAL,
    gpm         REAL,
    viewers     INTEGER
);

-- 应用层视图：日经营汇总（业务方直接查这个，不碰底层表）
DROP VIEW IF EXISTS v_daily_gmv;
CREATE VIEW v_daily_gmv AS
SELECT
    substr(pay_time, 1, 10)      AS dt,
    COUNT(DISTINCT main_order_no) AS order_cnt,
    SUM(paid_amount)             AS gmv,
    ROUND(SUM(paid_amount) * 1.0 / COUNT(DISTINCT main_order_no), 2) AS aov
FROM fact_order_item
WHERE order_status <> '已关闭'
GROUP BY substr(pay_time, 1, 10);

-- 应用层视图：SKU 销量与退货
DROP VIEW IF EXISTS v_sku_sales;
CREATE VIEW v_sku_sales AS
SELECT
    o.sku_code,
    s.sku_name,
    SUM(o.qty)                                   AS sold_qty,
    SUM(o.paid_amount)                           AS gmv,
    SUM(CASE WHEN o.after_sale <> '无' THEN o.qty ELSE 0 END) AS refund_qty,
    ROUND(SUM(CASE WHEN o.after_sale <> '无' THEN o.qty ELSE 0 END) * 1.0
          / NULLIF(SUM(o.qty), 0) * 100, 1)      AS refund_rate
FROM fact_order_item o
LEFT JOIN dim_sku s ON s.sku_code = o.sku_code
GROUP BY o.sku_code, s.sku_name;
