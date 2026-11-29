# anki-auto

[English](README.md) | **简体中文**

缩写：**AA**（Anki Auto）。

把每周欧路生词本导出的两份 CSV（四六级 + 科林斯）转换成可导入 Anki 的个性化真题词卡，并对不确定的 LLM 判断保留人工复核门。

```text
CSV → inspect → plan → candidates → draft（LLM）→ accept/review
    → build → verify → master merge
```

确定性规则、候选分配、卡片格式、去重、延迟队列和校验都由代码负责。LLM 只从提供的候选中选择义项和例句。`accepted.json` 是事实来源；Anki txt 和总表都是派生产物。

> 状态：v0.1.0 已在 GitHub 发布。当前接口是 CLI；React + Tauri GUI 仍在规划中。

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
└─ out/{batch}/              # Anki txt
```

使用公开仓库时，把个人数据放在仓库外：

```bash
ANKI_AUTO_HOME=/path/to/anki-auto-private anki-auto ...
```

仓库内只保留 `data/quality/` 下的公共质量规则。

## 本地词典语料库

M1 提供私有、只读的词典语料库：

```bash
anki-auto --home /path/to/anki-auto-private corpus inspect
anki-auto --home /path/to/anki-auto-private corpus build
```

目录结构：

```text
home/
├─ dictionaries/
│  ├─ cet/       # 欧路 .eudic
│  └─ collins/   # .mdx + .mdd（.mdd 不处理）
└─ corpus/
   └─ corpus.sqlite
```

语料库和词典文件都留在私有目录，不进入仓库。MDX 读取使用内置的独立
reader，不依赖 `mdict-utils`。查词命令属于 M2。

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
  --batch 2026-12-05
```

`weekly` 是主命令，`auto` 是别名。`--batch` 可省略，会从文件名解析。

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

`--no-review` 显式跳过复核门，自动接受所有模型决定（P1a 行为）。`--no-merge` 只构建和校验卡片，不更新 `data/master/master.csv`。

机器可读输出：

```bash
anki-auto weekly ... --json    # 最终 WeeklyResult JSON
anki-auto weekly ... --jsonl   # 逐行进度/结果事件
```

## 交互式复核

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

## GUI

`anki-auto gui` 会打开当前的 tkinter 演示窗口。它只是每周流程的薄包装，后续会被 React + Tauri 界面替换；Python service 和 JSON 契约会复用给新 GUI。CLI 始终作为 headless/兜底入口保留。

## 开发

```bash
pytest
ruff check src tests
```

确定性回归测试覆盖解析、词形、去重、分配、卡片格式、复核决定、延迟词和每周编排。LLM 测试使用 `MockLLMClient`，不会发起网络请求。

## 文档

- [文档索引](docs/README.md)
- [问题与处置记录](docs/key/001-issues-and-fixes.md)
- [项目计划](docs/specs/project-plan-v0-1.md)
- [工作流与 LLM 规则手册](docs/specs/workflow-llm-handbook-v0-1.md)
- [更新日志](CHANGELOG.md)
- [设计决策](docs/decisions.md)

参考数据和个人学习记录不会进入安装包。不要公开 `data/master/`、`data/accepted/`、`matieral/`、`runs/`、`out/` 或 `.env`。

## 许可证

MIT，见 [LICENSE](LICENSE)。
