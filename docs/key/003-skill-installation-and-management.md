# 003 · Skill Installation and Management

> Document ID: 003
> Document type: Key document (numbered document)
> Started: 2026-12-20
> Status: active
> Owner: project owner
> Last reviewed: 2026-12-20
> Scope: How to decide whether a skill is worth finding, how to evaluate and install one, and how to keep the local skill set small and auditable.
> Reading note: Read this before searching for, installing, updating, or removing an agent skill. Skills add instructions and sometimes scripts or external access; installation is not a substitute for reviewing them.

## 1. 核心判断

一件事如果同时满足三个条件——反复做或步骤多、属于有固定套路的领域、现有能力里没有现成可用的 skill——就值得去找一个相关 skill。只满足一个条件时，直接做即可。

Skill 是**程序性知识**，不是项目业务规则。本项目的业务规则仍以 `docs/specs/` 和 `docs/decisions.md` 为准；skill 只能辅助搜索、审查、测试和操作，不能替代代码规则或验收。

## 2. 什么时候值得找

| 场景 | 搜索关键词示例 |
|---|---|
| 同一类任务会重复出现，比如每周写周报、整理文档、做词卡 | 任务关键词，如「周报」「Anki」 |
| 交付物有固定格式和规范：PPT、Word、Excel、PDF、论文精读或综述、文献引用 | `ppt`、`paper`、`docx` |
| 要连外部服务或数据源：飞书、剪映、地图、金融行情、电商 | 服务名，如「飞书」「地图」 |
| 有明确方法论或工作流：代码评审、写测试、TDD、重构、React/Next.js 最佳实践、安全审计 | 技术栈 + 动作，如 `react review` |
| 要调用专业工具但不确定正确用法，或怕用错 | 工具名，如 `git`、`gh`、`ffmpeg` |

这些情况不必找：

- 一次性、几分钟能完成的小事；
- 通用知识问答或纯推理分析；
- 涉及账号密码、密钥、支付、隐私数据的操作（宁可手动做）；
- 已有内置 skill 能覆盖的；
- 没有具体需求、只想「先装个备用」的（装多了反而干扰匹配）。

## 3. 找 skill 的顺序

1. **先看已有的**：直接说需求，确认当前环境能否匹配到已安装的 skill。
2. **再看当前宿主的入口**：
   - Claude Code 使用 Skill 工具 / `/<skill-name>`；
   - 不同宿主可能提供 `find_plugin`、插件市场或内置技能列表，以实际环境为准；
   - 需要授权时，先走授权流程，不要假设已经可用。
3. **最后才去外部找**：
   - `skills.sh` 看排行榜；
   - 本机运行 `npx skills find <关键词>`；
   - 权威源头包括 GitHub 上的 `anthropics/skills`、`vercel-labs/skills` 等，很多第三方目录的数据来自这里。

当前已安装的 `find-skills` 就是用于发现和安装其他 skill 的元 skill；它本身不提供项目业务能力。

## 4. 先判断 skill 类型

| 类型 | 典型内容 | 风险要点 |
|---|---|---|
| 纯说明型 | 只有 `SKILL.md`：流程、清单、写作规范、评判标准 | 最轻最安全，换哪个 agent 都能跑 |
| 说明 + 本地脚本型 | `SKILL.md` 加 Python/Shell 脚本或模板 | 会在本机跑代码、读写文件，需过一眼脚本 |
| 外部服务型 | 通过 MCP、API 或 CLI 连外部系统，要 OAuth、API Key 或环境变量 | 看授权范围、密钥存哪、数据发往哪里 |

再看质量三项：

- **安装量**：优先 1K 以上，低于 100 警惕；
- **来源**：官方或大厂（`vercel-labs`、`anthropics`、`microsoft`、`github` 等）更容易审计；
- **仓库星数**：少于 100 要审慎；安装量高但来源不透明的汇总站也要警惕。

最后过一遍安全四问：

1. `SKILL.md` 有没有让你把数据发到某个地址？
2. 要不要密钥？密钥存在哪？
3. 带不带脚本？脚本会不会碰文件或联网？
4. 申请的权限是否超出它宣称的功能？

## 5. 安装审计与信任边界

`npx skills add` 会输出审计结果，常见列包括：

```text
Gen      通用静态检查
Socket   供应链/网络行为提示
Snyk     安全风险评级（如 Low Risk / Critical Risk）
```

规则：

- **审计结果不是装饰**。出现 Critical / 4 issues 时先看审查链接和 SKILL.md 再决定是否使用；
- 不要为了绕过提示随意加 `--bypass-audit`；
- 安装成功只代表文件落盘，不代表内容可信；
- skill 会以当前 agent 的权限运行；带脚本或外部服务的 skill 尤其需要先读代码/权限；
- 本项目私有数据（`.env`、词典、corpus、master、accepted、runs/out）不因安装 skill 而被授权上传。

已遇到的实际例子（2026-12-20）：

| Skill | 来源 | 安装量/仓库 | 审计与处理 |
|---|---|---|---|
| `find-skills` | `vercel-labs/skills` | 官方来源 | Gen Safe、Socket 0；Snyk Critical · 4 issues；保留用于发现 skill，使用前查看报告 |
| `python-testing-patterns` | `wshobson/agents` | 44.1K installs；仓库 ~43.9K stars | Gen Safe、Socket 0、Snyk Low Risk；已全局安装，用于 pytest 测试模式 |

`wechatide-skill` 也在全局目录中，但它属于微信开发者工具工作流，与当前 `anki-auto` 项目无关；不需要为了本项目启用或使用。

## 6. 安装位置与项目级/全局级

Skills CLI 的通用安装位置：

```text
~/.agents/skills/<skill-name>/SKILL.md       # 通用 skills 目录
~/.claude/skills/<skill-name>                # Claude Code 链接（通常为 symlink）
```

Windows 下对应用户目录，例如：

```text
C:\Users\<user>\.agents\skills\<skill-name>
C:\Users\<user>\.claude\skills\<skill-name>
```

- **项目级优先**：`npx skills add <repo@skill>` 默认安装到当前项目；确认好用再考虑全局；
- **全局安装**：加 `-g`，所有该项目之外的会话都可能匹配到；
- **不要随意用 `-y`**：`-g -y` 会跳过确认；手动安装时应先看清目录和审计结果；
- `npx skills use` 号称“运行但不安装”，但会下载并执行 npm 包，并非零副作用；只想看内容可先读 GitHub 上的 `SKILL.md`；
- 项目级安装可能生成/更新 `skills-lock.json`，按仓库需要决定是否提交；
- 全局 skill 会占上下文并增加误匹配，按需安装，定期清理。

## 7. 常用命令

| 命令 | 作用 |
|---|---|
| `npx skills find <关键词>` | 搜索技能（交互式） |
| `npx skills list` / `npx skills ls` | 查看已安装技能 |
| `npx skills add <仓库@技能名>` | 安装到当前项目 |
| `npx skills add <仓库@技能名> -g` | 全局安装（建议先不加 `-y`） |
| `npx skills add <仓库@技能名> --dry-run` | 预览安装，不写入 |
| `npx skills use <仓库@技能名>` | 生成使用提示；会下载/执行 npm 包 |
| `npx skills update` | 更新已安装技能 |
| `npx skills remove` | 卸载技能 |
| `npx skills init <名称>` | 新建自己的 `SKILL.md` 模板 |

本项目的建议：

- 查找：`/find-skills` 或 `npx skills find <query>`；
- 测试：`/python-testing-patterns`；
- 代码审查：内置 `/code-review`；
- 规格/设计：内置 `/spec-workflow`；
- 安全审查：内置 `/security-review`；
- 不确定是否需要时先不装，先在当前会话用现有能力完成任务。

## 8. 平台说明

- 不同 agent 宿主的 skill 发现、授权和安装入口可能不同；本文的 CLI 命令以 `npx skills` 为准，平台入口以实际环境为准。
- Skill 管“怎么做”，插件/连接器管“连哪个外部系统”，项目 CLI 管“本项目业务操作”；三者不要混用。
- 外部目录的安装量、网址和审计结果会随时间变化；记录日期为 2026-12-20。
