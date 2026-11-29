# Remotion 剪辑

当用户在 P6 选择 `remotion` 时，直接调用 Remotion 插件并读取本文件。不创建额外的 Remotion 包装脚本、编排器或中间命令层；插件内的创建、时间线、字幕和渲染流程就是执行入口。开始写代码前读取 `remotion-best-practices`；多镜头时间线读取其中的 Video Editing 和 Multi-scene Video，字幕读取 Captions，导出读取 Rendering。

本文件中的 `07_剪辑/`、`08_质检/` 和 `09_交付/` 都相对于当前作品单元，例如 `04_分集制作/EP01_第01集/07_剪辑/`；独立短片则位于 `04_分集制作/SHORT_独立短片/07_剪辑/`。不同作品单元不得共用 Remotion 工程、时间线或字幕。

Remotion 只负责剪辑、字幕、声音拼装和渲染。Seedance 视频仍由用户按生成包制作。若 Remotion 插件不可用，暂停并让用户在“安装插件后继续”和“改为自行剪辑”之间选择，不静默改用其他剪辑软件。

## 一、剪辑责任

P6 只允许两种选择：

- `remotion`：执行 Agent 在项目内建立 Remotion 时间线并完成剪辑。
- `user`：执行 Agent 提供剪辑包，用户自行剪辑并回传成片。

记录用户选择：

```powershell
python scripts/projectctl.py editing-owner --project "<项目>" --unit EP01 --set remotion --reviewer "用户本轮明确选择"
python scripts/projectctl.py editing-owner --project "<项目>" --unit EP01 --set user --reviewer "用户本轮明确选择"
```

不得根据旧项目、模板或上一集自动沿用。旧配置中的 `codex` 不是有效值。

## 二、剪辑输入

开始前确认以下材料真实存在：

- 通过验收的 Seedance 原始视频和镜头入出点
- `07_剪辑/edit-plan.md`
- `07_剪辑/timeline.csv`
- `07_剪辑/sound-cues.csv`
- 已批准的配音、音色锚点和音效
- 字幕正文与时间码
- 项目画幅、帧率、版本号和成片目录

原始生成视频不得移动、覆盖或作为剪辑结果。剪辑只读取副本或稳定路径，并把输出另存到 `05_交付成片/<作品单元>/`。

## 三、环境预检

进入 Remotion 剪辑前直接运行以下检查，不创建包装脚本。预检结果写入当前作品单元的 `edit-plan.md`；任何一项失败都停止 P6。

首次建立工程前，在终端确认：

```powershell
node --version
npm --version
npx --version
git --version
ffprobe -version
```

`ffprobe` 不在 PATH 时，设置 `FFPROBE_PATH` 并确认该可执行文件能返回版本信息。

工程建立并安装依赖后，在 `07_剪辑/remotion/` 内运行：

```powershell
npx remotion versions
npx remotion studio --no-open
```

检查要求：

- `npx remotion versions` 成功，所有 Remotion 包版本一致
- Studio 能启动并生成实际本地地址
- Studio 列表中存在当前作品单元的 `Master` 和 `Release`
- 两个 Composition 的画幅、尺寸和帧率符合项目记录
- 若 Studio 因文件监听上限失败，按 Remotion 插件建议使用 `--webpack-poll 1000` 重试；仍失败则停止并请求用户处理

把实际版本、Studio 地址、Composition 检查结果和失败原因写入 `edit-plan.md`。

## 四、建立 Remotion 项目

当前作品单元的 Remotion 源码放在：

```text
07_剪辑/remotion/
```

如果项目尚不存在，在作品单元的 `07_剪辑/` 内运行：

```powershell
npx create-video@latest --yes --blank --no-tailwind remotion
cd remotion
npm i
npx remotion add @remotion/media @remotion/transitions @remotion/captions
```

每个分集或独立短片建立独立 composition。推荐 ID：

```text
EP01-Master
EP01-Release
```

独立短片使用 `SHORT-Master` 和 `SHORT-Release`。

Composition 的宽高由项目画幅决定，必须输出 720p。帧率使用项目批准的输出帧率；源视频帧率不一致时先统一并记录转换，不从混合帧率素材直接拼时间线。

## 五、媒体管理

Remotion 通过 `public/` 和 `staticFile()` 访问媒体。需要进入 Remotion 的视频、音频、字幕和图片可复制或链接到 `07_剪辑/remotion/public/`，但项目主文件仍以 `03_共享素材`、`04_分集制作` 或 `05_交付成片` 中的文件为准，不能使用 `02_图片总览` 副本。

`timeline.csv` 的每个 `asset_path` 必须指向项目内真实文件。Remotion 的素材映射不得指向临时下载目录、聊天附件缓存或无法复现的外部路径。

## 六、可编辑时间线

每个镜头必须是独立、具名的 JSX 节点，不得用 `.map()` 或循环批量生成可编辑镜头。

默认使用 `TransitionSeries` 进行顺序剪辑，让修改一个镜头的时长后自动移动后续镜头：

```tsx
import { Video } from "@remotion/media";
import { TransitionSeries } from "@remotion/transitions";
import { staticFile } from "remotion";

export const EpisodeTimeline = () => {
  return (
    <TransitionSeries name="正片时间线">
      <TransitionSeries.Sequence name="SH001" durationInFrames={120}>
        <Video
          src={staticFile("第01集-生成单元001-v001.mp4")}
          trimBefore={0}
        />
      </TransitionSeries.Sequence>
      <TransitionSeries.Sequence name="SH002" durationInFrames={90}>
        <Video
          src={staticFile("第01集-生成单元001-v001.mp4")}
          trimBefore={120}
        />
      </TransitionSeries.Sequence>
    </TransitionSeries>
  );
};
```

实际实现要求：

- 数值帧和素材路径使用项目真实值，不保留示例占位。
- 每个镜头使用描述性名称，与 `timeline.csv` 的 `shot_id` 对应。
- 默认硬切。只有已批准分镜要求时才添加 Remotion transition。
- 需要独立拖动单个镜头时，可以改用独立定位的 `<Video>` 和硬编码 `from`、`trimBefore`、`durationInFrames`。
- 场景较多时，每个场景一个组件文件，再由主时间线按顺序引用。
- 不在组件渲染时读取桌面文件或动态计算剪辑点。剪辑点必须来自已登记的 `timeline.csv` 并落成可审查的代码常量。

## 七、声音

使用 `@remotion/media` 的 `<Audio>` 导入已批准音频。对白、环境声、动作声和必要音效分别建轨，声音补位以 `sound-cues.csv` 为准。

- 对白和配音按镜头时间码裁切、延迟和音量调整。
- 原始视频内音轨可静音，再用独立 `<Audio>` 保留或替换声音。
- 环境声和动作声不得盖住对白。
- 全片不使用背景音乐。
- 不能以“Remotion 可以放音乐”为理由新增歌曲、旋律或节拍轨道。

Seedance 原生音色不稳定时，使用用户已批准的外部 TTS 或用户提供的音频文件，并把实际文件、参数和版本登记到声音档案。不得声称 Remotion 插件本身已经生成角色配音。

## 八、字幕

字幕单独实现，不在视频素材中预烧。推荐把 SRT 放入 `07_剪辑/remotion/public/`，用 `@remotion/captions` 的 `parseSrt()` 读取。

建立两个 composition：

- `Master`：只含画面和声音，无字幕，用于无字幕母版。
- `Release`：同一条时间线加字幕层，用于发布版。

两个字幕版本必须共用同一份字幕正文和时间码。样式要求：

- 720p 时字号 34px
- 白字黑边
- 下沿五分之一居中
- 思源黑体 SemiBold，缺字体回退微软雅黑
- 单条最多两行，每行约 18 个中文字符
- 单条至少显示 1 秒
- 不显示角色名

Remotion 只负责烧录字幕版；外挂 SRT/ASS 仍作为独立交付物保存。字幕层必须可单独关闭，不能覆盖无字幕母版。

## 九、预览与导出

先启动 Remotion Studio 检查时间线：

```powershell
npx remotion studio --no-open
```

检查每个镜头起止、转场、对白、字幕、音量、黑帧和缺镜。确认后分别渲染：

```powershell
npx remotion render EP01-Master "<成片目录>/第01集-无字幕母版-v001.mp4"
npx remotion render EP01-Release "<成片目录>/第01集-烧录字幕-v001.mp4"
```

渲染参数按当前 Remotion CLI 实际帮助执行。最终文件必须是 720p MP4、H.264 视频和 AAC 音频，帧率与项目记录一致。渲染完成后使用 `ffprobe` 实测两版文件，时长差不得超过 0.5 秒。

输出版本号递增，不覆盖旧成片。Remotion 工程、时间线、素材映射和渲染命令写入 `07_剪辑/edit-plan.md`，以便后续修改和复现。

## 十、用户自行剪辑

用户选择 `user` 时，执行 Agent 不创建或覆盖用户的 Remotion 工程。必须交付：

- 按镜头顺序排列的 `timeline.csv`
- 每个镜头的素材路径、入点、出点、目标时长和转场
- `sound-cues.csv` 和精确音效补位表
- 字幕正文、时间码、SRT/ASS 和烧录样式
- 720p、H.264、AAC、无背景音乐和无预告片要求
- 成片、无字幕母版、烧录字幕版和回传命名

用户回传后仍由执行 Agent 执行 P7 和 Gate C。不得把“用户已经剪完”当成质检通过。

## 十一、完成条件

- 当前作品单元的 `07_剪辑/remotion/package.json` 和 `07_剪辑/remotion/src/Root.tsx` 存在
- 每条 `timeline.csv` 镜头都能在 Remotion 时间线中定位
- Master 和 Release 使用同一条时间线
- 两个视频真实存在，通过 `ffprobe`
- 无字幕母版确无字幕，发布版字幕与 SRT/ASS 一致
- 无背景音乐、缺镜、黑帧、冻结帧、口型错位或待补音效
- 所有成片版本号一致
