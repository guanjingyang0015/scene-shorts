"""Audit editor-annotated framing intervals, independent of shot type or face models."""
import argparse
import json
from pathlib import Path
from scene_lib import fields, integer, need, numbers


def analyze(data):
    fields(data, "fps frames ranges close_ratio")
    fps, n = data.get("fps"), data.get("frames")
    need(integer(fps) and 1 <= fps <= 120 and integer(n) and n > 0,
         "帧率须为 1–120 的整数，帧数须为正整数")
    threshold = data.get("close_ratio", .4)
    need(numbers([threshold]) and 0 < threshold <= 1, "近景阈值应在 0–1 之间且不为 0")
    ranges = data.get("ranges")
    need(isinstance(ranges, list) and ranges, "需按时间顺序填写全部区间")
    visible = close = last = 0
    runs = []
    for row in ranges:
        need(isinstance(row, list) and len(row) == 3, "区间项为 [开始帧,结束帧,脸宽占比]")
        a, b, ratio = row
        need(integer(a) and integer(b) and last == a < b <= n, "区间重叠、断开或越界")
        need(numbers([ratio]) and 0 <= ratio <= 1, "脸宽占比应在 0–1 之间")
        last = b
        if ratio > 0:
            visible += b - a
        if ratio >= threshold:
            close += b - a
            if runs and runs[-1][1] == a:
                runs[-1][1] = b
            else:
                runs.append([a, b])
    need(last == n, "末段未覆盖全片")
    longest = max(runs, key=lambda r: r[1]-r[0], default=[0, 0])

    def stat(frames):
        return {"frames": frames, "seconds": round(frames / fps, 4),
                "percent": round(100 * frames / n, 2)}

    return {"fps": fps, "frames": n, "close_ratio": threshold, "visible": stat(visible),
            "close": stat(close), "support": stat(visible-close), "absent": stat(n-visible),
            "longest_close": {"range": longest, "seconds": round((longest[1]-longest[0])/fps, 4)},
            "close_runs": runs}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="按人工标注汇总可见、近景和连续近景时间")
    ap.add_argument("annotations", type=Path)
    ap.add_argument("--out", type=Path, help="可选，写入新的统计文件")
    args = ap.parse_args()
    report = analyze(json.loads(args.annotations.read_text(encoding="utf-8-sig")))
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with args.out.open("x", encoding="utf-8") as fp:
            fp.write(txt + "\n")
    print(txt)
