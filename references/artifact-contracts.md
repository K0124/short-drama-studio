# 项目产物契约

每个项目是独立目录。`state.json` 由 `projectctl.py` 管理，不手工伪造状态。

## 目录

```text
<project>/
├── .gitignore
├── 00_项目首页/
│   ├── 从这里开始.md
│   └── 创作简报.md
├── 01_故事与设定/
│   ├── 故事圣经.md
│   ├── 总大纲.md
│   ├── 视觉设定.md
│   ├── 人物设定.yaml
│   └── 场景设定.yaml
├── 02_图片总览/
│   ├── 01_人物三视图/
│   ├── 02_场景图/
│   └── 03_关键帧/SHORT_独立短片或EP01_第01集/
├── 03_共享素材/
│   ├── 人物/CHR-001_角色名/服装A/
│   │   ├── 三视图_v001.png
│   │   └── 全身照_v001.png
│   ├── 场景/LOC-001_地点名/
│   │   ├── 基础视角A_v001.png
│   │   └── 补充视角B_v001.png
│   └── 用户原始素材/
├── 04_分集制作/EP01_第01集/
│   ├── 01_剧本/screenplay.md
│   ├── 02_分镜/storyboard.md
│   ├── 03_提示词/
│   │   ├── prompt-draft.md
│   │   ├── 第01集-Seedance制作包-v001.md
│   │   ├── generation-units.csv
│   │   ├── references.csv
│   │   └── returned-videos.csv
│   ├── 04_关键帧/
│   │   ├── keyframe-plan.csv
│   │   ├── keyframes.csv
│   │   └── EP01_KF001_SH001_起始_v001.png
│   ├── 05_视频/01_原始生成/
│   ├── 05_视频/02_裁切镜头/
│   ├── 06_声音/01_配音/
│   ├── 06_声音/02_音效/
│   ├── 07_剪辑/
│   │   ├── edit-plan.md
│   │   ├── timeline.csv
│   │   ├── sound-cues.csv
│   │   └── remotion/
│   ├── 08_质检/
│   │   ├── qc-report.md
│   │   ├── qc-state.yaml
│   │   └── qc-media.csv
│   ├── 09_交付/
│   │   ├── delivery-manifest.yaml
│   │   └── retrospective.md
│   └── 归档/Seedance制作包/
├── 05_交付成片/EP01_第01集/
│   ├── 第01集-无字幕母版-v001.mp4
│   ├── 第01集-烧录字幕-v001.mp4
│   └── 第01集-字幕-v001.srt
├── 95_旧版与返工/
└── _系统文件/
    ├── project.yaml
    ├── state.json
    ├── .secrets/image-api.local
    ├── 制作记录/
    │   ├── assets.csv
    │   └── generation-log.md
    └── 交接记录/
        ├── 子Agent/
        └── 拼版/
```

独立短片把 `EP01_第01集` 替换为 `SHORT_独立短片`，内部不拆成剧集。`07_剪辑/`、`08_质检/` 和 `09_交付/` 始终属于当前作品单元，不能放在项目根目录共用。

`02_图片总览` 只保存同名查看副本。人物三视图、场景图和关键帧的主文件分别位于 `03_共享素材` 与 `04_分集制作`。P3、P5A 标记 ready 时会自动同步；也可运行 `projectctl.py image-overview --project "<项目>"`。总览副本不能作为 Seedance、Remotion、P7 或 P8 的制作输入。

每集主目录只保留一个当前中文总制作包。它必须同时包含完整角色音色提示词总表、参考文件清单、生成单元表和每个生成单元带 `【音色】` 段的完整提示词。重做时新包使用更高版本，旧包移入 `归档/Seedance制作包/`；归档包不参与当前校验。

## 命名

面向用户查找的素材目录和文件名尽量使用中文。`project.yaml`、`state.json`、`manifest.json` 等机器控制文件保留稳定技术名，并统一放在 `_系统文件` 或对应作品单元中，便于脚本读取。

推荐媒体路径：

```text
03_共享素材/人物/CHR-001_林默/服装A/全身照_v001.png
03_共享素材/人物/CHR-001_林默/服装A/三视图_v001.png
03_共享素材/场景/LOC-001_咖啡馆/基础视角A_v001.png
03_共享素材/场景/LOC-001_咖啡馆/补充视角B_v001.png
04_分集制作/EP01_第01集/04_关键帧/EP01_KF001_SH001_起始_v001.png
04_分集制作/EP01_第01集/05_视频/01_原始生成/EP01_生成单元001_v001.mp4
04_分集制作/EP01_第01集/05_视频/02_裁切镜头/EP01_SH001_成片素材_v001.mp4
04_分集制作/EP01_第01集/06_声音/01_配音/EP01_角色CHR-001_配音_v001.wav
04_分集制作/EP01_第01集/06_声音/02_音效/EP01_门声_v001.wav
05_交付成片/EP01_第01集/第01集-无字幕母版-v001.mp4
05_交付成片/EP01_第01集/第01集-烧录字幕-v001.mp4
05_交付成片/EP01_第01集/第01集-字幕-v001.srt
```

共享人物和场景的主文件放在 `03_共享素材`；单集制作文件放在 `04_分集制作/<作品单元>`；最终成片放在 `05_交付成片/<作品单元>`。保留编号和 `v001` 版本号，中文说明放在编号之后或之前，不能覆盖旧版本。

版本化制作产物以文件名末尾的 `vNNN` 数字识别版本，不按修改时间判断。P5B 主目录只允许一个当前 `Seedance制作包`；其他版本必须归档。旧文件不得覆盖。

## 编号

```text
EP01-SC003
EP01-SH012
EP01-GEN001
CHR-001-COST-A
LOC-001-VIEW-A
EP01-KF001
```

## project.yaml

```yaml
title: "剧名"
format: series
production_mode: ai_video
language: zh-CN
aspect_ratio: "16:9"
target_total_seconds: 600
episode_duration_seconds: 55
episode_count: pending
audience: "受众"
platform: "平台"
genre: "类型"
visual_style: "用户确认的画风"
budget_cap: "用户确认"
deadline: "用户确认"
reviewer: "用户确认"
rights_clearance: confirmed
ai_disclosure: metadata_only
output_resolution: 720p
video_codec: h264
audio_codec: aac
background_music: false
opening_closing: false
cover: false
story_source: pending
narration_mode: pending
character_assets_source: pending
style_alignment: pending
image_api_approval: pending
image_api_provider: pending
voice_mode: pending
seedance_model: pending
```

P0 的 `language`、`aspect_ratio`、`visual_style`、`budget_cap`、`deadline`、`reviewer`、`rights_clearance` 和 `ai_disclosure` 必须来自用户明确回答，不得静默使用默认值。Gate S 校验会拒绝缺失项。

阶段决策使用：

```powershell
python scripts/projectctl.py decide --project "<项目>" --key story_source --value user_material --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key narration_mode --value not_used --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key character_assets_source --value user_provided --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key style_alignment --value keep --reviewer "用户本轮明确选择"
python scripts/projectctl.py image-api --project "<项目>" --provider "<用户选择的接口>" --reviewer "用户本轮明确选择接口与费用"
```

允许值：`story_source` 为 `user_material / agent_proposals / mixed`；`narration_mode` 为 `allowed / not_used`；`character_assets_source` 为 `user_provided / generate / mixed`；`style_alignment` 为 `keep / convert / not_applicable`。`codex_proposals` 作为旧项目兼容值保留。`image-api` 会同时记录接口名称和用户授权。

每个作品单元在 `state.json` 中分别保存以下决策：

```yaml
decisions:
  context_mode: pending
  context_mode_confirmed: false
  editing_owner: pending
```

每个作品单元第一次进入 P5A 时，必须询问用户选择一种制作途径，再通过 `context-mode --unit <作品单元> --set <模式>` 写入该单元并把 `context_mode_confirmed` 设为 `true`：

- `subagent`：主控用 `keyframe_agents.py prepare` 创建任务，宿主启动子 agent；每个 agent 最多 3 张，最多 3 个并发，主控统一 `collect`。
- `manual_parallel`：为当前 9 张批次剩余的上下文一次性生成全部开场白，由用户手动开启。
- `manual_sequential`：每次只准备下一条开场白，用户逐个开启。
- `background`：先输出当前作品单元的启动计划，用户授权后由 `context_runner.py --unit ... --execute` 启动后台 执行 Agent 会话。

不得把任何一种模式设为默认，也不得因旧配置残留跳过询问。除 `subagent` 外，其余模式都通过 `context_runner.py` 执行，不得描述为子 agent。

记录时必须提供用户确认来源：`context-mode --unit ... --set ... --reviewer "用户本轮明确选择"`。

`voice_mode` 可取：

- `prompt_only`：同一角色在所有视频中复用同一段完整音色提示词。
- `first_clip_anchor`：第一段清晰对白使用音色提示词生成，再截取音频作为后续锚点。

使用 `voice-mode --set ... --reviewer "用户本轮明确选择"` 记录。`seedance_model` 在用户选择后通过 `seedance-model --set mini|fast --reviewer ...` 写入；`editing_owner` 在 P6 前按作品单元通过 `editing-owner --unit ... --set remotion|user --reviewer ...` 写入。

选择 `remotion` 时，当前作品单元下的 `07_剪辑/remotion/package.json` 和 `07_剪辑/remotion/src/Root.tsx` 必须真实存在，P6 才能通过。选择 `user` 时不要求 Remotion 工程，但必须提供完整时间线、字幕和音效补位表。

选择 `remotion` 时，`07_剪辑/edit-plan.md` 必须填写环境预检结果：Node.js、npm、npx、Git、Remotion 版本、ffprobe、Studio 地址、Master/Release Composition、画幅尺寸与帧率、失败原因与处理。任一项为空时 P6 失败。

旧版项目如果仍使用根目录 `state.json`、`project.yaml`、`story/`、`visual/`、`episodes/` 和 `生成素材/`，先运行完整目录迁移：

```powershell
python scripts/projectctl.py migrate-layout --project "<项目>" --confirm
```

如果只是旧版项目级 `edit/`、`qc/`、`delivery/` 残留，指定作品单元运行：

```powershell
python scripts/projectctl.py migrate-unit-artifacts --project "<项目>" --unit EP01 --confirm
```

迁移遇到同名文件时整体停止，不覆盖现有文件。

## 人物与三视图

每个角色、每个服装版本分别登记：

```yaml
- character_id: CHR-001
  name: "角色"
  costume_id: CHR-001-COST-A
  full_body: "03_共享素材/人物/CHR-001_林默/服装A/全身照_v001.png"  # 可选
  turnaround: "03_共享素材/人物/CHR-001_林默/服装A/三视图_v001.png"
  turnaround_views: [front, side, back]
  visual_status: approved
```

`turnaround` 必须是一张包含正面、侧面、背面的合板，并有合格三视图即可通过角色素材门槛。`full_body` 可选；存在时校验文件，不存在不阻塞 P3。

## 场景

```yaml
- location_id: LOC-001
  name: "地点"
  views:
    - id: LOC-001-VIEW-A
      path: "03_共享素材/场景/LOC-001_咖啡馆/基础视角A_v001.png"
      purpose: "基础视角"
      status: approved
```

每个地点最多 3 个视角。时段、天气变体使用 `variant` 字段，不算新视角。

## 关键帧清单

项目单元在 `state.json` 中保存 `keyframe_plan_total`，进入 P5A 前根据已批准分镜设置：

```powershell
python scripts/projectctl.py keyframes --project "<项目>" --set-planned-total 12
```

`keyframe-plan.csv`：

```text
keyframe_id,shot_id,type,batch_id,target_path
EP01-KF001,EP01-SH001,start,1,04_分集制作/EP01_第01集/04_关键帧/EP01_KF001_SH001_起始_v001.png
EP01-KF002,EP01-SH002,end,1,04_分集制作/EP01_第01集/04_关键帧/EP01_KF002_SH002_结束_v001.png
```

计划行数必须等于 `keyframe_plan_total`。当前制作途径从该文件读取尚未生成的任务，并逐项列出关键帧编号、镜头、类型和目标文件。每个上下文或子 agent 最多分配三张；只有计划末尾不足三张时，才列出实际剩余的 1—2 张。

`keyframes.csv`：

```text
keyframe_id,shot_id,type,path,batch_id,context_id,status
EP01-KF001,EP01-SH001,start,04_分集制作/EP01_第01集/04_关键帧/EP01_KF001_SH001_起始_v001.png,1,context-001,generated
```

三视图、场景图和关键帧会自动同步到 `02_图片总览`。`path` 字段只填 `03_共享素材` 或 `04_分集制作` 中的主文件；图片总览副本不参与关键帧计数、版本状态、Seedance 参考数量或质检。

子 agent 路径中，每个子 agent 只生成指定的 1—3 张，只写自己的目标图片、`result.json` 和可选备注；主控运行 `collect` 唯一写入 `keyframes.csv`。手动和后台路径使用各自独立上下文目录，最终仍由主控合并。累计 9 张后请求一次用户确认；最后不足 9 张单独确认。

## Seedance 参考清单

`generation-units.csv`：

```text
generation_id,shot_ids,scene_ids,character_ids
EP01-GEN001,EP01-SH001;EP01-SH002,LOC-001,CHR-001;CHR-002
```

每个生成单元必须登记覆盖镜头、当前场景和全部出镜人物；多个编号用分号分隔。P5B 会逐项核对该单元是否包含每个场景视角和每个人物三视图的必需图片参考。

`references.csv`：

```text
generation_id,reference_no,kind,path,owner_id,purpose,required,duration_seconds
```

- 每代总文件 ≤ 10
- images ≤ 9
- videos ≤ 3
- audios ≤ 3
- video/audio duration total ≤ 15 秒

## 用户回传

`returned-videos.csv`：

```text
generation_id,path,status,notes
```

用户只回传文件和问题说明，不要求设置截图。执行 Agent 自行检测文件属性。

## 字幕与交付

`qc-media.csv`：

```text
role,path
无字幕母版,05_交付成片/EP01_第01集/第01集-无字幕母版-v001.mp4
烧录字幕版,05_交付成片/EP01_第01集/第01集-烧录字幕-v001.mp4
```

P7 使用当前作品单元 `08_质检/qc-media.csv`，通过 `ffprobe` 逐个读取这两个实际文件，校验 MP4、H.264、AAC 和时长，并按项目画幅校验精确尺寸。16:9 应为 1280×720，9:16 应为 720×1280、1:1 应为 720×720。两版时长差超过 0.5 秒时失败。`FFPROBE_PATH` 可在 `ffprobe` 未加入 PATH 时指定可执行文件。

每个交付单元至少提供：

```text
EP01_MASTER_NOSUB_v001.mp4
EP01_RELEASE_SUB_v001.mp4
EP01_v001.srt
```

无字幕母版、烧录字幕版、外挂字幕必须来自同一剪辑版本。交付清单顶层 `version`、三个交付物各自的 `version` 字段和文件名中的 `vNNN` 数字必须完全一致；版本缺失或混用会阻止 P8。最终视频为 720p MP4/H.264/AAC，保留生成模型原始帧率。

交付目录不得包含任何预告片、先导片、宣传片、片花或营销混剪。

P8 重新解码交付清单中的母版和字幕版，并核对它们与 `qc-media.csv` 是否为同一路径或具有相同 SHA-256 内容。清单填写 `checksum` 时，必须与实际文件一致。P8 实际解析 `.srt` 或 `.ass`：至少一个带文字的字幕块，起止时间格式正确且递增，最后结束时间不得超过最终烧录字幕版时长加 0.5 秒。空字幕、损坏时间码、错误尺寸、冒充成片和超出片尾都会阻止交付。

P8 扫描 `03_共享素材`、`04_分集制作`、`05_交付成片` 和当前作品单元的 `09_交付`，并核对交付清单名称和路径；发现封面、缩略图、海报、片头、片尾、整季合并、合集、混剪、宣传片或预告类交付物时阻止交付。用户原始素材目录不作为成品交付物扫描。
