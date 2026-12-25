"""Estimate framing in a local vertical film using OpenCV YuNet. No identification or upload."""
import argparse
import json
import math
from pathlib import Path

import cv2
from framing import analyze
from scene_lib import need


def excluded(value, n):
    intervals = []
    if not value:
        return intervals
    for term in value.split(","):
        a, b = map(int, term.split(":"))
        need(0 <= a < b <= n and (not intervals or a >= intervals[-1][1]),
             "排除区间须按帧号递增、不重叠，结束帧不计入")
        intervals.append((a, b))
    return intervals


def size_of_face(frame, detector):
    height, width = frame.shape[:2]
    # Preserve image geometry. The detector is created once for this size.
    faces = detector.detect(frame)[1]
    if faces is None or not len(faces):
        return 0.0
    values = []
    for face in faces:
        x, y, w, h = map(float, face[:4])
        if (all(math.isfinite(v) for v in (x, y, w, h))
                and 0 <= x+w/2 < width and 0 <= y+h/2 < height and w > 0 and h > 0):
            values.append(min(w/width, 1.0))
    return round(max(values, default=0), 5)


def scan(path, model, skip="", step=1, threshold=.4, confidence=.68):
    need(model.is_file() and path.is_file(), "需要本地视频和 YuNet ONNX 模型")
    need(1 <= step <= 30 and 0 < confidence < 1 and 0 < threshold <= 1,
         "检查抽帧间隔、检测置信度和近景阈值")
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        need(cap.isOpened() and n > 0 and 1 <= fps <= 120 and abs(fps-round(fps)) < .0001,
             "需要已导出的整数恒帧率视频")
        ignore = excluded(skip, n)
        ranges = []
        reader = None
        k = 0
        for number in range(n):
            need(cap.grab(), f"视频在第 {number} 帧提前结束")
            if k < len(ignore) and number == ignore[k][1]:
                k += 1
            if k < len(ignore) and number == ignore[k][0]:
                ranges.append([number, ignore[k][1], 0])
                continue
            if ranges and ranges[-1][1] > number:
                continue
            end = min(n, number+step, ignore[k][0] if k < len(ignore) else n)
            ok, frame = cap.retrieve()
            need(ok and frame is not None, f"第 {number} 帧解码失败")
            h, w = frame.shape[:2]
            need(h >= w > 0 and h <= 4*w, "需要竖屏成片")
            dims = (360, round(360*h/w))
            if reader is None:
                reader = cv2.FaceDetectorYN.create(str(model), "", dims, confidence, .32, 400)
            small = cv2.resize(frame, dims, interpolation=cv2.INTER_AREA)
            ranges.append([number, end, size_of_face(small, reader)])
        need(not cap.grab(), "实际帧数超过视频声明的帧数")
    finally:
        cap.release()
    data = dict(fps=round(fps), frames=n, close_ratio=threshold, ranges=ranges)
    report = analyze(data)
    return data, report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("video", type=Path)
    cli.add_argument("model", type=Path)
    cli.add_argument("out", type=Path, help="供 framing.py 使用的新 JSON 文件")
    cli.add_argument("--exclude", default="", help="已确认无真人区间，例如 0:12,100:125")
    cli.add_argument("--step", type=int, default=1)
    cli.add_argument("--confidence", type=float, default=.68)
    cli.add_argument("--close-ratio", type=float, default=.4)
    args = cli.parse_args()
    need(not args.out.exists() and args.out.parent.is_dir(), "输出文件已存在或目录缺失")
    cv2.setNumThreads(1)
    data, report = scan(args.video, args.model, args.exclude, args.step, args.close_ratio, args.confidence)
    with args.out.open("x", encoding="utf-8") as fh:
        json.dump(data, fh, allow_nan=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("仅估算画面内最宽的脸。多人、画中画、插画、遮挡和静态头像须手工复核。")


if __name__ == "__main__":
    main()
