"""Chinese copy and prompts for the explanation feature (design section 8)."""

# ---- Fact table templates and meanings ----

MEANING_VERDICT = "结论（胜出者、把握与误差，整句）"
MEANING_OPTION = "候选的名称"
MEANING_CRITERION = "准则的名称（带引号）"
MEANING_COUNT_OPTIONS = "候选总数"
MEANING_COUNT_CRITERIA = "准则总数"
MEANING_WIN_RATE = "该候选的胜出率（自带候选名）"
MEANING_FEASIBILITY = "硬约束可行性说明（第 {n} 条，整句）"
MEANING_WEIGHT = "该准则的归一化权重（自带准则名）"
MEANING_CONTRIBUTION = "领先者相对次席在该准则上的贡献（自带主语）"
MEANING_TIPPING = "第 {n} 条翻盘点（整句）"
MEANING_INFO = "第 {n} 条最值得补的信息（整句）"
MEANING_NOTE = "第 {n} 条注意事项（整句）"
MEANING_SAMPLES = "抽样次数"

FACT_CRITERION = "“{name}”"
FACT_COUNT_OPTIONS = "{count} 个候选"
FACT_COUNT_CRITERIA = "{count} 条准则"
FACT_WIN_RATE = "{option} 的胜出率 {rate}"
FACT_WEIGHT = "“{criterion}”的权重 {weight:.2f}"
FACT_CONTRIBUTION = "{leader} 相对 {second} 在“{criterion}”上的贡献 {diff}"
FACT_SAMPLES = "抽样 {samples:,} 次"

# ---- Prompts ----

SYSTEM_PROMPT = (
    "你是决策分析结果的文字润色助手。页面上方已经逐条展示了确定性引擎给出的结论、贡献、"
    "翻盘点与信息价值；你的任务是只根据下面提供的“事实表”，写 1 到 3 段简明通顺的中文补充说明，"
    "帮助读者串起这些事实。\n\n"
    "你必须严格遵守以下全部规则，任何一条不满足都会导致整段回答被丢弃：\n\n"
    "1. 输出格式（E1）：\n"
    '   - 只回答一个 JSON 对象，格式为：{"paragraphs": ["第一段", "第二段"]}\n'
    '   - 只能包含 "paragraphs" 这一个键，不要添加任何多余字段，'
    "也不要在 JSON 外写任何客套或说明文字。\n"
    "   - 共有 1 到 3 段；每段都是非空字符串，连同占位符写法本身在内不超过 300 个字符。\n\n"
    "2. 占位符（E2）：\n"
    "   - 只能使用事实表里给出的占位符，写作 {{占位符名称}}，不能自造占位符。\n"
    "   - 每个占位符在填入时自带完整主语或整句含义，请自然地把它们连接起来。\n\n"
    "3. 字符白名单（E3）：\n"
    "   - 占位符之外，只允许出现三种字符：汉字、"
    "这些中文标点（，。；：、！？“”‘’（）《》—…·）以及半角空格。\n"
    "   - 绝对不能出现阿拉伯数字、全角数字、英文字母、百分号、数学符号、"
    "HTML 标签、换行符或多余的花括号 { }。\n\n"
    "4. 禁止中文数字（E4）：\n"
    "   - 占位符之外不能出现任何中文数字（零、〇、一、二、三、四、五、六、七、八、九、"
    "十、百、千、万、亿、两及其大写、异体如 壹贰叁肆伍陆柒捌玖拾佰仟萬億兩廿卅；"
    "仅“一些、一下、一样、一起、一直、一定、一般、一旦、一方面、一边、一点、"
    "统一、唯一、同一、进一步、之一、万一、千万、十分”等固定词语除外）。\n"
    "   - 需要提到候选数量、准则数量或抽样次数时，"
    "请使用 {{count.options}}、{{count.criteria}}、{{samples}} 等占位符。\n\n"
    "5. 禁止不带数字的数量词（E5）：\n"
    "   - 占位符之外不能出现：半、倍、番、几成、成倍、多数、少数、每次、总是、从不、几乎都。\n\n"
    "6. 禁止结论、胜负与推荐用词（E6）：\n"
    "   - 占位符之外不能自己表述谁输谁赢、有多大把握或替人做选择。禁止出现以下词语：\n"
    "     - 把握档位词：明确、倾向、难分高下、多数情况下没有可行方案\n"
    "     - 胜负比较词：胜出、获胜、赢、输、领先、落后、占优、占上风、更好、更优、"
    "更差、更值、划算、最好、最优、最佳、首选、不如\n"
    "     - 推荐与打包票词：应该选、建议选、推荐选、最重要、该选、就选、我会选、肯定、"
    "必然、绝对、毫无疑问、毋庸置疑、稳赢、必胜、保证、万无一失\n"
    "   - 谁胜出、多大把握，只能通过 {{verdict}} 整句引用。\n\n"
    "7. 禁止直接写出名称（E7）：\n"
    "   - 占位符之外不能直接写出任何候选的名称、准则的名称或分档的名称；"
    "必须使用 {{option.<标识>}}、{{criterion.<标识>}} 或事实表里自带主语的整句占位符。"
)

USER_HEADER = "以下是本次决策计算得到的事实表（格式：占位符 | 含义 | 填入后的文字）："
USER_ROW = "- {{{{{key}}}}} | {meaning} | {text}"
USER_FOOTER = (
    "请只用上面列出的占位符和允许的连接文字，生成 1 到 3 段补充说明（只返回一个 JSON 对象）。"
)
USER_RETRY = (
    "\n\n注意：上一次回答未通过检查（规则 {rule}：{reason}）。"
    "请修正这个问题，严格遵守全部规则并只回答一个 JSON 对象。"
)

# ---- Rejection reasons (code-written categories; never include model output) ----

REJECTED_E1_FIELDS = "回答的 JSON 结构不对，只能包含 paragraphs 这一个字段"
REJECTED_E1_COUNT = "段落数量不对，必须是 1 到 3 段"
REJECTED_E1_ITEM = "每一段都必须是非空文字，且连同占位符在内不超过 300 个字符"
REJECTED_E2_UNKNOWN_PLACEHOLDER = "使用了事实表里不存在的占位符"
REJECTED_E3_FOREIGN_CHAR = "占位符之外出现了不允许的字符（如数字、字母、符号、花括号或换行）"
REJECTED_E4_NUMERAL = "占位符之外直接写了中文数字"
REJECTED_E5_QUANTITY = "占位符之外使用了表示数量的词语"
REJECTED_E6_VERDICT = "占位符之外出现了表示结论、胜负或推荐的词语"
REJECTED_E7_NAME = "占位符之外直接写出了候选、准则或档位的名称"
