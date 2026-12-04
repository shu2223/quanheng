"""All Chinese copy of the timing model: errors, verdicts, sentences of the explanation.

What is the same for every kind of model (the names of the levels, the bullets, the last
line, the first three assumptions) is in `quanheng.zh`.

Two words are kept apart on purpose (design 6.5). A *组* is one draw of the numbers the user
gave as ranges; a *可能* is something that may happen when the time comes. The word 情况 is
not used here at all: in the choice model it says "in 78% of cases", which here would read as
"in 78% of the afterwards", exactly what the share is not. A test keeps both rules.
"""

# ---- 校验（5.6）：每条都带位置，位置由调用的地方给出 ----
SCHEMA_VERSION_BAD = "schema_version 必须是整数 1（不能是 true、1.0，也不能不写）"
SCHEMA_TOO_NEW = (
    "这份时机模型文件是第 {found} 版，这个版本的权衡只认识到第 {known} 版。需要更新权衡之后再打开。"
)
LEVEL_NOT_ALLOWED = "时机模型的数值不带档位（level）：档位是选择模型的概念"
UNIT_MISMATCH = "数值自己的单位（unit）必须是空的，或者和顶层的单位 {unit} 相同，现在是 {value}"
NAME_BLANK = "名称去掉首尾空白之后不能是空的，它会出现在结论句里"
NAMES_SAME = "两种做法的名称不能相同：{name}"
NO_EVENT = (
    "降价（drop）、涨价（rise）、买不到（unavailable）、计划有变（plan_change）"
    "至少要写一项，否则两种做法没有区别"
)
PRICE_NOT_POSITIVE = "现价的下限必须大于 0：没有价格就没有这个问题"
PROBABILITY_RANGE = "概率必须在 0 到 1 之间（含两端），现在写的是 {text}"
PROBABILITY_SUM = (
    "降价、涨价、买不到三个概率的上限加起来是 {total}，超过了 1。"
    "三种可能互不重叠，概率加起来不能超过 100%，请把范围收窄"
)
NOT_NEGATIVE = "{what}的下限不能小于 0，现在写的是 {text}"
NOT_NEGATIVE_DROP = "{what}的下限不能小于 0，现在写的是 {text}。负的降幅就是涨价，请写在涨价里"
DROP_RATIO_TOO_BIG = "降价的比例上限不能超过 1（最多降到 0），现在写的是 {text}"
DROP_MONEY_TOO_BIG = (
    "降价的金额上限不能超过现价的下限 {price}，否则降价之后的价格会是负的，现在写的是 {text}"
)
LOOKS_LIKE_TIMING = '看起来是时机模型的文件，缺少 "kind": "timing"'

# ---- 名称 ----
NOW_NAME = "现在买"
WAIT_NAME = "等一等"
INPUT_NAMES = {
    "now.price": "现价",
    "wait.cost": "等待本身的代价",
    "drop.probability": "降价的概率",
    "drop.size": "降价的幅度",
    "rise.probability": "涨价的概率",
    "rise.size": "涨价的幅度",
    "unavailable.probability": "买不到的概率",
    "unavailable.cost": "买不到时的花费",
    "plan_change.probability": "计划有变的概率",
    "plan_change.loss": "计划有变时的损失",
}
OUTCOME_LABELS = {
    "drop": "价格降了",
    "rise": "价格涨了",
    "unavailable": "买不到了",
    "unchanged": "价格没变",
    "plan_change": "计划变了",
}
TERM_NAMES = {
    "drop": "价格降了",
    "rise": "价格涨了",
    "unavailable": "买不到了",
    "plan_change": "计划变了",
    "wait_cost": "等待本身的代价",
}

# ---- 结论（6.5） ----
LEVEL_FIXED = "按你填的数"
VERDICT_DECISIVE = (
    "{level} {winner}　从你填的范围里取 {samples} 组数，{winner} 在 {p} 的组里期望成本更低（{err}）"
)
VERDICT_TOSS_UP = (
    "难分高下　从你填的范围里取 {samples} 组数，{winner} 略占上风，"
    "在 {p} 的组里期望成本更低（{err}）"
)
VERDICT_TOSS_UP_EQUAL = (
    "难分高下　从你填的范围里取 {samples} 组数，{a} 和 {b} 各在一半的组里期望成本更低"
)
VERDICT_FIXED = (
    "按你填的数 {winner}　按这些数算，{winner} 的期望成本更低。"
    "每一组算出来都一样，所以没有稳健度可报"
)
VERDICT_FIXED_SAME = "按你填的数 一样划算　按这些数算，{a} 和 {b} 的期望成本相同"
REMINDER = (
    "这个比例是结论的稳健度：你填的数在各自的范围里怎么取，结论站得住的比例。"
    "它不是“事后更省”的概率；到时候实际付多少，见“到时候的几种可能”。"
    "期望成本是把到时候的几种可能按概率平均。"
)
REMINDER_FIXED = "到时候实际付多少，见“到时候的几种可能”。期望成本是把到时候的几种可能按概率平均。"

# ---- 期望成本和等能省多少（7.1） ----
COSTS_TITLE = "两种做法的期望成本"
COST_LINE = "{name}：按你填的数平均 {mean}；中间 90% 的组在 {low}–{high}{unit}之间"
COST_LINE_NO_RANGE = "{name}：按你填的数平均 {mean}"
SAVINGS_LINE = "{wait} 比 {now}：{mean}；中间 90% 的组从{low}到{high}"
SAVINGS_LINE_NO_RANGE = "{wait} 比 {now}：{mean}"
SAVINGS_MEAN_SAME = "平均一样"
SAVINGS_MEAN = "平均{phrase}"
SAVINGS_EQUAL = "一样"
SAVES = "省 {amount}"
COSTS_MORE = "多花 {amount}"

# ---- 到时候的几种可能（7.2） ----
OUTCOMES_TITLE = "到时候的几种可能（按你填的数平均）"
OUTCOMES_NOTE = "这里的可能性是到时候各种事情发生的可能，不是结论有几成把握。"
OUTCOME_LINE = "{label}：可能性 {probability}；{now_name} 付 {now}，{wait_name} 付 {wait}"
RANGE_IN_BRACKETS = "（{low}–{high}）"

# ---- 为什么（7.3） ----
WHY_TITLE = "为什么是 {winner}（按你填的数平均，各种可能让 {winner} 比 {other} 平均省下多少）"

# ---- 翻盘点（7.4） ----
TIPPING_TITLE = "什么会让结论翻转"
TIPPING_BEYOND = "{name}{direction}{gap}{value}（{stated}）"
TIPPING_BETWEEN = "{name}在 {low} 到 {high} 之间（{stated}）"
TIPPING_AT_CURRENT = "如果{name}确定就是{gap}{value}（你填的数的平均），结论就会翻转"
TIPPING_STATED = "你填的是{gap}{value}"
TIPPING_STATED_OMITTED = "你没有填，按 0 算"
TIPPING_RELATIVE = "现价的 {value}"
TIPPING_MORE = "另有 {k} 个输入也会翻转结论，但临界值离你填的值更远"
TIPPING_SEARCH_RANGE = "搜索范围：概率从 0 到它能取的最大值，金额从 0 到模型里最大金额的两倍"
TIPPING_REST = "其余 {n} 个输入在搜索范围内怎么变都不会翻转结论。" + TIPPING_SEARCH_RANGE
TIPPING_NONE = "在搜索范围内，任何单个输入怎么变都不会翻转结论。" + TIPPING_SEARCH_RANGE

# ---- 最值得补的信息（7.5） ----
INFO_TITLE = "最值得补的信息"
INFO_LINE = "{name}：在你给的范围低端时 {leader} 占优的比例是 {low}，高端时是 {high}"
INFO_NONE = "没有哪一个输入单独弄准后会明显改变把握。"

# ---- 注意事项（7.6） ----
NO_UNCERTAINTY = (
    "你填的数里没有会改变结论的范围，每一组算出来都一样。"
    "所以这个结论只说明按这些数算是这样，不反映你对这些数有多有把握。拿不准的数，请填成范围"
)
POINT_ESTIMATE = (
    "这些关于将来的数填的是确定值：{names}。这次的稳健度没有反映你对它们的把握；拿不准就填成范围"
)
NAMES_COMMA = "、"
MEAN_DISAGREES = (
    "结论按多数的组给出；但按你填的数整体平均，是 {other} 的期望成本更低（平均省 {amount}）。"
    "少数组里差距很大，请看“等能省多少”的范围"
)
LOSS_ABOVE_PRICE = "计划有变时的损失比现价还高，请确认没有填错"
UNAVAILABLE_BELOW_PRICE = (
    "买不到时的花费比现价还低。请确认填的是改用别的办法一共要付多少，而不是比现价多出来的部分"
)
REBOOK_CHEAPER = (
    "现在买了之后要是降价，退掉重买的损失比降下来的钱少。"
    "这个模型不算退掉重买，所以“{now}”其实比算出来的更划算"
)
RISE_ABOVE_ALTERNATIVE = (
    "涨价之后比改用别的办法还贵，到时候你多半会改用别的办法。"
    "这里仍按涨价后的价格算，所以“{wait}”其实比算出来的更划算"
)

# ---- 假设（7.7）：前三条是 quanheng.zh 的 ----
ASSUMPTION_EXPECTED_COST = "按期望成本比较：把到时候的几种可能按概率平均，没有考虑你对风险的好恶"
ASSUMPTION_SINGLE_TIME_POINT = (
    "只比较“现在”和“等到那个时点”：中途不再看一次；计划不变的话，到时候按到时的价格买，"
    "买不到才改用别的办法；买了之后不会退掉重买；计划在那个时点之后才变的不算"
)
ASSUMPTION_EXCLUSIVE_OUTCOMES = (
    "降价、涨价、买不到互不重叠，剩下的可能是价格没变；计划变不变与它们无关"
)
ASSUMPTION_OWN_ESTIMATES = "各种可能的概率是填进来的估计，权衡没有用历史数据检验过它们"
ASSUMPTION_NO_WAITING_COST = "没有计入等待本身的代价（按 0 算）"
ASSUMPTION_WAITING_COST_IS_YOURS = "等待本身的代价是你自己的估价，计划变了也照算"

# ---- 假设追问（第 8 节） ----
PATCH_NO_SUCH_TARGET = "目标不存在: {target}"
PATCH_UNSUPPORTED_TARGET = "不支持的目标: {target}"
PATCH_NO_LEVEL = "{target}：时机模型没有档位，只能给数值"
PATCH_INVALID_AFTER = "改过之后的决策不成立，没有计算"
WHATIF_CHANGED = "结论变了。"
WHATIF_RATIO = "现价的 {value}"
WHATIF_NEW_NOTE = "改完之后新出现的提醒：{note}"
WHATIF_NOW_FIXED = "{name}改成了确定值：比例的变化里，有一部分只是因为它不再拿不准"

# ---- 输入的写法（第 9 节） ----
INPUT_OMITTED = "没有填，按 0 算"
