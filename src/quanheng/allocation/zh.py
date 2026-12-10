"""All Chinese copy of the allocation model: validation, warnings, explanations, and what-if."""

# ---- 校验（5.7）：每条都带位置，位置由调用的地方给出 ----
SCHEMA_VERSION_BAD = "schema_version 必须是整数 1（不能是 true、1.0，也不能不写）"
SCHEMA_TOO_NEW = (
    "这份分配模型文件是第 {found} 版，这个版本的权衡只认识到第 {known} 版。需要更新权衡之后再打开。"
)
LEVEL_NOT_ALLOWED = "分配模型的数值不带档位（level）：档位是选择模型的概念"
DUPLICATE_CATEGORY_ID = "类别的标识 {cid} 重复"
CHOICE_ID_COLLIDES = "候选组的标识 {cid} 和类别的标识重名，它们在权重里不能用同一个标识"
DUPLICATE_OPTION_ID = "候选的标识 {oid} 重复"
TOO_FEW_FLEXIBLE = "可调类别至少要有 {low} 个，现在只有 {count} 个：只有一个去处就没有什么可分的"
TOO_MANY_WEIGHTED = "可调类别加上候选组最多只能有 {high} 项，现在是 {count} 项"
TOO_MANY_CATEGORIES = "类别总数最多 {high} 个，现在是 {count} 个"
BOUNDS_NEGATIVE = "下限不能小于 0，现在是 {value}"
BOUNDS_ORDER = "下限必须小于上限，现在是 {lower} 和 {upper}"
HALF_OUT_OF_RANGE = "半程点必须落在从下限到上限的 1% 到 49% 之间（不含中点以上），现在写的是 {text}"
HALF_MUST_BE_USER_INPUT = (
    "半程点是你的偏好，来源必须是手填（user_input），不能由文件或语言模型代替填写"
)
TOTAL_NOT_POSITIVE = "总量的下限必须大于 0，现在写的是 {text}"
AMOUNT_NEGATIVE = "金额的下限不能小于 0，现在写的是 {text}"
OPTION_VALUE_RANGE = "候选本身的分数必须在 0 到 10 之间（含两端），现在写的是 {text}"
BY_OPTION_NEEDS_CHOICE = "有随候选而定的类别时，必须给出候选组（choice）"
CHOICE_NEEDS_BY_OPTION = "有候选组时，至少要有一个随候选而定的类别（by_option）"
OPTION_COUNT = "候选要有 {low} 到 {high} 个，现在是 {count} 个"
OPTION_AMOUNTS_MISMATCH = (
    "候选 {option} 的 amounts 必须正好包含全部随候选而定的类别（{expected}），现在是 {found}"
)
WEIGHTS_KEYS_MISMATCH = (
    "weights.values 的键必须正好是可调类别和候选组的标识（{expected}），现在是 {found}"
)
LOOKS_LIKE_ALLOCATION = '看起来是分配模型的文件，缺少 "kind": "allocation"'

# ---- 档位与位置名称 ----
PLAN_LEVEL_NAMES = {
    "firm": "明确",
    "rough": "大致确定",
    "wide": "说不准",
    "infeasible": "多数情况下不够分",
}
PLAN_LABEL_SHORT = {
    "firm": "明确",
    "rough": "大致",
    "wide": "说不准",
    "infeasible": "不够分",
}
NONE_FEASIBLE_LEVEL = "没有可行方案"
VERDICT_CHOICE_INFEASIBLE = "多数情况下没有可行方案　{p} 的情况下没有任何候选够分"

# ---- 结论与提醒（7.1） ----
VERDICT_CHOICE_WINNING = "“胜出”指：按每次抽样的数值把{unit_noun}分到最好之后，总的好处最高。"
VERDICT_PLAN_FIRM = (
    "{prefix}分法明确　每一类的建议区间都不超过总量的 {threshold}"
    "（最宽的是“{category}”，占 {share}）"
)
VERDICT_PLAN_ROUGH = "{prefix}分法大致确定　最宽的是“{category}”，建议区间占总量的 {share}"
VERDICT_PLAN_WIDE = "{prefix}分法说不准　“{category}”的建议区间占了总量的 {share}"
VERDICT_PLAN_INFEASIBLE = (
    "多数情况下不够分　在 {share} 的情况下，总量扣掉固定的部分之后，不够各类的下限"
)
VERDICT_FOR_OPTION_PREFIX = "选 {option} 时，"
REMINDER = (
    "在你给出的范围、曲线和权重之内成立。曲线和权重是你的偏好，"
    "是这类模型里最主观的部分；不代表事后一定更好。"
)

# ---- 建议的分法（7.2） ----
PLAN_TITLE = "建议的分法（{whom}可分配 {allocatable}）"
PLAN_TITLE_GLOBAL = "建议的分法（可分配 {allocatable}）"
PLAN_OPTION_PREFIX = "选 {option} 时，"
PLAN_LINE = "{name}　{central}（{low}–{high}）{unit}　{level}"
PLAN_LINE_EXACT = "{name}　{central}{unit}　{level}"
PLAN_WHAT_INTERVAL = "括号里是建议区间：在你给的范围之内抽样，九成情况下最优的金额落在里面"
PLAN_NO_CORNER = (
    "每一类的区间是分别统计的，不能每类都取下端或都取上端。"
    "要一个加起来正好等于总量的分法，用括号外的数"
)
PLAN_PINNED_LOWER = "“{name}”在 {share} 的情况下顶着下限 {limit}：是下限决定了它，不是曲线"
PLAN_PINNED_UPPER = "“{name}”在 {share} 的情况下顶着上限 {limit}：是上限拦住了它，不是曲线"
PLAN_SURPLUS = "有 {share} 的情况下各类都到了上限，还有剩（多在 {low}–{high}{unit}之间）"
PLAN_SURPLUS_EXACT = "各类都到了上限，还剩 {amount}{unit}"
PLAN_ENDPOINT_SE = "区间两端各有抽样误差，最大约 ±{se}{unit}"
SHORTFALL_TITLE = "按中心值还差多少"
SHORTFALL_LINE = "{prefix}各类的下限合计 {need}，可分配的只有 {have}，还差 {gap}"
OTHER_OPTION_TITLE = "如果选 {option}（可分配 {allocatable}）"
OTHER_OPTION_INFEASIBLE = (
    "如果选 {option}（够分的抽样占比 {share}，不足 {min_count} 次，无法给出建议区间）"
)

# ---- 为什么（7.3） ----
WHY_PLAN_TITLE = "为什么这样分（按中心值计算）"
WHY_PLAN_TITLE_FOR_OPTION = "选 {option} 时，为什么这样分（按中心值计算）"
WHY_PLAN_PRINCIPLE = "在中间的几类，再多一份的好处相等：从哪一类挪一份到另一类，都不会更好"
WHY_INTERIOR = "“{name}”{amount}：在上下限之间"
WHY_AT_LOWER = (
    "“{name}”{amount}：顶着下限。再多一份的好处只有中间各类的 {ratio} 倍，"
    "按曲线它该更少，是下限托着"
)
WHY_AT_LOWER_ALL_FIXED = "“{name}”{amount}：顶着下限"
WHY_AT_UPPER = (
    "“{name}”{amount}：顶着上限。再多一份的好处是中间各类的 {ratio} 倍，放宽这个上限最有用"
)
WHY_AT_UPPER_SURPLUS = "“{name}”{amount}：顶着上限，各类都已到上限"
WHY_CHOICE_TITLE = "为什么是 {winner}（按中心值计算，{winner} 相对 {other} 的各项差别）"
WHY_CHOICE_SELF = "{name}本身"
WHY_CHOICE_ALLOCATABLE = "选 {winner} 时可分配 {win_amt}，选 {other} 时 {lose_amt}"
WHY_CHOICE_ALLOCATABLE_ONE = "按中心值，{option} 的下限不够分"

# ---- 翻盘点（7.4） ----
TIPPING_TITLE = "什么会让结论翻转"
TIPPING_SEARCH_RANGE = (
    "搜索范围：金额是你填的范围向两边各放宽中心值的一半，分数 0 到 10，权重 0 到 1，"
    "半程点在允许的范围内"
)
TIPPING_MORE = "另有 {k} 个输入也会翻转结论，但临界值离你填的值更远"
TIPPING_REST = "其余 {n} 个输入在搜索范围内怎么变都不会翻转结论"
TIPPING_NONE = "在搜索范围内，任何单个输入怎么变都不会翻转结论"
TIPPING_VALUE = "{name}{direction} {value}（你填的是 {stated}）"
TIPPING_AT_CURRENT = "如果{name}确定就是 {value}，结论就会翻转"
TIPPING_NO_FEASIBLE = "（变为没有候选够分）"
TIPPING_UNIT_SCORE = " 分"

# ---- 最值得补的信息 & 分法主要随什么变（7.5） ----
INFO_CHOICE_TITLE = "最值得补的信息"
INFO_CHOICE_LINE = "{name}：在低端时 {leader} 的胜出率是 {low}，高端时是 {high}"
INFO_CHOICE_WEIGHT = "{name}：权重偏低时 {leader} 的胜出率是 {low}，偏高时是 {high}"
INFO_SENSITIVITY_TITLE = "分法主要随什么变"
INFO_SENSITIVITY_LINE = (
    "{name}：解释了分法波动的 {share}。{name}在你给的范围低端时，“{cat}”约 {low}，高端时约 {high}"
)
INFO_SENSITIVITY_NONE = "没有哪一个输入单独弄准后会明显收窄区间。"

# ---- 注意事项（7.6） ----
NO_UNCERTAINTY = (
    "所有输入都是确定值，所以区间缩成了一个数。这不代表结论稳，只代表你没有给出任何范围"
)
CENTRAL_DISAGREES = (
    "按中心值算，是 {central} 更好；但在多数抽样里，是 {winner} 胜出。这里以抽样为准"
)
CENTRAL_OUTSIDE = "“{category}”按中心值算出的金额落在建议区间之外，请以区间为准"
POOR_CONSISTENCY = "两两比较的一致性差，权重的波动已放大"
FEW_SAMPLES = "选 {option} 时够分的抽样不足 {min_count} 次，没有给它的区间"
FEW_SAMPLES_SINGLE = "够分的抽样不足 {min_count} 次，没有给出建议区间"
EXTRAPOLATED = (
    "已把“{category}”的上下限改到原来的范围之外：超出部分按同一条曲线外推，这一段你没有描述过"
)

# ---- 假设（7.7） ----
ASSUMPTION_LOG_CURVE = (
    "每个可调类别的好处按对数曲线计算：给得越多，再多一份的好处越小；曲线的弯度由你给的半程点决定"
)
ASSUMPTION_ADDITIVE = "总的好处是各类好处按权重相加，类别之间互不影响"
ASSUMPTION_SUBJECTIVE = "半程点和权重是你的偏好，不是事实"
ASSUMPTION_FIXED_CATEGORIES = "固定类别只从总量里扣掉，不计好处"
ASSUMPTION_CHOICE_VALUE = (
    "候选本身的好处按你打的分线性计入；花在随候选而定的类别上的消耗本身不算好处"
)

# ---- 假设追问（第 8 节） ----
PATCH_NO_SUCH_TARGET = "目标不存在: {target}"
PATCH_NO_LEVEL = "{target}：分配模型没有档位，只能给数值"
PATCH_INVALID_AFTER = "改过之后的决策不成立，没有计算"
PATCH_LOWER_BELOW_ZERO = (
    "{target}：下限降得太低，按你给的半程点，这条曲线在 {zero} 以下没有定义（新下限是 {value}）"
)
PATCH_HALF_STILL_OUT = "{target}：按你改过之后的值，原来的半程点仍然要落在曲线外推允许的范围内"
WHATIF_PLAN_PREFIX = "按 {option} 的分法："
WHATIF_PLAN_HANDOFF = "之前按 {before} 的分法，之后按 {after} 的分法。"
WHATIF_PLAN_LINE = (
    "{name}：{before_central}（{before_low}–{before_high}）"
    "→ {after_central}（{after_low}–{after_high}）"
)
WHATIF_PLAN_EXACT = "{name}：{before_central} → {after_central}"
WHATIF_PLAN_LEVEL = "分法稳健度：{before} → {after}"
WHATIF_PLAN_LEVEL_SAME = "分法稳健度没变（仍是{level}）。"

# ---- 输入名称 ----
TOTAL_NAME = "总量"
FIXED_NAME = "{name}（固定）"
HALF_NAME = "“{name}”的半程点"
LOWER_NAME = "“{name}”的下限"
UPPER_NAME = "“{name}”的上限"
OPTION_AMOUNT_NAME = "{option} 的“{category}”"
OPTION_VALUE_NAME = "{option} 本身的分数"
WEIGHT_NAME = "“{name}”的权重"
