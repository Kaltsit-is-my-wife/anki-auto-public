# anki-auto

[English](README.md) | **简体中文**

缩写：**AA**（Anki Auto）。

把每周欧路生词本导出的两份 CSV（四六级 + 科林斯）转换成可导入 Anki 的个性化真题词卡，并对不确定的 LLM 判断保留人工复核门。

```text
CSV → inspect → plan → candidates → draft（LLM）→ accept/review
    → build → verify → 导入 Anki → 显式 merge
```

确定性规则、候选分配、卡片格式、去重、延迟队列和校验都由代码负责。LLM 只从提供的候选中选择义项和例句。`accepted.json` 是事实来源；Anki txt 和总表都是派生产物。

> 状态：已提供 **Anki Auto Studio（本地现代网页工作台）**、Tkinter 桌面窗口及完整 CLI；支持内置零配置演示模式与 Windows 独立可执行程序打包。

## 快速上手（三种方式任选其一）

### 方式 A：Windows 免装 Python 直接运行（Releases）
1. 前往仓库的 **GitHub Releases**（或 GitHub Actions 构建产物）下载 `anki-auto-studio-windows.exe`。
2. 双击直接启动本地工作台并在浏览器打开；如需零配置先体验内置 3 词演示，可在命令行运行：
   ```cmd
   anki-auto-studio-windows.exe --demo
   ```

### 方式 B：下载 GitHub 源码 / ZIP 一键启动（推荐）
- **Windows**：双击仓库根目录的 `start-studio.bat`（首次会自动创建 `.venv`、安装依赖并打开浏览器工作台；加 `--demo` 可免密钥体验）。
- **macOS / Linux**：
  ```bash
  chmod +x start-studio.sh
  ./start-studio.sh         # 正常模式
  ./start-studio.sh --demo  # 内置 3 词零配置演示模式
  ```

### 方式 C：通过 pip / 命令行安装使用
```bash
pip install -e .
anki-auto studio --demo   # 免 API 密钥零配置体验演示批次
anki-auto studio          # 正常启动现代网页工作台
```

## CLI 命令总览

所有命令都接受 `--home DIR`；真实个人数据应使用私有 home（或
`ANKI_AUTO_HOME`）。

| 命令 | 用途 |
|---|---|
| `anki-auto studio` / `anki-auto-studio` | 启动现代本地网页工作台（支持 `--demo` 无密钥演示） |
| `anki-auto init` / `doctor` / `config` | 创建/检查/查看数据目录 |
| `anki-auto corpus inspect` / `build` | 探查/重建私有词典语料库 |
| `anki-auto lookup WORD` | 展示 CET 例句、Collins 义项和已有总表记录 |
| `anki-auto notebook add/list/stats/remove/process` | 管理并处理生词本 |
| `anki-auto words --csv ...` | 纯单词 CSV → 语料库 → 逐词 LLM |
| `anki-auto review --batch ... --gui` | 本地复核 UI |
| `anki-auto merge --batch ...` | 导入 Anki 后合并 master |
| `anki-auto exports` | 查看已导出/已合并/空批次状态 |
| `anki-auto weekly --cet ... --collins ...` | 完整周批次：草稿、复核、建卡、校验 |
| `anki-auto review --batch ...` | 交互式复核队列 |
| `anki-auto draft` / `accept` / `build` / `verify` | 单独执行某个阶段 |
| `anki-auto gui` | 每周制卡的 Tkinter 窗口 |

`lookup` 只是数据层；LLM 选择和建卡通过 `notebook process` 完成。详见
[本地词典语料库与查词](#本地词典语料库与查词)。

## 环境要求

- Python 3.11+
- 一个 OpenAI 兼容接口的 API Key（默认使用 DeepSeek Flash）

## 从 Release 安装

从 [GitHub Releases 页面](https://github.com/Kaltsit-is-my-wife/anki-auto-public/releases)
下载 wheel 或 sdist，然后安装 wheel：

```bash
python -m pip install anki_auto-0.1.0-py3-none-any.whl
```

随后运行 `anki-auto init`、`anki-auto doctor`，并用 `--home` 或
`ANKI_AUTO_HOME` 指向数据目录。PyPI 发布尚未启用。

## 开发安装

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1
# Windows Git Bash
source .venv/Scripts/activate
# Linux / macOS
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env
```

在 `.env` 中填入 `LLM_API_KEY`，或直接设置环境变量。不要提交 `.env`。

激活虚拟环境后可以使用 `anki-auto` 命令；不激活时使用 `python -m anki_auto`。

仓库根也提供开发启动器：

```bash
./anki-auto ...          # Git Bash
.\anki-auto.bat ...      # cmd / PowerShell
python -m anki_auto ...  # 激活后的任意 shell
```

## 数据目录

源码仓库运行时默认使用仓库根作为数据目录；安装后的版本默认使用平台用户数据目录。可以覆盖：

```bash
anki-auto --home /path/to/data ...
# 或
ANKI_AUTO_HOME=/path/to/data anki-auto ...
```

数据目录结构：

```text
home/
├─ .env
├─ data/
│  ├─ master/master.csv
│  ├─ accepted/{batch}/accepted.json
│  ├─ deferred/deferred.json
│  └─ raw/{batch}/input/
├─ runs/{batch}/             # drafts、review.json、报告、LLM 缓存
├─ out/{batch}/              # Anki txt
└─ notebook/notebook.json    # 延迟处理生词本（不是事实来源）
```

使用公开仓库时，把个人数据放在仓库外：

```bash
ANKI_AUTO_HOME=/path/to/anki-auto-private anki-auto ...
```

仓库内只保留 `data/quality/` 下的公共质量规则。

## 本地词典语料库与查词

M1 从欧路 `.eudic`、柯林斯 `.mdx` 和 Longman `.mdx` 构建私有、只读的 SQLite
语料库；M2 增加单词查询，展示解析后的 CET 例句、Collins 义项、Longman 双语兜底
例句和已有总表记录。

### 建库

```bash
anki-auto --home /path/to/anki-auto-private corpus inspect
anki-auto --home /path/to/anki-auto-private corpus build
```

- `corpus inspect` 只扫描、抽样和报告，不建库；
- `corpus build` 全量重建 `home/corpus/corpus.sqlite`，不做单本词典增量构建；
- 报告写入 `home/corpus/inspect_report.json` 和
  `home/corpus/build_report.json`。

目录结构：

```text
home/
├─ dictionaries/
│  ├─ cet/       # 欧路 .eudic
│  ├─ collins/   # .mdx + .mdd（.mdd 不处理）
│  └─ longman/   # .mdx；只取双语例句
└─ corpus/
   └─ corpus.sqlite
```

语料库和词典文件都留在私有目录，不进入仓库。MDX 读取使用内置的独立
reader，不依赖 `mdict-utils`。可以用 `ANKI_AUTO_DICTIONARIES` 指向别的词典根目录。

### 查词

```bash
anki-auto --home /path/to/anki-auto-private lookup implicit
anki-auto --home /path/to/anki-auto-private lookup implicit --json
```

人类可读输出分为：

- CET 真题例句：来源、英文、中文；
- Collins 义项：词性、中文义项；
- Longman 双语兜底例句；
- 总表已有记录（如果该词处理过）。

Longman 只做兜底：CET 例句经去重/质量过滤后没有可用候选时，才使用它的双语例句。
兜底卡标记 `fallback_used`，保留 Longman 来源，并强制进入复核。词典角色显式配置为
`cet` / `collins` / `fallback`，不再按文件格式推断。

退出码：

| 退出码 | 含义 |
|---|---|
| `0` | 找到单词 |
| `1` | 单词不存在，或语料库/配置错误 |

输出中的备注：

- `master_exists`：单词已在总表中；`notebook process` 默认跳过，`--force` 才重新处理；
- `matched_variant:...`：使用了保守词形回退；
- `not_in_corpus`：CET、Collins 和 Longman 都没有找到记录。

**M2 范围**：查词目前只做数据层。它不调用 LLM、不建卡、不导出 Anki。
`lookup` **不会**自动把单词加入生词本。

### 生词本（M3a/M3b）

用生词本延迟 LLM 处理。显式加入单词：

```bash
anki-auto --home /path/to/anki-auto-private notebook add implicit metric
anki-auto --home /path/to/anki-auto-private notebook list
anki-auto --home /path/to/anki-auto-private notebook list --status pending --json
anki-auto --home /path/to/anki-auto-private notebook stats
anki-auto --home /path/to/anki-auto-private notebook remove metric
```

攒够后处理 pending 词：

```bash
anki-auto --home /path/to/anki-auto-private notebook process
anki-auto --home /path/to/anki-auto-private notebook process --batch 2026-11-29-notebook
anki-auto --home /path/to/anki-auto-private notebook process --force
anki-auto --home /path/to/anki-auto-private notebook process --no-review
anki-auto --home /path/to/anki-auto-private notebook process --retry-failed
anki-auto --home /path/to/anki-auto-private notebook process --concurrency 10
```

`notebook process` 对每个 pending 词：

1. 查 CET 例句和 Collins 义项；
2. 做 master/跨批/批内去重；
3. 把去重后的全部 CET 例句和 Collins 义项交给现有 LLM 判定——
   **每词一次调用，不做多词合并请求**；
4. 标记项进入复核门（默认），或 `--no-review` 全部自动接受；
5. build/verify 生成 Anki txt。

如果复核未完成，命令退出码为 `3`；复核后继续：

```bash
anki-auto --home /path/to/anki-auto-private review --batch <batch>
anki-auto --home /path/to/anki-auto-private notebook process --resume --batch <batch>
```

- 存储位置：`home/notebook/notebook.json`；它只是输入清单，不是事实来源；
- 状态：`pending`、`review_pending`、`processed`、`skipped`、`deferred`、
  `failed`；
- 老词默认跳过，`--force` 才重新处理；
- `--retry-failed` 只重试 `failed` 状态的词（例如网络超时），不动 pending/暂定项；
- `--concurrency N` 可选并发（`1`–`20`，默认 `10`），逐词 LLM 请求并发执行；
  结果顺序、缓存、失败记录和 accepted 卡片顺序保持确定；
- `notebook list` / `stats` 是只读的查询和统计入口；
- 处理默认不自动合并总表。

### 纯单词 CSV 流程

如果每周导出只有一个单词列表，用这个入口：

```bash
anki-auto --home /path/to/anki-auto-private words \
  --csv "待导出DE_2026-12-05_纯单词.csv" \
  --batch 2026-12-05 --concurrency 10
```

- CSV 必须是 UTF-8；单列可以没有表头，多列表头必须包含 `单词` / `word` / `生词`；
- CSV 会快照到 `data/raw/{batch}/input/{batch}_纯单词.csv`；
- 单词加入生词本，在本地语料库查 CET 例句和 Collins 义项，做 master 去重，
  再走现有“每词一次 LLM”的流程；不再需要四六级/科林斯两份 CSV；
- 老词默认跳过，`--force` 才重新处理；
- 有待复核时退出码为 `3`；可在终端或 `--gui` 复核，然后：
  `notebook process --resume --batch <batch>`。

### 复核 UI

```bash
anki-auto --home /path/to/anki-auto-private review --batch <batch> --gui
```

本地 tkinter UI 只做展示，所有决定仍由 `review.py` 应用。界面显示草稿、
Collins 义项、候选例句和历史总表；支持批准、改例句/义项、兜底、延迟、跳过。
每次决定立即保存到 `review.json`、`accepted.json` 和 `deferred.json`。

### 导出与合并管理（M4）

```bash
anki-auto --home /path/to/anki-auto-private exports
anki-auto --home /path/to/anki-auto-private merge --batch <batch> --dry-run
anki-auto --home /path/to/anki-auto-private merge --batch <batch>
```

- `exports` 列出所有 accepted 批次，状态为 `merged`、`exported`、
  `empty` 或 `no_output`；
- `merge` 在 **Anki txt 已导入之后**执行：备份 master、按 batch
  幂等合并，并写入 `runs/{batch}/export_manifest.json`，记录 accepted/txt
  哈希、卡片数、校验状态、合并时间和备份路径；
- `--dry-run` 只显示 master 合并前后的数量，不修改；
- 0 卡批次标记 `empty`，禁止合并；
- 未合并的 accepted 批次会参与跨批正面去重，后续批次不会静默复用它们的例句；
- `notebook merge` / `notebook exports` 保留为别名。

排错：

- 提示语料库不存在：先运行 `corpus build`；
- 查不到词：检查拼写；不是词典词头的派生词会明确报告缺失；
- Windows 控制台乱码：命令前加 `PYTHONUTF8=1`，或把 `--json` 重定向到 UTF-8 文件。

## 首次初始化

```bash
anki-auto init       # 创建数据目录、空总表和所需目录
anki-auto doctor     # 检查 Python、home、prompt、总表、API key、tkinter
anki-auto config     # 显示当前生效路径和非敏感配置
```

`doctor` 和 `config` 也支持 `--json`。

## 每周主流程

```bash
anki-auto weekly \
  --cet "四六级.csv" \
  --collins "科林斯.csv" \
  --batch 2026-12-05 --concurrency 10
```

`weekly` 是主命令，`auto` 是别名。`--batch` 可省略，会从文件名解析。
`--concurrency N`（1–20，默认 10）并发执行逐词 LLM 请求；输出顺序和复核结果保持确定。

如果有词需要人工复核，命令会以退出码 `3` 结束，写入 `runs/{batch}/review.json`，并且**不会**生成卡片、不会更新总表。

先查看复核队列：

```bash
anki-auto review --batch 2026-12-05
anki-auto review --batch 2026-12-05 --list   # 只读概览
```

复核完成后继续：

```bash
anki-auto auto --resume --batch 2026-12-05
```

`--no-review` 显式跳过复核门，自动接受所有模型决定（P1a 行为）。`weekly` 默认**不更新**总表：把 txt 导入 Anki 后执行

```bash
anki-auto merge --batch 2026-12-05
```

`--merge` 才会在 verify 后自动合并；`--no-merge` 仅保留兼容，现在等同于默认行为。`notebook merge` 仍作为 `anki-auto merge` 的别名。

机器可读输出：

```bash
anki-auto weekly ... --json    # 最终 WeeklyResult JSON
anki-auto weekly ... --jsonl   # 逐行进度/结果事件
```

## 交互式复核

需要本地窗口时加 `--gui`：`anki-auto review --batch <batch> --gui`。

对每个待复核词，`review` 会显示草稿、Collins 义项、历史义项和编号候选例句。

| 按键 | 作用 |
|---|---|
| `a` | 批准草稿（草稿本身是 defer 时进入延迟队列） |
| `c` | 修改例句和/或义项 |
| `f` | 生成只有释义的兜底卡 |
| `d` | 进入延迟队列 |
| `s` | 跳过此词（必须填写原因） |
| `b` / `n` | 上一条 / 下一条 |
| `?` | 帮助 |
| `q` | 保存并退出 |

每个决定都会立即保存。其他复核选项：

```bash
anki-auto review --batch 2026-12-05 --word metric
anki-auto review --batch 2026-12-05 --all
anki-auto review --batch 2026-12-05 --accepted runs/2026-12-05/accepted_llm.json
```

复核未完成时，`accepted.json` 只包含自动接受的部分，是**临时状态**。队列清空前不要用它构建卡片，也不要提交。

## 单阶段命令

用于调试、评测或不调用模型地重跑某一阶段：

```bash
anki-auto inspect    --batch 2026-12-05
anki-auto plan       --batch 2026-12-05
anki-auto candidates --batch 2026-12-05
anki-auto draft      --batch 2026-12-05
anki-auto accept     --batch 2026-12-05
anki-auto build      --batch 2026-12-05
anki-auto verify     --batch 2026-12-05
anki-auto run        --batch 2026-12-05   # inspect → plan → candidates
```

常用变体：

```bash
anki-auto draft --batch 2026-12-05 --word metric --no-accept
anki-auto draft --batch 2026-12-05 --no-review
anki-auto draft --batch 2026-12-05 --concurrency 10
anki-auto accept --batch 2026-12-05 --no-review
anki-auto build --batch 2026-12-05 --accepted runs/2026-12-05/accepted_llm.json
```

复核队列未清空时，`build` 会拒绝执行。

## 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功，包括 0 卡批次 |
| `1` | 硬失败 |
| `2` | 部分 LLM 失败；保留成功产物 |
| `3` | 等待人工复核 |

## 产物

```text
out/{batch}/Anki真题词汇卡_{batch}_例句版.txt   # 手动导入 Anki
runs/{batch}/report.md                         # 人类可读报告
runs/{batch}/report.json                       # 机器可读报告
runs/{batch}/run_summary.json                  # 运行摘要、tokens、复核计数
data/accepted/{batch}/accepted.json            # 事实来源
data/master/master.csv                         # verify 通过后才更新
```

`accepted.json` 和 `review.json` 带 `schema_version: 2`；缺少该字段的旧文件仍可读取，因为 P1c 新字段都是可选的。

Anki 导入仍需手动完成。

## GUI 与现代网页工作台（Studio）

- **现代网页工作台（推荐）**：运行 `anki-auto studio`（或 `anki-auto studio --demo` 零配置体验），覆盖双 CSV 制卡、正反面预览与翻转审卡、生词本与纯单词表、本地词典编译查词、导出合并与总表查询，以及网页内安全配置 `.env` API 密钥与个性化主题。
- **Tkinter 桌面窗口**：运行 `anki-auto gui`，选好两份每周 CSV 后点击「生成草稿」。遇到待审核草稿时，
点击「打开审核」，处理完后点击「继续生成」完成制卡和校验。用「打开导出目录」找到
文本文件，再手动导入 Anki。退出后可以用同一个数据目录重新打开应用，输入批次，
点击「继续批次」接着处理。

两种界面与命令行共用同一套面向对象后端服务与审核记录。

## 开发

```bash
pytest
ruff check src tests
```

确定性回归测试覆盖解析、词形、去重、分配、卡片格式、复核决定、延迟词和每周编排。LLM 测试使用 `MockLLMClient`，不会发起网络请求。

## 文档

- [文档索引](docs/README.md)
- [软件工程课程大作业总览](docs/specs/se-00-course-overview-v0-1.md)（[阶段划分](docs/specs/se-01-project-phases-v0-1.md) / [总体架构](docs/specs/se-02-system-architecture-v0-1.md) / [用例模型](docs/specs/se-03-use-case-model-v0-1.md) / [对象模型](docs/specs/se-04-object-model-v0-1.md) / [行为模型](docs/specs/se-05-behavior-model-v0-1.md)）
- [问题与处置记录](docs/key/001-issues-and-fixes.md)
- [项目计划](docs/specs/project-plan-v0-1.md)
- [工作流与 LLM 规则手册](docs/specs/workflow-llm-handbook-v0-1.md)
- [更新日志](CHANGELOG.md)
- [设计决策](docs/decisions.md)

参考数据和个人学习记录不会进入安装包。不要公开 `data/master/`、`data/accepted/`、`matieral/`、`runs/`、`out/` 或 `.env`。

## 许可证

MIT，见 [LICENSE](LICENSE)。
