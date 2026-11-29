# Agent 执行协议

## 每轮循环

1. 运行 `status` 和 `next`。
2. 只读取当前阶段需要的规则和已批准上游文件。
3. 生成或修正当前阶段产物。
4. 运行 `validate --stage <阶段>`。
5. 通过后运行 `stage --status ready`。
6. 到达 S、A1、A2、B、K、C 时停止，等待用户明确批准。
7. 用户批准后运行 `gate --approve`，保存批准来源。

P5B 制作包重做时递增 `vNNN`，先创建新包，再把旧包移到当前作品单元的 `归档/Seedance制作包/`；主目录必须始终只有一个当前总包。不得用修改时间或“最终版”等名称代替稳定版本号。

P5B 的 `generation-units.csv` 必须列出每个生成单元覆盖的镜头、场景和全部出镜人物。`references.csv` 缺任一场景视角或人物三视图时，P5B 保持阻塞。

## 常用命令

```powershell
python scripts/projectctl.py status --project "<项目>"
python scripts/projectctl.py next --project "<项目>"
python scripts/projectctl.py validate --project "<项目>" --stage P3
python scripts/projectctl.py stage --project "<项目>" --stage P3 --status ready --note "已生成并校验"
python scripts/projectctl.py gate --project "<项目>" --gate B --approve --reviewer "用户本轮明确批准"
python scripts/projectctl.py reopen --project "<项目>" --from P4 --reason "分镜机位调整"
python scripts/projectctl.py credentials purge --project "<项目>" --confirm
python scripts/projectctl.py archive-seedance --project "<项目>" --file "<旧版Seedance总包>"
```

阶段决策必须带用户确认来源：

```powershell
python scripts/projectctl.py decide --project "<项目>" --key story_source --value user_material --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key narration_mode --value not_used --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key character_assets_source --value user_provided --reviewer "用户本轮明确选择"
python scripts/projectctl.py decide --project "<项目>" --key style_alignment --value keep --reviewer "用户本轮明确选择"
python scripts/projectctl.py image-api --project "<项目>" --provider "<用户选择的接口>" --reviewer "用户本轮明确选择接口与费用"
python scripts/projectctl.py seedance-model --project "<项目>" --set mini --reviewer "用户本轮明确选择"
```

直接分集项目在 P1 通过 Gate A1 后运行：

```powershell
python scripts/projectctl.py episodes --project "<项目>" --set-count 12 --reviewer "用户本轮明确选择"
```

## 关键帧批次

每个上下文或子 agent 最多制作 3 张。计划最后只剩 1—2 张时，按实际余量制作，不为凑满 3 张增加画面。开始制作前根据已批准分镜确定本集或独立短片的计划关键帧总数并记录：

```powershell
python scripts/projectctl.py keyframes --project "<项目>" --set-planned-total 12
```

同时建立 `keyframe-plan.csv`，列出每个关键帧的编号、镜头、类型、批次和目标路径。每项任务必须逐项写明具体关键帧，每个上下文或子 agent 最多三张；计划最后不足三张时才列出剩余 1—2 张。

每个上下文完成指定的 1—3 张后停止。主控收集全部结果、生成拼版并合并 CSV；每累计 9 张提交一次：

```powershell
python scripts/projectctl.py gate --project "<项目>" --gate K --batch 1 --approve --reviewer "用户确认"
```

最后一组不足 9 张仍使用下一个批次号。非最后一批批准后，项目回到 P5A 继续下一批；只有已登记关键帧达到计划总数且所有批次均获用户批准，Gate K 才正式完成。此后才能生成 Seedance 制作包。

生成制作包前还要选择并记录角色音色方案：

```powershell
python scripts/projectctl.py voice-mode --project "<项目>" --set prompt_only --reviewer "用户本轮明确选择"
python scripts/projectctl.py voice-mode --project "<项目>" --set first_clip_anchor --reviewer "用户本轮明确选择"
```

`prompt_only` 让同一角色的完整音色提示词在所有视频中复用；`first_clip_anchor` 从该角色第一段清晰对白截取锚点。无论哪种模式，中文总制作包和每个生成单元的完整提示词都必须包含 `【音色】` 段。

每个作品单元第一次进入 P5A 时必须先询问用户选择途径，不得使用默认值：

```powershell
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set subagent --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set manual_parallel --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set manual_sequential --reviewer "用户本轮明确选择"
python scripts/projectctl.py context-mode --project "<项目>" --unit EP01 --set background --reviewer "用户本轮明确选择"
```

`context-mode --unit ... --set` 会把当前作品单元中的 `context_mode_confirmed` 写为 `true`。P5A 校验和所有执行脚本在未确认时必须拒绝启动。

选择 `subagent` 时准备任务包：

```powershell
python scripts/keyframe_agents.py prepare --project "<项目>" --batch "1" --agents 3
```

主控读取 `批次计划.json`，按其中 `agents` 数组逐个调用宿主真实的子 Agent、任务或独立上下文能力，每个任务最多 3 张，最多同时运行 3 个。子 agent 的任务消息使用对应 `启动提示词.md`；子 agent 不得修改 `state.json`、CSV 或其他 agent 目录。宿主不支持子 agent 时暂停并显示待启动提示词。

选择 `manual_parallel`、`manual_sequential` 或 `background` 时使用 `context_runner.py`。手动并行一次准备当前 9 张批次剩余任务的全部开场白；手动顺序每次只准备下一条；后台自动先查看启动计划，用户授权后才加 `--execute`。

```powershell
python scripts/context_runner.py --project "<项目>" --unit EP01 --batch "1" --context-id "<当前上下文>"
```

接入其他 Agent 的后台 CLI 时，用参数模板指定命令：

```powershell
python scripts/context_runner.py `
  --project "<项目>" --unit EP01 --batch "1" --context-id "<当前上下文>" `
  --agent-command "<Agent CLI>" --agent-arg "<工作目录参数>" `
  --agent-arg "{project}" --agent-arg "{prompt_file}" --execute
```

默认继续使用 Codex CLI 的 `exec` 参数。`{prompt}` 传入完整任务文本，`{prompt_file}` 传入已写入交接目录的任务提示词路径。

## 剪辑责任

进入 P6 前必须让用户在两种方式中明确选择：

```powershell
python scripts/projectctl.py editing-owner --project "<项目>" --unit EP01 --set remotion --reviewer "用户本轮明确选择"
python scripts/projectctl.py editing-owner --project "<项目>" --unit EP01 --set user --reviewer "用户本轮明确选择"
```

`remotion` 表示由执行 Agent 直接调用 Remotion 插件，在当前作品单元的 `07_剪辑/remotion/` 内建立时间线并渲染；必须先读取 [Remotion 剪辑规则](remotion-editing.md) 和 Remotion 插件，不另建包装脚本。进入工程前检查 Node.js、npm/npx、Git、Remotion 版本、Studio Composition 和 `ffprobe`，结果写入 `07_剪辑/edit-plan.md`。`user` 表示用户自行剪辑，执行 Agent 只交付剪辑时间线、音效补位、字幕和回传要求。旧值 `codex` 不是有效模式，P6 校验必须要求重新确认。

旧版项目如果仍是根目录 `state.json`、`project.yaml`、`story/`、`visual/`、`episodes/` 和 `生成素材/` 结构，先运行：

```powershell
python scripts/projectctl.py migrate-layout --project "<项目>" --confirm
```

如果仅是根目录残留 `edit/`、`qc/`、`delivery/`，在用户指定作品单元后用以下命令迁移：

```powershell
python scripts/projectctl.py migrate-unit-artifacts --project "<项目>" --unit EP01 --confirm
```

## 生图接口

1. 用户提供接口后，把凭证写入 `<项目>/_系统文件/.secrets/image-api.local`。
2. 验证接口和单张不落盘测试图。
3. 调用后记录接口、模型和参数，不记录密钥。
4. 全部人物、场景和关键帧图片完成且无需补图后，立即执行 `credentials purge --confirm`。
5. 后续补图需要用户重新提供凭证。

## 上下文交接

每批结束必须先生成带编号拼版和 `manifest.json`：

```powershell
python scripts/make_contact_sheet.py --output-dir "<项目>/_系统文件/交接记录/<批次>" --title "<任务名>" "<图片路径>"
```

然后写交接说明：

- 当前集或独立短片
- 本批文件编号和路径
- 已批准状态
- 待生成内容
- 接口和模型
- 下一批任务

同时把机器可读交接写入同一目录：

```powershell
python scripts/projectctl.py handoff --project "<项目>" --output "<项目>/_系统文件/交接记录/<批次>/handoff.json"
```

选择 `subagent` 时，全部子 agent 返回后检查和合并：

```powershell
python scripts/keyframe_agents.py status --project "<项目>" --batch "1"
python scripts/keyframe_agents.py collect --project "<项目>" --batch "1"
```

`collect` 只允许主控调用。它会核对全部 `result.json`、关键帧编号、目标文件、1080p、每个 agent 最多 3 张和每批最多 9 张，然后唯一写入 `keyframes.csv`。合并后由主控生成拼版、运行 P5A 校验；当前批次达到 9 张或计划总数完成时才请求 Gate K，否则继续下一次 `prepare`。

## 外部媒体

- Seedance 视频由用户生成；执行 Agent 只产出制作包并接收视频。
- 用户只回传视频，不要求参数截图。
- 执行 Agent 自行检测文件时长、尺寸和帧率。
- 外部发布不属于本 Skill；到本地交付结束。

P7 需用 `ffprobe` 读取当前作品单元 `08_质检/qc-media.csv` 登记的无字幕母版和烧录字幕版，实测 MP4、项目画幅对应的精确尺寸、H.264、AAC 和时长。若 `ffprobe` 不在 PATH，设置 `FFPROBE_PATH` 指向实际可执行文件。

P8 必须重新解码交付清单中的母版和字幕版，并核对它们与 P7 文件同路径或哈希一致；随后检查版本、解析 SRT/ASS、验证字幕范围，并扫描生成成品区域和当前作品单元的交付目录。

## 完成报告

只报告实际存在的文件。必须区分：

- 已生成并通过审核
- 已生成但待审核
- 只有提示词或任务包
- 被阻塞
- 需要用户提供接口、素材、剪辑或发布
