# 短剧总控台

面向 AI 短剧制作的本地优先工作流：把故事、剧本、分镜、视觉素材、关键帧、AI 视频、剪辑和质检串成一条可控、可恢复、便于复用流程。

项目的两个核心目标是：

- **低成本制作 AI 短剧**：先确定故事和镜头，再按需生成关键帧与视频，避免无计划试错。
- **自动化实现 AI 短剧创作**：用状态机、产物契约、自动校验和人工审核闸门管理完整制作流程。

项目不绑定特定 Agent。Codex、Claude Code、Cursor、Copilot、Gemini CLI 或其他能读写文件并运行 Python 的 Agent 都可以作为主控；[AGENTS.md](AGENTS.md) 是统一入口。

## 为什么使用这个项目

### 1. 全流程，不止提示词

从立项到本地成片，覆盖：

```text
P0 立项
  → P1 故事与总大纲
  → P2 剧本
  → P3 人物与场景基础视角
  → P4 分镜与镜头提示词
  → P5A 关键帧
  → P5B AI 视频制作包
  → P6 剪辑
  → P7 质检
  → P8 本地交付
```

每个阶段都有明确产物和验收入口，不依赖聊天记录猜测项目进度。

### 2. 为低成本制作而设计

- 分集短剧以 50—60 秒为一集，先完成并验收一集，再制作下一集。
- 默认每集 1—3 个主要场景、7—12 个镜头，单镜 4—8 秒。
- 先制作基础场景与人物三视图，再生成关键帧和视频，减少角色不一致造成的返工。
- 不以背景音乐、片头片尾、预告片或包装素材扩大制作范围。
- 关键帧和生成任务都建立计划表，生成数量、时长和参考文件有明确上限。

### 3. 自动化与人工审核并重

工作流不会把“机器检查通过”当成“用户已经验收”。故事方向、剧本、分镜、关键帧和最终成片都设置独立审核闸门。

自动化主要用于：

- 推进和恢复项目状态
- 校验目录结构、文件清单和阶段依赖
- 管理人物、场景、关键帧与视频的对应关系
- 检查视频规格、字幕、声音和交付文件
- 生成可编辑的剪辑与质检记录

需要审美、授权和成本判断的环节仍由用户明确决定。

### 4. 本地优先，便于恢复

- 项目状态保存在 `state.json`，可从文件恢复，不依赖某一次对话。
- 图片、视频、字幕和交付清单按作品单元组织。
- 生图接口凭证放在受限本地文件中，排除在 Git、日志、清单和交付包之外。
- 所有交付物都在本地生成和检查，不上传到内容平台。

## 适用场景

- 分集 AI 短剧
- 独立 AI 短片
- 从故事梗概到分镜的制作计划
- 角色和场景一致性素材管理
- Seedance 视频生成任务拆分
- Remotion 自动剪辑或用户自行剪辑
- 已有短剧项目的流程诊断与续作

## 快速开始

### 环境要求

- Python 3.11 或更高版本
- Git
- `ffprobe`，用于最终视频规格质检
- 可选：Pillow，用于生成图片拼版
- 可选：Node.js 与 Remotion，用于自动剪辑

### 通用安装

克隆到任意目录：

```powershell
git clone https://github.com/K0124/short-drama-studio.git "<任意目录>\short-drama-studio"
```

在 Agent 中打开该目录，并输入：

```text
读取 AGENTS.md 和 SKILL.md，使用短剧总控台开始或恢复项目。
```

Agent 只需要文件读写和命令执行能力；不需要特定 SDK。没有子 Agent 能力时，使用手动并行或手动顺序模式。

### Agent 适配

- **Codex**：安装到 `~/.codex/skills/short-drama-studio` 后，可用 `$short-drama-studio` 调用。
- **Claude Code**：在仓库根目录启动会话，`CLAUDE.md` 会自动指向通用入口。
- **Gemini CLI**：在仓库根目录启动会话，`GEMINI.md` 会自动指向通用入口。
- **Copilot / Cursor / 通用 Agent**：要求 Agent 遵循 `AGENTS.md`；Copilot 也会读取 `.github/copilot-instructions.md`。

Codex 适配安装命令：

```powershell
git clone https://github.com/K0124/short-drama-studio.git "$env:USERPROFILE\.codex\skills\short-drama-studio"
```

### 创建项目

让执行 Agent 使用该流程，并提供作品形态、标题、目标时长、画幅、受众、平台、类型、语言、画风、预算、截止日期、审核人、权利状态和 AI 披露方式。

这些关键决策不会静默默认。项目初始化后可运行：

```powershell
python scripts/projectctl.py status --project "<项目目录>"
python scripts/projectctl.py next --project "<项目目录>"
```

`next` 每次只返回当前需要推进的一个阶段。完成产物、运行 `validate` 并得到用户批准后，才能通过对应审核闸门。

### 运行测试

```powershell
python -m unittest discover -s tests -v
```

## 核心设计

### 状态驱动

项目状态、已批准闸门和当前阶段写入项目控制文件。新对话从文件恢复，不依赖旧聊天记录。

### 产物契约

剧本、分镜、关键帧计划、生成单元、质检和交付文件都有对应模板或 CSV/YAML 结构，便于自动校验与机器处理。

### 用户审核闸门

关键闸门包括：

- Gate S：立项规格
- Gate A1：故事与总大纲
- Gate A2：剧本
- Gate B：分镜与基础视觉素材
- Gate K：关键帧批次
- Gate C：成片质检与验收

### 成本约束

- 先生成必要素材，再生成关键帧和视频。
- 每次视频生成都登记镜头、场景、人物与参考文件。
- 单次生成时长和参考文件数量有明确上限。
- 不把未用到的镜头、预告片或包装内容加入生产范围。

## 项目结构

```text
short-drama-studio/
├── AGENTS.md                 # Agent 通用入口
├── SKILL.md                  # 完整制作规则
├── CLAUDE.md                 # Claude Code 适配入口
├── GEMINI.md                 # Gemini CLI 适配入口
├── agents/openai.yaml        # Skill 显示信息与默认调用说明
├── .github/                  # Copilot 适配入口
├── assets/project-template/  # 通用项目模板
├── references/               # 制作流程、契约与提示词资料
├── scripts/                  # 项目状态、关键帧和媒体处理工具
└── tests/                    # 自动化测试
```

实际短剧项目会使用独立的项目目录，不与本 Skill 源码混放。

## 当前边界

- 本项目负责工作流、文件治理、质量检查和本地交付，不提供图片或视频模型本身。
- 使用 Seedance、生图服务或其他 AI 服务时，需要遵守对应平台条款并自行确认费用。
- 自动剪辑需要 Node.js、Remotion 和 `ffprobe`；环境不完整时应先完成预检。
- 真实人物、品牌、影视片段、音乐、肖像和声音必须具有合法使用权。
- Seedance 单次时长和界面参数可能变化，制作前应以当前平台为准。
- 执行 Agent 工作流止于本地交付；平台登录、发布和运营不在本项目范围内。

## 参与贡献

欢迎提交 Issue 和 Pull Request。提交代码前请运行测试，不要包含接口密钥、真实项目素材或无权公开的第三方内容。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

本项目采用 [MIT License](LICENSE) 开源。
