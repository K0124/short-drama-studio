# 短剧总控台：Agent 通用入口

本仓库是 Agent 中立的短剧制作系统。任何能够读取文件、写入文件并运行 Python 的 AI Agent 都可以使用；Codex、Claude Code、Cursor、Copilot、Gemini CLI 等只是不同的宿主。

## 首次进入

1. 完整读取 `SKILL.md`。
2. 读取 `references/agent-operating-model.md`。
3. 根据任务读取 `references/artifact-contracts.md`、`references/production-workflow.md` 和当前阶段需要的资料。
4. 对已有项目运行：

```powershell
python scripts/projectctl.py status --project "<项目目录>"
python scripts/projectctl.py next --project "<项目目录>"
```

5. 每次只推进 `next` 返回的一个阶段。

## 宿主能力

- **主控 Agent**：唯一可以修改 `state.json`、记录闸门和合并关键帧结果的 Agent。
- **工作 Agent**：只处理任务包指定的 1—3 张关键帧，只写自己的目标文件和 `result.json`。
- **子 Agent 能力**：只有宿主真实提供任务启动能力时才能选择 `subagent` 模式；不支持时必须让用户改选手动并行、手动顺序或后台自动。
- **后台 Agent 能力**：默认适配器使用 Codex CLI，也可通过 `context_runner.py --agent-command` 和 `--agent-arg` 接入其他 Agent。

不得把“可以生成开场白”描述成“已经启动子 Agent”，也不得把机器自检记录成用户批准。

## 固定约束

- 所有阶段决策、配额、审核闸门和完成条件以 `SKILL.md` 与 `references/` 为准。
- 项目状态必须从文件恢复，不依赖旧聊天记忆。
- 生成图片、视频或调用付费接口前，必须取得用户对接口、费用和额度范围的明确授权。
- 不把 API Key、Token、密码或其他凭证写入项目清单、日志、Git 或交付物。
- 到本地交付为止；不登录内容平台、不发布视频、不填写平台简介。

## Agent 适配

- Codex：可将仓库安装到 `~/.codex/skills/short-drama-studio`，使用 `$short-drama-studio` 调用。
- Claude Code：在仓库根目录打开会话，`CLAUDE.md` 会指回本文件。
- Gemini CLI：在仓库根目录打开会话，`GEMINI.md` 会指回本文件。
- GitHub Copilot / Cursor 等：打开仓库并明确要求 Agent 遵循 `AGENTS.md`；也可使用 `.github/copilot-instructions.md`。
- 通用 Agent：把本文件、`SKILL.md` 和命令行工具一起提供给 Agent，无需插件 SDK。

