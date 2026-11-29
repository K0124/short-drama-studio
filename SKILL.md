---
name: short-drama-studio
description: Build or resume a generic short-drama project through story, screenplay, visual assets, Seedance AI-video production, Remotion or user editing, QC, and local delivery. Use when the task is short-drama production or a script, storyboard, shot package, or production audit.
metadata:
  version: "4.1.0"
---

# 短剧总控台

把短剧从立项推进到本地交付。支持分集短剧和独立短片，也支持只完成一个剧本、分镜或诊断任务。

本 Skill 的执行核心与具体宿主无关。任何能读写文件并运行 Python 的 Agent 都可按 [Agent 通用入口](AGENTS.md) 使用；Codex、Claude Code、Cursor、Copilot、Gemini CLI 等只在任务启动和工具适配层不同。

本 Skill 只保存通用方法。禁止在 Skill 目录保存剧名、故事、角色、图片、视频、接口凭证或成片；项目产物必须写入用户指定的独立项目目录。

## 开始

先判断任务是完整项目还是单一交付。

- 只写剧本、单场诊断、分镜或提示词：直接完成该产物，不强制初始化项目。
- 完整项目或续作：检查 `project.yaml` 和 `state.json`，然后运行：

  ```powershell
  python scripts/projectctl.py status --project "<项目目录>"
  python scripts/projectctl.py next --project "<项目目录>"
  ```

- 新项目：读取 [完整制作要求](references/master-requirements.md)、[项目流程](references/production-workflow.md) 和 [产物契约](references/artifact-contracts.md)，询问 P0 必需信息后初始化：

  ```powershell
  python scripts/projectctl.py init "<项目目录>" --title "<剧名>" --format series --target-duration 600 --episode-duration 55 --aspect-ratio "<用户选择>" --audience "<受众>" --platform "<平台>" --genre "<类型>" --language "<用户选择>" --visual-style "<用户确认的画风>" --budget-cap "<用户选择>" --deadline "<用户选择>" --reviewer "<审核人>" --rights-clearance confirmed --ai-disclosure metadata_only --production-mode ai_video
  ```

画幅、作品语言、视觉风格、预算、截止日期、权利状态和 AI 披露方式都必须由用户明确回答。不得静默默认 `16:9`、简体中文或其他值。用户说“你决定”时，先给出推荐项和影响，再取得用户对具体选项的最终确认。

## 固定流程

```text
P0 立项 → Gate S
P1 故事与总大纲 → Gate A1
P2 当前集或独立短片剧本 → Gate A2
P3 人物与场景基础视角
P4 分镜与镜头级提示词草稿 → Gate B
AI 视频：P5A 关键帧 → Gate K → P5B Seedance 制作包 → 用户生成
P6 剪辑 → P7 质检 → Gate C → P8 本地交付
```

每次只推进 `next` 返回的一个阶段。用户在 Gate S、A1、A2、B、K、C 明确批准后才能记录通过；不得把 执行 Agent 的自检写成用户批准。

## 提示词素材库

P4 镜头级提示词、单镜头提示词或 P5B 最终 Seedance 提示词需要更具体的镜头与表演词汇时，先读 [短剧提示词素材库索引](references/prompt-atlas/00-index.md)，再只读取当前任务需要的模块。

- 素材库提供景别、运镜、表演、分镜画面、风格和组合范例，不改变剧本、分镜或视觉圣经。
- 示例中的画幅、分辨率、时长和风格只供改写，不得覆盖项目已确认配置。
- 素材库不授权背景音乐、字幕、标题、UI、水印、封面、预告或营销包装；这些内容已经移除或改写。
- 用户批准的是项目内容，不是素材库中的候选句子。P5B 仍须按 Seedance 规则重写完整提示词和参考映射。

## 必须询问的决策点

只询问当前阶段需要且用户尚未明确回答的项目；已经明确回答的内容直接记录，不重复盘问。

| 阶段 | 必须询问并记录 | 记录方式 |
|---|---|---|
| P0 | 作品形态、标题、目标总时长、分集时长、画幅、受众、平台、类型、语言、画风、预算、截止日期、审核人、权利状态、AI 披露方式 | `init` 参数；Gate S 用户批准 |
| P1 | 故事来源；分集短剧的最终集数 | `decide --key story_source ...`；`episodes --set-count ... --reviewer ...` |
| P2 | 是否允许使用旁白：允许或明确不用 | `decide --key narration_mode --value ... --reviewer ...` |
| P3 | 人物素材来源：用户提供、执行 Agent 生成或混合 | `decide --key character_assets_source --value ... --reviewer ...` |
| P3 | 现有素材画风处理：保留、转换或不适用 | `decide --key style_alignment --value ... --reviewer ...` |
| P3 | 使用哪个生图接口以及用户是否授权该接口和费用 | 说明候选与限制，用户确认后 `image-api --provider ... --reviewer ...` |
| P5A | 关键帧途径：子 agent 并行、手动并行、手动顺序或后台自动 | 当前作品单元执行 `context-mode --unit ... --set ... --reviewer ...` |
| P5B | 角色音色方案：固定提示词或首段截取 | `voice-mode --set ... --reviewer ...` |
| P5B | Seedance 模型：mini 或 fast | `seedance-model --set ... --reviewer ...` |
| P6 | 剪辑责任：Remotion 插件或用户 | 当前作品单元执行 `editing-owner --unit ... --set remotion|user --reviewer ...` |
| 所有闸门 | Gate S、A1、A2、B、K、C 的用户明确批准 | `gate --approve --reviewer ...` |

缺少对应决策时不得进入下一阶段；不得根据模板、旧项目、上一集或上一部作品自动沿用。

## 必须保持的制作约束

- 分集短剧每集 50—60 秒；先按剧情转折与钩子拆集，再用 `50 × N ≤ 总秒数 ≤ 60 × N` 校验。各集是一个局部冲突，同时推进季线。一集通过 Gate C 后才写下一集。
- 独立短片整体制作，不拆集，不套用单集 50—60 秒限制，必须保持单一完整故事弧。
- 默认分集短剧 1—3 个主要场景、7—12 个镜头；单镜默认 4—8 秒。超出预算先确认。
- 没有片头、片尾、演职员动画、背景音乐、封面或整季合并版。不得制作任何形式的预告片，包括先导片、概念预告、人物预告、剧情预告、电影节预告、宣传片、片花、营销混剪和下集预告。最终逐集交付 720p MP4/H.264/AAC。
- 所有 Seedance 原始视频不得包含字幕、标题、说明、UI、水印或任何提示性文字；文字统一在后期添加。
- 地点先做一张基础视角，分镜后再补必要视角；每地点最多 3 个视角，时段/天气变体不增加视角数量。
- 同一角色同一服装的正侧背三视图必须合成一张参考图，这是角色进入下游制作的必要素材。全身照是可选补充，不要求另行必备；已有合格三视图即可。已有完整素材优先复用；缺失三视图由执行 Agent 通过用户授权的生图接口补齐。
- 现有角色素材与整体画风不一致时询问保留或转换。所有出镜人物与服装版本的三视图通过 Gate B 后才能进入关键帧。
- 项目采用“共享素材 → 分集制作 → 最终交付”的用户优先结构。共享人物与场景放在 `03_共享素材`，单集剧本、分镜、提示词、关键帧、视频、声音、剪辑、质检和交付记录都放在 `04_分集制作/EPxx_第xx集`；最终成片放在 `05_交付成片/EPxx_第xx集`；控制文件放在 `_系统文件`。所有目录和媒体文件名尽量中文，并保留稳定编号和 `v001` 版本号。
- 人物三视图、场景图和关键帧在生成或登记后必须同步一份同名副本到 `02_图片总览/01_人物三视图`、`02_图片总览/02_场景图`、`02_图片总览/03_关键帧/<作品单元>`。图片总览只用于查看和审核；主文件、CSV、状态、Seedance 参考清单和后续处理只使用共享素材或分集制作中的主文件。副本不参与计数、版本和校验。P3、P5A 标记 ready 时自动同步，也可运行 `python scripts/projectctl.py image-overview --project "<项目>"`。

## AI 视频分支

阅读 [Seedance 交接规则](references/seedance-handoff.md)。

- 用户提供生图接口后，接口与凭证在项目内复用。凭证保存在项目受限文件，不进入日志、素材清单或交付包；全部图片完成且无待补图片后立即删除。
- 关键帧固定 1080p。进入 P5A 前按已批准分镜建立 `keyframe-plan.csv`，逐项写明关键帧编号、镜头、类型、Gate K 批次和目标文件，再用 `projectctl.py keyframes --set-planned-total <总张数>` 记录计划总数；两者数量必须一致。每个上下文最多制作 3 张，累计 9 张必须停止并提交 Gate K。达到计划总数且所有批次均获用户批准后，Gate K 才正式通过。
- 每个作品单元第一次进入 P5A、制作第一张关键帧之前，必须停下并询问用户选择制作途径：`子 agent 并行`、`手动并行`、`手动顺序` 或 `后台自动`。不得把子 agent 视为默认，不得沿用模板值、旧项目或上一集的选择。用户明确选择后再对当前单元运行 `context-mode --unit <作品单元> --set <模式> --reviewer "用户本轮明确选择"`，该命令会记录该单元的 `context_mode_confirmed: true`；未确认时 P5A 校验和执行脚本必须拒绝启动。
- 进入 P5B 前必须询问角色音色方案：`prompt_only` 固定音色提示词，或 `first_clip_anchor` 从第一段有效对白截取锚点。使用 `projectctl.py voice-mode --set ... --reviewer "用户本轮明确选择"` 记录。
- 全部关键帧通过 Gate K 后，为该集或独立短片生成一个完整 Seedance 制作包。
- 先询问并锁定 Seedance 模型：当前约定 mini 单次 10 秒、fast 单次 15 秒；实际使用前核对当前界面，再用 `projectctl.py seedance-model --set ... --reviewer "用户本轮明确选择"` 记录。
- 每个生成单元同时满足：总参考文件 ≤ 10、图片 ≤ 9、视频 ≤ 3、音频 ≤ 3、视频和音频参考合计 ≤ 15 秒。
- 每个生成单元必须在 `generation-units.csv` 登记覆盖镜头、当前场景和全部出镜人物，并上传每个场景视角及每个人物三视图；任一必需参考缺失时 P5B 不得通过。再按必要性上传关键帧、动作参考和音色锚点。
- 中文总制作包必须包含“角色音色提示词”总表；每个生成单元的完整提示词都必须重复写入对应角色的 `【音色】` 段，不能写“同上”“见总表”“沿用上文”等省略写法，即使选择首段截取也必须保留完整音色文字。
- 整个项目固定同一视频模型和核心参数。每集或独立短片当前只保留一个中文 Seedance 总制作包，直接包含全部参考文件清单、镜头分组、每个生成单元的完整提示词、输出命名和回传要求，不拆成多个零散提示词文件。重做时把旧包移入该作品单元的 `归档/Seedance制作包/`，主目录只留当前包。
- 以 `目标时长 ÷ 模型单次上限` 向上取整作为理论最少生成次数，在连续性和参考文件允许时尽量合并相邻镜头，用足单次时长。
- 用户只回传视频；执行 Agent 自行检测实际文件规格，不要求设置截图或参数证明。

## 声音、字幕与编辑

- AI 视频优先使用 Seedance 原生对白和音效。固定音色提示词模式在每个角色所有视频提示词中使用同一段音色描述；首段截取模式从该角色第一段清晰对白提取临时锚点，Gate C 声音审核通过后正式锁定。
- 如果 Seedance 音频参考不能稳定复用，使用用户批准的外部 TTS 或用户提供的音频重新配音，重新对齐口型、字幕、音效和对白。剪辑工具选择不代替配音方案确认。
- 全片不使用背景音乐。原生音效优先；缺失的非音乐音效使用已授权的本地音效文件补齐，并登记到补位表。
- 字幕只显示对白正文，不显示角色名；白字黑边，下沿五分之一居中，720p 34px，思源黑体 SemiBold，缺字体回退微软雅黑。单条最多 2 行、每行约 18 个中文字符、至少显示 1 秒。
- 进入每个作品单元的 P6 前必须询问由 Remotion 插件剪辑还是由用户自行剪辑，并用 `projectctl.py editing-owner --unit <作品单元> --set remotion|user --reviewer "用户本轮明确选择"` 记录；未记录或旧值 `codex` 残留时 P6 校验必须失败。
- 选择 `remotion` 时直接调用 Remotion 插件并阅读 [Remotion 剪辑规则](references/remotion-editing.md)，不另建 Remotion 包装脚本或编排层。先通过插件检查 Node.js、npm/npx、Git、Remotion 版本、Studio 中的 Composition 和 `ffprobe`，把结果写入当前单元的 `07_剪辑/edit-plan.md`；预检失败时停止，由用户选择安装依赖或改为自行剪辑。通过预检后，在当前作品单元的 `07_剪辑/remotion/` 建立工程；每个镜头必须是独立可编辑节点，分别渲染无字幕母版和烧录字幕版。
- 选择 `user` 时不创建或覆盖用户时间线，只交付剪辑计划、镜头时间线、音效补位表、字幕和回传要求。
- 每个交付单元保留无字幕母版、烧录字幕版和外挂 SRT/ASS。用户自行剪辑仍须回传 720p 成片、字幕和剪辑说明，由执行 Agent 完成 Gate C。
- P7 必须用 `ffprobe` 实测当前作品单元 `08_质检/qc-media.csv` 中登记的无字幕母版和烧录字幕版：MP4 容器、H.264、AAC、有效时长，并按项目画幅校验精确尺寸，例如 16:9 为 1280×720、9:16 为 720×1280、1:1 为 720×720。无法解码或规格不符时不得标记 P7 完成。`ffprobe` 不在 PATH 时通过环境变量 `FFPROBE_PATH` 指定。
- P8 必须重新解码最终交付的视频，不能只读取 P7 结果。交付清单中的母版和字幕版必须与 P7 登记文件同路径，或具有完全相同的内容哈希；字幕范围以重新解码的最终烧录字幕版时长为准。

## 状态与恢复

项目状态写入 `state.json`。生成每个阶段后运行 `validate`，通过后标记 `ready`。P5B 主目录必须只有一个当前 Seedance 总制作包，旧包归档。旧文件不覆盖。到达闸门时停止并请求用户审核；通过后运行 `gate` 记录批准来源。

项目状态和关键帧交接必须从项目文件恢复，不依赖旧聊天记忆。主控是唯一状态写作者。除子 agent 路径外，手动并行、手动顺序和后台自动均通过 `context_runner.py` 执行。任何单个上下文都最多查看 10 张图像、最多制作 3 张关键帧。

旧版项目如果仍使用根目录 `state.json`、`project.yaml`、`story/`、`visual/`、`episodes/` 和 `生成素材/`，先运行 `projectctl.py migrate-layout --project "<项目>" --confirm`。迁移会移到 `_系统文件`、`01_故事与设定`、`03_共享素材`、`04_分集制作`、`05_交付成片` 和 `95_旧版与返工`，并同步图片总览；遇到同等目标冲突时停止，不覆盖已有文件。仅作品级 `edit/`、`qc/`、`delivery/` 残留时，指定作品单元运行 `migrate-unit-artifacts`。旧项目级 `context_mode` 和 `editing_owner` 不会自动继承，必须按集重新确认。

P5A 开始前必须展示并等待用户选择：

```text
请选择关键帧制作途径：
1. 子 agent 并行：主控启动子 agent，最多同时 3 个
2. 手动并行：主控生成当前批次的开场白，用户手动开启多个上下文
3. 手动顺序：每次只准备下一条开场白
4. 后台自动：用户授权后通过已配置的 Agent CLI 启动隔离会话
```

用户选择后记录：

```powershell
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set subagent --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set manual_parallel --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set manual_sequential --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set background --reviewer "用户本轮明确选择"
```

选择 `subagent` 时执行：

```powershell
python scripts/keyframe_agents.py prepare --project "<项目>" --batch "1" --agents 3
python scripts/keyframe_agents.py status --project "<项目>" --batch "1"
python scripts/keyframe_agents.py collect --project "<项目>" --batch "1"
```

`prepare` 在 `_系统文件/交接记录/子Agent/批次-<编号>/运行-<编号>/` 下生成每个 agent 的 `启动提示词.md`、`任务.json` 和 `result.json`。主控读取 `批次计划.json`，调用宿主实际的子 Agent、任务或独立上下文能力，把对应 `启动提示词.md` 作为任务消息；优先使用不继承父对话历史的模式。最多同时启动 3 个，子 agent 不得再创建下级 agent；若宿主没有相应能力，暂停并展示待启动提示词，不得假装已经执行。

子 agent 完成后，主控先运行 `status` 确认全部 `ready`，再运行 `collect`。合并工具会核对编号、目标路径、3 张上限、9 张批次上限、图片可解码性和 1080p，并由主控唯一写入 `keyframes.csv`。随后由主控生成本批拼版、运行 P5A 校验并标记 `ready`；当前批次达到 9 张或计划总数全部完成时才请求 Gate K。未满 9 张且计划未完成时，继续运行下一次 `prepare`。

选择 `manual_parallel` 时，完成当前上下文的 3 张后运行 `context_runner.py`，一次生成当前 9 张批次剩余任务的全部开场白，由用户手动开启。选择 `manual_sequential` 时，每次只生成下一条开场白。选择 `background` 时，先查看不带 `--execute` 的启动计划，用户授权后才可启动隔离后台会话。使用 `context_runner.py` 的流程不能描述为已经使用子 agent。

具体命令见 [Agent 执行协议](references/agent-operating-model.md)，各宿主兼容方式见 [Agent 兼容说明](references/agent-compatibility.md)。素材格式见 [素材生成规范](references/craft/04-assets.md)，编剧方法见 [编剧诊断](references/craft/01-screenwriting.md)，Seedance 提示词方法见 [Seedance 制作](references/craft/03-seedance.md)，Remotion 剪辑见 [Remotion 剪辑规则](references/remotion-editing.md)，镜头与表演词汇见 [提示词素材库](references/prompt-atlas/00-index.md)。

## 结束条件

只有以下条件全部满足才能说项目完成：

- 当前交付单元通过 Gate C。
- 无字幕母版、烧录字幕版和外挂字幕真实存在并可读取，并且三者清单版本号与文件名版本号完全一致。P8 会解析 SRT/ASS，要求至少一个带文字的有效字幕块，起止时间递增，最后结束时间不超过成片时长。
- 无阻断问题、无待添加音效、无背景音乐、无模型生成文字残留。P8 扫描 `03_共享素材`、`04_分集制作`、`05_交付成片` 和当前作品单元的 `09_交付` 后，不存在封面、缩略图、海报、片头片尾、整季合并、合集、混剪或任何预告类文件。
- 文件为本地可播放的 720p MP4/H.264/AAC。
- 所有源文件、生成记录、凭证删除记录和交付清单已归档。

执行 Agent 到本地交付为止，不登录平台、不上传、不填写简介、不执行发布。
