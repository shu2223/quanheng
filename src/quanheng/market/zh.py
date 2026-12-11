"""Chinese messages for market pack checking, distillation, and kit generation."""

ERROR_LABEL = "错误"
WARNING_LABEL = "提醒"
FIX_PREFIX = "  改法："

TOO_LARGE = "文件太大（{size:,} 字节），行情包最多支持 {limit:,} 字节（5 MB）。"
TOO_LARGE_FIX = "减少记录条数，或删掉多余备注后重试。"

BAD_ENCODING = "文件不是有效的 UTF-8 文本，或者包含空字节。"
BAD_ENCODING_FIX = "请用 UTF-8 编码保存标准文本文件。"

BAD_JSON = "文件内容不是合法的 JSON 格式：{reason}"
BAD_JSON_FIX = "检查括号、引号和逗号，不要包含 NaN、Infinity 或重复的字段名。"

TOO_DEEP = "文件嵌套层级超过 {limit} 层。"
TOO_DEEP_FIX = "请按标准行情包结构扁平存放。"

NOT_OBJECT = "顶层必须是一个 JSON 对象。"
NOT_OBJECT_FIX = "请把最外层改成 {{...}} 对象。"

KIND_BAD = 'kind 必须是 "market"。'
KIND_BAD_FIX = '把顶层的 "kind" 设为 "market"。'

SPEC_BAD = 'spec 必须是 "1.0"。'
SPEC_BAD_FIX = '把顶层的 "spec" 设为 "1.0"。'

MODE_BAD = 'mode 必须是 "listings"（房源/商品清单）或 "price_series"（历史价格走势）。'
MODE_BAD_FIX = '把顶层的 "mode" 设为 "listings" 或 "price_series"。'

LANGUAGE_BAD = 'language 必须是 "zh-CN"。'
LANGUAGE_BAD_FIX = '把 "language" 设为 "zh-CN" 或省略该字段。'

STRUCTURE_FIX = "对照行情整理说明书核对字段名与数值类型。"

ID_BAD = "标识格式不对，只能使用小写字母、数字、下划线和短横线（1–64 个字符）。"
ID_BAD_FIX = '例如改成 "tokyo-rent-2026" 或 "price"。'

VERSION_BAD = "version 必须是大于或等于 1 的整数。"
VERSION_BAD_FIX = "把 version 设为 1 或更大的整数。"

TITLE_BAD = "标题不能为空，且不能超过 {limit} 个字。"
TITLE_BAD_FIX = "写一个简明清晰的中文标题。"

DATE_BAD = "日期格式不对，必须是有效的 YYYY-MM-DD 日期（如 2026-12-11）。"
DATE_BAD_FIX = "把日期改成 YYYY-MM-DD 格式的真实日历日期。"

CRITERIA_COUNT = "准则数量必须在 {low} 到 {high} 条之间（当前有 {count} 条）。"
CRITERIA_COUNT_FIX = "保留 1 到 10 条核心比较准则。"
CRITERION_DUP_ID = '准则标识 "{id}" 重复。'
CRITERION_DUP_NAME = '准则名称 "{name}" 重复或为空。'
CRITERION_DUP_FIX = "每条准则的标识和名称都必须唯一且非空。"

RECORDS_COUNT = "记录数量必须在 {low} 到 {high} 条之间（当前有 {count} 条）。"
RECORDS_COUNT_FIX = "至少提供 2 条、最多 5,000 条记录。"
RECORD_ID_BAD = '记录标识 "{id}" 格式不对（只能用字母、数字、下划线和短横线，1–64 位）。'
RECORD_DUP_ID = '记录标识 "{id}" 重复。'
RECORD_NAME_BLANK = "记录名称不能为空。"
RECORD_FIX = "确保每条记录都有唯一的英文/数字标识和中文名称。"

UNKNOWN_CRITERION = '记录里的指标 "{cid}" 不在准则清单里。'
UNKNOWN_CRITERION_FIX = "只填写 criteria 中声明过的指标标识，或把该指标补进 criteria。"

TOO_FEW_VALUES = '准则 "{name}" 有效数值不足 2 个，无法用于市场参照计算。'
TOO_FEW_VALUES_FIX = "请至少为 2 条记录提供该准则的有效数字。"

MISSING_VALUES_WARN = "共有 {count} 处缺失值（null），统计市场标尺时会自动跳过这些空缺。"
MISSING_VALUES_WARN_FIX = "如需补全可回源补充；若原本就缺数，忽略此提醒即可。"

FLAT_CRITERION_WARN = '准则 "{name}" 的所有有效数值完全相同，无法区分候选优劣。'
FLAT_CRITERION_WARN_FIX = "若该指标本身确实无差异，可考虑在比选时移除。"

ITEM_BLANK = "商品或航线名称（item）不能为空。"
ITEM_BLANK_FIX = "填上清晰的名称，例如“东京-大阪单程机票”。"

HORIZON_BAD = "horizon_days 必须是 {low} 到 {high} 之间的整数。"
HORIZON_BAD_FIX = "填目标等待天数（如 7 或 14），或省略该字段按相邻记录配对。"

SERIES_COUNT = "历史价格记录必须在 {low} 到 {high} 条之间（当前有 {count} 条）。"
SERIES_COUNT_FIX = "至少提供 5 条、最多 5,000 条观测记录。"

DUP_OBSERVED_AT = '同一组（"{group}"）在日期 {date} 出现了重复记录。'
DUP_OBSERVED_AT_FIX = "同一天同一组只保留一条观测；不同出发日期/班次请用 group 区分。"

PRICE_REQUIRED = "有货/可买（available=true）的记录必须提供大于 0 的价格。"
PRICE_REQUIRED_FIX = "填上大于 0 的价格，或把售罄记录标为 available=false 且 price=null。"

PRICE_FORBIDDEN = "售罄/无票（available=false）的记录不能再带价格（请设为 null 或省略）。"
PRICE_FORBIDDEN_FIX = "把售罄记录的 price 设为 null。"

NO_TRANSITIONS = "有效价格点不足 2 个，或没有配对出任何有效的历史转移（涨跌/售罄）样本。"
NO_TRANSITIONS_FIX = "检查是否有足够连续日期的同组记录，以及是否至少有 2 条可买价格记录。"

LOW_TRANSITIONS_WARN = (
    "有效历史转移样本只有 {count} 对（少于 {limit} 对），提炼出的涨跌概率波动区间会较宽。"
)
LOW_TRANSITIONS_WARN_FIX = "尽量补充更多同航线/同品类的历史采样，或注意结论里的区间不确定性。"

UNREADABLE = "无法读取文件：{reason}"
UNREADABLE_NOT_FOUND = "找不到文件"
UNREADABLE_IS_DIRECTORY = "这是一个文件夹，不是文件"
UNREADABLE_NO_PERMISSION = "没有读取权限"
UNREADABLE_OTHER = "读取失败（{kind}）"
UNREADABLE_FIX = "检查文件路径和读取权限。"

INTERNAL = "检查时遇到意外错误（{kind}）。"
INTERNAL_FIX = "请检查文件格式后重试。"

SUMMARY_NOT_CHECKED = "文件未能读取，没有完成检查。"
SUMMARY_CLEAN = "通过检查，没有发现问题。"
SUMMARY_WARNED = "通过检查，有 {warnings} 条提醒。"
SUMMARY_ERRORS = "发现 {errors} 个错误，未通过检查。请修改后再检查。"
SUMMARY_ERRORS_WARNED = "发现 {errors} 个错误和 {warnings} 条提醒，未通过检查。请修改后再检查。"

# Distillation & instantiation
OUTLIER_REASON = "{name} 为 {value}{unit}，明显偏离常规区间"
FLAT_ANCHOR_WARN = "“{name}”的有效数值全部相等，已自动拉出基础参考区间以便计算。"
TOO_FEW_ACTIVE_WARN = "如果剔除全部异常值，剩余记录不足 2 条，本次暂保留全部记录。"
LOW_SAMPLE_DISTILL_WARN = (
    "有效历史转移样本仅 {count} 对（少于 {limit} 对），提炼出的概率不确定性较大，请注意稳健度提示。"
)
DROP_CLAMPED_WARN = (
    "历史最大降幅超过了你填的当前价，已自动把最大降幅限制在当前价之内。"
)
SELECT_COUNT_ERR = "请选择 {low} 到 {high} 个候选再发起比选（当前选了 {count} 个）。"
SELECT_DUPLICATE_ERR = "选中的候选中存在重复记录。"
SELECT_UNKNOWN_ERR = "选中的记录“{id}”不在该行情包内。"
NO_TIMING_EVENTS_ERR = "该历史行情包没有提取出任何有效的涨价、降价或售罄规律，无法生成时机决策。"
LIVE_PRICE_ERR = "当前价格必须大于 0。"
CHOICE_TITLE_DEFAULT = "{title}（精选 {count} 项）"
CHOICE_DESC_TEMPLATE = (
    "来自行情包《{title}》（采集日期：{collected_at}，基于 {count} 条有效行情提炼市场标尺）。"
)
TIMING_TITLE_DEFAULT = "{item}：现在买还是等一等？"
TIMING_DESC_TEMPLATE = (
    "来自历史行情包《{title}》（采集日期：{collected_at}，共 {count} 对有效转移样本）。"
)
WAIT_NAME_DEFAULT = "再等等"
IMPORTED_LOCATION_RECORD = "行情记录 {id}"
IMPORTED_LOCATION_LATEST = "最新记录（{date}）"
IMPORTED_LOCATION_PROB = "基于 {count} 对历史转移（{k} 次）"
IMPORTED_LOCATION_SIZE = "基于 {count} 次历史变动幅度"
IMPORTED_LOCATION_UNAVAIL_COST = "按历史最高价估算备选成本（请按实际情况核对）"
