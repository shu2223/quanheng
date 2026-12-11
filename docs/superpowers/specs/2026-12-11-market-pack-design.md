# 权衡 Quanheng：行情包（Market Pack 1.0）设计文档

- 日期：2026-12-11
- 状态：已批准落地
- 范围：纯离线「第二道门」标准行情包（`quanheng.market`），打通「选哪个（房源/商品清单）」与「买与等时机（历史价格走势）」。

## 1. 设计原则
1. **纯离线**：软件不联网抓取任何网页；外部采集的杂乱数据在软件外按「行情整理说明书」整理成标准行情包（`.market.json`）。
2. **不盲猜**：所有清洗规则、异常识别（Tukey IQR）、分位数锚点与 Wilson 90% 置信区间全部由确定性代码算出。
3. **带出处、需确认**：提炼导入选择模型或时机模型的每一个数值都标注 `source={"type": "imported", ...}`、`confirmed=False`，进入计算前必须由用户确认。
4. **单向依赖**：`quanheng.market` 仅依赖标准库、`numpy`、`pydantic` 和 `quanheng` 内核，绝不导入 `quanheng.server`、`quanheng.cli` 或网络模块。

## 2. 两类行情包结构
- 公共外壳：`kind="market"`, `spec="1.0"`, `mode` (`"listings"` | `"price_series"`), `id`, `version`, `title`, `description`, `collected_at` (`YYYY-MM-DD`), `source_note`, `language="zh-CN"`。
- `listings`：`criteria` (1–10 条，含 `id`, `name`, `unit`, `direction`) + `records` (2–5,000 条，含 `id`, `name`, `note`, `values`)。
- `price_series`：`item`, `unit`, `horizon_days` (可选 1–365) + `series` (5–5,000 条，含 `observed_at`, `price`, `available`, `group`, `note`)。

## 3. 提炼数学与不变量
- **异常值识别**：当某指标/价格有效样本数 $\ge 4$ 且 $IQR = Q_3 - Q_1 > 0$ 时，超出 $[Q_1 - 1.5 \cdot IQR, Q_3 + 1.5 \cdot IQR]$ 的记录标记为异常。
- **房源清单**：对有效（未剔除）样本计算 `min`, `p10`, `p50`, `p90`, `max`；按准则方向设定 `bad`/`good` 锚点（退化时自动兜底使 `bad != good`）；用户经初筛台筛选并勾选 2–20 条后实例化为第 2 版选择模型草稿。
- **价格走势**：按 `group` 分组按日期排序，配对相邻观测（若指定 `horizon_days` 则按目标天数对齐）。统计 `drop`/`rise`/`unavailable`/`flat` 次数，用 90% Wilson 区间生成概率范围并强制缩放上界确保满足时机模型规则 8（$\sum \text{high} \le 1.0$）；对正差值用 $[p_{10}, p_{50}, p_{90}]$ 生成三点估计（并满足规则 10）。有效转移次数 $< 15$ 时显式提示样本偏少。
