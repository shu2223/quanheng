"""Chinese copy of the problem-file rules: statements, reasons, messages and fixes.

The engine's and the command line's own copy stays in `quanheng.zh`.
"""

from quanheng.problem import limits

LEVEL_NAMES = {"error": "错误", "warning": "提醒"}
PHASE_NAMES = {"reading": "读取", "structure": "结构", "content": "内容"}

# 说明文字里出现这些字眼时提醒（P904）。靠关键词猜，可能误报，所以永远只是提醒。
RANKING_WORDS = (
    "最重要",
    "最关键",
    "首要",
    "建议选",
    "推荐选",
    "应该选",
    "优先选",
    "必选",
    "更值得",
)

_CRITERIA_MIN, _CRITERIA_MAX = limits.COUNTS["ProblemFile.criteria"]
_LEVELS_MIN, _LEVELS_MAX = limits.COUNTS["LevelsInput.levels"]

# 规则编号 -> （陈述，理由）。陈述里的数字取自 limits，不在这里另写一遍。
RULE_TEXT: dict[str, tuple[str, str]] = {
    # ---- 读取 ----
    "P000": (
        "校验器没能完成校验：文件读不了，或者校验器内部出错（后者正常情况下不会出现）",
        "对任何输入都给出一条有编号的发现，而不是一段调用栈",
    ),
    "P001": (
        "文件必须是 UTF-8 编码。开头的 BOM 可以有，会被忽略",
        "只认一种编码，同一份文件在哪台机器上读出来都一样",
    ),
    "P002": (
        f"文件不超过 {limits.MAX_BYTES:,} 字节",
        "导入的文件是不可信的数据，大小要有上限",
    ),
    "P003": (
        "文件必须是合法的 JSON，不能有 `NaN` 和 `Infinity`",
        "严格的 JSON 只有一种读法；注释、尾随逗号、单引号，各家解析器的处理并不一致",
    ),
    "P004": (
        "最外层必须是一个对象",
        "问题文件的字段都挂在最外层的对象上",
    ),
    "P005": (
        "同一个对象里不能有重复的键",
        "键重复时各家解析器取哪一个并不一致，文件的含义就不确定了",
    ),
    "P006": (
        f"嵌套不超过 {limits.MAX_DEPTH} 层",
        "规范定义的结构只有几层，过深的嵌套只会拖垮解析器",
    ),
    "P007": (
        f"一个数字的写法不超过 {limits.MAX_NUMBER_CHARS} 个字符",
        "写得再长，浮点数也存不下那么多位，过长的数字只会拖慢解析",
    ),
    "P008": (
        "字符串和键里不能有孤立的代理字符",
        "孤立的代理字符不是合法的文字，显示不了，也没法按 UTF-8 保存",
    ),
    "P009": (
        "文件不能是空的",
        "空文件里没有可以校验的内容",
    ),
    # ---- 结构 ----
    "P101": (
        '`kind` 必须是 `"problem"`',
        "靠它区分问题文件和决策文件",
    ),
    "P102": (
        '`spec_version` 必须写成"主版本.次版本"',
        "文件按它自己声明的版本来判定，所以版本要读得出来",
    ),
    "P103": (
        "`spec_version` 必须是校验器支持的版本；太新时提示更新权衡",
        "校验器不认识的版本，它没法判定",
    ),
    "P104": (
        "必填的字段不能缺",
        "缺了必填的内容，表单生成不出来，或者使用者看不到该看的说明",
    ),
    "P105": (
        "不能有这个版本的规范没有定义的字段",
        "多出来的字段不会被检查，也不会显示给使用者；权重、分数、推荐这类不该有的内容就挡在这里",
    ),
    "P106": (
        "字段的类型必须正确",
        "类型不对的内容没法按约定的含义去读",
    ),
    "P107": (
        "固定取值的字段只能取规定的值",
        "这些字段决定文件怎么被解读，规定之外的写法没有定义",
    ),
    # ---- 内容：标识 ----
    "P201": (
        f"`id` 是 {limits.PROBLEM_ID_MIN} 到 {limits.PROBLEM_ID_MAX} 个小写字母、数字、连字符，"
        "首尾不是连字符",
        "`id` 用来认出同一个问题的不同版本，也会出现在文件名和命令里",
    ),
    "P202": (
        f"`version` 不小于 {limits.MIN_VERSION}",
        "版本从 1 开始，文件每改一次加一",
    ),
    "P203": (
        f'准则、档位、资料的标识符合"标识"的格式：1 到 {limits.IDENTIFIER_MAX} 个字符，'
        "只含字母、数字、下划线、连字符",
        "标识会写进决策文件，也用在命令行里，所以只用最保险的字符",
    ),
    "P204": (
        "标识不重复：准则之间、同一条准则的档位之间、资料之间",
        "引用靠标识，重复了就不知道指的是哪一个",
    ),
    "P205": (
        "名称不重复：准则名称之间、同一条准则的档位名称之间",
        "名称会出现在表单和结论句里，重名的两项使用者分不清",
    ),
    # ---- 内容：文字 ----
    "P301": (
        "必填的文字去掉首尾空白后不为空",
        "只有空白的文字等于没写",
    ),
    "P302": (
        "文字不超过该字段的长度上限",
        "每段文字都要在界面上放得下；名称越短，越没有夹带排序和推荐的余地",
    ),
    "P303": (
        "文字只含可见字符和空格（多行字段另外允许换行）。"
        "不允许其他控制字符、格式字符（含零宽和双向控制）、私用区和未分配的码位、"
        "行分隔符和段分隔符",
        "看不见的字符能让显示出来的文字和实际的内容不一样",
    ),
    "P304": (
        "单行字段里不能有换行",
        "单行字段显示在标题、表单标签和结论句里，只有一行的位置",
    ),
    # ---- 内容：数量 ----
    "P401": (
        f"准则 {_CRITERIA_MIN} 到 {_CRITERIA_MAX} 条",
        f"没有准则就无从比较；超过 {_CRITERIA_MAX} 条，两两比较就多得做不完",
    ),
    "P402": (
        f"每条分档准则 {_LEVELS_MIN} 到 {_LEVELS_MAX} 个档位",
        f"只有一档拉不开差距；超过 {_LEVELS_MAX} 档，相邻两档已经很难分清",
    ),
    "P403": (
        "各个列表不超过数量上限",
        "列表要在界面上看得完，由文件生成的决策也要有大小的上限",
    ),
    "P404": (
        "`scope.applies_to` 至少一项",
        "使用者靠它判断这份文件适不适合自己",
    ),
    # ---- 内容：数字 ----
    "P501": (
        "数字有限，绝对值不超过 10 的 15 次方",
        "超出这个范围，浮点数连整数都不能精确表示，算出来的结果不可靠",
    ),
    "P502": (
        '"差"和"好"的取值不相等',
        "分数按这两个参照值线性换算，相等就没法换算",
    ),
    "P503": (
        "常见范围的下限小于上限",
        "下限不小于上限，就不成一个范围",
    ),
    # ---- 内容：资料和引文 ----
    "P601": (
        "引文指向的资料在资料清单里",
        "引文要对得上出处，使用者才能自己去查",
    ),
    "P602": (
        "资料的网址以 `http://` 或 `https://` 开头",
        "网址只在使用者点击时由浏览器打开，所以只接受普通网页的地址",
    ),
    "P603": (
        "日期写成 `YYYY-MM-DD`，并且是真实存在的日期",
        "日期要能比较先后；资料有没有过时也靠它判断",
    ),
    "P604": (
        "资料的查阅日期不晚于写作日期",
        "文件不可能引用写成之后才查阅的资料",
    ),
    # ---- 内容：引用关系 ----
    "P701": (
        "硬约束指向的准则存在",
        "硬约束要落在一条具体的准则上",
    ),
    "P702": (
        "硬约束只能加在数值准则上",
        "第一版里分档准则不设硬约束：达不到硬性要求的候选，直接不列进来",
    ),
    "P703": (
        '硬约束的方向和参照值一致："好"比"差"小的准则用 `<=`，反之用 `>=`',
        '硬约束是朝"好"的方向划一条底线；方向反了，被排除的就成了好的候选',
    ),
    "P704": (
        "一条准则最多一条硬约束",
        "同一个方向上的两条底线，只有更严的那一条起作用",
    ),
    "P705": (
        "关联指向的两条准则都存在",
        "关联说明会连同两条准则的名称一起显示给使用者",
    ),
    "P706": (
        "关联的两条准则不能是同一条",
        "关联说的是两条不同的准则之间并不独立",
    ),
    "P707": (
        "同一对准则只能有一条关联",
        "同一对准则的说明写在一处，使用者不用自己拼",
    ),
    # ---- 内容：提醒 ----
    "P901": (
        f"准则超过 {limits.WARN_CRITERIA_ABOVE} 条",
        "准则越多，两两比较越累，每一条的权重也越难给准。确实需要就保留",
    ),
    "P902": (
        "有资料从未被任何引文引用",
        "没有被引用的资料，使用者看不出它支持的是哪个数",
    ),
    "P903": (
        "`excluded` 为空",
        "列出考虑过但没有纳入的因素，使用者才看得到被省掉的东西。确实没有就保留为空",
    ),
    "P904": (
        "说明文字里出现排序或推荐的字眼（可能误报）",
        "排序和推荐是使用者自己的判断，文件不该替他做。这条规则靠关键词猜，会误报",
    ),
    "P905": (
        "资料清单为空",
        "没有资料，参照值就只有作者自己的理由可看",
    ),
}

# ---- 发现里用到的名字 ----
WHOLE_FILE = "（整份文件）"
JSON_TYPE_NAMES = {
    "object": "对象",
    "list": "列表",
    "string": "字符串",
    "number": "数字",
    "boolean": "布尔值",
    "null": "null",
}

# ---- 读取阶段 ----
INTERNAL = "校验器内部出错（{kind}），没能完成校验。"
INTERNAL_FIX = "这不是文件的问题，而是权衡的缺陷。请连同这份文件一起报告。"
UNREADABLE = "读不了这个文件：{reason}。"
UNREADABLE_FIX = "检查路径对不对、它是不是一个文件、有没有读取权限。这不是文件内容的问题。"
UNREADABLE_NOT_FOUND = "找不到这个文件"
UNREADABLE_IS_DIRECTORY = "这是一个文件夹，不是文件"
UNREADABLE_NO_PERMISSION = "没有读取权限"
UNREADABLE_OTHER = "系统拒绝了读取（{kind}）"

TOO_LARGE = "文件有 {size:,} 字节，超过了 {limit:,} 字节的上限。"
TOO_LARGE_FIX = "精简内容。最占地方的通常是引文的原句和过长的说明文字。"
EMPTY = "文件是空的。"
BLANK = "文件里只有空白。"
EMPTY_FIX = "写入问题文件的内容：最外层是一个 JSON 对象，字段见规范。"
NOT_UTF8 = "文件不是 UTF-8 编码：从第 {offset} 个字节（从 0 数起）开始读不出来。"
NOT_UTF8_LOOKS_LIKE = "文件不是 UTF-8 编码，看起来是 {encoding}。"
NOT_UTF8_FIX = "用 UTF-8 编码重新保存这个文件。"

BAD_JSON = "不是合法的 JSON：第 {line} 行第 {column} 列，{problem}。"
BAD_JSON_CAUSES = "最可能的原因：{causes}。"
BAD_JSON_FIX = "只写严格的 JSON：键和字符串都用双引号，不写注释，最后一项后面不加逗号。"
# 解析器的英文报错（开头的几个词） -> 中文说明
JSON_PROBLEMS = {
    "Expecting property name enclosed in double quotes": "这里应该是一个用双引号括起来的键",
    "Expecting ',' delimiter": "这里少了一个逗号，或者前面的括号、引号没有配对",
    "Expecting ':' delimiter": "键的后面少了冒号",
    "Expecting value": "这里应该是一个值",
    "Extra data": "JSON 已经结束，后面还有多余的内容",
    "Unterminated string starting at": "从这里开始的字符串没有结束，少了收尾的双引号",
    "Invalid control character at": "字符串里有没有转义的控制字符",
    "Invalid \\escape": "字符串里有 JSON 不认识的反斜杠转义",
    "Invalid \\uXXXX escape": "字符串里的反斜杠 u 后面必须是四位十六进制数字",
    "Illegal trailing comma before end of object": "最后一项的后面多了一个逗号",
    "Illegal trailing comma before end of array": "最后一项的后面多了一个逗号",
}
JSON_PROBLEM_UNKNOWN = "解析器在这里读不下去了"
JSON_PROBLEM_ENDS_EARLY = "文件到这里就没有了，但 JSON 还没有结束，括号或引号没有配对"
JSON_PROBLEM_CONSTANT = "这里写了 {name}"
# （原因，改法）
JSON_HINT_FENCE = (
    "文件外面包着 Markdown 代码块（```）",
    "去掉 ``` 所在的那几行，文件里只留从 { 到 } 的内容。",
)
JSON_HINT_TEXT_BEFORE = (
    "{ 之前有不属于 JSON 的文字",
    "删掉 { 之前的文字，文件必须从 { 开始。",
)
JSON_HINT_TEXT_AFTER = (
    "JSON 结束之后还有别的内容",
    "删掉最后一个 } 之后的全部内容。",
)
JSON_HINT_COMMENT = (
    "写了注释（// 或 /* */），JSON 里不能有注释",
    "删掉注释。想留下的说明写进相应的文字字段。",
)
JSON_HINT_TRAILING_COMMA = (
    "最后一项的后面多了一个逗号",
    "删掉 } 或 ] 前面的那个逗号。",
)
JSON_HINT_SINGLE_QUOTE = (
    "用了单引号",
    "键和字符串一律用双引号。",
)
JSON_HINT_PYTHON = (
    "用了 Python 的写法（True、False、None）",
    "布尔值写成小写的 true、false。问题文件里不用 null，不需要的字段直接省略。",
)
JSON_HINT_CONSTANT = (
    "写了 NaN 或 Infinity，它们不是 JSON 的数字",
    "换成一个具体的、有限的数字；没有合适的数就不要写这个字段。",
)
JSON_HINT_UNQUOTED_KEY = (
    "键没有加双引号",
    '每个键都写成 "键": 值 的样子。',
)
JSON_HINT_NEWLINE = (
    "字符串中间直接换了行",
    "字符串里的换行写成 \\n，整个字符串保持在同一行。",
)
JSON_HINT_TAB = (
    "字符串里有制表符",
    "把制表符换成空格。",
)
JSON_HINT_NUL = (
    "文件里有空字符（U+0000），多半是按 UTF-16 或 UTF-32 保存的",
    "用 UTF-8 编码重新保存这个文件。",
)
JSON_HINT_TRUNCATED = (
    "文件没有写完，或者被截断了",
    "补全后面的内容，让每个 {、[ 和双引号都有配对的收尾。",
)

NOT_OBJECT = "最外层是{actual}，不是对象。"
NOT_OBJECT_FIX = "把全部内容放进一对花括号 { } 里，字段直接写在这个对象上。"
NOT_OBJECT_WRAPPED_FIX = "去掉最外面的 [ ]，文件的最外层就是那个对象本身。"
DUPLICATE_KEY = "键 {key} 在同一个对象里出现了 {count} 次。"
DUPLICATE_KEY_FIX = "只保留一个。要写多项内容时用列表。"
TOO_DEEP = "嵌套超过了 {limit} 层（第 {line} 行）。"
TOO_DEEP_FIX = "规范定义的结构只有几层。检查括号有没有写错，或者是不是把别的内容整个塞了进来。"
NUMBER_TOO_LONG = "第 {line} 行有一个数字写了 {length} 个字符，超过了 {limit} 个。"
NUMBER_TOO_LONG_FIX = "写成位数合理的数字，例如 70000 或 0.35。"
LONE_SURROGATE_VALUE = "这段文字里有孤立的代理字符 {char}。"
LONE_SURROGATE_KEY = "这个键里有孤立的代理字符 {char}。"
LONE_SURROGATE_FIX = (
    "删掉它，或者换成完整的字符。代理字符必须成对出现，例如 \\uD83D\\uDE00 合起来才是一个字符；"
    "直接写出那个字符最保险。"
)

# ---- 字段说明：规范里的字段表和"缺少必填字段"的改法都用它 ----
CLASS_NAMES = {
    "ProblemFile": "最外层",
    "Scope": "适用范围（scope）",
    "Authoring": "作者信息（authoring）",
    "Source": "资料（sources 的每一项）",
    "Options": "候选的说明（options）",
    "Criterion": "准则（criteria 的每一项）",
    "NumberInput": '数值输入（input，type 为 "number"）',
    "Anchor": "参照值（bad、good）",
    "Typical": "常见范围（typical）",
    "Basis": "依据（basis）",
    "Quote": "引文（quotes 的每一项）",
    "LevelsInput": '分档输入（input，type 为 "levels"）',
    "Level": "档位（levels 的每一项）",
    "Constraint": "可以考虑的硬约束（constraints 的每一项）",
    "Dependency": "关联（dependencies 的每一项）",
    "Excluded": "没有纳入的因素（excluded 的每一项）",
}
FIELD_DOCS = {
    "ProblemFile.kind": "文件类型",
    "ProblemFile.spec_version": "这份文件依据的规范版本",
    "ProblemFile.model": "要填的是哪个模型。现在只有选择模型",
    "ProblemFile.id": "问题的标识。同一个问题出新版本时保持不变",
    "ProblemFile.version": "版本号，从 1 开始。文件每改一次加一",
    "ProblemFile.language": "文件的语言。现在只接受中文",
    "ProblemFile.title": "用一句问话写出要决定的问题",
    "ProblemFile.summary": "两三句说明：比较的是什么，不讨论什么",
    "ProblemFile.scope": "适用范围。使用者据此判断这份文件适不适合自己",
    "ProblemFile.authoring": "谁写的、写于哪天。如实填写",
    "ProblemFile.sources": "资料清单。依据里的引文按标识指向这里",
    "ProblemFile.options": "一个候选指的是什么、怎么命名",
    "ProblemFile.criteria": "准则：要比较的各个方面",
    "ProblemFile.constraints": "可以考虑的硬约束。只是建议，门槛由使用者填",
    "ProblemFile.dependencies": "哪些准则之间有关联，并不相互独立",
    "ProblemFile.excluded": "考虑过但没有纳入的因素，以及原因",
    "Scope.applies_to": "适用的情况，每项一句",
    "Scope.not_for": "不适用的情况，每项一句",
    "Scope.assumptions": "作者做的假设，每项一句",
    "Authoring.author": "作者：模型名或人名",
    "Authoring.created": "写作日期",
    "Source.id": "资料的标识，引文靠它指过来",
    "Source.title": "资料的标题",
    "Source.url": "资料的网址",
    "Source.publisher": "发布这份资料的机构或网站",
    "Source.accessed": "查阅日期",
    "Options.noun": '候选的统称，例如"房子"',
    "Options.guidance": "一个候选指的是什么、使用者该怎么给它起名字",
    "Criterion.id": "准则的标识",
    "Criterion.name": "准则的名称",
    "Criterion.definition": "量的到底是什么：含什么，不含什么",
    "Criterion.why": "为什么要比这一项",
    "Criterion.how_to_get": "使用者怎么取得这个数，或者怎么判断属于哪一档",
    "Criterion.input": "输入方式：数值或分档",
    "NumberInput.type": "输入方式的类型",
    "NumberInput.unit": '单位，例如"日元/月"',
    "NumberInput.bad": '建议的"差"的参照值和它的依据，写成 {"value": 数字, "basis": {…}}',
    "NumberInput.good": '建议的"好"的参照值和它的依据，写成 {"value": 数字, "basis": {…}}',
    "NumberInput.typical": "常见范围和它的依据。只用来提醒可能填错了，不进入计算",
    "NumberInput.usually_uncertain": "这个值是不是通常拿不准。是的话，表单默认让使用者填一个范围",
    "Anchor.value": "参照值",
    "Anchor.basis": '为什么取这个数，写成 {"reason": "…"}，可以再带 quotes',
    "Typical.low": "常见范围的下限",
    "Typical.high": "常见范围的上限",
    "Typical.basis": '这个范围的依据，写成 {"reason": "…"}，可以再带 quotes',
    "Basis.reason": "理由：为什么取这个数",
    "Basis.quotes": "引文：指向资料清单里的资料，附上原句",
    "Quote.source": "资料的标识，必须在资料清单里",
    "Quote.text": "资料里的原句，照原样抄录",
    "LevelsInput.type": "输入方式的类型",
    "LevelsInput.levels": "档位，从差到好排列",
    "Level.id": "档位的标识",
    "Level.label": "档位的名称",
    "Level.description": "这一档的说明",
    "Constraint.criterion": "加在哪条准则上，写准则的标识",
    "Constraint.op": '方向："<=" 是不超过，">=" 是不低于',
    "Constraint.prompt": "向使用者问门槛的那句话",
    "Constraint.reason": "为什么值得设这条底线",
    "Dependency.criteria": "有关联的两条准则的标识",
    "Dependency.note": "它们怎么关联",
    "Excluded.name": "没有纳入的因素",
    "Excluded.reason": "为什么没有纳入",
}

# ---- 结构阶段 ----
KIND_MISSING = "缺少 kind。"
KIND_WRONG = 'kind 必须是 "problem"，现在是{actual}。'
KIND_IS_DECISION = '这个 kind 是决策文件的，问题文件的 kind 是 "problem"。'
KIND_FIX = '在最外层写上 "kind": "problem"。'
VERSION_MISSING = "缺少 spec_version。"
VERSION_NOT_STRING = "spec_version 要写成带引号的字符串，现在是{actual}。"
VERSION_BAD_FORMAT = 'spec_version 要写成"主版本.次版本"，例如 "1.0"，现在是{actual}。'
VERSION_FIX = '写成 "spec_version": "{version}"，带引号。'
VERSION_TOO_NEW = "这份文件声明的规范版本是 {actual}，这个校验器只认识到 {newest}。"
VERSION_TOO_NEW_FIX = (
    "如果文件确实是按更新的规范写的，请更新权衡（quanheng）之后再校验；"
    '如果是按 {newest} 写的，把 spec_version 改成 "{newest}"。'
)
VERSION_UNKNOWN = "没有 {actual} 这个版本的规范。校验器支持的版本：{supported}。"

MISSING = "缺少必填的字段 {name}。"
MISSING_FIX = "在 {where} 里补上 {name}：{doc}。"
MISSING_TOP_FIX = "在最外层的对象里补上 {name}：{doc}。"
MISSING_TYPE_FIX = '在这个对象里写上 "type": "number"（数值）或 "type": "levels"（分档）。'
EXTRA = "{name} 不是规范 {version} 定义的字段。"
EXTRA_FIX = "删掉它。{where}可以有的字段：{allowed}。"
EXTRA_RENAME_FIX = "把键名改成 {target}。"
EXTRA_DUPLICATE_OF_FIX = "这里已经有 {target} 了，删掉 {name}，把想说的内容并进 {target}。"
# （键名，这类内容为什么不能有、该怎么办）。键名不分大小写。
EXTRA_HINTS: tuple[tuple[frozenset[str], str], ...] = (
    (
        frozenset({"weight", "weights", "importance", "priority", "rank", "ranking", "order"}),
        "问题文件不能带权重、重要性或排序，它们是使用者自己的判断，由他在权衡里设定。删掉这个字段。",
    ),
    (
        frozenset({"score", "scores", "points", "point"}),
        "问题文件不带分数。档位只要从差到好排好：最差一档记 0 分、最好一档记 10 分是刻度的定义，"
        "中间各档的分数由使用者设定。删掉这个字段。",
    ),
    (
        frozenset({"min", "max", "minimum", "maximum", "range", "valid_range", "bounds"}),
        "文件不能规定使用者能填什么。想提示常见的取值范围，用 typical"
        "（low、high、basis），它只用来提醒，不拦着使用者。删掉这个字段。",
    ),
    (
        frozenset({"cap_at_good", "cap", "capped"}),
        '超过"好"之后是否不再加分，由使用者在自己的决策里决定，文件不能设定。删掉这个字段。',
    ),
    (
        frozenset(
            {"recommendation", "recommendations", "recommended", "recommend", "conclusion"}
            | {"winner", "best", "verdict", "default", "preferred"}
        ),
        "问题文件不能推荐或预设任何候选、任何结论。删掉这个字段。",
    ),
    (
        frozenset({"formula", "expression", "expr", "code", "script", "compute", "calc"}),
        "问题文件不能带公式、表达式或代码。需要使用者自己算的量，把算法用文字写进 how_to_get。"
        "删掉这个字段。",
    ),
    (
        frozenset({"threshold", "limit", "value_limit"}),
        "硬约束的门槛由使用者自己填，文件只写哪条准则、哪个方向、为什么。删掉这个字段。",
    ),
    (
        frozenset({"candidates", "alternatives", "choices", "items", "data"}),
        "问题文件不带候选和它们的数据，候选由使用者在权衡里填。删掉这个字段。",
    ),
)
# 档位上的 value 多半是想给分数。
EXTRA_LEVEL_VALUE = "Level.value"
# 常见的错名字 -> 规范里的名字，按所在的对象分。
FIELD_ALIASES = {
    "Criterion.description": "definition",
    "Criterion.label": "name",
    "Criterion.title": "name",
    "Criterion.rationale": "why",
    "Criterion.reason": "why",
    "Criterion.how_to_measure": "how_to_get",
    "Criterion.how": "how_to_get",
    "Criterion.measurement": "how_to_get",
    "Level.name": "label",
    "Level.title": "label",
    "Level.text": "label",
    "Level.desc": "description",
    "Source.name": "title",
    "Source.link": "url",
    "Source.href": "url",
    "Source.date": "accessed",
    "Source.accessed_at": "accessed",
    "Source.accessed_on": "accessed",
    "Basis.rationale": "reason",
    "Basis.explanation": "reason",
    "Basis.citations": "quotes",
    "Basis.quote": "quotes",
    "Basis.sources": "quotes",
    "Quote.quote": "text",
    "Quote.source_id": "source",
    "Quote.id": "source",
    "NumberInput.worst": "bad",
    "NumberInput.best": "good",
    "NumberInput.units": "unit",
    "NumberInput.common_range": "typical",
    "NumberInput.uncertain": "usually_uncertain",
    "Typical.min": "low",
    "Typical.max": "high",
    "Anchor.reason": "basis",
    "Constraint.criterion_id": "criterion",
    "Constraint.operator": "op",
    "Constraint.question": "prompt",
    "Constraint.why": "reason",
    "Dependency.reason": "note",
    "Dependency.description": "note",
    "Excluded.factor": "name",
    "Excluded.why": "reason",
    "Scope.applies": "applies_to",
    "Scope.not_applicable": "not_for",
    "Options.name": "noun",
    "Options.description": "guidance",
    "ProblemFile.name": "title",
    "ProblemFile.question": "title",
    "ProblemFile.description": "summary",
    "ProblemFile.author": "authoring",
    "ProblemFile.references": "sources",
}

WRONG_TYPE = "这里应该是{expected}，现在是{actual}。"
WRONG_TYPE_FIX = "改成{expected}。"
EXPECTED_NAMES = {
    "string": "字符串",
    "integer": "整数",
    "number": "数字",
    "boolean": "布尔值（true 或 false）",
    "list": "列表（写在 [ ] 里）",
    "object": "对象（写在 { } 里）",
    "union": "对象（写在 { } 里）",
    "fixed": "规定的取值",
}
ACTUAL = "{type} {value}"
NULL_VALUE = "这里写了 null。"
NULL_FIX = "问题文件里不用 null：这个字段不需要就整个省略，需要就写上内容。"
UNQUOTE_FIX = "去掉引号，写成 {value}。"
UNQUOTE_BOOLEAN_FIX = "去掉引号，写成 true 或 false。"
NEEDS_NUMBER_FIX = "写成一个数字，不带引号、单位和文字，例如 70000。单位写在 unit 里。"
NEEDS_INTEGER_FIX = "写成不带小数点的整数，例如 1。"
NEEDS_BOOLEAN_FIX = "写成 true 或 false，不带引号。"
NEEDS_QUOTES_FIX = "加上双引号，写成 {value}。"
NEEDS_LIST_FIX = "写成列表，哪怕只有一项：[{value}]。"
NEEDS_OBJECT_FIX = "写成一个对象。{where}的字段：{fields}。"
PAIR_SIZE = "这里要恰好两个准则的标识，现在有 {count} 个。"
PAIR_FIX = "一条关联只说两条准则。三条以上的关联拆成几条，每条写一对。"

FIXED = "{name} 只能是 {allowed}，现在是{actual}。"
FIXED_FIX = "改成 {allowed}。"
FIXED_FIXES = {
    "ProblemFile.model": '规范 1.0 只有选择模型，写成 "model": "choice"。',
    "ProblemFile.language": (
        '规范 1.0 只接受中文的问题文件，写成 "language": "zh-CN"，全文用中文写。'
    ),
    "Constraint.op": '只有两种写法："<=" 是不超过，">=" 是不低于。',
    "Criterion.input": (
        '输入方式只有两种："number"（数值）和 "levels"（分档）。'
        "是或否这样的选择，写成两个档位的 levels；"
        "要使用者自己算出来的量仍然用 number，把算法写进 how_to_get。"
    ),
}
OR = " 或 "
LIST_SEPARATOR = "、"
ACTUAL_OBJECT = "一个对象"
ACTUAL_LIST = "一个列表"
ACTUAL_NULL = "空值 null"
NEEDS_INPUT_FIX = (
    '写成一个对象：数值输入是 {"type": "number", "bad": {…}, "good": {…}}，'
    '分档输入是 {"type": "levels", "levels": […]}。'
)

# ---- 内容阶段 ----
PROBLEM_ID_EXAMPLE = "rent-one-room-tokyo"
BAD_PROBLEM_ID = "id 是 {actual}，不符合格式：{problems}。"
BAD_PROBLEM_ID_FIX = (
    '改成 "{suggestion}" 这样的写法：{low} 到 {high} 个字符，只用小写英文字母、数字和连字符，'
    "开头和结尾不能是连字符。中文的问题名称写在 title 里。"
)
ID_TOO_SHORT = "只有 {length} 个字符，至少要 {low} 个"
ID_TOO_LONG = "有 {length} 个字符，最多 {high} 个"
ID_EMPTY = "是空的"
ID_BAD_CHARS = "里面有不能用的字符 {chars}"
ID_HYPHEN_EDGE = "开头或结尾是连字符"
ID_UPPERCASE = "里面有大写字母，要全部小写"
VERSION_TOO_SMALL = "version 是 {actual}，最小是 {low}。"
VERSION_TOO_SMALL_FIX = "第一版写 1。以后这份文件每改一次，version 加一。"
BAD_IDENTIFIER = "标识 {actual} 不符合格式：{problems}。"
BAD_IDENTIFIER_FIX = (
    '改成 "{suggestion}" 这样的写法：1 到 {high} 个字符，只用英文字母、数字、下划线和连字符。'
    "{names}别处引用这个标识的地方要跟着改。"
)
IDENTIFIER_NAME_HINTS = {
    "Criterion.id": "标识只给程序看，中文的名称写在 name 里。",
    "Level.id": "标识只给程序看，中文的名称写在 label 里。",
    "Source.id": "标识只给程序看，资料的名称写在 title 里。",
}
IDENTIFIER_PREFIXES = {"Criterion.id": "c", "Level.id": "l", "Source.id": "s"}
DUPLICATE_ID = "标识 {actual} 和 {first} 重复。"
DUPLICATE_ID_FIX = "给其中一个换一个没用过的标识，再核对引用它的地方指的是哪一个。"
DUPLICATE_NAME = "名称 {actual} 和 {first} 重复。"
DUPLICATE_NAME_FIX = "把两个名称改得一眼就能分开。如果它们量的其实是同一件事，就合并成一项。"

BLANK_TEXT = "这里只有空白。"
EMPTY_TEXT = "这里是空的。"
BLANK_TEXT_FIX = "写上内容：{doc}。"
BLANK_ITEM_FIX = "写上内容，或者删掉这一项。这个列表的每一项是：{doc}。"
TOO_LONG = "这段文字有 {length} 个字符，超过了 {limit} 个的上限。"
TOO_LONG_FIX = "缩短到 {limit} 个字符以内。{hint}"
TOO_LONG_HINTS = {
    "Criterion.name": "名称只写它叫什么，展开的解释放进 definition。",
    "Level.label": "名称只写这一档叫什么，展开的解释放进 description。",
    "Options.noun": '这里只写候选的统称，例如"房子"，说明放进 guidance。',
    "Excluded.name": "这里只写这个因素叫什么，原因放进 reason。",
    "ProblemFile.title": "标题只写那一句问话，说明放进 summary。",
    "NumberInput.unit": '这里只写单位本身，例如"日元/月"，口径写进 definition。',
    "Quote.text": "只抄最能支持这个数的那一两句。",
}
BAD_CHARS = "这段文字里有不允许出现的字符：{chars}。"
BAD_CHARS_MORE = "{chars}等"
BAD_CHARS_FIX = (
    "删掉这些字符，需要空白的地方用普通的空格。它们多半是复制粘贴带进来的，肉眼看不见。"
    "多行文字里的换行只用 \\n。"
)
CHAR_KINDS = {
    "control": "控制字符",
    "format": "格式字符",
    "separator": "行或段的分隔符",
    "surrogate": "代理字符",
    "private": "私用区字符",
    "unassigned": "没有分配的码位",
}
CHAR_NAMES = {
    0x0009: "制表符",
    0x000A: "换行",
    0x000D: "回车",
    0x00AD: "软连字符",
    0x200B: "零宽空格",
    0x200C: "零宽不连字符",
    0x200D: "零宽连字符",
    0x200E: "从左到右标记",
    0x200F: "从右到左标记",
    0x2028: "行分隔符",
    0x2029: "段分隔符",
    0x202A: "双向控制符",
    0x202B: "双向控制符",
    0x202C: "双向控制符",
    0x202D: "双向控制符",
    0x202E: "双向控制符",
    0x2060: "零宽连接符",
    0x2066: "双向控制符",
    0x2067: "双向控制符",
    0x2068: "双向控制符",
    0x2069: "双向控制符",
    0xFEFF: "零宽不换行空格（BOM）",
}
CHAR_DESCRIBED = "{code}（{name}）"
NEWLINE_IN_SINGLE_LINE = "这是单行字段，里面不能换行。"
NEWLINE_IN_SINGLE_LINE_FIX = (
    "写成一行。几个要点如果是列表里的一项，就拆成几项；长的说明放进可以写多行的字段。"
)

NO_CRITERIA = "一条准则也没有，至少要有 {low} 条。"
NO_CRITERIA_FIX = "在 criteria 里写上要比较的各个方面，每条准则一个对象。"
TOO_MANY_CRITERIA = "有 {count} 条准则，最多 {high} 条。"
TOO_MANY_CRITERIA_FIX = (
    "合并量同一件事的准则，去掉在候选之间拉不开差距的。不纳入的因素写进 excluded。"
    "最好不超过 {warn} 条。"
)
TOO_FEW_LEVELS = "有 {count} 个档位，至少要 {low} 个。"
TOO_FEW_LEVELS_FIX = (
    "补上档位，从差到好排列。只有是和否两种情况，就写两档。如果这一项其实量得出数字，改用数值输入。"
)
TOO_MANY_LEVELS = "有 {count} 个档位，最多 {high} 个。"
TOO_MANY_LEVELS_FIX = (
    "合并相邻的、使用者很难分清的档位。分得这么细的量通常量得出数字，可以改用数值输入。"
)
TOO_MANY_ITEMS = "这个列表有 {count} 项，最多 {limit} 项。"
TOO_MANY_ITEMS_FIX = "删减或合并到 {limit} 项以内，留下最要紧的。"
NO_APPLIES_TO = "applies_to 是空的，至少要有一项。"
NO_APPLIES_TO_FIX = "写上这份文件适用于什么情况，每项一句。使用者靠它判断适不适合自己。"

NUMBER_NOT_FINITE = "这个数太大，已经超出了浮点数能表示的范围。"
NUMBER_TOO_LARGE = "这个数是 {actual}，绝对值超过了 10 的 15 次方。"
NUMBER_FIX = '写成实际会出现的数。数量级太大时换一个更大的单位，例如把"元"换成"万元"。'
VERSION_NUMBER_FIX = "版本号从 1 开始，每改一次加一。"
SAME_ANCHORS = '"差"和"好"的取值都是 {value}。'
SAME_ANCHORS_FIX = (
    "bad 写使用者会觉得差的取值，good 写会觉得好的取值，两个数不能相等。"
    "如果这一项在候选之间其实没有差别，就不该是一条准则。"
)
BAD_TYPICAL = "常见范围的下限 {low} 不小于上限 {high}。"
BAD_TYPICAL_FIX = (
    'low 写较小的数，high 写较大的数，和哪一头算"好"没有关系。'
    "如果只有一个常见的数而不是范围，就省略 typical。"
)

UNKNOWN_SOURCE = "引文指向的资料 {actual} 不在资料清单里。"
UNKNOWN_SOURCE_FIX = "在 sources 里补上这条资料，或者把 source 改成已有的标识：{known}。"
KNOWN_MORE = "{listed} 等 {count} 个"
UNKNOWN_SOURCE_NONE_FIX = "资料清单是空的。在 sources 里补上这条资料，或者删掉这条引文。"
BAD_URL = "网址 {actual} 不是以 http:// 或 https:// 开头的。"
EMPTY_URL = "网址是空的。"
BAD_URL_FIX = (
    "写完整的网址，从 https:// 或 http:// 开始，全部小写。"
    "没有网址的资料（比如一本书），省略 url 这个字段。"
)
BAD_DATE_FORMAT = "日期 {actual} 不是 YYYY-MM-DD 的写法。"
BAD_DATE_FORMAT_FIX = "写成四位年、两位月、两位日，用连字符隔开，例如 2026-11-30。"
NO_SUCH_DATE = "{actual} 这一天不存在。"
NO_SUCH_DATE_FIX = "核对年、月、日，写一个日历上有的日期。"
ACCESSED_AFTER_CREATED = "查阅日期 {accessed} 晚于写作日期 {created}。"
ACCESSED_AFTER_CREATED_FIX = (
    "核对这两个日期。authoring.created 是文件写成的那一天，资料只能是当天或者之前查阅的。"
)

UNKNOWN_CONSTRAINT_CRITERION = "硬约束指向的准则 {actual} 不存在。"
UNKNOWN_CONSTRAINT_CRITERION_FIX = "把 criterion 改成一条数值准则的标识：{known}。"
NO_NUMBER_CRITERIA_FIX = "这份文件里没有数值准则，删掉这条硬约束。"
CONSTRAINT_ON_LEVELS = "硬约束指向的 {actual} 是分档准则。"
CONSTRAINT_ON_LEVELS_FIX = (
    "硬约束只能加在数值准则上，删掉这一条。达不到这项要求的候选，使用者不列进来就行；"
    "可以把这句提醒写进 options.guidance。"
)
WRONG_DIRECTION = (
    '{name}的"好"（{good}）比"差"（{bad}）{relation}，硬约束应该是 {expected}，现在是 {actual}。'
)
SMALLER = "小"
LARGER = "大"
WRONG_DIRECTION_FIX = (
    "把 op 改成 {expected}：{meaning}。如果你的本意就是现在这个方向，"
    "那是这条准则的 bad 和 good 写反了。"
)
OP_MEANINGS = {"<=": "这一项不能超过使用者填的门槛", ">=": "这一项不能低于使用者填的门槛"}
SECOND_CONSTRAINT = "准则 {actual} 上已经有一条硬约束了（{first}）。"
SECOND_CONSTRAINT_FIX = "一条准则只留一条硬约束，删掉多出来的。"
UNKNOWN_DEPENDENCY_CRITERION = "关联指向的准则 {actual} 不存在。"
UNKNOWN_DEPENDENCY_CRITERION_FIX = "改成已有准则的标识：{known}。"
SELF_DEPENDENCY = "关联的两头都是 {actual}。"
SELF_DEPENDENCY_FIX = "一条关联说的是两条不同的准则。改掉其中一个，或者删掉这条关联。"
SAME_PAIR = "{a} 和 {b} 之间已经有一条关联了（{first}）。"
SAME_PAIR_FIX = "把两条的说明并进同一条的 note，删掉多出来的。"

MANY_CRITERIA = "有 {count} 条准则。超过 {warn} 条之后，两两比较的次数增加得很快，权重也更难给准。"
MANY_CRITERIA_FIX = "看看有没有可以合并的，或者在候选之间拉不开差距的。确实都需要，就保留。"
UNUSED_SOURCE = "资料 {actual} 没有被任何引文引用。"
UNUSED_SOURCE_FIX = "在用到它的那条依据里加一条引文（quotes），写明原句；或者把它从资料清单里删掉。"
NOTHING_EXCLUDED = "没有列出考虑过但没有纳入的因素。"
NOTHING_EXCLUDED_FIX = (
    "把你考虑过又放弃的因素和原因写进 excluded，让使用者看到被省掉了什么。确实没有，就保留为空。"
)
RANKING_WORD = (
    "这段文字里有 {words}，读起来像是在替使用者排序或者推荐。这条提醒靠关键词判断，可能误报。"
)
RANKING_WORD_FIX = (
    "问题文件只描述问题，不替使用者判断哪一项更重要、该选哪个。"
    "换成不带排序和推荐的说法。如果是误报，保留原文就行。"
)
NO_SOURCES = "资料清单是空的。"
NO_SOURCES_FIX = (
    "查过的资料列进 sources，并在依据里用 quotes 引用。"
    "确实只凭常识写的，就保留为空，把理由（reason）写充分。"
)

# ---- 校验结果的文字输出 ----
FIX_LABEL = "改法："
SUMMARY_CLEAN = "没有错误，也没有提醒。文件合规。校验只检查形式，内容是否正确要作者自己把关。"
SUMMARY_WARNED = (
    "没有错误，{warnings} 条提醒。文件合规。提醒不妨碍使用：逐条看过，能改的改掉，"
    "确实该保留的就保留。校验只检查形式，内容是否正确要作者自己把关。"
)
SUMMARY_COUNTS = "{errors} 个错误，{warnings} 条提醒。文件不合规。"
SUMMARY_ERRORS_ONLY = "{errors} 个错误。文件不合规。"
SUMMARY_FAILED = {
    "reading": "这是读取阶段的错误：文件还读不进来，后面的规则都没有检查。改完请再校验一次。",
    "structure": "这是结构阶段的错误：结构对了才会检查内容的规则。改完请再校验一次。",
    "content": "改完请再校验一次。",
}
SUMMARY_NOT_CHECKED = "没能完成校验，文件的内容没有被检查。"
MORE_FINDINGS = "另有 {count} 条发现没有列出。先改上面这些，再校验一次。"

# ---- 生成的规范和模式 ----
SCHEMA_TITLE = "权衡问题文件 {version}"
SCHEMA_DESCRIPTION = (
    "由权衡的代码生成。这份模式表达不了跨字段的规则：符合它不等于合规，"
    "只有校验命令 quanheng problem check 说了算。"
)
CLASS_SHORT = {
    "ProblemFile": "最外层",
    "Scope": "适用范围",
    "Authoring": "作者信息",
    "Source": "资料",
    "Options": "候选的说明",
    "Criterion": "准则",
    "NumberInput": "数值输入",
    "Anchor": "参照值",
    "Typical": "常见范围",
    "Basis": "依据",
    "Quote": "引文",
    "LevelsInput": "分档输入",
    "Level": "档位",
    "Constraint": "硬约束",
    "Dependency": "关联",
    "Excluded": "没有纳入的因素",
}
SPEC_FIELDS_HEADER = "| 字段 | 类型 | 必填 | 限制 | 说明 |\n|---|---|---|---|---|"
SPEC_FIELD_ROW = "| `{name}` | {type} | {required} | {limits} | {doc} |"
SPEC_YES, SPEC_NO = "是", "否"
SPEC_NONE = "—"
SPEC_TYPE_FIXED = "固定为 {values}"
SPEC_TYPE_ONE_OF = "{values} 之一"
SPEC_TYPE_SINGLE = "单行文字"
SPEC_TYPE_MULTI = "多行文字"
SPEC_TYPE_IDENTIFIER = "标识"
SPEC_TYPE_DATE = "日期"
SPEC_TYPE_STRING = "字符串"
SPEC_TYPE_INTEGER = "整数"
SPEC_TYPE_NUMBER = "数字"
SPEC_TYPE_BOOLEAN = "布尔值"
SPEC_TYPE_LIST = "列表，每项是{item}"
SPEC_TYPE_OBJECT = '对象，见"{name}"'
SPEC_TYPE_UNION = '对象，是"{names}"之一'
SPEC_UNION_JOIN = '"或"'
SPEC_MAX_CHARS = "不超过 {limit} 个字符"
SPEC_ITEM_MAX_CHARS = "每项不超过 {limit} 个字符"
SPEC_COUNT_RANGE = "{low} 到 {high} 项"
SPEC_COUNT_MAX = "最多 {high} 项"
SPEC_COUNT_EXACT = "恰好 {count} 项"
SPEC_PROBLEM_ID = "{low} 到 {high} 个字符；只含小写字母、数字、连字符；首尾不是连字符"
SPEC_VERSION_MIN = "不小于 {low}"
SPEC_DATE = "真实存在的日期"
SPEC_URL = "以 `http://` 或 `https://` 开头"
SPEC_JOIN = "；"
# 字段表"限制"一栏里，跨字段的规则用一句话提一下。
SPEC_FIELD_NOTES = {
    "Source.id": "各条资料之间不重复",
    "Source.accessed": "不晚于 `authoring.created`",
    "Criterion.id": "各条准则之间不重复",
    "Criterion.name": "各条准则之间不重复",
    "Anchor.value": "`bad` 和 `good` 的取值不能相等",
    "Typical.low": "小于 `high`",
    "Typical.high": "大于 `low`",
    "Quote.source": "必须是 `sources` 里的一条资料",
    "Level.id": "同一条准则内不重复",
    "Level.label": "同一条准则内不重复",
    "LevelsInput.levels": "从差到好排列",
    "Constraint.criterion": "必须是一条数值准则；一条准则最多一条硬约束",
    "Constraint.op": "`good` 比 `bad` 小的准则用 `<=`，反之用 `>=`",
    "Dependency.criteria": "必须是两条不同的准则；同一对准则只能出现一次",
}
SPEC_RULES_HEADER = "| 编号 | 级别 | 陈述 | 理由 |\n|---|---|---|---|"
SPEC_RULE_ROW = "| {id} | {level} | {statement} | {reason} |"
SPEC_PHASE_HEADINGS = {
    "reading": "### 读取（第一阶段）",
    "structure": "### 结构（第二阶段）",
    "content": "### 内容（第三阶段）",
}
SPEC_LIMITS = (
    "- 文件不超过 {max_bytes:,} 字节（P002）。",
    "- 嵌套不超过 {max_depth} 层，最外层的对象算第 1 层（P006）。",
    "- 一个数字的写法不超过 {max_number_chars} 个字符（P007）。",
    "- 数字必须有限，绝对值不超过 10 的 15 次方（P501）。",
    "- 文字里哪些码位算未分配，按 Unicode {unicode} 判定（P303）。",
)
SPEC_KEYWORD_FIELD = "{owner}的 `{field}`"

# ---- 写出套件 ----
KIT_NOT_EMPTY = "目录 {directory} 不是空的。换一个空目录，或者加 --force 覆盖其中同名的文件"
KIT_NOT_A_DIRECTORY = "{directory} 是一个文件，不是目录"
