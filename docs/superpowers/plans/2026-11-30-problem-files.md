# 问题文件（里程碑 1c）实施计划

**目标：** 让一份由 LLM 在应用之外写成的问题文件，经过校验后导入权衡；使用者填入数据、确认建议、设定偏好，由引擎算出结论；同一个问题可以反复使用。

**架构：** 引擎一侧新增包 `quanheng.problem`（问题文件的结构、规则表、三个阶段的校验、身份、套件、从问题生成决策草稿、沿用）。决策文件升到第 2 版，带上来历标记、档位和对问题文件的引用。服务层加问题库和相关接口，界面加问题库、导入报告和按问题生成的填写表单。依赖方向不变：引擎不导入服务层。

**技术：** 沿用现有的全部选型，不新增运行时依赖。读取阶段用标准库的 `json`，结构阶段用 Pydantic，内容规则是普通函数。

**设计文档：** `docs/superpowers/specs/2026-11-30-problem-file-design.md`（下称"设计"）。执行者要先读它，再读总体设计 `2026-11-26-quanheng-design.md`。

**本计划之外：** 应用内的 LLM 功能（1d）、计算关系（设计第 14 节）、时机和分配模型。

计划分四个部分，对应设计第 13 节的 1c-1 到 1c-4。每个部分做完都能单独交付。

---

## 实现时定下的事

设计第 15 节留给实现者的事项，以及写计划时新发现的，在这里定下来。

| 事项 | 决定 | 理由 |
|---|---|---|
| 规范 1.0 什么时候定稿 | 第三部分做完才定稿。在那之前套件标明"草案"，格式还可以改 | 设计 7.5 承诺"已经合规的文件永远合规"。要等真正用文件建过决策，才知道格式够不够用 |
| 结构和规则的分工 | Pydantic 只管结构（类型、必填、多余字段、固定取值）。格式、长度、数量、数值范围全部是内容规则 | 每条发现都要有确定的规则编号；Pydantic 自带的约束报不出我们的编号 |
| 规则编号 | 按阶段和分组分段：`P0xx` 读取，`P1xx` 结构，`P2xx` 标识，`P3xx` 文字，`P4xx` 数量，`P5xx` 数字，`P6xx` 资料和引文，`P7xx` 引用关系，`P9xx` 提醒。完整的表见下文 | 看编号就知道是哪一类问题 |
| 文案放哪 | 规则的陈述、理由、报错、改法放在 `src/quanheng/problem/zh.py`；引擎和命令行的文案仍在 `src/quanheng/zh.py` | 规则文案很多，和包放在一起；仍然是集中存放 |
| 内容哈希 | 先通过校验，再把结构模型导出（默认值都填上，数字都是浮点），按键排序、不留空白写成 JSON，取 SHA-256 | 重新排版、省略空列表、把 70000 写成 70000.0 都不改变身份 |
| 来历标记的写法 | `{"origin": "user"}`，或 `{"origin": "problem", "suggested": …, "basis": …, "state": "unconfirmed" \| "confirmed" \| "changed"}` | 改过的值也留着当初的建议，沿用时要拿它比较（设计 9.7） |
| 草稿 | `quanheng.choice.draft` 里的一种结构：数值和硬约束的门槛可以暂缺，其余和决策文件相同 | 设计第 10 节要求它是正式的结构；界面保存的草稿已经是这个形状 |
| 假设追问里的"设为某一档" | `PatchOp` 加一个 `level`；命令行写成 `--set scores.a.light=bright`，等号后面不是数字就当作档位标识 | 改动最小，命令行的写法不变 |
| 套件怎么分发 | 手写的部分放在包里（`src/quanheng/problem/kit/`）；`quanheng problem kit 目录` 写出完整套件；仓库里另存一份生成好的 `docs/problem-kit/`，持续集成检查它是最新的 | 装了包就有套件；不装包的人和 LLM 也能直接读仓库里那份 |
| 问题库的存储 | `<数据目录>/problems/<哈希>.problem.json`，存导入时的原始字节；回收站在 `<数据目录>/trash/problems/` | 和决策的存储方式一致 |
| 接口路径 | 见第三部分 | |
| 一份决策的候选上限 | 由问题文件建出的决策最多 20 个候选 | 保证"合规文件生成的决策不超过存储上限"能成立并能测试 |
| 引擎版本号 | 第二部分把版本升到 0.2.0 | 决策文件升到了第 2 版 |
| 分支和提交 | 四个部分各一个分支、各一个 PR，依次叠在前一个上。每个任务结束提交一次，提交信息沿用仓库的写法。不推送，推送和开 PR 由发起人决定 | 每个 PR 能单独审阅 |

## 全局约束

- 总体设计和 1a、1b 计划里的约束全部继续有效。尤其是：新增依赖必须是宽松许可证；引擎不导入服务层和网络库；面向使用者的文字是中文并集中存放；所有模型禁止多余字段、禁止 NaN 和无穷大。
- 先写测试，看它失败，再写实现。
- 校验器是规范的可执行版本：**不许有"规范里写了、代码没查"的规则，也不许有"代码查了、规范里没写"的检查。**
- 问题文件是不可信的数据：不执行其中任何内容，不访问其中任何网址。
- 现有的决策文件（第 1 版）、现有的命令行输出、现有的基准文件，结果和文字逐字不变。
- 凡是来自问题文件、会影响计算的内容，在引擎入口确认之前不能计算。缺标记不等于已确认。
- 界面的工作一律先加载苹果风设计规范（`emil:apple-design`、`emil:emil-design-eng`），做完用 `apple-design` 审查一遍，对比度用实际数值计算。
- 每个任务结束时，`ruff check`、`ruff format --check`、`mypy`、`pytest` 全部通过；动了前端的任务另外通过 `npm run typecheck`、`npm run lint`、`npm test`。

## 重点检查的情况

设计没有逐条写出、但 LLM 或使用者很可能撞上的情况。每条的测试写进对应的任务。

1. **LLM 写的不是严格的 JSON**：带注释、尾随逗号、单引号、外面包着 Markdown 代码块。要报 `P003`，说明里点出最可能的原因，而不是只给解析器的英文报错。
2. **数字写成了字符串**（`"70000"`）或布尔值写成了字符串。报 `P106`，改法里写明"去掉引号"。
3. **标识写成了中文**或带空格。报 `P201` 或 `P203`，改法里给出一个可用的例子。
4. **档位只有一个**，或者把"是/否"写成了布尔字段。报 `P402` 或 `P106`。
5. **改了一轮忘了加版本号**：`id` 和版本号相同、内容不同的文件再次导入。两份都保留并标明（设计 9.1）。
6. **使用者调了中间档位的分数**：已经选了这一档的格子，分数要跟着变。引擎拒绝档位和分数不一致的文件。
7. **问题文件被删了**：用它建的决策照常打开、照常计算，只是没有定义和取数方法。
8. **旧版本的权衡读到第 2 版的决策文件**：现有代码对 `schema_version` 的校验会直接拒绝。确认报错能看懂。
9. **只有两个档位的准则**：没有中间档位可调，界面不显示分数滑块。
10. **一条准则的两个参照值，使用者只改了一个**：另一个仍然要确认。

## 文件结构

| 文件 | 职责 |
|---|---|
| `src/quanheng/problem/model.py` | 问题文件的结构（只管结构） |
| `src/quanheng/problem/limits.py` | 全部长度、数量、数值上限 |
| `src/quanheng/problem/rules.py` | 规则登记表、`Finding`、`Report` |
| `src/quanheng/problem/zh.py` | 规则的陈述、理由、报错、改法 |
| `src/quanheng/problem/reading.py` | 第一阶段：读取 |
| `src/quanheng/problem/structure.py` | 第二阶段：结构 |
| `src/quanheng/problem/content.py` | 第三阶段：内容规则 |
| `src/quanheng/problem/check.py` | 校验入口、排序、兜底、文字和 JSON 输出 |
| `src/quanheng/problem/identity.py` | 规范化和内容哈希 |
| `src/quanheng/problem/kit.py` | 生成模式、规范文档，写出套件 |
| `src/quanheng/problem/kit/` | 手写的 `SPEC.template.md`、`AUTHORING.md`，以及 `examples/` |
| `src/quanheng/problem/instantiate.py` | 从问题文件生成决策草稿 |
| `src/quanheng/problem/reuse.py` | 沿用上次的 |
| `src/quanheng/choice/draft.py` | 决策草稿的结构，草稿转成决策 |
| `src/quanheng/choice/model.py`、`quantity.py`、`weights.py` | 决策文件第 2 版 |
| `src/quanheng/choice/tipping.py`、`whatif.py`、`explain.py`、`zh.py`、`cli.py` | 分档格子的分析和讲解，新命令 |
| `src/quanheng/server/problems.py`、`api.py`、`schemas.py` | 问题库和接口 |
| `web/src/…` | 见第三部分 |
| `docs/problem-kit/` | 生成好的套件 |
| `tests/test_problem_*.py`、`tests/data/` | 每个模块一个测试文件；规则集快照 |

## 问题文件的字段（1.0）

长度按 Unicode 码位计数。"单行"不允许换行，"多行"允许。"标识"指 1 到 32 个字符，只含字母、数字、下划线、连字符。

| 位置 | 字段 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| 顶层 | `kind` | `"problem"` | 是 | |
| | `spec_version` | 字符串 | 是 | `"1.0"` |
| | `model` | `"choice"` | 是 | |
| | `id` | 字符串 | 是 | 3 到 64 个字符；小写字母、数字、连字符；首尾不是连字符 |
| | `version` | 整数 | 是 | 不小于 1 |
| | `language` | `"zh-CN"` | 是 | |
| | `title` | 单行 | 是 | 不超过 80 |
| | `summary` | 多行 | 是 | 不超过 400 |
| | `scope.applies_to` | 单行的列表 | 是 | 1 到 10 项，每项不超过 120 |
| | `scope.not_for`、`scope.assumptions` | 单行的列表 | 否 | 最多 10 项，每项不超过 120 |
| | `authoring.author` | 单行 | 是 | 不超过 100 |
| | `authoring.created` | 日期 | 是 | `YYYY-MM-DD`，真实存在的日期 |
| | `sources` | 列表 | 否 | 最多 50 条 |
| | `options.noun` | 单行 | 是 | 不超过 10 |
| | `options.guidance` | 多行 | 是 | 不超过 400 |
| | `criteria` | 列表 | 是 | 1 到 10 条 |
| | `constraints`、`dependencies`、`excluded` | 列表 | 否 | 最多 10、45、20 条 |
| 资料 | `id` | 标识 | 是 | |
| | `title` | 单行 | 是 | 不超过 200 |
| | `url` | 字符串 | 否 | `http://` 或 `https://` 开头，不超过 500 |
| | `publisher` | 单行 | 否 | 不超过 100 |
| | `accessed` | 日期 | 是 | 不晚于 `authoring.created` |
| 准则 | `id` | 标识 | 是 | |
| | `name` | 单行 | 是 | 不超过 20 |
| | `definition`、`why`、`how_to_get` | 多行 | 是 | 各不超过 400 |
| | `input` | 数值或分档 | 是 | 由 `type` 区分 |
| 数值输入 | `type` | `"number"` | 是 | |
| | `unit` | 单行 | 否 | 不超过 20 |
| | `bad`、`good` | `{value, basis}` | 是 | `value` 是数字 |
| | `typical` | `{low, high, basis}` | 否 | |
| | `usually_uncertain` | 布尔 | 否 | 默认否 |
| 分档输入 | `type` | `"levels"` | 是 | |
| | `levels` | 列表 | 是 | 2 到 7 个，从差到好 |
| 档位 | `id` | 标识 | 是 | |
| | `label` | 单行 | 是 | 不超过 20 |
| | `description` | 多行 | 否 | 不超过 200 |
| 依据 | `reason` | 多行 | 是 | 不超过 400 |
| | `quotes` | 列表 | 否 | 最多 3 条，每条 `{source: 标识, text: 多行，不超过 500}` |
| 硬约束 | `criterion`、`op` | 标识、`"<="` 或 `">="` | 是 | |
| | `prompt` | 单行 | 是 | 不超过 100 |
| | `reason` | 多行 | 是 | 不超过 300 |
| 关联 | `criteria` | 恰好两个标识 | 是 | |
| | `note` | 多行 | 是 | 不超过 300 |
| 没有纳入的因素 | `name`、`reason` | 单行、多行 | 是 | 不超过 40、300 |

其他上限：文件不超过 262,144 字节；嵌套不超过 32 层；一个数字的写法不超过 32 个字符；数字必须有限，绝对值不超过 10 的 15 次方。

## 规则表（1.0）

"错"是错误，"提"是提醒。前一个阶段有错误，后面的阶段不执行。

**读取（第一阶段）**

| 编号 | 级别 | 陈述 |
|---|---|---|
| P000 | 错 | 校验器内部出错（兜底，正常情况下不会出现） |
| P001 | 错 | 文件必须是 UTF-8 编码。开头的 BOM 可以有，会被忽略 |
| P002 | 错 | 文件不超过 262,144 字节 |
| P003 | 错 | 文件必须是合法的 JSON，不能有 `NaN` 和 `Infinity` |
| P004 | 错 | 最外层必须是一个对象 |
| P005 | 错 | 同一个对象里不能有重复的键 |
| P006 | 错 | 嵌套不超过 32 层 |
| P007 | 错 | 一个数字的写法不超过 32 个字符 |
| P008 | 错 | 字符串和键里不能有孤立的代理字符 |
| P009 | 错 | 文件不能是空的 |

**结构（第二阶段）**

| 编号 | 级别 | 陈述 |
|---|---|---|
| P101 | 错 | `kind` 必须是 `"problem"` |
| P102 | 错 | `spec_version` 必须写成"主版本.次版本" |
| P103 | 错 | `spec_version` 必须是校验器支持的版本；太新时提示更新权衡 |
| P104 | 错 | 必填的字段不能缺 |
| P105 | 错 | 不能有这个版本的规范没有定义的字段 |
| P106 | 错 | 字段的类型必须正确 |
| P107 | 错 | 固定取值的字段只能取规定的值 |

**内容（第三阶段）**

| 编号 | 级别 | 陈述 |
|---|---|---|
| P201 | 错 | `id` 是 3 到 64 个小写字母、数字、连字符，首尾不是连字符 |
| P202 | 错 | `version` 不小于 1 |
| P203 | 错 | 准则、档位、资料的标识符合"标识"的格式 |
| P204 | 错 | 标识不重复：准则之间、同一条准则的档位之间、资料之间 |
| P205 | 错 | 名称不重复：准则名称之间、同一条准则的档位名称之间 |
| P301 | 错 | 必填的文字去掉首尾空白后不为空 |
| P302 | 错 | 文字不超过该字段的长度上限 |
| P303 | 错 | 文字只含可见字符和空格（多行字段另外允许换行）。不允许其他控制字符、格式字符（含零宽和双向控制）、私用区和未分配的码位、行分隔符和段分隔符 |
| P304 | 错 | 单行字段里不能有换行 |
| P401 | 错 | 准则 1 到 10 条 |
| P402 | 错 | 每条分档准则 2 到 7 个档位 |
| P403 | 错 | 各个列表不超过数量上限 |
| P404 | 错 | `scope.applies_to` 至少一项 |
| P501 | 错 | 数字有限，绝对值不超过 10 的 15 次方 |
| P502 | 错 | "差"和"好"的取值不相等 |
| P503 | 错 | 常见范围的下限小于上限 |
| P601 | 错 | 引文指向的资料在资料清单里 |
| P602 | 错 | 资料的网址以 `http://` 或 `https://` 开头 |
| P603 | 错 | 日期写成 `YYYY-MM-DD`，并且是真实存在的日期 |
| P604 | 错 | 资料的查阅日期不晚于写作日期 |
| P701 | 错 | 硬约束指向的准则存在 |
| P702 | 错 | 硬约束只能加在数值准则上 |
| P703 | 错 | 硬约束的方向和参照值一致："好"比"差"小的准则用 `<=`，反之用 `>=` |
| P704 | 错 | 一条准则最多一条硬约束 |
| P705 | 错 | 关联指向的两条准则都存在 |
| P706 | 错 | 关联的两条准则不能是同一条 |
| P707 | 错 | 同一对准则只能有一条关联 |
| P901 | 提 | 准则超过 7 条 |
| P902 | 提 | 有资料从未被任何引文引用 |
| P903 | 提 | `excluded` 为空 |
| P904 | 提 | 说明文字里出现排序或推荐的字眼（可能误报） |
| P905 | 提 | 资料清单为空 |

`P904` 的词表：最重要、最关键、首要、建议选、推荐选、应该选、优先选、必选、更值得。检查的字段：`summary`、`options.guidance`、各条准则的 `definition`、`why`、`how_to_get`，档位的 `description`，依据的 `reason`，硬约束的 `reason`，关联的 `note`。

## 决策文件第 2 版

新增的内容。原有字段不变。

```text
ChoiceModel
  schema_version   2（第 1 版仍然可读，加载时升级）
  problem          {id, version, hash, title} 或空
  dependencies     [{criteria: [标识, 标识], note}]，默认空
  criteria[]
    from_problem   问题文件里这条准则的标识，或空
    anchors        {bad: 来历, good: 来历}        数值准则必填，分档准则必须为空
    levels         [{id, label, score}]          分档准则必填，数值准则必须为空
    level_order    来历                           分档准则必填
  scores[候选][准则]
    level          档位标识，或空
  weights
    set_by_user    布尔，默认否

来历（参照值）   {"origin": "user"}
              或 {"origin": "problem", "suggested": 数字, "basis": 依据快照, "state": 状态}
来历（档位顺序） {"origin": "user"}
              或 {"origin": "problem", "suggested": [档位标识…], "state": 状态}
状态            "unconfirmed"（等待确认）、"confirmed"（已确认）、"changed"（使用者改过）
依据快照         {reason, quotes: [{text, source: {title, url, publisher, accessed}}]}
```

加载时校验：

- 第 1 版的文件：每条准则补上 `anchors`，两个来历都是使用者；版本改成 2。其余不变。
- 第 2 版的文件：数值准则缺 `anchors`、分档准则缺 `level_order`，就是无效文件。
- 状态是"等待确认"或"已确认"时，当前的值必须等于 `suggested`（参照值相等；档位标识的顺序相同）。
- 分档准则："差"是 0、"好"是 10；档位 2 到 7 个、标识不重复；分数第一个是 0、最后一个是 10、不下降。
- 格子带 `level` 时：准则必须是分档的，取值必须是确定值并且等于这一档的分数，来源必须是手填。
- 硬约束不能加在分档准则上。
- `from_problem` 不为空时，`problem` 必须存在。

未确认的内容按这个顺序列出：先是各条准则的 `criteria.<标识>.bad`、`criteria.<标识>.good`、`criteria.<标识>.level_order`，然后是现有的 `scores.…`。

---

## 第一部分（1c-1）：规范、校验器、套件

做完之后：`quanheng problem check` 和 `quanheng problem kit` 可用，可以开始让 LLM 写问题文件。分支 `milestone-1c-1-checker`。

### 任务 0：提交设计文档和本计划

- [x] 把 `docs/superpowers/specs/2026-11-30-problem-file-design.md`、本计划、里程碑表的改动提交到 `problem-file-design` 分支。提交信息：`docs: design and plan for problem files (milestone 1c)`。
- [x] 从它切出 `milestone-1c-1-checker`。

### 任务 1：规则登记表

**文件：** `src/quanheng/problem/__init__.py`、`rules.py`、`zh.py`、`limits.py`；`tests/test_problem_rules.py`；`tests/data/problem-rules-1.json`

**接口：**

```python
class Rule:            # 冻结的数据类
    id: str            # "P" 加三位数字
    level: Literal["error", "warning"]
    phase: Literal["reading", "structure", "content"]
    statement: str     # 一句陈述
    reason: str        # 一句理由

RULES: dict[str, Rule]

class Finding(Model):
    rule: str
    level: Literal["error", "warning"]
    loc: str           # 例如 "criteria.0.input.bad.basis.quotes.0.source"；整份文件的问题为空串
    message: str       # 这一处具体错在哪
    fix: str           # 怎么改

class Report(Model):
    findings: list[Finding]
    @property
    def ok(self) -> bool: ...   # 没有错误级发现
```

**先写的测试：**

- 编号格式正确、不重复；每条规则的陈述和理由不为空。
- 上文规则表里的每个编号都登记了，登记表里没有表外的编号。
- 错误级规则的编号集合等于 `tests/data/problem-rules-1.json` 里的快照。快照只能在升主版本时改（设计 7.5）。

**步骤：** 写测试，确认失败；把上文的规则表和上限表录入；通过；提交。

### 任务 2：第一阶段，读取

**文件：** `src/quanheng/problem/reading.py`；`tests/test_problem_reading.py`

**接口：** `read(data: bytes) -> tuple[dict[str, Any] | None, list[Finding]]`。有发现时第一个返回值为空。

**做法：**

- 先查大小（`P002`）和空文件（`P009`），再按 UTF-8 解码并去掉 BOM（`P001`）。
- 解析之前先扫一遍文本：跳过字符串内部，数括号的深度（`P006`）和数字写法的长度（`P007`）。这样极深的嵌套和极长的数字不会进到解析器里。
- 用 `json.loads` 解析：`parse_constant` 拒绝 `NaN` 和 `Infinity`，`object_pairs_hook` 查重复的键（`P005`）。解析失败是 `P003`；说明里按特征点出最可能的原因（以 ```` ``` ```` 开头、含 `//` 或 `/*`、`,}` 或 `,]`、单引号）。
- 解析成功后遍历所有字符串和键，查孤立的代理字符（`P008`）；最外层不是对象是 `P004`。

**先写的测试：** 重点检查的情况第 1 条的每种写法；20 万层嵌套；5000 位的数字；`"\ud800"`；重复的键（含嵌套对象里的）；带 BOM 的合规文件能读；空文件、只有空白的文件；`[]`、`"x"`、`3`；刚好等于和刚好超过大小上限的文件。每个用例断言规则编号，并断言没有异常抛出。

### 任务 3：结构模型和第二阶段

**文件：** `src/quanheng/problem/model.py`、`structure.py`；`tests/test_problem_structure.py`

**接口：**

```python
class ProblemFile(Model): ...     # 字段见"问题文件的字段"，只声明类型和必填
SUPPORTED: dict[int, int]         # 主版本 -> 认识的最高次版本，现在是 {1: 0}

def validate(data: dict[str, Any]) -> tuple[ProblemFile | None, list[Finding]]
```

**做法：**

- 先查 `kind`（`P101`）和 `spec_version`（`P102`、`P103`），不合格就停，不再往下报。
- 再用 Pydantic 校验。它的错误按类型映射：缺字段是 `P104`，多余字段是 `P105`，固定取值不对是 `P107`，其余是 `P106`。位置转成点号写法。
- 文件按它自己声明的版本判定（设计 7.5）。现在只有 1.0，但 `SUPPORTED` 和按版本取字段集的写法要留好。

**先写的测试：** 设计 6.6 的示例通过；逐个删掉必填字段；顶层和各层各加一个多余字段（包括 `weights`、档位上的 `score`、数值输入上的 `min`、`cap_at_good`）；重点检查的情况第 2、4 条；`spec_version` 是 `"1"`、`"1.1"`、`"2.0"`、`1.0`（数字）时各自的编号和说明。

### 任务 4：第三阶段，内容规则

**文件：** `src/quanheng/problem/content.py`；`tests/test_problem_content.py`

**接口：** `check_content(problem: ProblemFile) -> list[Finding]`。每条规则一个函数，登记在一张表里，测试保证表里的规则编号和登记表里内容阶段的编号一一对应。

**先写的测试：** `P2xx` 到 `P9xx` 每条规则至少一个触发它的用例和一个刚好不触发的边界用例（长度刚好等于上限、数量刚好等于上限、查阅日期等于写作日期、2 月 29 日在平年和闰年）。`P303` 要覆盖：制表符、零宽空格、从右到左的控制符、私用区字符。`P703` 要覆盖"好"比"差"大和小两种方向。`P904` 的每个词各一个用例，另加一个不该触发的句子。

### 任务 5：校验入口和命令

**文件：** `src/quanheng/problem/check.py`；`src/quanheng/cli.py`；`tests/test_problem_check.py`、`tests/test_cli_problem.py`

**接口：**

```python
def check_bytes(data: bytes) -> Report      # 三个阶段，前一阶段有错误就停；发现按位置、再按编号排序
def check_path(path: Path) -> Report        # 读不了的文件也是一条发现，不抛异常
def render_text(report: Report) -> str
```

命令：`quanheng problem check 文件 [--json]`。退出码 0 表示没有错误，2 表示有错误或读不了。

**先写的测试：**

- 同一份文件校验两次，输出逐字节相同。
- 读取阶段有错误时没有结构和内容阶段的发现；结构阶段同理。
- 兜底：让某条内容规则抛异常，得到一条 `P000`，退出码 2，输出里没有调用栈。
- 文字输出的格式和设计 7.6 一致；`--json` 的输出能解析回 `Report`。
- 文件不存在、是目录、没有读权限。

### 任务 6：示例语料

**文件：** `src/quanheng/problem/kit/examples/valid/*.problem.json`（三份：设计里的租房示例扩充到 5 条准则；一份全部是数值准则的；一份带 7 个档位和 10 条准则、各项尽量贴近上限的）；`examples/invalid/` 下每条错误级规则至少一份；`examples/invalid/expected.json`；`tests/test_problem_corpus.py`

**先写的测试：** 合规示例的发现数为零（提醒也不能有）；每份不合规示例的发现和 `expected.json` 里列出的完全相同（编号和位置）；每条错误级规则都有示例覆盖，读取阶段里没法存成文本文件的那几条（`P001`、`P002`、`P006`、`P007`、`P008`）由测试现场构造。

### 任务 7：身份

**文件：** `src/quanheng/problem/identity.py`；`tests/test_problem_identity.py`

**接口：** `canonical_bytes(problem: ProblemFile) -> bytes`、`content_hash(problem: ProblemFile) -> str`（64 位十六进制）。

**先写的测试：** 重新缩进、调换键的顺序、加 BOM、把 `70000` 写成 `70000.0`、省略一个空列表，哈希都不变；改一个字、调换两个档位的顺序、调换两条准则的顺序，哈希都变。

### 任务 8：生成物和套件

**文件：** `src/quanheng/problem/kit.py`；`kit/SPEC.template.md`、`kit/AUTHORING.md`；`docs/problem-kit/`；`.github/workflows/ci.yml`；`tests/test_problem_kit.py`

**接口：** `schema() -> dict`、`render_spec() -> str`、`write_kit(directory: Path, *, force: bool = False) -> list[Path]`。命令：`quanheng problem schema`、`quanheng problem kit 目录 [--force]`。目标目录非空而没有 `--force` 时拒绝，退出码 2。

**内容：**

- `SPEC.md` = 手写的模板（意图、字段说明、每样内容的去向、不能有的东西、版本规则，取自设计第 6、7 节）加上生成的规则表和上限表。顶部标明"草案"，直到第三部分做完。
- `AUTHORING.md` 按设计第 8 节写：角色、过程、假设怎么处理、完成标准、校验器不检查而作者必须自己把关的清单（准则之间不重复计算、定义清楚、档位确实从差到好、说明文字里不排序不推荐、引文如实）。写明"符合 `schema.json` 不等于合规，只有校验命令说了算"。
- 持续集成加一步：重新生成 `docs/problem-kit/`，`git diff --exit-code` 检查没有变化。

**先写的测试：** 写出的套件里有规定的全部文件；`SPEC.md` 里每条规则的编号、级别、陈述和登记表一致，没有多也没有少；`schema.json` 是合法的 JSON 模式，合规示例都符合它；写出的 `examples/` 和包里的相同；仓库里的 `docs/problem-kit/` 和现场生成的相同。

### 任务 9：稳健性

**文件：** `tests/test_problem_robustness.py`

**先写的测试：** 对三份合规示例各做 2000 次随机改动（固定种子：删一个键、把一个值换成别的类型、截断文本、插入一个任意码位、复制一个键），每次调用 `check_bytes`，断言不抛异常，并且返回的 `Report` 要么有错误、要么 `ok`。不使用 Hypothesis。

### 任务 10：说明文档和验收

- [x] 中英文 README 各加一小节：问题文件是什么、怎么拿到套件、怎么校验。里程碑表里把 1c-1 标成已完成。
- [x] **验收（手动，不进持续集成）**：把写出的套件和一个真实的问题交给一个能运行命令的 LLM，不给别的帮助，看它能否写出没有错误的文件。把用的模型、问题、轮数、卡在哪条规则上记在 PR 说明里。卡住的地方回头改报错文字或编写指南，而不是放宽规则。

---

## 第二部分（1c-2）：决策文件第 2 版和引擎

做完之后：命令行能从问题文件生成决策草稿，并求解填好的决策。分支 `milestone-1c-2-engine`。

### 任务 11：决策文件第 2 版

**文件：** `src/quanheng/choice/model.py`、`quantity.py`、`weights.py`；`pyproject.toml`（版本号只在这里，`uv.lock` 跟着更新）；`tests/test_choice_model_v2.py`，并更新 `tests/test_package.py`

**接口：** 见上文"决策文件第 2 版"。`ChoiceModel` 用加载前的校验器把第 1 版升级。

**先写的测试：**

- 仓库里现有的示例和全部现有测试不改就通过；基准结果和基准文字逐字不变。
- 第 1 版的文件加载后，每条准则的两个来历都是使用者，`unconfirmed_inputs()` 的结果和以前相同。
- "加载时校验"里的每一条，各有一个被拒绝的用例，报错指明位置。
- 保存再加载，内容不变；保存出的文件是第 2 版。
- 重点检查的情况第 8 条：现有代码（1b 的提交）加载第 2 版文件的报错文字。把实际文字记在测试的注释里；如果看不懂，在这一版的 `zh.py` 里为"版本太新"加一句明确的话，供以后的版本使用。

### 任务 12：确认关卡

**文件：** `src/quanheng/choice/model.py`；`src/quanheng/zh.py`；`tests/test_choice_gate.py`

**做法：** `unconfirmed_inputs()` 加上状态是"等待确认"的参照值和档位顺序。`draw()` 不用改，它已经在入口调用这个方法。

**先写的测试：** 一个参照值未确认时，`solve_choice`、`compare`（前后两次）都抛 `UnconfirmedInputError`，目标列表正确；命令行退出码 3 并列出目标；两个参照值确认了一个，另一个仍在列表里（重点检查的情况第 10 条）；状态是"改过"的不在列表里。

### 任务 13：草稿和从问题生成

**文件：** `src/quanheng/choice/draft.py`、`src/quanheng/problem/instantiate.py`；`src/quanheng/cli.py`；`tests/test_problem_instantiate.py`

**接口：**

```python
class DecisionDraft(Model): ...   # 和 ChoiceModel 相同，只是数值和硬约束的门槛可以为空
def to_model(draft: DecisionDraft) -> ChoiceModel          # 还有空缺时抛出带位置的错误
def instantiate(problem: ProblemFile, hash: str, option_names: list[str]) -> DecisionDraft
```

`instantiate` 的规则（对照设计 6.4 的去向表）：

- 候选的标识依次是 `o1`、`o2`……，2 到 20 个，名称去掉首尾空白后不为空、不重复。
- 数值准则：名称、单位、参照值照抄；两个来历都是"来自问题文件、等待确认"，带上建议值和依据快照（引文里的资料标识换成资料的标题、网址、出版方、查阅日期）。不封顶。
- 分档准则："差"0、"好"10；档位表按文件的顺序，分数等距（第 i 个是 `10 * i / (个数 - 1)`）；档位顺序的来历是"来自问题文件、等待确认"。
- 每个格子为空；数值准则在 `usually_uncertain` 时初始写法是范围，否则是确定值。
- 权重每条 50，`set_by_user` 为否。没有硬约束（文件里的只是建议，不复制）。
- `dependencies` 照抄；`problem` 填上标识、版本、哈希、标题；每条准则的 `from_problem` 是它在文件里的标识。

命令：`quanheng problem draft 文件 --option 名字 --option 名字 [-o 输出]`。文件有错误时退出码 2，并输出校验发现。

**先写的测试：**

- **去向测试**：对三份合规示例生成草稿，逐个字段断言：格子的数值为空；每个参照值和档位顺序的状态是"等待确认"；没有硬约束；`cap_at_good` 为否；`set_by_user` 为否。再用一张"影响计算的字段"清单核对 `ChoiceModel` 的全部字段，新加的字段不在清单里就让测试失败，逼着做出归类。
- 草稿直接转成决策会失败，报出空缺的位置；填好数值之后转成功，但引擎因为未确认而拒绝；全部确认后能算出结果。
- 贴近上限的那份合规示例，20 个候选，生成的草稿填满之后不超过 1,000,000 字节。
- 草稿的 JSON 能被 `web/src/model/draft.ts` 的 `normalize` 读入（这一条在第三部分的前端测试里再验证一次）。

### 任务 14：分档格子的翻盘点

**文件：** `src/quanheng/choice/tipping.py`、`result.py`；`tests/test_choice_tipping_levels.py`

**做法：** `TippingPoint` 加 `level: str | None`。带档位标识的格子不走网格和二分：依次把格子固定在每一档的分数上，调用现有的 `leader_with_pinned`；在让领先者换人的档位里，取离当前档位最近的一个（距离相同取更差的一档）。`flips_at` 是那一档的分数，`level` 是它的标识。没有任何一档会翻转时两者为空。排序规则不变。

**先写的测试：** 把格子改到报告的那一档，结论确实翻转；改到它和当前档位之间的任何一档，结论不翻转；没有档位会翻转时归入"怎么变都不会翻转"；不带档位标识的格子，结果和以前逐位相同。

### 任务 15：分档格子的假设追问

**文件：** `src/quanheng/whatif.py`、`cli.py`、`zh.py`；`tests/test_whatif_levels.py`

**做法：** `PatchOp` 的 `value` 改成可空，新增 `level`，两者必须恰好给一个。目标是带档位的格子时：只接受 `set` 加 `level`，把取值和档位标识一起换掉；`set` 加数字、`scale`、`shift` 都拒绝，报错里列出可选的档位。目标不是分档格子时给 `level` 也拒绝。命令行：等号后面不是数字就当作档位标识。

**先写的测试：** 上面每一种组合；改之后的模型通过加载校验；前后对比的随机流不变（沿用现有测试的断言方式）。

### 任务 16：讲解

**文件：** `src/quanheng/choice/explain.py`、`solve.py`、`zh.py`；`tests/test_explain_levels.py`

**做法：**

- 翻盘点的句子：`如果 {候选} 的"{准则}"是"{档位}"或更差，结论就会翻转（你选的是"{当前档位}"）`；方向相反时是"或更好"。
- 假设追问的改动行：`{候选} 的"{准则}"：{原档位} → {新档位}`。
- "这次计算的假设"：模型里有分档准则时加一句"分档准则各档的分数是你设定的偏好，没改过的按等距计算"；每条关联加一句，写明两条准则的名称、关联说明，以及"计算时仍按相互独立处理"。
- 新增一段"参照值的来历"：列出来自问题文件的参照值和档位顺序，各自是已确认还是改过，以及当初的理由和引文（引文标明未经核实）。结构化讲解里相应加一个段落。
- 末行：有问题文件的引用时加上"，问题文件 {标识} 第 {版本} 版"。

**先写的测试：** 每种句子的逐字断言；不引用问题文件、没有分档准则的模型，讲解逐字不变（现有的基准文字测试继续通过）。

### 任务 17：基准和说明文档

- [x] `examples/` 里加一份由合规示例生成、填好、确认过的决策，连同它的基准结果和基准讲解。测试保证：问题库不存在时，命令行求解它得到的讲解和基准相同。
- [x] 中英文 README：命令行一节加上"从问题文件到结果"的三条命令。里程碑表更新。

---

## 第三部分（1c-3）：服务层和界面

做完之后：在浏览器里从导入走到结果。规范 1.0 定稿。分支 `milestone-1c-3-ui`。

### 任务 18：问题库的存储

**文件：** `src/quanheng/server/problems.py`；`tests/test_server_problems.py`

**接口：** `ProblemStore`：`add(data: bytes) -> Stored`（先校验，有错误就抛出带发现的异常；已经在库里就返回已有的）、`list_all()`、`get(hash)`、`raw(hash)`、`delete(hash)`（移到回收站）。读不了或不再合规的文件在列表里跳过，不让整个列表失败。

**先写的测试：** 同一内容换个排版再导入，库里仍是一份；`id` 和版本相同、内容不同，两份并存，列表里都标明；删除后文件在回收站里；哈希不是 64 位十六进制时一律当作不存在（防止路径穿越）。

### 任务 19：接口

**文件：** `src/quanheng/server/api.py`、`schemas.py`、`app.py`；`web/src/api/openapi.json`、`schema.d.ts`（重新生成）；`tests/test_server.py`

| 方法和路径 | 作用 |
|---|---|
| `POST /api/problems/check` | 请求体是文件的文本；返回校验发现，不保存 |
| `POST /api/problems` | 导入。有错误时返回 400 和发现；成功返回 201、概要和提醒 |
| `GET /api/problems` | 列表：哈希、标识、版本、标题、作者、写作日期、最早的查阅日期、提醒数、用它建的决策数、是否有同版本不同内容的另一份 |
| `GET /api/problems/{hash}` | 整份问题文件、提醒、用它建的决策 |
| `DELETE /api/problems/{hash}` | 移到回收站 |
| `POST /api/problems/{hash}/decisions` | 请求体是候选的名称；生成草稿，存成一份新决策并返回 |
| `GET /api/kit` | 套件的压缩包 |

现有的 `POST /api/whatif` 接受带 `level` 的修改。现有的决策接口不变。

**先写的测试：** 每个接口的正常和失败路径；不带令牌一律 403；导入超过大小上限的文本返回 413；从问题建出的决策直接调 `POST /api/solve` 返回 409 和未确认的目标；`npm run gen:api` 之后生成物没有未提交的变化。

### 任务 20：前端的数据层

**文件：** `web/src/model/draft.ts`、`draft.test.ts`、`web/src/api/client.ts`、`web/src/zh.ts`

**做法：** 草稿的类型加上第 2 版的全部内容。`normalize` 读入时原样保留来历、依据快照、档位表、格子上的档位标识、`problem`、`dependencies`、`from_problem`、`set_by_user`；`toModel` 原样写出，版本写 2。编辑的规则写成纯函数并测试：

- 确认一个参照值；改一个参照值（状态变成"改过"，另一个不变）。
- 确认或调整档位顺序。
- 改中间档位的分数：保持不下降，已经选了这一档的格子跟着变（重点检查的情况第 6 条）。
- 给格子选一档；把格子改成直接打分（去掉档位标识）。
- 改准则的名称或单位：去掉 `from_problem`。
- 动过权重：`set_by_user` 变成是；改参照值引起的自动换算不算。

**先写的测试：** 上面每条规则；**往返测试**：后端 `instantiate` 生成的草稿（存成测试用的固定文件），经过 `normalize` 再 `JSON.stringify`，和原来的内容相同；确认并填好之后 `toModel` 的结果能被后端接受。

### 任务 21：界面，问题库

加载苹果风设计规范之后再动手。

- 首页分成"问题"和"决策"两组。问题一行显示标题、作者、版本；资料过时和"版本号相同、内容不同"用标记显示。
- 导入：选文件或粘贴文本，先调校验接口。有错误时显示发现的列表（编号、位置、说明、改法）和"复制全部发现"，不导入。只有提醒时显示提醒和"仍然导入"。
- 问题页：设计 9.1 列出的全部内容。资料的网址是普通链接，新窗口打开，不带来源信息。作者写的说明文字标明"问题文件作者的说明"。按钮："用它新建决策""下载编写套件""删除"（说明有几份决策用了它）。

### 任务 22：界面，按问题填表

- 新建：给候选起名字（按 `options` 的说明），2 到 20 个。
- 模型页认得由问题建出的决策：
  - 每条准则的卡片顶部显示定义、为什么要比、怎么取数。问题文件不在库里时不显示，其余照常。
  - 参照值：等待确认的两个值并排显示，下面是各自的理由和引文（标明未经核实，附资料标题和链接），一个"确认这两个参照值"的按钮。改了哪个，哪个不再需要确认。没有跨准则的"全部确认"。
  - 分档准则：档位顺序显示成"从差到好：… → … → …"，可以确认或调整；每个候选一个档位选择；超过两档时显示中间档位的分数滑块，写明"这是你的偏好，默认等距"；每个格子可以改成直接打分。
  - 常见范围的提醒按设计 9.2 的算法，显示范围和依据，不拦着。
  - 文件建议的硬约束列成一组，每条一个开关和一个门槛输入，默认关闭。硬约束的准则下拉里不出现分档准则。
- 底部的提示沿用现在的写法，数字包括未确认的参照值和档位顺序。

### 任务 23：界面，权重和结果

- 两两比较：分档准则的变化幅度写成"从'最差档的名称'变到'最好档的名称'"。
- 结果页：分档格子的翻盘点句子来自引擎；"试一试"填入的是"设为某一档"；假设追问的目标是分档格子时，数值输入换成档位选择，"乘以""加上"不可选。
- 结果页写明"档位分数的影响不在这些分析里，想看的话改掉之后重新计算"。
- "参照值的来历"和"这次计算的假设"用引擎给的句子。

### 任务 24：走一遍、审查、定稿

- [x] 在内置浏览器里用浅色、深色、手机宽度各走一遍：导入合规示例、导入一份有错误的示例、新建决策、逐条确认、填数、设权重、看结果、假设追问、删除问题文件后再打开决策。
- [x] 用 `apple-design` 审查，对比度用实际数值计算，修完再走一遍。
- [x] 把套件里的"草案"去掉，规范 1.0 定稿。同时把这时全部通过校验的示例收进回归测试的语料。
- [x] 中英文 README 和里程碑表更新。

---

## 第四部分（1c-4）：复用

做完之后：第二次用同一个问题更省事。分支 `milestone-1c-4-reuse`。

### 任务 25：沿用的逻辑

**文件：** `src/quanheng/problem/reuse.py`；`src/quanheng/server/api.py`；`tests/test_problem_reuse.py`

**接口：**

```python
def pick_previous(decisions: list[Stored], problem_id: str) -> Stored | None
    # 最近保存的、出自同一个 id、能转成 ChoiceModel 并且没有未确认内容的那一份
def carry_over(draft: DecisionDraft, previous: ChoiceModel) -> tuple[DecisionDraft, list[Carried]]
```

`carry_over` 按设计 9.7 逐条准则处理，按 `from_problem` 配对：

- 参照值：这一次的建议值和依据快照，与上一次记下的 `suggested` 和 `basis` 完全相同，就把上一次的取值和状态搬过来（包括"改过"的值）；不同就保持等待确认。"差"和"好"分别判断。
- 档位：这一次的档位标识顺序与上一次的 `suggested` 相同，就把上一次的档位表（顺序和分数）和状态搬过来。
- 权重：上一次 `set_by_user` 为是，并且两次的准则标识集合相同，才搬过来，连同把握程度。
- 返回的清单逐项写明搬了什么、没搬什么、为什么。

`POST /api/problems/{hash}/decisions` 加一个参数 `carry_over`；`GET /api/problems/{hash}` 的返回里加上"有没有可以沿用的决策，是哪一份"。

**先写的测试：** 设计第 12 节"复用"列出的六种情况各一个；上一次改过的参照值被搬过来之后状态仍是"改过"；搬过来的草稿仍然要填数值才能计算。

### 任务 26：界面，沿用和提醒

- 新建决策时，有可以沿用的就显示"沿用上次的参照值和权重"，默认不勾选，写明来自哪一份、哪一天。建好之后列出沿用了什么、没沿用什么。
- 资料过时的提醒：最早的查阅日期距今超过 12 个月时，在问题页和列表里显示。

### 任务 27：收尾

- [x] 中英文 README 和里程碑表：1c 全部完成。
- [x] 总体设计第 12 节同步。
- [x] 回头读一遍设计第 2 节的"成功"和"失败"，逐条对照现状，把达不到的写进 PR 说明。
