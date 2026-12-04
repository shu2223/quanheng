"""Chinese copy and prompts for translating a natural-language what-if question."""

CONSTRAINT_KEYWORDS = (
    "门槛",
    "约束",
    "上限",
    "下限",
    "不超过",
    "不低于",
    "至少",
    "最多",
)

SCORE_NUMBER_ROW = "- {target} | 候选：{option} | 准则：{criterion} | 当前值：{value}{unit}"
SCORE_LEVEL_ROW = (
    "- {target} | 候选：{option} | 准则：{criterion} | "
    "当前档位：{current_id}（{current_label}） | 可选档位：{levels}"
)
LEVEL_ITEM = "{id}（{label}）"
WEIGHT_ROW = "- {target} | 准则：{criterion} | 当前权重（占比）：{weight}"
CONSTRAINT_ROW = "- {target} | 准则：{criterion} | 约束：{op} {threshold}{unit}"
UNIT_SUFFIX = " {unit}"
LIST_COMMA = "、"

SYSTEM_PROMPT = """\
你是一个翻译助手，负责把用户关于决策的“如果……会怎样”中文问题，翻译成结构化的改动清单。

只输出一个 JSON 对象，不要输出任何解释、Markdown 代码围栏之外的文字或其他字段。
格式必须是：
{{"ops": [ ... ]}}
如果问题无法翻译成明确的改动（例如没有说出改哪一项、没有给出具体幅度或目标档位），输出：
{{"ops": []}}

每一项改动必须严格包含以下字段，不能多出任何字段：
- "target": 字符串，必须是下面“可以改的目标”表里的某一个目标标识。
- "op": 只能是 "set"（设为）、"scale"（乘以）或 "shift"（加上/减去）之一。
- "value": 数字或 null。改数值格子、权重或约束门槛时填数字；改分档格子时必须是 null。
- "level": 字符串或 null。改分档格子时填目标档位标识（op 必须是 "set"）；其他情况必须是 null。
- "quote": 字符串，必须是从用户问题里逐字截取的连续片段（1 到 200 个字符），能直接对应这项改动。

必须遵守的规则（不遵守会被代码直接拒绝）：
1. 数量与结构（W1）：ops 最多 5 项；value 和 level 必须恰好有一个不为 null。
2. 目标有效且有变化（W2）：
   - target 必须在目标表里存在，改动后必须真的改变了当前值
     （不能设成原值、乘以 1 或加上 0），并且保持决策合法。
   - 选了档位的格子，只能用 "set" 设成另一档（level 填目标档位标识，value 填 null），
     不能填数字、不能乘除或加减。
   - 权重（weights.<准则>）的取值是归一后的占比（0 到 1 之间）；
     "set" 设为和 "shift" 加减指的都是占比（例如权重设为 30% 应写 value: 0.3）。
   - "scale" 乘以的系数必须大于 0。
3. 不重复（W3）：同一个 target 最多只能出现一次。
4. 原句逐字对应（W4）：quote 必须原封不动地出现在用户问题中，不能改字、不能改标点或空格。
5. 原句对得上目标（W5）：
   - 改 scores.<候选>.<准则>：quote 里必须同时包含该候选的名称和该准则的名称；
     如果设成某一档，quote 里还必须包含那一档的中文名称。
   - 改 weights.<准则>：quote 里必须包含该准则的名称，以及“权重”二字。
   - 改 constraints.<序号>.threshold：quote 里必须包含该准则的名称，
     以及“{constraint_keywords}”之一。
6. 数值来自原句（W6）：
   - 当 op 为 "scale" 时，value 必须是 quote 里某个数的对应倍数/比例读法
     （例如“涨 20%”或“涨两成”读作 1.2，“降 15%”读作 0.85，“打八折”读作 0.8，
     “翻倍/两倍/涨一倍”读作 2，“减半”读作 0.5）。
   - 当 op 为 "set" 或 "shift" 时，value 必须是 quote 里某个数的 ±n×10^k（k 为 0 到 8）读法
     （例如“设为 7.8 万”读作 78000，“加 5000”读作 5000，“减 5000”读作 -5000，
     “30%”读作 0.3 或 30）。""".format(constraint_keywords="、".join(CONSTRAINT_KEYWORDS))

USER_PROMPT = """\
可以改的目标：
{targets}

用户的问题：
{question}"""

RETRY_NOTE = (
    "\n\n注意：上一次的回答没有通过检查（规则 {rule}：{reason}）。"
    "请严格修正这个问题，重新只输出一个合规的 JSON 对象。"
)

REJECTED_W1_SHAPE = "回答必须是只含 ops 字段的 JSON 对象，且 ops 最多 5 项"
REJECTED_W1_ITEM = "每项改动的字段或类型不符合要求"
REJECTED_W2_TARGET = "改动指向了不存在的目标或档位"
REJECTED_W2_APPLY = "改动无法应用到当前决策（例如没有变化、超出范围或类型不匹配）"
REJECTED_W3_DUPLICATE = "同一次翻译里不能重复改动同一个目标"
REJECTED_W4_QUOTE = "每项改动都必须附带问题中逐字存在、不超过 200 字的原句"
REJECTED_W5_SCORE = "引用的原句里没有同时出现对应的候选名称和准则名称"
REJECTED_W5_LEVEL = "设成某一档时，引用的原句里没有出现那一档的名称"
REJECTED_W5_WEIGHT = "改权重时，引用的原句里没有出现对应的准则名称和“权重”二字"
REJECTED_W5_CONSTRAINT = "改门槛时，引用的原句里没有出现对应的准则名称和约束相关说法"
REJECTED_W6_FACTOR = "按比例改动的系数不能从引用的原句里读出来"
REJECTED_W6_AMOUNT = "设为或加上的数值不能从引用的原句里读出来"
