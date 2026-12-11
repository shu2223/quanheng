"""Chinese copy shared by every kind of model, and the commands that use it.

The copy of the other parts lives next to them: `quanheng/problem/zh.py` for problem files,
`quanheng/timing/zh.py` for the timing model, `quanheng/llm/zh/` for the in-app LLM.
"""

PATCH_ANCHOR = "锚点不是假设追问的目标"
PATCH_VALUE_OR_LEVEL = (
    "每项修改要么给一个数值（value），要么给一个档位（level）：不能两个都给，也不能都不给"
)
PATCH_LEVEL_ITEM = "{id}（{label}）"
PATCH_LEVEL_ONLY = (
    "{target} 选的是档位，只能设为另一档（--set 目标=档位标识）。"
    "数字、乘以、加上对档位没有意义。可选的档位：{levels}"
)
PATCH_LEVEL_UNKNOWN = "{target} 没有档位 {level}。可选的档位：{levels}"
PATCH_NOT_LEVEL_CELL = "{target} 不是选了档位的格子，不能设为档位 {level}，请给一个数值"
PATCH_INVALID = "改过之后的决策不成立，没有计算"
PATCH_NO_CHANGE = "{target} 本来就是 {now}，这项修改什么也没有改变"

# ---- 档位 ----
LEVEL_NAMES = {
    "clear": "明确",
    "leaning": "倾向",
    "toss_up": "难分高下",
    "mostly_infeasible": "多数情况下没有可行方案",
}

# ---- 结论 ----
VERDICT_DECISIVE = "{level} {winner}　{winner} 在 {p} 的情况下胜出（{err}）"
VERDICT_TOSS_UP = "难分高下　{winner} 略占上风，在 {p} 的情况下胜出（{err}）"
VERDICT_INFEASIBLE = "多数情况下没有可行方案　{p} 的情况下没有任何候选满足全部硬约束"
REMINDER = "在你给出的范围和偏好之内成立，不代表事后一定更好。"
SOME_INFEASIBLE = "有 {p} 的情况下没有任何候选可行。"
OPTION_INFEASIBLE = "{option} 有 {p} 的情况不满足硬约束。"

# ---- 贡献 ----
CONTRIB_TITLE = "为什么是 {leader}（按中心值计算，{leader} 相对 {second} 的各项贡献）"
CONTRIB_LINE = "{criterion} {diff}"
CENTRAL_DISAGREES = "注意：按中心值计算是 {option} 领先，与抽样结果不一致，以抽样结果为准。"

# ---- 翻盘点 ----
TIPPING_TITLE = "什么会让结论翻转"
TIPPING_SCORE = "{option} 的“{criterion}”{direction} {value}{unit}（你填的是 {stated}）"
TIPPING_WEIGHT = "“{criterion}”的权重{direction} {value}（现在是 {current}）"
TIPPING_SCORE_AT_CURRENT = (
    "如果 {option} 的“{criterion}”确定就是 {value}{unit}（你填的中心值），结论就会翻转"
)
TIPPING_WEIGHT_AT_CURRENT = "如果“{criterion}”的权重确定就是 {value}，结论就会翻转"
TIPPING_MORE = "另有 {k} 个输入也会翻转结论，但临界值离你填的值更远"
TIPPING_REST = "其余 {n} 个输入在参照范围内怎么变都不会翻转结论"
TIPPING_NONE = "在参照范围内，任何单个输入怎么变都不会翻转结论"
BELOW = "低于"
ABOVE = "高于"
TIPPING_LEVEL = (
    "如果 {option} 的“{criterion}”是“{level}”{beyond}，结论就会翻转（你选的是“{current}”）"
)
OR_WORSE = "或更差"
OR_BETTER = "或更好"

# ---- 信息 ----
INFO_TITLE = "最值得补的信息"
INFO_SCORE = (
    "{option} 的“{criterion}”：在你给的范围低端时 {leader} 的胜出率是 {low}，高端时是 {high}"
)
INFO_WEIGHT = "“{criterion}”有多重要：权重偏低时 {leader} 的胜出率是 {low}，偏高时是 {high}"
INFO_NONE = "没有哪一个输入单独弄准后会明显改变把握。"

# ---- 注意 ----
OUTSIDE_ANCHORS = "注意：{option} 的“{criterion}”超出了你设的参照范围。"
POOR_CONSISTENCY_NOTE = "注意：两两比较的结果前后不够一致，权重的波动已放大。"

# ---- 约束差距 ----
GAP_TITLE = "放宽哪条约束最容易得到可行方案"
GAP_LINE = "“{criterion}” {op} {threshold}：最接近的是 {option}，还差 {gap}{unit}"
GAP_LINE_CENTRAL_MET = (
    "“{criterion}” {op} {threshold}：按中心值 {option} 能满足，但抽样中多数情况下不满足"
)

# ---- 假设 ----
ASSUMPTIONS_TITLE = "这次计算的假设"
ASSUMPTION_INDEPENDENT = "各个不确定的输入相互独立"
ASSUMPTION_UNIFORM_RANGE = "只给了范围的输入，范围内每个值同样可能"
ASSUMPTION_TRIANGULAR_THREE_POINT = "给了最可能值的输入，越靠近最可能值越可能"
ASSUMPTION_LINES = (
    ASSUMPTION_INDEPENDENT,
    "数值按“差”和“好”两个参照值线性换算成分数",
    ASSUMPTION_UNIFORM_RANGE,
    ASSUMPTION_TRIANGULAR_THREE_POINT,
    "权重按你选的把握程度上下浮动",
)

ASSUMPTION_LEVEL_SCORES = "分档准则各档的分数是你设定的偏好，没改过的按等距计算"
ASSUMPTION_DEPENDENCY = "“{a}”和“{b}”有关联，计算时仍按相互独立处理。问题文件作者的说明：{note}"

# ---- 参照值的来历 ----
ORIGINS_TITLE = "参照值的来历"
SIDE_NAMES = {"bad": "差", "good": "好"}
ORIGIN_ANCHOR = {
    "confirmed": "“{criterion}”的“{side}”是 {value}{unit}：问题文件的建议，你已确认",
    "changed": (
        "“{criterion}”的“{side}”是 {value}{unit}：你改过，问题文件建议的是 {suggested}{unit}"
    ),
    "unconfirmed": "“{criterion}”的“{side}”是 {value}{unit}：问题文件的建议，尚未确认",
}
ORIGIN_ORDER = {
    "confirmed": "“{criterion}”的档位从差到好是 {order}：问题文件的建议，你已确认",
    "changed": "“{criterion}”的档位从差到好是 {order}：你调整过，问题文件建议的是 {suggested}",
    "unconfirmed": "“{criterion}”的档位从差到好是 {order}：问题文件的建议，尚未确认",
}
LEVEL_ARROW = " → "
ORIGIN_REASON = "理由：{reason}"
ORIGIN_QUOTE = "引文（未经核实）：“{text}”——{source}"
ORIGIN_QUOTE_SOURCE = "{title}（{details}）"
ORIGIN_QUOTE_ACCESSED = "{date} 查阅"
LIST_COMMA = "，"

# ---- 文字讲解的缩进（只用于命令行） ----
BULLET = "  · "
INDENT = "  "
NUMBERED = "  {n}. "
DETAIL = "    "

# ---- 末行 ----
META_LINE = "抽样 {samples} 次，种子 {seed}，引擎 {engine}，NumPy {numpy}"
META_PROBLEM = "，问题文件 {id} 第 {version} 版"

# ---- 数值写法 ----
RANGE_TEXT = "{low}–{high}"
THREE_POINT_TEXT = "{low}–{high}，最可能 {mode}"

# ---- 假设追问 ----
WHATIF_SCORE_TARGET = "{option} 的“{criterion}”"
WHATIF_WEIGHT_TARGET = "“{criterion}”的权重"
WHATIF_CONSTRAINT_TARGET = "“{criterion}”的门槛"
WHATIF_CHANGE = "{target}：{before} → {after}"
WHATIF_BEFORE = "之前：{verdict}"
WHATIF_AFTER = "之后：{verdict}"
WHATIF_FLIPPED = "结论翻转了。"
WHATIF_NOT_FLIPPED = "结论没有翻转。"

# ---- 命令行与决策文件 ----
FILE_NOT_FOUND = "找不到文件：{path}"
FILE_UNREADABLE = "无法读取文件 {path}：{reason}"
FILE_NOT_UTF8 = "文件 {path} 不是 UTF-8 编码"
FILE_EMPTY = "文件 {path} 是空的"
FILE_BAD_JSON = "文件 {path} 不是合法的 JSON：{reason}"
FILE_NOT_OBJECT = "文件 {path} 的最外层必须是一个 JSON 对象"
FILE_WRONG_KIND = '文件 {path} 的 kind 必须是 "choice"，现在是 {kind}'
FILE_WRONG_KIND_ANY = '文件 {path} 的 kind 必须是 "choice"、"timing" 或 "allocation"，现在是 {kind}'
FILE_INVALID = "文件 {path} 内容有误："
FILE_CANNOT_WRITE = "无法写入文件 {path}：{reason}"
FILE_NOT_ENCODABLE = "内容里有无法保存成 UTF-8 的字符，没有写入文件 {path}"
FILE_UNFINISHED = "文件 {path} 是一份还没有填完的决策草稿，以下位置还空着："
SAMPLES_NOT_INT = "抽样次数必须是整数：{value}"
SAMPLES_OUT_OF_RANGE = "抽样次数必须在 {low} 到 {high} 之间：{value}"
SEED_NOT_INT = "种子必须是整数：{value}"
SEED_NEGATIVE = "种子必须是非负整数：{value}"
PATCH_MISSING_EQUALS = "格式应为 目标=数值：{value}"
PATCH_NOT_NUMBER = "等号后面必须是数字：{value}"
WHATIF_NO_OPS = "whatif 至少需要一个 --set、--scale 或 --shift"
UNCONFIRMED_HEADER = "以下数值尚未确认，引擎拒绝计算（请先确认，把 confirmed 改为 true）："
UNCONFIRMED_SUGGESTIONS_HEADER = (
    "以下内容尚未确认，引擎拒绝计算（criteria 开头的是问题文件建议的参照值或档位顺序，"
    "核对之后把它的 state 改为 confirmed；scores 开头的是数值，把 confirmed 改为 true）："
)
ERROR_PREFIX = "错误："

# ---- 数的大小 ----
NUMBER_TOO_LARGE = "这个数太大了：决策里的数，绝对值不能超过 10 的 15 次方（1,000,000,000,000,000）"
SCORE_TOO_FAR = (
    "{option} 的“{criterion}”是 {value}{unit}，离两个参照值太远："
    "比“差”到“好”这段距离的 10 的 15 次方倍还远，没法换算成分数。请检查这个数和两个参照值的单位"
)

# ---- 决策文件第 2 版 ----
SCHEMA_TOO_NEW = (
    "这份决策文件是第 {found} 版，这个版本的权衡只认识到第 {known} 版。请更新权衡之后再打开。"
)
V1_HAS_V2_FIELD = (
    "{place} 是第 2 版决策文件才有的字段，而这份文件是第 1 版（schema_version 是 1，或者没有写）"
)
ANCHORS_MISSING = (
    "缺少 anchors：第 2 版的决策文件里，数值准则的两个参照值都要写明来历，缺了不会被当作已确认"
)
ANCHORS_ON_LEVELS = "分档准则不能有 anchors，它的来历写在 level_order 里"
LEVEL_ORDER_MISSING = "缺少 level_order：分档准则的档位顺序要写明来历，缺了不会被当作已确认"
LEVEL_ORDER_ON_NUMBER = "level_order 只能写在分档准则上（有 levels 的准则）"
ANCHOR_NOT_SUGGESTED = (
    "{side} 现在是 {value}，当初建议的是 {suggested}，状态却是 {state}。"
    "改过的值，状态要写成 changed"
)
ORDER_NOT_SUGGESTED = (
    "档位现在的顺序是 {value}，当初建议的是 {suggested}，状态却是 {state}。"
    "调整过的顺序，状态要写成 changed"
)
LEVELS_SCALE = "分档准则的 bad 必须是 {bad}，good 必须是 {good}"
LEVELS_COUNT = "档位要有 {low} 到 {high} 个，现在是 {count} 个"
LEVEL_ID_DUPLICATE = "档位标识 {level} 重复"
LEVEL_FIRST_SCORE = "最差一档（第一个）的分数必须是 {bad}，现在是 {value}"
LEVEL_LAST_SCORE = "最好一档（最后一个）的分数必须是 {good}，现在是 {value}"
LEVEL_SCORES_DESCEND = "档位的分数从差到好不能下降：{level} 的分数 {value} 比前一档的 {previous} 低"
CELL_LEVEL_NOT_LEVELS = "{place} 带有档位 {level}，但准则 {criterion} 不是分档准则"
CELL_LEVEL_UNKNOWN = "{place} 的档位 {level} 不在准则 {criterion} 的档位表里"
CELL_LEVEL_NOT_EXACT = "{place} 选了档位 {level}，取值就必须是确定值，也就是这一档的分数"
CELL_LEVEL_SCORE = "{place} 选的是档位 {level}，取值必须是这一档的分数 {score}，现在是 {value}"
CELL_LEVEL_SOURCE = "{place} 选了档位 {level}，来源就必须是手填（user_input）"
CONSTRAINT_ON_LEVELS = "constraints.{index} 不能加在分档准则 {criterion} 上"
FROM_PROBLEM_WITHOUT_PROBLEM = (
    "criteria.{index} 标明来自问题文件（from_problem），但这份决策文件没有 problem"
)
DEPENDENCY_UNKNOWN = "dependencies.{index} 引用了不存在的准则 {criterion}"
DEPENDENCY_SAME = "dependencies.{index} 的两条准则不能是同一条"

# ---- 问题文件 ----
DRAFT_OPTION_COUNT = (
    "候选要有 {low} 到 {high} 个，现在是 {count} 个（每个候选用一个 --option 名称）"
)
DRAFT_OPTION_BLANK = "第 {n} 个候选的名称是空的"
DRAFT_OPTION_DUPLICATE = "第 {n} 个候选的名称和第 {first} 个重复：{name}"
DRAFT_OPTION_NEWLINE = "第 {n} 个候选的名称里有换行，名称只能写成一行"
DRAFT_OPTION_BAD_CHARS = (
    "第 {n} 个候选的名称里有不允许出现的字符：{chars}。它们多半是复制粘贴带进来的，"
    "肉眼看不见，请删掉后重新输入"
)
DRAFT_OPTION_TOO_LONG = "第 {n} 个候选的名称有 {length} 个字符，超过了 {limit} 个的上限"
DRAFT_OPTION_UNREADABLE = "第 {n} 个候选的名称里有无法保存的字符（编码不对），请重新输入"
DRAFT_EXISTS = "文件 {path} 已经存在。为了不盖掉填到一半的决策，换一个文件名，或者先把它移走"
DRAFT_WRITTEN = (
    "决策草稿已写入 {path}。接下来：填上每个候选的数值；逐条核对问题文件建议的参照值和"
    "档位顺序，同意就把它的 state 改为 confirmed；然后运行 quanheng solve {path}"
)
KIT_WRITTEN = "编写套件已写入 {directory}，共 {count} 个文件。从 AUTHORING.md 读起。"

# ---- 沿用上次的（设计 9.7）----
CARRY_ANCHOR = {
    "confirmed": "“{criterion}”的“{side}”：沿用上次确认的 {value}{unit}",
    "changed": (
        "“{criterion}”的“{side}”：沿用上次你改成的 {value}{unit}"
        "（问题文件建议的是 {suggested}{unit}）"
    ),
}
CARRY_ORDER = {
    "confirmed": "“{criterion}”的档位：沿用上次确认的顺序（{order}）和各档的分数（{scores}）",
    "changed": "“{criterion}”的档位：沿用上次你调整过的顺序（{order}）和各档的分数（{scores}）",
}
CARRY_SCORES_COMMA = "、"
CARRY_NAMES_COMMA = "、"
CARRY_NAME = "“{name}”"
CARRY_WEIGHTS = "权重：沿用上次你设定的权重和把握程度"
CARRY_WEIGHTS_PAIRWISE = "权重：沿用上次你设定的权重和把握程度，连同两两比较的记录"
CARRY_LEVELS_THEN = "（上次问题文件给的是 {order}）"
NOT_CARRIED_CRITERION = "“{criterion}”没有沿用，要重新确认：{why}"
NOT_CARRIED_ANCHOR = "“{criterion}”的“{side}”没有沿用，要重新确认：{why}"
NOT_CARRIED_ORDER = "“{criterion}”的档位顺序没有沿用，要重新确认：{why}"
NOT_CARRIED_WEIGHTS = "权重没有沿用，从默认值开始：{why}"
CARRY_THEN_UNIT = "，单位是 {unit}"
CARRY_WHY = {
    "absent": (
        "上次的决策里没有这条出自问题文件的准则（它是这次新加的，或者上次被删掉了、改过名称或单位）"
    ),
    "ambiguous": "上次的决策里有不止一条准则对应它，分不清该沿用哪一条",
    "kind_differs": "它的填法和上次不同（一次是填数值，一次是选档位）",
    "text_differs": "它的名称或单位和上次不同（上次叫“{then_name}”{unit}）",
    "notes_differ": (
        "问题文件对它的说明和上次不同（定义、为什么要比、怎么取数，或者某一档的说明）"
    ),
    "file_gone": (
        "上次用的是这个问题的另一份文件，那份文件已经不在问题库里，"
        "没法知道它对这条准则的说明有没有变"
    ),
    "no_record": "上次的决策没有记下问题文件当时的建议，没法比较",
    "was_unconfirmed": "上次并没有确认它",
    "suggestion_differs": "问题文件这次建议的是 {this}{unit}，上次建议的是 {then}{unit}",
    "basis_differs": "问题文件这次给的依据和上次不同",
    "would_flip": (
        "上次你把它改成了 {value}{unit}，这次另一个参照值是 {other}{unit}，"
        "两个放在一起，好坏的方向就和问题文件说的不一样了"
    ),
    "would_equal": (
        "上次你把它改成了 {value}{unit}，这次另一个参照值也是 {other}{unit}，"
        "两个值一样，就分不出好坏了"
    ),
    "levels_differ": "档位和上次不同{then}",
    "level_names_differ": "有档位的名称和上次不同",
    "weights_default": "上次的权重没有设定过，用的是默认值",
    "criteria_differ": "两次的准则不一样",
    "scales_differ": (
        "{criteria}和上次不完全一样（参照值、档位、名称、单位或问题文件的说明有不同），"
        "而权重是照上次的设的"
    ),
}

# ---- 本地服务 ----
SERVE_STARTED = "权衡已启动：{url}\n按 Ctrl+C 停止。"
SERVE_DEV_STARTED = "权衡接口已启动（开发模式）：{url}\n前端开发服务器的地址：{origins}"
SERVE_PORT_BUSY = "端口 {port} 已被占用，换一个端口，或者不带 --port 让权衡自己挑一个"
SERVE_PORT_OUT_OF_RANGE = "端口必须在 1 到 65535 之间：{value}"
SERVE_DEV_NEEDS_TOKEN = (
    "开发模式需要用环境变量 QUANHENG_TOKEN 指定令牌（web/scripts/dev.mjs 会自动设置）"
)
SERVE_STORAGE_ERROR = "读写数据目录时出错：{error}"
API_FORBIDDEN = "拒绝访问：只接受来自本机权衡页面的请求"
API_NOT_FOUND = "找不到这个决策"
API_DECISION_UNREADABLE = (
    "这份决策的文件里有编码不对的字符，没法打开。它不是权衡存下的，多半是用别的工具改过。"
    "可以删掉它，或者另存一份新的盖过它"
)
API_DECISION_CONFLICT = "这份决策刚才在别的标签页里被改过，这次没有覆盖；请刷新页面查看最新内容"
API_STORAGE = (
    "读写数据目录时出错，这一步没有完成。请检查存放决策和问题文件的目录能不能写、"
    "磁盘有没有满，然后再试一次"
)
API_UNENCODABLE = "内容里有无法保存的字符（编码不对），请重新输入"
API_TOO_LARGE = "决策内容太大，超过了 {limit} 字节"
API_BODY_TOO_LARGE = "请求的内容太大：不能超过 {limit} 字节"
API_NO_SUCH_ROUTE = "没有这个接口"
API_METHOD_NOT_ALLOWED = "这个接口不接受 {method} 请求"
API_INVALID = "内容有误"
API_SCALE = "有的数离它的两个参照值太远，没法换算成分数，没有计算"
API_SOLVE_TOO_LARGE = "候选、准则和抽样次数乘起来太大，没有计算；请减少抽样次数"
TOO_MANY_OPTIONS = "候选最多 {limit} 个"
TOO_MANY_CRITERIA = "准则最多 {limit} 条"
API_UNCONFIRMED = "还有未确认的数值，引擎拒绝计算"
API_UNCONFIRMED_SUGGESTIONS = (
    "还有未确认的内容，引擎拒绝计算。问题文件建议的参照值和档位顺序要逐条确认"
)
API_PROBLEM_NOT_FOUND = "问题库里没有这份问题文件"
API_PROBLEM_TOO_LARGE = "文件太大：问题文件不能超过 {limit} 字节（规则 P002）"
API_PROBLEM_INVALID = "这份文件不是合规的问题文件，没有导入"
API_PROBLEM_INVALID_CUT = (
    "这份文件不是合规的问题文件，没有导入。校验一共有 {total} 条发现，这里只列出其中 {shown} 条"
)
API_OPTION_COUNT = "候选要有 {low} 到 {high} 个，现在是 {count} 个"
API_CARRY_OVER_CHANGED = (
    "可以沿用的那份决策变了：它被改过或删掉了，或者有了更新的一份。"
    "这次没有新建决策，请重新看一下要不要沿用"
)
UI_NOT_BUILT_TITLE = "界面还没有构建"
UI_NOT_BUILT_BODY = (
    "从源码运行时，需要先构建界面：在 web 目录里运行 npm ci 和 npm run build，然后刷新本页。"
    "接口已经可以使用。"
)
API_RESCALE_UNKNOWN = "权重里没有准则 {criterion}"
API_RESCALE_EQUAL = "锚点的“差”和“好”不能相等"
API_RESCALE_NEGATIVE = "权重必须是非负数，且合计大于 0"
API_RESCALE_TOO_FAR = "新旧两组参照值的间距差得太悬殊，权重没法按原来的比例换算"
API_RESCALE_FLIPPED = "锚点方向反了：“好”必须留在“差”的同一侧，权重无法按原来的比例换算"
