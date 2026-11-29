# 《{{TITLE}}》剪辑计划

作品单元：{{UNIT_ID}}

## 剪辑方式

- 剪辑方式：pending
- 可选值：`remotion` / `user`
- 用户自行剪辑时：回传成片、外挂字幕和剪辑说明，由执行 Agent 做 Gate C 质检

## 目标规格

- 画幅：{{ASPECT_RATIO}}
- 输出：720p MP4 / H.264 / AAC
- 帧率：沿用项目批准的剪辑帧率；混合帧率素材先统一
- 单集时长：分集短剧 50—60 秒；独立短片按项目目标时长
- 无背景音乐、无片头片尾、无任何预告片

## 时间线

| 序号 | 镜头 | 素材路径 | 入点 | 出点 | 转场 | 对白/音效 | 字幕 | 备注 |
|---|---|---|---|---|---|---|---|---|

## Remotion 工程

仅在剪辑方式为 `remotion` 时填写。

- 工程目录：`07_剪辑/remotion/`
- 主 Composition：`<作品单元>-Master`
- 字幕 Composition：`<作品单元>-Release`
- 时间线组件：`src/<作品单元>Timeline.tsx`
- 字幕组件：`src/<作品单元>Captions.tsx`
- 原始素材映射：
- 声音映射：
- 渲染命令：
- 最后检查的 Studio 地址：

每个镜头必须是独立、具名、可编辑的 JSX 节点。默认使用 `TransitionSeries`，数值帧和素材路径使用真实值。

## Remotion 环境预检

- Node.js：
- npm：
- npx：
- Git：
- Remotion 版本：
- ffprobe：
- Studio 地址：
- Master Composition：
- Release Composition：
- 画幅、尺寸与帧率：
- 失败原因与处理：

## 字幕

- 720p，34px
- 白色文字、黑色描边、下沿五分之一居中
- 思源黑体 SemiBold，缺字体时回退微软雅黑
- 单条最多 2 行，每行约 18 个中文字符，至少 1 秒
- Master 不含字幕，Release 使用同一条时间线叠加字幕
- 外挂 SRT/ASS 与烧录字幕版本一致

## 输出

- 无字幕母版
- 烧录字幕版
- 外挂 SRT/ASS

## 用户自行剪辑交付

- 镜头顺序、素材路径、入点、出点和目标时长
- 音效补位表
- 字幕正文、时间码和烧录样式
- 成片、无字幕母版和烧录字幕版的版本命名
- 回传后仍须完成 P7 和 Gate C

## 待办

- [待填写]
