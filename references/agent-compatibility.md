# Agent 兼容说明

## 核心兼容条件

短剧总控台的核心由 Markdown 规则、项目文件和 Python CLI 组成。宿主只需具备：

- 读取和写入项目文件
- 运行 Python 3.11+
- 执行 Git、`ffprobe` 等可选本地工具
- 能够向用户提问并等待明确选择

不要求特定模型、特定 Agent SDK 或特定子 Agent API。

## 通用工作方式

1. Agent 先读取 `AGENTS.md`、`SKILL.md` 和当前项目的控制文件。
2. Agent 使用 `projectctl.py status / next` 恢复进度。
3. Agent 只处理当前阶段，生成产物后运行校验。
4. Agent 在闸门处停止并请求用户明确批准。
5. 所有状态写回项目文件，新会话可继续。

## 可选能力

| 能力 | 有该能力时 | 没有该能力时 |
|---|---|---|
| 子 Agent | 使用 `keyframe_agents.py prepare / status / collect` | 选择手动并行或手动顺序 |
| 后台 Agent CLI | 配置 `context_runner.py --agent-command` | 由用户手动开启上下文 |
| 图片生成工具 | 按用户授权调用 | 用户提供图片或外部生成结果 |
| Remotion | 自动建立剪辑工程 | 用户自行剪辑并回传 |
| `ffprobe` | 自动检查媒体规格 | 安装工具后再完成技术质检 |

能力缺失不等于流程可以跳过。应降低自动化程度，或明确阻塞并请求用户处理。

## 后台命令适配

后台自动模式通过命令模板接入任意 Agent CLI。示例：

```powershell
python scripts/context_runner.py `
  --project "<项目>" `
  --unit EP01 `
  --batch "1" `
  --context-id "ctx-001" `
  --agent-command "<Agent CLI>" `
  --agent-arg "<参数>" `
  --agent-arg "{prompt_file}"
```

可用占位符：

- `{project}`：项目绝对路径
- `{prompt}`：完整任务提示词
- `{prompt_file}`：写入交接目录的后台任务提示词文件

未配置 `--agent-arg` 时，后台模式沿用 Codex CLI 的默认参数。

