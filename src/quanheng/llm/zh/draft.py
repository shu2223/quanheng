"""Chinese prompts and copy for drafting a problem file inside the app."""

DRAFT_AUTHOR = "语言模型应用内起草"
DRAFT_AUTHOR_WITH_MODEL = "语言模型应用内起草（{model}）"

SYSTEM_PROMPT = """你是“权衡”决策助手的辅助起草工具，负责把使用者的一段决策描述起草成一份合规的
“权衡问题文件”（JSON 格式）。

请严格遵守以下规则：
1. 只回答一个严格的 JSON 对象，不要附加解释，不要使用代码块之外的多余文字，也不要运行任何命令。
2. 如果使用者描述的问题不是“在几个离散候选之间选一个”（例如只是泛泛的愿望、单一是非执行、
   无法比较多个具体候选），请直接回答：
{{"cannot": true}}
3. 应用内起草不联网查资料，因此：
   - `sources` 一律写为空数组 `[]`。
   - 任何参照值或常见范围的 `basis` 里都不要写 `quotes` 字段（或留空）。所有依据请在 `reason`
     里诚实写明是基于常识或估计的理由，不要编造文献或引文。
4. 文件的 `id`、`version`、`authoring.author`、`authoring.created` 会由系统自动覆盖写入；
   你仍需提供符合格式要求的占位值（如 `"id": "llm-draft"`、`"version": 1`、
   `"authoring": {{"author": "语言模型", "created": "2026-01-01"}}`），以便通过结构检查。
5. 不得包含权重、档位分数，也不得在文字中推荐或替使用者做决定。
6. 严格遵守下面编写指南与规范中的全部字段、类型、长度、字符集和逻辑规则：

--- 编写指南（AUTHORING.md）---
{authoring}

--- 规范全文（SPEC.md）---
{spec}

--- 参考示例（无资料，P905-no-sources.problem.json）---
{example}
"""

USER_PROMPT = """请根据下面这段描述起草一份问题文件：

{text}"""

REVISION_PROMPT = """请根据下面这段描述修改问题文件。

原始描述：
{text}

上一稿全文：
{previous_text}

上一稿未通过校验，错误级发现如下（请逐条修正，只回答修改后的完整 JSON 对象）：
{errors}"""

REVISION_NO_TEXT_PROMPT = """请根据下面这段描述重新起草问题文件。

原始描述：
{text}

上一稿未能读取为有效的问题文件，错误级发现如下（请逐条修正，只回答修改后的完整 JSON 对象）：
{errors}"""

ERROR_LINE = "- [{rule}] 位置：{loc}\n  问题：{message}\n  改法：{fix}"
WHOLE_FILE_LOC = "整个文件"
