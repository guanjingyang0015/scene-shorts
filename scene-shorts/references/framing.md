# 镜头稳像和人物构图

先把口播中的展示动作标出来。讲颜色时让观众看清颜色，讲操作时给按钮留空间，提问时再看向观众。可以保留原声，让讲述者短暂离开画面。人物从近景切到侧边时，尽量借真实的转头、物件经过或切镜完成。不要给主体和背景分别叠加持续的往返漂移。

## 从导出的影片估算近景

如果手边有兼容 OpenCV 的本地 YuNet ONNX 模型，可用 [measure.py](../scripts/measure.py) 直接检查整数恒帧率竖屏成片。模型可参考 [OpenCV Zoo 的 YuNet 目录](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)。先检查授权。脚本不下载模型、不做身份比对、不保存脸部图片。

~~~sh
python scripts/measure.py work/film.mp4 work/yunet.onnx work/detected.json
python scripts/framing.py work/detected.json --out work/summary.json
~~~

默认每帧检测，记录最宽的人脸检测框宽度除以画面宽度。可先用 `--step 5` 抽查，结果把抽样帧延续至下一次取样。正式比较使用相同的权重、步长、阈值和画幅。近景默认阈值 0.40，可指定 `--close-ratio 0.35`。通过 `--exclude 0:12,100:125` 将已回看确认没有真人出镜的区间记为零，帧号从 0 开始，右端不包含。换成片中实际的帧号。

检测可能认到插画或海报，也会漏掉转头、遮挡和小脸。多人物时无法区分谁在说话。抽查检测结果，核对最长连续近景区间和临界帧，有误时把标注另存为新文件再跑 framing.py。没有模型时直接按下方手工标注。

## 依照背景估算相机的平移

预剪完成后，用原始背景仍然存在的母片计算位移。先在剪辑表里标出硬切点。前景遮罩、视频和剪辑表必须来自同一条时间线。详见 [预剪](prepare.md)、[遮罩](matte.md) 和 [分镜格式](production.md)。

下面的 `work` 代表技能目录以外的制作工程。脚本默认拒绝覆盖已有文件。

~~~sh
python scripts/steady.py work/master.mp4 work/offsets.json --cuts work/master.cuts.json --masks work/masks --plan work/plan.json --plan-out work/adjusted.json
python scripts/compose.py work/adjusted.json work/stabilized
python scripts/audit.py work/adjusted.json work/stabilized
~~~

- `--cuts` 可读预剪生成的剪辑表、从第 0 帧开始的各段起点数组（如 `[0,48,127]`），或一组 `[原片起点,原片终点,剪后起点]`。终点不计入该段。起点必须递增，各段覆盖整个剪后视频。仅当全片连续且没有硬切时省略。每一段单独估算运动，避免把镜头切换误认成手抖。
- `--masks` 取同尺寸的六位帧号灰度 PNG，白色为人。光流估计会避开人体和遮罩边缘。没有遮罩时仅取外围背景，适合人在正中的实拍。相机摇动导致背景发生大幅改变、反光、背景人流、极暗或纯绿幕场景可能没有可靠跟踪点。背景纹理不足时沿用上一帧机位，整段无可用纹理时输出零补偿。无法从纯色绿幕推断人物晃动来自何处。
- `--seconds` 控制时间平滑半径，默认 0.48 秒。减小它可以保留更多有意的镜头运动。`--fraction` 为单轴最大补偿占源视频短边的比例，默认 0.04。此工具只补偿平移，无法修正旋转、果冻效应、失焦或模糊。
- `--plan` 与 `--plan-out` 一起指定，按原计划逐帧计算 `scene` 镜头的人物位置并叠加补偿。新计划和原计划在同一目录。脚本保留原素材、遮罩、表情、语音、道具和原有运镜。原片镜头 `source` 和纯插镜 `insert` 保持原样。贴身道具若位于独立图层，需要跟随人物同步移动。手工添加的漂移和硬切跳位要在原计划中另行修正。
- 只需偏移表时，省略计划参数。输出 JSON 每帧一个 `[dx,dy]`，单位为原片像素，右和下为正。在同宽高比、未额外裁切的合成中，人物图层宽为 `w`、原片宽为 `W`，将 `dx × w / W` 和 `dy × w / W` 分别加到该层的横坐标和顶部纵坐标上。不要对已补偿的计划再次叠加。
- 核验时看相邻帧中背景参照物是否稳定、转头和点头是否自然。查看硬切前后眼线、肩线是否跳动，检查新位置是否引入边缘缺口、道具错位、字幕遮挡。没有明显改善就沿用原计划。

## 把真人出现时间和近景时间分开看

按成片标注时间段，再汇总。首次使用可执行这两条命令。

~~~sh
python scripts/framing.py examples/framing.json
python scripts/test_framing.py
~~~

复制 [示例标注](../examples/framing.json) 到自己的工程。填写整数帧率 `fps`、成片总帧数 `frames` 和一组 `ranges`。每项为 `[开始帧,结束帧,真人脸宽占画面宽度的比例]`，从第 0 帧开始，左闭右开，不能漏帧或重叠。没有清晰动态讲述者时填 0。静态头像、插画人物、倒影、仅有原声的镜头都不计入。脸宽按正面左右两颊在画面中的水平距离估算，排除头发、帽子、肩膀和外框。变焦越过分界值时拆段。

~~~sh
python scripts/framing.py work/framing.json --out work/framing-report.json
~~~

- `close_ratio` 为近景分界，默认 0.4，即脸宽达到画面宽度的 40%。比较不同作品时请保持相同口径。
- `visible` 表示真人可见，包含 `close`（近景）和 `support`（其余可见画面）。`absent` 表示真人离场。百分比均按整片时长计算。
- `longest_close` 和 `close_runs` 会合并相邻的近景段落。示例全长 10 秒，人物可见 6 秒，近景共 3 秒，最长连续近景 2 秒。
- 该统计依赖人工标注，不运行人脸识别。没有通用的最佳出镜比例。把最长连续近景和讲述的内容一起看。若操作已经开始，观众仍看不清示范对象，先给对象留出稳定的主画面，再决定讲述者在哪个位置出现。
