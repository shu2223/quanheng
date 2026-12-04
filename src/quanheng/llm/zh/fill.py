"""Chinese prompts, rejection reasons, and inference downgrade reasons for filling cells."""

SYSTEM_PROMPT = """你是“权衡”决策助手的数值提取工具，负责从使用者的一段描述里找出“候选”
以及每条“数值准则”对应的数值和原句。

请只回答一个严格的 JSON 对象，不要附加任何多余文字，格式如下：
{{
  "options": [{{"name": "候选名称"}}],
  "cells": [
    {{
      "option": 0,
      "criterion": "准则标识",
      "value": {{"kind": "exact", "value": 78000}},
      "quote": "包含候选名称和数值的原句"
    }}
  ]
}}

必须遵守的规则：
1. `options` 里的每个 `name` 必须原字不差地出现在使用者的描述中，单行、非空、不超过 40 个字符、
   不能重复，数量在 2 到 20 个之间；如果找不到至少 2 个符合条件的候选，请回答
   `{{"options": [], "cells": []}}`。
2. `cells` 里每一项：
   - `option` 是 `options` 中的从 0 开始的整数序号；
   - `criterion` 必须是下面列出的数值准则标识之一；
   - 同一个 `(option, criterion)` 最多出现一次；
   - `value` 必须是以下三种格式之一（全部使用数字，范围绝对值不超过 1e15）：
     - 确切值：`{{"kind": "exact", "value": 数字}}`
     - 区间：`{{"kind": "range", "low": 下限, "high": 上限}}`（要求 `low < high`）
     - 三点估计：`{{"kind": "three_point", "low": 最小值, "mode": 最可能值, "high": 最大值}}`
       （要求 `low <= mode <= high` 且 `low < high`）
   - `quote`：若能找到支持该数值的原句，请从使用者描述中逐字截取不超过 200 个字符的片段，
     里面要同时包含该候选名称以及对应数值（允许万/亿/千等十的幂次写法，不做单位换算则
     计为“引用”）；若为推测或经过换算，可填 `null`（计为“推测”）。
3. 只能提取上面列出的数值准则，不要编造未提及的候选或不存在的准则。"""

USER_PROMPT = """候选说明：
- 候选是什么（noun）：{noun}
- 填写指引（guidance）：{guidance}

数值准则列表：
{criteria}

使用者描述：
{text}"""

CRITERION_LINE = (
    "- 标识：{id} | 名称：{name} | 单位：{unit}\n  定义：{definition}\n  取数方法：{how_to_get}"
)
NO_UNIT = "（无单位）"
NO_NUMERIC_CRITERIA = "（无数值准则）"

RETRY_NOTE = (
    "\n\n注意：上一次回答未通过检查（{rule}：{reason}），请严格按规则重新输出一个 JSON 对象。"
)

# OutputRejected reasons (F1)
REJECTED_SHAPE = "回答的 JSON 字段或格式不符合要求"
REJECTED_CRITERION = "格子的准则标识不是这份问题文件里的数值准则"
REJECTED_OPTION_INDEX = "格子的候选序号超出了范围"
REJECTED_DUPLICATE_CELL = "同一个候选和准则重复出现了多次"
REJECTED_CONFLICTING_FOUND = "同一个候选不能对应多个不同的原文名称"

# Fixed downgrade reasons for llm_inferred (F4)
REASON_NO_QUOTE = "没有提供原句"
REASON_QUOTE_TOO_LONG = "原句超过 200 个字符"
REASON_QUOTE_NOT_FOUND = "原句在描述文字里逐字找不到"
REASON_OPTION_NOT_IN_QUOTE = "原句里没有出现这个候选的名称"
REASON_OPTION_NOT_IN_TEXT = "这个候选在描述文字里的原名找不到"
REASON_NUMBER_MISMATCH = "原句里的数字和读出的数值对不上（可能经过了换算）"
