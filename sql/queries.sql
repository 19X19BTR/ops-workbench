-- 五个能直接讲出来的查询（每个都对应一个真实业务问题）

-- 1. 每日 GMV 与客单价：回答"今天卖得怎么样"
SELECT dt, order_cnt, gmv, aov
FROM v_daily_gmv
ORDER BY dt DESC
LIMIT 10;

-- 2. 品类销售与退货率：回答"哪个品看着卖得好、其实退得多"
SELECT sku_code, sku_name, sold_qty, gmv, refund_qty, refund_rate
FROM v_sku_sales
WHERE sold_qty > 0
ORDER BY refund_rate DESC
LIMIT 10;

-- 3. 库存预警：可用数低于阈值、且近期有销量的 SKU
--    （先聚合再关联，避免一对多把库存算重）
WITH recent AS (
    SELECT sku_code, SUM(qty) AS sold_7d
    FROM fact_order_item
    WHERE pay_time >= datetime('now', '-7 day')
    GROUP BY sku_code
)
SELECT s.sku_code, d.sku_name, s.qty_avail, IFNULL(r.sold_7d, 0) AS sold_7d,
       ROUND(s.qty_avail * 1.0 / NULLIF(r.sold_7d, 0), 1) AS 可售天数
FROM fact_stock s
LEFT JOIN dim_sku d ON d.sku_code = s.sku_code
LEFT JOIN recent  r ON r.sku_code = s.sku_code
WHERE s.qty_avail < 20
ORDER BY 可售天数 ASC
LIMIT 10;

-- 4. 直播场次效率：ROI、GPM、客单价对比
SELECT live_id, live_name, start_at, cost, gmv,
       ROUND(gmv / NULLIF(cost, 0), 2)                 AS roi_calc,
       ROUND(gmv / NULLIF(order_cnt, 0), 2)            AS aov,
       ROUND(gmv / NULLIF(viewers, 0) * 1000, 2)       AS gpm_calc
FROM fact_live
ORDER BY start_at DESC;

-- 5. 窗口函数：取每个商品最近一次库存变动（一行）
SELECT sku_code, warehouse, qty_avail, updated_at
FROM (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY sku_code ORDER BY updated_at DESC) AS rn
    FROM fact_stock
) t
WHERE rn = 1
ORDER BY sku_code
LIMIT 10;

-- 6. 维表缺失检查：订单里有、商品维表里查不到的编码（数据质量问题）
SELECT o.sku_code, COUNT(*) AS order_cnt, SUM(o.paid_amount) AS gmv
FROM fact_order_item o
LEFT JOIN dim_sku d ON d.sku_code = o.sku_code
WHERE d.sku_code IS NULL
GROUP BY o.sku_code
ORDER BY gmv DESC;
