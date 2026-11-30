# 服务层与界面（里程碑 1b）实施计划

**目标：** 不配置 LLM，只靠手动填表，在浏览器里完成一次完整的二选一：新建或打开决策 → 填候选、准则、分数 → 设权重 → 看结果 → 假设追问。

**架构：** 在同一个发行包里加一层 `quanheng.server`（FastAPI），它只调用引擎，不被引擎导入。浏览器端是 `web/` 下的 React + TypeScript + Vite 应用，构建产物放进 `src/quanheng/server/static/`，随 Python 包分发。`quanheng serve` 一条命令启动服务并打开浏览器，使用者不需要装 Node。

**设计文档：** `docs/superpowers/specs/2026-11-26-quanheng-design.md`，尤其是第 6、8.2、8.4、8.5、10、13 节。

**本计划之外：** LLM 起草、LLM 讲解、自然语言假设追问（1c）。界面上不出现这些功能的入口，也不放占位按钮。

## 设计文档第 13 节留给实现者的决定

| 事项 | 决定 | 理由 |
|---|---|---|
| 模块划分 | 引擎和服务在同一个发行包里，服务是子包 `quanheng.server`；不拆包 | 现在只有一个使用者入口，拆包只增加发布成本。依赖方向由 `tests/test_import_rule.py` 保证 |
| 命令行的位置 | `cli.py` 视为外层，可以按需导入 `quanheng.server`；引擎模块不得导入 `quanheng.cli` | `quanheng serve` 要启动服务，而 `quanheng solve` 不应加载 FastAPI，所以在子命令里延迟导入 |
| 防止其他网页调用本地接口 | 三道检查：Host 必须是回环地址（防 DNS 重绑定）；带 Origin 的请求必须来自本服务自己的地址；所有 `/api/` 请求必须带 `X-Quanheng-Token`，令牌每次启动随机生成，只注入到本服务返回的页面里 | 别的网页读不到本服务的页面（没有 CORS），拿不到令牌；自定义请求头还会触发预检，而服务不回应预检 |
| 接口路径 | 纯计算：`POST /api/solve`、`/api/whatif`、`/api/weights/pairwise`、`/api/weights/rescale`、`/api/validate`。本地存储：`/api/decisions`（列表、新建）和 `/api/decisions/{id}`（读、存、删）。另有 `GET /api/health`、`GET /api/example` | 纯计算接口无状态，请求里带完整模型，和存储分开，符合架构图里"纯计算接口 / 本地存储"的划分 |
| 存储 | 本机用户数据目录（macOS `~/Library/Application Support/quanheng`，Windows `%APPDATA%\quanheng`，Linux `$XDG_DATA_HOME/quanheng`），可用环境变量 `QUANHENG_DATA_DIR` 覆盖。每个决策一个 JSON 文件，内容就是决策文件本身，命令行可以直接求解 | 简单、可对比、可携带 |
| 草稿 | 存储接受还没填完的模型（任何 JSON 对象，不超过 1 MB），每次保存都返回校验结果；求解时才强制完整 | 填到一半关掉页面不丢东西 |
| 删除 | 移到数据目录下的 `trash/`，不直接删除文件 | 误删可以找回 |
| 结论和讲解的文字 | 引擎新增结构化讲解（每一段的标题和每一行），命令行的文字讲解由它拼出，逐字不变（金标准测试保证）。界面只显示服务返回的这些句子，不自己拼结论措辞 | 设计文档 7.3：结论措辞由代码按阈值决定，只有一处来源 |
| 前后端类型同步 | FastAPI 导出接口描述 → `web/src/api/openapi.json` → `openapi-typescript` 生成 `schema.d.ts`；持续集成检查两者是最新的 | 不手写两份类型 |
| 图表库、组件库 | 都不用。条形图和直方图用手写的 SVG 和 CSS | 只有两种图，引入库得不偿失 |
| 视觉 | 苹果风：系统字体（中文用苹方），分组列表、分段控件、大标题、半透明顶栏；浅色和深色两套颜色；尊重"减少动态效果" | 发起人要求界面统一使用苹果风的设计规范 |
| 界面文案 | 界面自己的文案（按钮、标题、提示）集中放在 `web/src/zh.ts`；结论和讲解的句子来自引擎的 `zh.py` | 设计文档 3：文案集中存放，方便以后加英文 |
| 前端质量工具 | ESLint（typescript-eslint）、`tsc --noEmit`、Vitest + Testing Library | 都是 MIT 许可证 |
| 前端依赖的版本 | Vite 7（不用 8）、TypeScript 5.9（不用 6、7） | Vite 8 必须依赖 lightningcss，它是 MPL-2.0，和 1a 计划不用 Hypothesis 的理由相同；typescript-eslint 只支持到 TypeScript 6.0，openapi-typescript 只支持 TypeScript 5。以后上游放开再升级 |
| 测试用的 HTTP 客户端 | httpx2（BSD-3） | Starlette 1.10 的测试客户端不再推荐 httpx |
| 假设追问的速度 | 引擎的 `solve_choice` 和 `compare` 新增 `analyses=False`，跳过翻盘点和信息价值；接口的假设追问用它，命令行不变 | 翻盘点占一次求解九成以上的时间，而前后对比只用到结论和胜出率。这样一次追问从约 4 秒降到几十毫秒 |

## 任务

1. **结构化讲解**（`src/quanheng/choice/explain.py`、`zh.py`）：新增 `explain_sections()`，返回带标题和行的结构；`explain_choice()` 改为由它拼出文字。金标准文字不变。`explain_whatif` 同理。
2. **服务层**（`src/quanheng/server/`）：`app.py` 组装应用；`security.py` 三道检查；`store.py` 本地存储；`api.py` 接口；`static/` 放构建产物；`run.py` 选端口、启动、打开浏览器。`cli.py` 加 `serve` 子命令。
3. **前端骨架**（`web/`）：Vite、TypeScript、ESLint、Vitest；`npm run gen:api` 生成类型；构建到 `src/quanheng/server/static/`；开发时 Vite 把 `/api` 代理到本地服务。
4. **界面**：决策列表 → 编辑（候选与准则、分数表、硬约束、权重）→ 结果（结论、为什么、翻盘点、最值得补的信息、分差分布、假设、假设追问）。
5. **持续集成与文档**：新增前端检查任务；更新中英文 README 的状态表和用法。

## 重点检查的情况

1. **有未确认的数值**：计算按钮不可用，并列出是哪些；即使绕过界面直接调接口，也返回 409 和未确认的位置。
2. **改了锚点**：权重自动按新的参照范围换算，并提示"权重已按新的参照范围换算"；锚点方向反了（"好"跑到"差"的另一边）时拒绝换算并说明原因。
3. **草稿不完整**：列表里照常显示，打开后能继续编辑；求解时给出能看懂的错误位置。
4. **端口被占用**：自动换一个空闲端口；`--port` 指定的端口被占用时报错退出，退出码 2。
5. **没有构建前端**（从源码直接运行）：页面提示先运行 `npm run build`，接口照常可用。
6. **其他网页调用本地接口**：缺令牌、令牌不对、Origin 不对、Host 不是回环地址，都被拒绝，有测试。
