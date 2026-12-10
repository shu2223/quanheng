# Quanheng 权衡

English | [简体中文](README.zh-CN.md)

Quanheng is a formula-first decision engine. You describe a decision, and the engine compares your options with transparent, reproducible math. The principle: **the LLM only translates; every number and every conclusion is produced by deterministic code.**

## Status

Early development. Milestones (from section 12 of the design document and section 13 of the problem-file design):

| # | Scope | What you can do when it is done | Status |
|---|---|---|---|
| 0 | Repository skeleton: package layout, CI, bilingual README | Install it and run the tests | Done |
| 1a | Values and provenance, sampling, choice-model engine, CLI | Solve a hand-written decision file | Done |
| 1b | Service layer and UI, manual form path | Complete a two-option decision in the browser | Done |
| 1c-1 | Problem files: structure, rule table, checker, generated specification and schema, authoring kit | Have an LLM write a problem file and check it until it has no errors | Done |
| 1c-2 | Decision file version 2 and the engine: confirmation gate, level criteria, drafts from a problem | Generate a draft from a problem file on the command line and solve the filled-in decision | Done |
| 1c-3 | Service and interface: problem library, import, forms generated from a problem | Go from import to result in the browser | Done |
| 1c-4 | Reuse: carry over from the last decision, reminder for old sources | Using the same problem a second time takes less work | Done |
| 1d | In-app LLM: explanation, natural-language follow-up on assumptions, in-app drafting, value extraction | Optional enhancement | Done |
| 2a | Timing model: engine and command line (buy now or wait) | Solve a hand-written timing decision and ask "what if" | Done |
| 2b | Timing model: service and interface | Decide between now and later in the browser | Done |
| 3a | Allocation model: logarithmic solver, Monte Carlo engine, and CLI | Solve resource-allocation decisions and run bounded what-if analyses | Done |
| 3b | Allocation model: service and interface | Complete resource-allocation decisions in the browser with curve charts and intervals | Done |
| 4 | File import | Designed separately | Not started |
| 5 | Desktop shell | Later | Not started |

## Try it

From a source checkout you need Python 3.11 or later and [uv](https://docs.astral.sh/uv/); the browser interface also needs Node 20.19 or later, and has to be built once (the page says "not built" until then):

```bash
uv sync
cd web && npm ci && npm run build && cd ..
```

The interface and the output are in Chinese.

### In the browser

```bash
uv run quanheng serve
```

This starts a local service on `127.0.0.1` and opens the interface in your browser. The first page has a card for each kind of decision (choice among options, now or later, how to split an amount), each with a bundled example, and two groups below: problems and decisions. Create a decision or open an example, fill in options, criteria and values, set the weights (pairwise comparisons or direct scores), then read the result and ask "what if"; or import a problem file first and make a choice decision from it (see "Using a problem file in the browser"). Decisions are saved as decision files in your user data directory (`~/Library/Application Support/quanheng` on macOS, `%APPDATA%\quanheng` on Windows, `~/.local/share/quanheng` on Linux; override with `QUANHENG_DATA_DIR`). Imported problem files are kept as they are in the `problems` folder there. Deleted decisions and problem files go to the `trash` folder. Only pages served by this service can call it: every request needs a per-launch token, a loopback `Host`, and a matching `Origin`.

Running from a source checkout, build the interface once first (see Development).

### On the command line

Solve the bundled example. The interface is Chinese, so the output is too.

```bash
uv run quanheng solve examples/rent-a-or-b.json
```

```text
租 A 还是租 B？
倾向 A　A 在 81% 的情况下胜出（±0.8%）
在你给出的范围和偏好之内成立，不代表事后一定更好。

为什么是 A（按中心值计算，A 相对 B 的各项贡献）
  通勤 +0.15
  房租 -0.08
  面积 -0.04
  采光 +0.03

什么会让结论翻转
  · "通勤"的权重低于 0.25（现在是 0.35）
  · "房租"的权重高于 0.42（现在是 0.30）
  · B 的"通勤"低于 41.11 分钟（你填的是 40–55）
  · A 的"通勤"高于 36.21 分钟（你填的是 25–35）
  · "面积"的权重高于 0.37（现在是 0.20）
  · 另有 6 个输入也会翻转结论，但临界值离你填的值更远
  · 其余 1 个输入在参照范围内怎么变都不会翻转结论

最值得补的信息
  1. B 的"通勤"：在你给的范围低端时 A 的胜出率是 49%，高端时是 98%
  2. "通勤"有多重要：权重偏低时 A 的胜出率是 47%，偏高时是 97%
  3. A 的"通勤"：在你给的范围低端时 A 的胜出率是 95%，高端时是 60%

这次计算的假设
  · 各个不确定的输入相互独立
  · 数值按"差"和"好"两个参照值线性换算成分数
  · 只给了范围的输入，范围内每个值同样可能
  · 给了最可能值的输入，越靠近最可能值越可能
  · 权重按你选的把握程度上下浮动

抽样 10,000 次，种子 0，引擎 0.3.0，NumPy 2.4.6
```

Ask what happens if A's rent goes up by 20% (`--set`, `--scale` and `--shift` can be combined and are applied in the order given):

```bash
uv run quanheng whatif examples/rent-a-or-b.json --scale scores.a.rent=1.2
```

```text
A 的"房租"：78,000 → 93,600
之前：倾向 A　A 在 81% 的情况下胜出（±0.8%）
之后：明确 B　B 在 100% 的情况下胜出（±0.0%）
结论翻转了。
```

Add `--json` for machine-readable output, and `--samples N` / `--seed S` to change the sampling. Exit codes: 0 success, 2 bad file or arguments, 3 something unconfirmed (a value, or a reference value or an order of levels that a problem file suggested).

### A decision about timing

A timing decision compares buying now with waiting until a later date, given what may happen by then: the price drops, rises, the item is gone, or your plan changes. You give each chance and amount as a value or a range. Nothing is invented for you, and the share in the verdict says how robust it is to your ranges, not how likely you are to be better off afterwards.

```bash
uv run quanheng solve examples/flight-now-or-wait.json
```

```text
去大阪的机票，现在买还是等到 12 月 20 日？
倾向 现在买　从你填的范围里取 10,000 组数，现在买 在 78% 的组里期望成本更低（±0.8%）
...
两种做法的期望成本
  · 现在买：按你填的数平均 38,600 日元；中间 90% 的组在 37,068–40,134 日元之间
  · 等到 12 月 20 日：按你填的数平均 39,375 日元；中间 90% 的组在 36,841–41,964 日元之间
  · 等到 12 月 20 日 比 现在买：平均多花 775 日元；中间 90% 的组从多花 2,401 日元到省 780.9 日元
```

`whatif` works as it does for a choice (`--set`, `--scale` and `--shift` on the numbers of the file). In the browser, the first page has a card for each kind of decision.

### A decision about splitting an amount

An allocation decision splits one amount (a monthly budget, say) among categories, and can also choose between candidates that change what is left to split. Each flexible category has a lower and an upper bound and a "half point": the amount at which half of the category's benefit is reached, which fixes how quickly more money stops helping. The solver is exact, not iterative; the intervals say how much the best split moves as your ranges and weights vary. The half points and weights are your preferences, not facts.

```bash
uv run quanheng solve examples/budget-two-homes.json
```

```text
每月的钱怎么分、住哪套房？
倾向 公寓 B　公寓 B 在 77% 的情况下胜出（±0.8%）
选 公寓 B 时，分法说不准　“娱乐”的建议区间占了总量的 16%
“胜出”指：按每次抽样的数值把日元/月分到最好之后，总的好处最高。
在你给出的范围、曲线和权重之内成立。曲线和权重是你的偏好，是这类模型里最主观的部分；不代表事后一定更好。

建议的分法（选 公寓 B 时，可分配 112,000 日元/月）
  伙食　83,200（64,109–90,000） 日元/月　大致
  娱乐　28,800（17,177–48,291） 日元/月　说不准
  · 括号里是建议区间：在你给的范围之内抽样，九成情况下最优的金额落在里面
  · 每一类的区间是分别统计的，不能每类都取下端或都取上端。要一个加起来正好等于总量的分法，用括号外的数
  · 区间两端各有抽样误差，最大约 ±584 日元/月
...
```

`examples/budget-monthly.json` is the same without candidates. `whatif` also takes the bounds of a category, outside the range you gave (the part beyond is extrapolated along the same curve, and the answer says so), and the total:

```bash
uv run quanheng whatif examples/budget-two-homes.json --set total=230000
```

```text
总量：190,000–210,000 → 230,000

之前：倾向 公寓 B　公寓 B 在 77% 的情况下胜出（±0.8%）
之后：难分高下　公寓 A 略占上风，在 59% 的情况下胜出（±1.0%）
结论翻转了。
...
```

## Problem files

A problem file is a reusable template for one kind of decision: which criteria to compare, what each one measures, how to get the number, and suggested reference values with their reasons. An LLM (or a person) writes it outside the application against a specification; a checker validates it. It carries no weights, no scores and no recommendation: those stay with you. Specification 1.0 covers choice decisions only, with its text in Chinese (`zh-CN`). A file that passes the checker can be imported in the browser and filled in there (see "Using a problem file in the browser"), or turned into a decision draft and solved on the command line (see "From a problem file to a result").

Write the authoring kit to a folder: the specification, a JSON Schema, a guide for the author, and example files.

```bash
uv run quanheng problem kit my-kit
```

The same kit is checked in at [docs/problem-kit](docs/problem-kit) (written in Chinese). Give that folder and your question to an LLM that can run commands and have it check its file until no errors are left:

```bash
uv run quanheng problem check my-question.problem.json
```

```text
P601 错误 criteria.0.input.bad.basis.quotes.0.source
  引文指向的资料 "s9" 不在资料清单里。
  改法：在 sources 里补上这条资料，或者把 source 改成已有的标识："s1"。

1 个错误。文件不合规。改完请再校验一次。
```

Every finding has a rule number, a place, a message and a fix. Exit code 0 means no errors (reminders may remain), 2 means errors or a file that cannot be read; `--json` prints the findings for programs, and `quanheng problem schema` prints the JSON Schema alone. Three things to know:

- The checker is the executable form of the specification: every rule in the specification is checked, and nothing is checked that the specification does not state. Conforming to the JSON Schema is not the same as complying; only the check command decides.
- The checker judges form, not truth. A file that passes can still be wrong about the facts; the guide lists what the author has to vouch for.
- Specification 1.0 is final. Within a major version a file that complies keeps complying: later minor versions only add optional fields, new kinds of input and reminder-level rules.

### Using a problem file in the browser

1. **Import.** "导入问题文件" on the first page: choose a file or paste its text. Quanheng checks it first. With errors nothing is imported; each finding is listed with its rule, place, what is wrong and how to fix it, and "复制全部发现" copies exactly what `quanheng problem check` prints, to paste back to the LLM that wrote the file. With reminders only, you can read them and import anyway. The library knows a file by its content: the same content laid out differently is the same file, and two files with the same `id` and version but different content are both kept and marked.
2. **Read.** The problem page shows everything the file says: scope, each criterion's definition and how to get its value, the suggested reference values with their reasons, levels, constraints worth considering, dependencies between criteria, what the author left out, and the sources. All of it is the author's word and is marked as such; Quanheng has checked the format, not the facts or the quotes.
3. **New decision.** "用它新建决策": name 2 to 20 options the way the file says to.
4. **Fill in and confirm.** Each criterion's card shows the author's definition, why it is compared and how to get the value. The two suggested reference values stand side by side with their reasons and quotes (marked as unverified). Confirm them with that criterion's own button, or type your own value; a value you changed needs no confirmation. Nothing confirms several criteria at once. For a criterion with levels you confirm the order from worst to best, choose one level per option (or score a cell directly when unsure), and may move the scores of the levels in between, which are your preference and start at equal steps. Constraints the file suggests are all off until you switch one on and give it a threshold.
5. **Weights and result.** As for any decision. A what-if on a cell that holds a level sets it to another level. The result page lists where each reference value came from: confirmed or changed, with the reason and quotes it came with.

**Using the same problem a second time.** Once a decision of the problem is filled in whole (every value given, nothing left to confirm), the page for a new decision has one more switch, "沿用上次的参照值和权重" (carry over the reference values and weights of last time). It names the decision it would carry over from, when that was saved and which options it compared. It is off until you switch it on. Then:

- A reference value keeps the value and state you left it with last time (confirmed stays confirmed, a value you changed stays your value) only when the file suggests exactly what that decision recorded as the suggestion, with exactly the same basis. "Bad" and "good" are judged separately.
- Levels keep your order and the scores you gave them only when their ids, names and order are unchanged.
- A criterion that is itself not the same gives nothing at all: its name or unit changed, or the problem file now says something else about it (its definition, why it is compared, how to get its value, what a level describes).
- Weights are carried only when you had set them, the criteria are the same, and each criterion has the reference values or levels it had last time.
- Options, their values, constraints and the switch that stops giving credit beyond "good" are not carried.

The page of the new decision first shows a list that says item by item what was carried, what was not, and why; then you fill it in. What was not carried still waits for you. A new version of the problem file, or two files with the same version number, are judged by the same rule, criterion by criterion. What a file says about a criterion is kept in the problem file only, not in a decision, so when last time's decision was made from another file, that file must still be in the library to be compared; if it was deleted, nothing can be carried over until it is imported again. The list is kept in this browser tab until you have read it; the decision file itself does not record which confirmations were carried over.

When the oldest source of a problem file was looked up more than twelve months ago, the list on the first page and the problem page say that its sources are old.

While anything is unconfirmed the interface will not compute, and neither will the engine when called directly (409, with the list of what is waiting). After a problem file is deleted, decisions made from it still open and compute; only the definitions are gone. The first page and the problem page offer the authoring kit as a download, the same files `quanheng problem kit` writes.

### From a problem file to a result

Three commands: check, make a decision draft, solve.

```bash
uv run quanheng problem check my-question.problem.json
uv run quanheng problem draft my-question.problem.json --option 樱台 --option 站前 --option 河畔 -o my-decision.json
uv run quanheng solve my-decision.json
```

The second command writes a decision draft (decision file version 2). Each `--option` is one option, and every value is empty. The reference values and the orders of levels that the problem file suggests are copied with their reasons and quotes, marked as waiting for confirmation (`"state": "unconfirmed"`). Every weight is 50. Constraints the file suggests are not copied. Before solving, three things are yours to do in `my-decision.json`:

- **Fill in the values.** A cell of a number criterion takes a `value`: one number, a range or a three-point estimate. A cell of a levels criterion takes a level: write the level's `id` into `level` and its `score` from `levels` into `value`; a file where the two disagree is rejected. If you cannot tell which level it is, leave `level` out and give a range between 0 and 10.
- **Confirm, criterion by criterion.** Read each reference value with its reason and quotes (nobody has verified the quotes). If you agree, set its `state` to `"confirmed"`; if you change the number, set it to `"changed"`. For a levels criterion, what you confirm is the order of the levels from worst to best.
- **State your preferences.** The weights, the scores of the levels in between, and whether to add a hard constraint are yours; a problem file cannot set them.

While the draft has gaps, `solve` lists them. While anything is unconfirmed, it refuses to compute, exits with 3 and lists what is waiting.

The repository has a decision made this way, [examples/rent-three-rooms.json](examples/rent-three-rooms.json), from the kit's example problem file:

```bash
uv run quanheng solve examples/rent-three-rooms.json
```

Its explanation has three things an ordinary decision's does not. Sentences about a cell that holds a level name the level, not its score. The assumptions say that level scores are your preference, and list every dependency the problem file states. A new section lists each suggested value, whether you confirmed or changed it, and the reason and quotes it came with:

```text
参照值的来历
  · "房租"的"差"是 110,000 日元/月：问题文件的建议，你已确认
    理由：接近常见范围的上端。
    引文（未经核实）："一居室的月租金多在 7 万至 12 万日元之间。"——（虚构）东京 23 区一居室租金统计（https://example.org/rent-2026，2026-11-29 查阅）
  …
  · "面积"的"好"是 35 平方米：你改过，问题文件建议的是 30 平方米
    理由：一个人住，起居和睡觉的地方已经能分开。
    引文（未经核实）："单身住户的居住面积多在 20 到 30 平方米之间。"——（虚构）单身住户居住面积调查（https://example.org/floor-area-2025，2026-11-28 查阅）
  …

抽样 10,000 次，种子 0，引擎 0.3.0，NumPy 2.4.6，问题文件 rent-one-room-tokyo 第 1 版
```

In a what-if, a cell that holds a level can only be set to another level; `--scale` and `--shift` mean nothing for a level and are refused:

```bash
uv run quanheng whatif examples/rent-three-rooms.json --set scores.o1.noise=heard
```

```text
樱台 的"安静程度"：关窗后安静 → 关窗后还听得到
之前：难分高下　樱台 略占上风，在 65% 的情况下胜出（±0.9%）
之后：难分高下　河畔 略占上风，在 56% 的情况下胜出（±1.0%）
结论翻转了。
```

A decision file carries everything needed to compute and to review it, so it can be solved on another machine without the problem file. Version 1 decision files are still read and give the same results. This version writes version 2, which an older Quanheng refuses to read rather than dropping the "unconfirmed" marks and computing anyway.

## Development

```bash
uv sync
uv run pytest
```

The interface lives in `web/` (React, TypeScript, Vite) and needs Node 20.19 or later:

```bash
cd web
npm ci
npm run dev        # the Python service and the Vite dev server together, at http://localhost:5173
npm run build      # into src/quanheng/server/static/, which ships inside the Python package
npm test && npm run lint && npm run typecheck
npm run gen:api    # after changing the HTTP interface: regenerate src/api/schema.d.ts
```

Build the interface before building a wheel (`uv build`), or the package will show a "not built" page.

The authoring kit for problem files is generated. After changing the rules, the limits, the structure, the guide or the examples, rewrite the checked-in copy (CI fails when it is stale):

```bash
uv run pytest tests/test_problem_corpus.py --update-corpus   # the invalid and warning examples, from their table
uv run quanheng problem kit docs/problem-kit --force
```

## Optional in-app LLM

Without any language-model configuration, all manual forms, the problem library, and every deterministic calculation remain complete. The helpers work on choice decisions and the problem files for them, not yet on timing or allocation decisions. Opening "语言模型（可选）" (`#/settings`) from the bottom of the home page — or setting `QUANHENG_LLM_BASE_URL`, `QUANHENG_LLM_MODEL`, and `QUANHENG_LLM_API_KEY` in the environment — enables four click-triggered helpers (the explanation can also be made to run by itself after each fresh result, with a switch on the settings page that is kept in this browser only):

- **Explanation**: adds up to three connecting paragraphs below the engine's deterministic output using placeholders only; prose outside placeholders is restricted by a Chinese character/punctuation whitelist with no numerals or verdict/ranking words, and code fills subject-bearing facts.
- **Natural-language what-if**: translates a question into form patches whose quotes appear verbatim in your question and whose magnitudes derive from numbers stated there; populates the form and stops until you click compare.
- **In-app problem drafting**: drafts a problem file from a short description, stamps identity (`id`, `version`, `authoring`) and strips `sources`/`quotes` in code, and runs the same problem-file checker (up to 3 page-driven attempts) before manual import.
- **Candidate and value extraction**: extracts candidate names and numeric criterion values from text; entries become `quoted` only when verbatim option name, quote, and numeric value and sign match (a bare number counts as itself, and as a multiple of ten only where the quote writes a unit such as 万), otherwise downgrading to `llm_inferred` with fixed code-written reasons — all entering unconfirmed.

**Connection and key boundaries**: calls OpenAI-compatible `/chat/completions` only. Remote endpoints require `https://`; `http://` is restricted to loopback hosts (verified on connect, bypassing proxies). API keys are never returned by the service, logged, or stored in decision files or browser storage; choosing "remember on this machine" stores plain text in `llm.json` in the user data directory (leave unchecked for memory-only, or use environment variables).

**Limitations**: deterministic checks verify form and numeric provenance rather than semantic accuracy; data sent leaves only for the configured provider; model prose is not reproducible — deterministic engine results always govern.

## Design documents

Written in Chinese.

- Overall design: [docs/superpowers/specs/2026-11-26-quanheng-design.md](docs/superpowers/specs/2026-11-26-quanheng-design.md)
- Problem files: [docs/superpowers/specs/2026-11-30-problem-file-design.md](docs/superpowers/specs/2026-11-30-problem-file-design.md)
- In-app LLM: [docs/superpowers/specs/2026-12-02-in-app-llm-design.md](docs/superpowers/specs/2026-12-02-in-app-llm-design.md)
- Timing model: [docs/superpowers/specs/2026-12-01-timing-model-design.md](docs/superpowers/specs/2026-12-01-timing-model-design.md)
- Allocation model: [docs/superpowers/specs/2026-12-02-allocation-model-design.md](docs/superpowers/specs/2026-12-02-allocation-model-design.md)

## License

MIT. See [LICENSE](LICENSE).
