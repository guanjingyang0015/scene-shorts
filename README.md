# Scene Shorts · 真人口播自动剪辑

把一段竖屏口播交给 Codex。讲观点时看人，讲操作时看物件，讲到结果时给观众几秒看清变化。

一个可直接安装的 Codex Skill，附本地 Python 工具、中文导演指南与离线自测。支持 9∶16 影片、逐句字幕、混音、三种比例封面和发布文案。

[安装到 Codex](#安装到-codex) · [本机试跑](#本机试跑) · [稳像与构图](scene-shorts/references/framing.md) · [更新记录](CHANGELOG.md)

## 安装到 Codex

把下面这句话发给 Codex。

> 请用 $skill-installer 从 https://github.com/guanjingyang0015/scene-shorts/tree/main/scene-shorts 安装 scene-shorts。检查本机 Python 和字体，并在临时目录执行一次离线自测。不要上传我的素材。

也可以克隆仓库，把里面带 SKILL.md 的 `scene-shorts` 子目录复制到 `~/.codex/skills/`。若已有同名版本，先保留本地修改。重启 Codex 后输入 `$scene-shorts`。

## 第一条视频

> $scene-shorts 请听完我附上的真人口播，按实录配字幕。剪成一条适合手机看的视频。讲到给窗帘换颜色时，固定客厅照片，只让窗帘换色。人物让开窗户。先做 8 秒试剪，保留原声，不发布。

附上你的实录。可以选填品牌、目标观众、平台、希望参考的旧片。只要脚本时说“只给口播词”。需要整片时直接说明。新主题由 Codex 结合你的内容规划分镜和制作可用素材。

| 工序 | 本地工具和指南 |
|---|---|
| 剪停顿、恒定帧率、按时间放音效 | [prepare.py 与 captions.py](scene-shorts/references/prepare.md) |
| 绿幕或普通背景抠像 | [matte.py](scene-shorts/references/matte.md) |
| 稳机位，保留自然动作 | [steady.py](scene-shorts/scripts/steady.py) |
| 分开核算真人可见、近景、最长连续近景 | [measure.py 与 framing.py](scene-shorts/references/framing.md) |
| 场景、前后景遮挡、字幕与导出 | [合成格式和运行命令](scene-shorts/references/production.md) |
| 检查解码、抽帧、音轨，制作封面 | [audit.py](scene-shorts/scripts/audit.py) · [封面与文案](scene-shorts/references/publishing.md) |

## 本机试跑

推荐 Python 3.11–3.12，使用独立虚拟环境。以下命令在仓库根目录执行。Windows 可以把激活命令换成 `.venv\Scripts\Activate.ps1`。

~~~sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r scene-shorts/scripts/requirements.txt
python -B scene-shorts/scripts/demo.py ../scene-check-01
python -B scene-shorts/scripts/framing.py scene-shorts/examples/framing.json
python -B scene-shorts/scripts/test_framing.py
~~~

自测目标必须是新目录。查看 `../scene-check-01/render/film.mp4`、`render/contact.jpg` 和 `covers/`。这个 4 秒无声样片使用几何标记验证绿幕、图层、字幕和编码。装好中文字体后，可以给 demo.py 加 `--zh` 并换一个新目录。

## 使用边界

- 原片、第三方音乐、商用字体、模型权重和任何个人项目都不随仓库分发。普通背景抠像另需兼容的本地 RVM 模型和 ONNX Runtime，使用前请核对各自许可证。
- 本地脚本不自动上传视频，也不自带语音识别、绘图或配乐服务。听录、审美选择和口型复核需要助手或剪辑者参与。外部服务是否可用取决于你的环境与授权。
- 稳像针对平移抖动，手持大旋转、变焦和运动模糊需另行检查。构图数值可由人工标注，也可使用单独提供的本地 YuNet 模型估算后复核。示例比例不构成所有短片的统一目标。

提交改进请附合成测试或复现步骤。不要提交客户素材、凭据或真实聊天记录。代码和文档采用 [MIT 许可](LICENSE)。
