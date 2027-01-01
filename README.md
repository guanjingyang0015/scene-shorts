# Scene Shorts · 真人口播自动剪辑

把一段竖屏口播交给 Codex。讲观点时看人，讲操作时看物件，讲到结果时给观众几秒看清变化。

一个可直接安装的 Codex Skill，附本地 Python 工具、中文导演指南与离线自测。支持 9∶16 影片、逐句字幕、混音、三种比例封面和发布文案。

[安装到 Codex](#安装到-codex) · [本机试跑](#本机试跑) · [稳像与构图](scene-shorts/references/framing.md) · [更新记录](CHANGELOG.md)

## 安装到 Codex

把下面这句话发给 Codex。

> 请用 $skill-installer 从 https://github.com/guanjingyang0015/scene-shorts/tree/main/scene-shorts 安装 scene-shorts。检查本机 Python 和字体，并在临时目录执行一次离线自测。不要上传我的素材。

也可以克隆仓库，把里面带 SKILL.md 的 `scene-shorts` 子目录复制到 `~/.codex/skills/`。若已有同名版本，先保留本地修改。重启 Codex 后输入 `$scene-shorts`。

## 真人边缘与画面质感

先把讲述者放进实际布景里，检查发丝、眼镜、肩线和衣服纹理。人物缩放使用预乘透明度，能减少原背景混色。可按镜头做局部净色、调色和共同颗粒，印刷风格可选沿人物外缘描线。画框渐隐损伤实心人物时，核验脚本会给出待查帧。

[怎么看出问题](scene-shorts/references/matte.md#人物融合与外描边) · [自然合成和外描边示例](scene-shorts/references/production.md#人物合成参数)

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

## 只改封面和标题

给一段已有内容，再说清受众和看完能做的事。可以直接这样问。

> $scene-shorts 发给刚开始接设计单的人。视频里演示了怎样从三份同名稿中找到客户确认的那张。只给封面字和发布标题。一组从容易发错写，一组从少翻聊天记录写，像同事提醒我一句。选一组，说说封面该放大哪个细节。

有底图时，按[独立封面示例](scene-shorts/references/publishing.md#已有底图只改封面)准备 JSON。从仓库根目录执行下面的命令，输出到新目录，保留原片。只有文字需求时不用运行。

~~~sh
python -m pip install "Pillow>=10.2,<13"
python -B scene-shorts/scripts/covers.py work/covers.json work/proof-a --stills --preview
~~~

只做独立底图排版需要 Pillow 和可用字体。底图两侧都有关键物件时，用 `"fit": "contain"` 保留整张图。输出三张不同比例的 JPG 和一张 `preview-160.png`。缩略图用来检查是否看得清，标题是否兑现仍需对照内容。原先的选帧计划也能加 `--preview`。

## 本机试跑

推荐 Python 3.11–3.12，使用独立虚拟环境。以下命令在仓库根目录执行。Windows 可以把激活命令换成 `.venv\Scripts\Activate.ps1`。

~~~sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r scene-shorts/scripts/requirements.txt
python -B scene-shorts/scripts/demo.py ../scene-check-01
python -B scene-shorts/scripts/framing.py scene-shorts/examples/framing.json
python -B scene-shorts/scripts/test_framing.py
python -B scene-shorts/scripts/test_covers.py
python -B scene-shorts/scripts/test_portrait.py
~~~

自测目标必须是新目录。查看 `../scene-check-01/render/film.mp4`、`render/contact.jpg` 和 `covers/`。这个 4 秒无声样片使用几何标记验证绿幕、图层、字幕和编码。装好中文字体后，可以给 demo.py 加 `--zh` 并换一个新目录。

## 使用边界

- 原片、第三方音乐、商用字体、模型权重和任何个人项目都不随仓库分发。普通背景抠像另需兼容的本地 RVM 模型和 ONNX Runtime，使用前请核对各自许可证。
- 本地脚本不自动上传视频，也不自带语音识别、绘图或配乐服务。听录、审美选择和口型复核需要助手或剪辑者参与。外部服务是否可用取决于你的环境与授权。
- 稳像针对平移抖动，手持大旋转、变焦和运动模糊需另行检查。构图数值可由人工标注，也可使用单独提供的本地 YuNet 模型估算后复核。示例比例不构成所有短片的统一目标。

提交改进请附合成测试或复现步骤。不要提交客户素材、凭据或真实聊天记录。代码和文档采用 [MIT 许可](LICENSE)。
