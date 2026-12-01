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
| 1c-2 | Decision file version 2 and the engine: confirmation gate, level criteria, drafts from a problem | Generate a draft from a problem file on the command line and solve the filled-in decision | Not started |
| 1c-3 | Service and interface: problem library, import, forms generated from a problem | Go from import to result in the browser | Not started |
| 1c-4 | Reuse: carry over from the last decision, reminder for old sources | Using the same problem a second time takes less work | Not started |
| 1d | In-app LLM: explanation, natural-language follow-up on assumptions, in-app drafting | Optional enhancement | Not started |
| 2 | Timing model | Designed separately | Not started |
| 3 | Allocation model | Designed separately | Not started |
| 4 | File import | Designed separately | Not started |
| 5 | Desktop shell | Later | Not started |

## Try it

### In the browser

```bash
uv run quanheng serve
```

This starts a local service on `127.0.0.1` and opens the interface in your browser: create a decision or open the bundled example, fill in options, criteria and values, set the weights (pairwise comparisons or direct scores), then read the result and ask "what if". Decisions are saved as decision files in your user data directory (`~/Library/Application Support/quanheng` on macOS, `%APPDATA%\quanheng` on Windows, `~/.local/share/quanheng` on Linux; override with `QUANHENG_DATA_DIR`). Deleted decisions go to the `trash` folder there. Only pages served by this service can call it: every request needs a per-launch token, a loopback `Host`, and a matching `Origin`.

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

抽样 10,000 次，种子 0，引擎 0.2.0，NumPy 2.4.6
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

Add `--json` for machine-readable output, and `--samples N` / `--seed S` to change the sampling. Exit codes: 0 success, 2 bad file or arguments, 3 unconfirmed numbers.

## Problem files

A problem file is a reusable template for one kind of decision: which criteria to compare, what each one measures, how to get the number, and suggested reference values with their reasons. An LLM (or a person) writes it outside the application against a specification; a checker validates it. It carries no weights, no scores and no recommendation: those stay with you. Importing a problem file and filling in a decision from it come with milestones 1c-2 and 1c-3; what works today is writing and checking files.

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
- The specification is a draft until the import path is built, so the format may still change.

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

## Design documents

Written in Chinese.

- Overall design: [docs/superpowers/specs/2026-11-26-quanheng-design.md](docs/superpowers/specs/2026-11-26-quanheng-design.md)
- Problem files: [docs/superpowers/specs/2026-11-30-problem-file-design.md](docs/superpowers/specs/2026-11-30-problem-file-design.md)

## License

MIT. See [LICENSE](LICENSE).
