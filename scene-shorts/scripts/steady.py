"""Estimate 2D translation on the background; compensate scene placement, not the face."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scene_lib import integer, interp, need, numbers, read_plan


def load(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def intervals(data, n):
    """Accept prepare.py output, [source_start,source_end,output_start] rows, or shot starts."""
    if isinstance(data, dict):
        need(data.get("frames") == n and isinstance(data.get("cuts"), list), "剪辑表帧数不匹配")
        rows = [c.get("output") if isinstance(c, dict) else None for c in data["cuts"]]
    elif isinstance(data, list) and all(integer(x) for x in data):
        rows = list(zip(data, data[1:] + [n]))
    else:
        need(isinstance(data, list), "剪辑表格式错误")
        rows = []
        for c in data:
            need(isinstance(c, list) and len(c) == 3 and all(integer(x) for x in c)
                 and 0 <= c[0] < c[1], "剪辑表区间错误")
            rows.append([c[2], c[2] + c[1] - c[0]])
    last = 0
    for pair in rows:
        need(isinstance(pair, (list, tuple)) and len(pair) == 2 and all(integer(x) for x in pair)
             and last == pair[0] < pair[1] <= n, "剪辑表须从 0 连续递增")
        last = pair[1]
    need(last == n and n > 0, "剪辑表未覆盖整片")
    return rows


def background(folder, frame, w, h, size):
    if folder is None:
        # Conservative fallback for a centered speaker. Prefer actual mattes.
        bg = np.full((h, w), 255, np.uint8)
        bg[h//6:, w//7:w-w//7] = 0
        return bg
    mat = cv2.imread(str(folder / f"{frame:06}.png"), cv2.IMREAD_GRAYSCALE)
    need(mat is not None and mat.shape == size, f"第 {frame} 帧遮罩缺失或尺寸错误")
    bg = cv2.resize(mat, (w, h), interpolation=cv2.INTER_AREA)
    return cv2.erode(np.uint8(bg < 16) * 255, np.ones((17, 17), np.uint8))


def shift(a, b, ma, mb):
    pts = cv2.goodFeaturesToTrack(a, 160, 0.008, 9, mask=ma, blockSize=5)
    if pts is None or len(pts) < 8:
        return None
    kwargs = dict(winSize=(15, 15), maxLevel=2)
    q, ok, err = cv2.calcOpticalFlowPyrLK(a, b, pts, None, **kwargs)
    back, valid, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **kwargs)
    q = q.reshape(-1, 2)
    keep = (ok.ravel() == 1) & (valid.ravel() == 1) & (err.ravel() < 22)
    keep &= np.linalg.norm((back - pts).reshape(-1, 2), axis=1) < .8
    h, w = ma.shape
    keep &= np.all((q >= 0) & (q < (w, h)), axis=1)
    delta = (q - pts.reshape(-1, 2))[keep]
    x, y = q[keep].astype(int).T
    delta = delta[mb[y, x] > 0]
    if len(delta) < 8:
        return None
    center = np.median(delta, axis=0)
    agree = np.linalg.norm(delta - center, axis=1) < 1.25
    if agree.sum() < max(7, len(delta) * .6) or np.linalg.norm(center) > min(w, h) * .06:
        return None
    return np.median(delta[agree], axis=0)


def smooth(steps, radius, limit):
    # A failed step holds the last camera location. Never reset mid-shot.
    pos = np.cumsum(np.asarray(steps, dtype=float), axis=0)
    win = np.hanning(radius * 2 + 3)[1:-1]
    win /= win.sum()
    padded = np.pad(pos, ((radius, radius), (0, 0)), mode="edge")
    target = np.stack([np.convolve(axis, win, "valid") for axis in padded.T], axis=1)
    error = target - pos
    return np.clip(error, -limit, limit)


def estimate(video, cuts, masks=None, seconds=.48, fraction=.04):
    need(numbers([seconds, fraction]) and .04 <= seconds <= 2 and 0 < fraction <= .15,
         "平滑半径为 0.04–2 秒，补偿上限为 0–0.15（不含 0）")
    cap = cv2.VideoCapture(str(video))
    offsets, held = [], 0
    try:
        need(cap.isOpened(), "无法打开母片")
        W, H, n = [int(cap.get(k)) for k in [3, 4, 7]]
        fps = cap.get(5)
        need(min(W, H) >= 96 and 0 < fps <= 120 and fps.is_integer(), "先准备整数帧率母片")
        if isinstance(cuts, dict):
            need(cuts.get("fps") == fps, "剪辑表帧率不匹配")
        rows = intervals(cuts, n)
        w = min(360, W)
        h = round(w * H / W)
        scale = np.array([W / w, H / h])
        for a, b in rows:
            steps = []
            for i in range(a, b):
                ok, frame = cap.read()
                need(ok and frame.shape[:2] == (H, W), f"无法解码第 {i} 帧")
                gray = cv2.cvtColor(cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA),
                                    cv2.COLOR_BGR2GRAY)
                bg = background(masks, i, w, h, (H, W))
                move = shift(prev, gray, prev_bg, bg) if i > a else None
                if move is None:
                    held += int(i > a)
                    steps.append([0., 0.])
                else:
                    steps.append(move * scale)
                prev, prev_bg = gray, bg
            corr = smooth(steps, max(1, round(fps * seconds)), min(W, H) * fraction)
            offsets.extend(corr.round(3).tolist())
        need(not cap.grab(), "母片帧数与解码结果不符")
    finally:
        cap.release()
    print(f"{n} 帧，{len(rows)} 段，{held} 帧背景信息不足，沿用上一帧机位")
    return offsets, W


def adjusted(keys, start, end, offsets, source_width):
    result = []
    for f in range(start, end):
        x, y, width = interp(keys, f)
        dx, dy = offsets[f]
        result.append([f, round(x + dx * width / source_width, 4),
                       round(y + dy * width / source_width, 4), width])
    return result


def write(file, data):
    with file.open("x", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, allow_nan=False)
        fp.write("\n")


def main():
    ap = argparse.ArgumentParser(description="估计逐帧背景平移补偿，保留原片和遮罩")
    ap.add_argument("video", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--cuts", type=Path, help="剪辑表 JSON，省略时视为单镜头")
    ap.add_argument("--masks", type=Path)
    ap.add_argument("--seconds", type=float, default=.48)
    ap.add_argument("--fraction", type=float, default=.04)
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--plan-out", type=Path)
    a = ap.parse_args()
    need(a.video.is_file() and not a.output.exists() and a.output.parent.is_dir(), "检查输入或输出路径，禁止覆盖")
    need(bool(a.plan) == bool(a.plan_out), "--plan 和 --plan-out 须一起使用")
    if a.plan:
        need(a.plan.resolve().parent == a.plan_out.resolve().parent and not a.plan_out.exists()
             and a.plan_out.resolve() != a.output.resolve(), "新计划须同目录、不同名")
        p = read_plan(a.plan)
        need(p["src"] == a.video.resolve(), "计划须使用相同母片")
        raw = load(a.plan)
    cv2.setNumThreads(1)
    offsets, width = estimate(a.video, load(a.cuts) if a.cuts else [0], a.masks,
                              a.seconds, a.fraction)
    if a.plan:
        for src, dst in zip(p["shots"], raw["shots"]):
            if src["mode"] == "scene":
                dst["actor"] = adjusted(src["actor"], src["start"], src["end"], offsets, width)
        write(a.plan_out, raw)
    write(a.output, offsets)


if __name__ == "__main__":
    main()
