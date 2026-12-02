-- 直播数据：原始落地表
DROP TABLE IF EXISTS raw_live;
CREATE TABLE raw_live (
    "直播间ID" TEXT,
    "直播间名称" TEXT,
    "直播间标题" TEXT,
    "直播间状态" TEXT,
    "开播时间" TEXT,
    "直播结束时间" TEXT,
    "直播时长（秒）" TEXT,
    "整体消耗" TEXT,
    "整体支付ROI" TEXT,
    "整体成交金额" TEXT,
    "整体成交订单数" TEXT,
    "整体成交订单成本" TEXT,
    "GPM" TEXT,
    "直播间整体曝光次数" TEXT,
    "直播间整体观看人数" TEXT,
    "直播间观看人数" TEXT,
    "直播间观看人次" TEXT,
    "直播间商品曝光人数" TEXT,
    "直播间商品曝光次数" TEXT,
    "直播间商品点击人数" TEXT,
    "直播间成交人数" TEXT,
    "商品点击率（人数）" TEXT,
    "点击成交转化率（人数）" TEXT,
    "看播成交转化率（人数）" TEXT,
    "人均观看时长" TEXT,
    "直播间成交订单数" TEXT
);

-- 直播数据：应用层视图（字段名与 Excel 一致）
DROP VIEW IF EXISTS v_live;
CREATE VIEW v_live AS SELECT
    "直播间ID",
    "直播间名称",
    "直播间标题",
    "直播间状态",
    "开播时间",
    "直播结束时间",
    "直播时长（秒）",
    "整体消耗",
    "整体支付ROI",
    "整体成交金额",
    "整体成交订单数",
    "整体成交订单成本",
    "GPM",
    "直播间整体曝光次数",
    "直播间整体观看人数",
    "直播间观看人数",
    "直播间观看人次",
    "直播间商品曝光人数",
    "直播间商品曝光次数",
    "直播间商品点击人数",
    "直播间成交人数",
    "商品点击率（人数）",
    "点击成交转化率（人数）",
    "看播成交转化率（人数）",
    "人均观看时长",
    "直播间成交订单数"
FROM raw_live;

-- 订单列表：原始落地表
DROP TABLE IF EXISTS raw_orders;
CREATE TABLE raw_orders (
    "主订单编号" TEXT,
    "子订单编号" TEXT,
    "选购商品" TEXT,
    "商品名称" TEXT,
    "商品ID" TEXT,
    "商家编码" TEXT,
    "商品数量" TEXT,
    "商品金额" TEXT,
    "订单提交时间" TEXT,
    "支付完成时间" TEXT,
    "订单状态" TEXT,
    "售后状态" TEXT,
    "订单应付金额" TEXT,
    "成交金额" TEXT
);

-- 订单列表：应用层视图（字段名与 Excel 一致）
DROP VIEW IF EXISTS v_orders;
CREATE VIEW v_orders AS SELECT
    "主订单编号",
    "子订单编号",
    "选购商品",
    "商品名称",
    "商品ID",
    "商家编码",
    "商品数量",
    "商品金额",
    "订单提交时间",
    "支付完成时间",
    "订单状态",
    "售后状态",
    "订单应付金额",
    "成交金额"
FROM raw_orders;

-- 商品库存：原始落地表
DROP TABLE IF EXISTS raw_stock;
CREATE TABLE raw_stock (
    "商品编码" TEXT,
    "优先商品名称" TEXT,
    "抖店商品ID" TEXT,
    "关联状态" TEXT,
    "实际库存数" TEXT,
    "订单占有数" TEXT,
    "可用数" TEXT,
    "颜色及规格" TEXT,
    "仓位" TEXT,
    "分仓名称" TEXT,
    "库存更新时间" TEXT
);

-- 商品库存：应用层视图（字段名与 Excel 一致）
DROP VIEW IF EXISTS v_stock;
CREATE VIEW v_stock AS SELECT
    "商品编码",
    "优先商品名称",
    "抖店商品ID",
    "关联状态",
    "实际库存数",
    "订单占有数",
    "可用数",
    "颜色及规格",
    "仓位",
    "分仓名称",
    "库存更新时间"
FROM raw_stock;

-- 商品分类货盘：原始落地表
DROP TABLE IF EXISTS raw_catalog;
CREATE TABLE raw_catalog (
    "源表行号" TEXT,
    "商品编码" TEXT,
    "优先商品名称" TEXT,
    "聚水潭商品名称" TEXT,
    "类型候选" TEXT,
    "材质候选" TEXT,
    "颜色候选" TEXT,
    "规格原文" TEXT,
    "源颜色字段" TEXT,
    "实际库存数（源行）" TEXT,
    "可用数（源行）" TEXT,
    "抖店关联状态" TEXT,
    "分类状态" TEXT,
    "分类依据" TEXT,
    "图片链接" TEXT
);

-- 商品分类货盘：应用层视图（字段名与 Excel 一致）
DROP VIEW IF EXISTS v_catalog;
CREATE VIEW v_catalog AS SELECT
    "源表行号",
    "商品编码",
    "优先商品名称",
    "聚水潭商品名称",
    "类型候选",
    "材质候选",
    "颜色候选",
    "规格原文",
    "源颜色字段",
    "实际库存数（源行）",
    "可用数（源行）",
    "抖店关联状态",
    "分类状态",
    "分类依据",
    "图片链接"
FROM raw_catalog;
