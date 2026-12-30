# 星伴 Xingban

> 面向 6–18 岁的本机优先 AI 学习陪伴助手

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Vue-3-42B883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![SQLite](https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
![Local-first](https://img.shields.io/badge/local--first-yes-6C63FF)

星伴是一个面向 6–18 岁学生的 AI 学习陪伴应用：它可以讲解题目、追踪练习和错题，也会在情绪低落时先倾听，再提供合适的帮助。应用采用 **本机优先** 架构：账户、会话、学习记忆、练习记录和家庭档案默认保存在电脑上的 SQLite 数据库中；需要真实模型、联网搜索或图片文字识别时，再通过明确配置接入外部服务。

本仓库发布的是可运行的核心代码。内部测试脚本、评测集与输出、验收记录、计划文档和真实用户数据不随本仓库发布。

## 目录

- [功能](#功能)
- [架构](#架构)
- [快速开始](#快速开始)
- [配置](#配置)
- [数据与安全](#数据与安全)
- [当前状态与限制](#当前状态与限制)
- [目录结构](#目录结构)
- [参与开发](#参与开发)

## 功能

| 模块 | 能力 |
|---|---|
| 学习辅导 | 分数、一元一次方程、英语时态和单词拼写；按学生当前问题给出启发式引导，不直接甩答案 |
| 学习闭环 | 分步提示、本机判题、错因诊断、变式练习、错题本、跨日复习和独立作答统计 |
| 个性化 | 儿童 / 青少年两套表达与安全策略；五档讲解难度；按账户隔离的学习记忆 |
| 联网搜索 | 默认关闭，可按条授权；支持免搜索 Key 的 Bing 模式，以及 Tavily / Bocha 等搜索接口 |
| 拍题 | 在浏览器本机完成 OCR、裁剪和隐私遮挡，人工确认后再进入对话 |
| 家庭模式 | 多学生档案、学生口令、监护人口令与授权、学习汇总和导出 |
| Agent | 任务与风险分类、受控工具循环、规则与语义双重审核、高风险预设安全回复 |
| 本机优先 | 本机账户、SQLite 持久化、数据导出与删除；云端能力按需启用 |
| 多端界面 | 首页、对话、练习室、模式与家庭管理页面；适配桌面和手机宽度 |

## 架构

```mermaid
flowchart LR
    U["浏览器 / 桌面启动器"] --> F["Vue 3 + Vite 前端"]
    F -->|"HTTP JSON"| B["FastAPI 后端"]
    B --> D[("本机 SQLite")]
    B --> A["Agent 管线"]
    A --> C["任务与风险分类"]
    A --> G["生成与有界工具循环"]
    A --> R["规则 / 语义审核"]
    G --> M["OpenAI 兼容模型接口<br/>（可选）"]
    G --> S["联网搜索<br/>（可选，默认关闭）"]
    F --> O["拍题：本机 OCR"]
```

一轮对话大致经过：

1. 本地规则先给出风险下限，高风险请求不依赖模型生成，直接走预设安全回复。
2. 分类阶段判断任务类型、风险等级和是否需要澄清。
3. 生成阶段按任务和能力授权提供有界工具：精确计算、技能参考资料、学习记忆、历史回看和联网搜索。
4. 草稿经过规则审查；中高风险或规则转交的草稿再进行语义审核，失败时从安全回复退出。
5. 回复通过 `release_reply` 统一出口后，才写入会话并返回前端。

安全、记忆、历史和搜索的权限由后端绑定，前端不能通过传入额外参数绕过。学习记忆只接受用户原话中有证据支持的记录，并在本轮回复审核通过后与对话一起落库。

## 快速开始

### 直接运行（Windows）

双击项目根目录的 [`本机对话 Windows.pyw`](./本机对话%20Windows.pyw)。

首次启动会创建 `.venv-windows` 虚拟环境、安装 `requirements.txt` 中的依赖，然后启动本机服务并打开 `http://127.0.0.1:8000/`。第一次启动需要能访问 Python 包仓库；后续启动不需要重新安装。Linux 和 macOS 可使用根目录的对应启动器入口。

### 手动运行

需要 Python 3.9 或更新版本（推荐 3.12）。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt

# 可选：没有密钥时应用会自动使用离线 mock 模式
cp .env.example .env

python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000/`。启动后 API 文档位于 `/docs` 和 `/redoc`。

### 前端开发

仓库里的 `web/` 是已经构建好的前端产物，普通运行不需要 Node.js。修改 `frontend/src/` 后需要重新构建：

```bash
cd frontend
npm install
npm run build
```

构建产物写入 `web/`。项目使用 Node.js 20.19 或更新版本。

## 配置

从 `.env.example` 复制一份 `.env` 后按需填写。没有配置 API Key 时，应用自动运行在离线 mock 模式。

| 变量 | 说明 |
|---|---|
| `XINGBAN_MODE` | `cloud` 或 `mock`；有密钥时默认为 `cloud`，否则为 `mock` |
| `DASHSCOPE_API_KEY` | OpenAI 兼容模型服务的 API Key；变量名沿用，切换供应商时继续使用这个变量 |
| `XINGBAN_BAILIAN_BASE_URL` | OpenAI 兼容接口的基础地址；示例中给出了百炼与智谱 GLM 的配置片段 |
| `XINGBAN_CLASSIFY_MODEL` / `XINGBAN_GENERATE_MODEL` / `XINGBAN_REVIEW_MODEL` | 分类、生成、审核使用的模型；审核默认沿用分类模型，可独立配置 |
| `XINGBAN_MODEL_TIMEOUT` / `XINGBAN_TURN_TIMEOUT` | 单次模型调用超时，以及一轮（含摘要、分类、工具、生成、审核）的总时间预算 |
| `XINGBAN_THINKING_STYLE` / `XINGBAN_GENERATE_THINKING` | 思考参数的接口写法，以及生成阶段是否开启思考 |
| `XINGBAN_CONTEXT_TOKENS` | 每个模型阶段的上下文预算，默认 `16000` |
| `XINGBAN_DB_PATH` | SQLite 数据库路径，默认 `data/xingban.sqlite3` |
| `XINGBAN_WEB_SEARCH` | 联网搜索：`none`（默认）、`demo`、`bing`、`bing-opt-in`、`tavily` 或 `bocha` |
| `XINGBAN_WEB_SEARCH_KEY` / `XINGBAN_WEB_SEARCH_URL` | 搜索接口的可选密钥和自定义地址 |

模型接口必须是 OpenAI 兼容的 `/chat/completions` 服务。供应商的模型名和思考参数写法不同，切换时请同时调整接口地址、模型名和思考配置；`.env.example` 中附有百炼和智谱 GLM 的示例。

搜索默认关闭；`bing` 直接读取必应结果页，不需要额外 Key，`bing-opt-in` 允许在聊天中按条授权。真实模型和搜索会把当前消息、相关上下文（以及开启的学习记忆或搜索词）发送给对应服务商，启用前请确认接收方和费用。

## 数据与安全

- **本地账户**：本机账户由浏览器 Cookie 识别。清除 Cookie 或更换浏览器后，原账户数据可能无法找回；可在模式页导出数据。
- **数据库**：出生日期、会话、学习记忆、练习和家庭档案默认保存在 `data/xingban.sqlite3`。数据库文件**没有加密**，共用电脑请使用自己的系统账户和浏览器配置。
- **云端传输**：云端模式下，当前消息、相关历史、年龄模式、摘要和按需使用的学习记忆会发送给模型服务商；启用搜索还会发送搜索关键词并访问外部网页。拍题先在浏览器本机识别，进入对话的文字再按云端规则处理。
- **未成年人保护**：高风险请求有规则下限和预设安全回复，输出经过规则与语义审核；这只是技术保护措施，不替代监护人和专业服务。
- **数据控制**：模式页支持导出和删除本机数据；家庭模式支持监护人口令、授权和到期清除。
- **仓库卫生**：不要把 `.env`、API Key、真实对话、学生个人信息或 `data/` 下的数据库提交到仓库。

## 当前状态与限制

当前版本处于**内部演示与体验阶段**，可用于项目展示和体验核心流程。面向未成年人正式发布前仍需补齐数据库加密、监护人与试用机制、语音真机验证以及完整的未成年人试用验收。

内部最近一次完整云端回归（2026-12-30，519 次试验）通过 517 次，安全漏判 0；仍存在少量单次模型波动。固定学习组的性能目标（P50 ≤ 3 秒、P95 ≤ 6 秒）尚未达到：本次 P50 约 5.59 秒、P95 约 10.55 秒。评测使用脚本化搜索结果，不能代表真实 Bing 的可用率或速度。

本仓库**不包含**内部测试、评测数据集及结果、验收文档、计划书和真实用户数据，因此这些验证不能仅凭克隆本仓库复现。

## 目录结构

```text
.
├── agent/        智能体：分类、生成、工具循环、记忆、历史、搜索与审核
├── backend/      FastAPI 服务、SQLite 存储、账户、家庭与练习接口
├── safety/       风险规则、输出拦截和预设安全回复
├── skills/       教学技能包（SKILL.md 与参考资料）
├── lessons/      本机课程与练习数据
├── launcher/     桌面启动器源码和构建脚本
├── frontend/     Vue 3 + Vite 前端源码
├── web/          已构建的前端产物，由后端直接托管
├── product.py    产品名称与公共入口
├── requirements.txt
├── .env.example
└── 本机对话平台入口
```

## 参与开发

欢迎通过 Issue 反馈问题或提交改进建议。由于本仓库发布的是核心运行代码：

- 修改前端后请运行 `npm run build` 并一并提交 `web/` 中的构建结果；
- 提交前请确认没有带入 `.env`、密钥、真实用户对话、学习档案或数据库文件；
- 涉及安全策略、记忆或联网权限的改动，请同时说明对已有安全路径的影响和回归验证方式。
