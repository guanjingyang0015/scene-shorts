"""Extract one 8-bit portrait alpha PNG per frame of a normalized master."""

import argparse
import json
from pathlib import Path
import sys

try:
    import cv2
    import numpy as np
except ImportError as error:
    raise SystemExit("请在当前 Python 环境安装 numpy 和 opencv-python。") from error


def parse_resets(text):
    try:
        result = {int(part) for part in text.split(",")}
        if min(result) < 0:
            raise ValueError
        return result
    except ValueError as error:
        raise argparse.ArgumentTypeError("请用逗号分隔非负帧号，如 75,120") from error


def arguments():
    parser = argparse.ArgumentParser(description="从已剪好的恒帧率视频导出逐帧灰度遮罩。")
    parser.add_argument("master", type=Path, help="无旋转标签的恒帧率 MP4")
    parser.add_argument("output", type=Path, help="新目录或空目录")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--green", action="store_true", help="均匀绿幕，无需模型")
    mode.add_argument("--model", type=Path, help="本地 RVM FP32 ONNX 模型")
    parser.add_argument("--reset", type=parse_resets, default=set(),
                        help="不连续剪辑后第一帧的帧号，首帧为 0，如 75,120")
    parser.add_argument("--ratio", type=float, help="RVM 内部降采样比例，默认长边约 512")
    parser.add_argument("--check", type=Path, help="可选抽帧检查图，指定遮罩目录外的新 PNG")
    parser.add_argument("--patches", type=Path, help="局部遮罩修正的 JSON 关键帧，见 references/matte.md")
    args = parser.parse_args()
    if args.ratio is not None and (args.green or not 0 < args.ratio <= 1):
        parser.error("--ratio 仅支持 RVM 模式，须大于 0 且不超过 1")
    return args


def rvm_inference(path, ratio):
    if not path.is_file():
        raise FileNotFoundError(f"本地模型不存在，请参照 references/matte.md 配置权重。{path}")
    try:
        import onnxruntime as ort
    except ImportError as error:
        raise RuntimeError("RVM 模式需要当前 Python 环境安装 onnxruntime。") from error
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    inputs = [f"r{i}i" for i in range(1, 5)]
    outputs = ["pha"] + [f"r{i}o" for i in range(1, 5)]
    if ({item.name for item in session.get_inputs()} != {"src", "downsample_ratio", *inputs}
            or any(item.type != "tensor(float)" for item in session.get_inputs())
            or not set(outputs) <= {item.name for item in session.get_outputs()}):
        raise ValueError("模型接口不匹配，请使用 RVM MobileNetV3 FP32 版 ONNX。")
    states = {}

    def infer(frame, reset):
        if reset:
            states.clear()
            states.update({name: np.zeros((1, 1, 1, 1), np.float32) for name in inputs})
        pixels = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        src = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None], dtype=np.float32)
        src /= 255
        step = np.array([ratio], dtype=np.float32)
        alpha, *next_states = session.run(outputs, dict(states, src=src, downsample_ratio=step))
        states.update(zip(inputs, next_states))
        if alpha.shape != (1, 1, *frame.shape[:2]) or not np.isfinite(alpha).all():
            raise ValueError("RVM 输出尺寸或数值错误。请检查模型、画幅与 --ratio。")
        return np.rint(np.clip(alpha[0, 0], 0, 1) * 255).astype(np.uint8)

    return infer


def green_key(frame, reset):
    # Excess green, softly keyed. Keep neutral colors and yellow objects.
    blue, green, red = cv2.split(frame)
    excess = cv2.subtract(green, cv2.max(blue, red))
    amount = np.clip((excess.astype(np.float32) - 18) / 62, 0, 1)
    return np.rint(255 * (1 - amount * amount * (3 - 2 * amount))).astype(np.uint8)


def read_patches(path, frames, resets):
    """Prepare per-frame normalized polygons. Never interpolate across a cut."""
    work = {}
    if not path:
        return work
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("局部修正应是非空 JSON 数组。")
    for patch in data:
        op, keys = patch["op"], patch["keys"]
        blur = float(patch.get("feather", 1.0))
        if op not in ("erase", "keep") or not 0 <= blur <= 24 or not keys:
            raise ValueError("局部修正需要 erase 或 keep、0 到 24 的羽化值与至少一个关键帧。")
        prev = -1
        for key in keys:
            index, points = key["frame"], np.asarray(key["points"], np.float32)
            if type(index) is not int or not prev < index < frames:
                raise ValueError("局部修正帧号必须为母片内严格递增的整数。")
            if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 3
                    or not ((points >= 0) & (points <= 1)).all()):
                raise ValueError("每个关键帧至少 3 个点，每个点为 0 至 1 之间的 [x,y]。")
            if prev >= 0:
                if points.shape != before.shape or any(prev < cut <= index for cut in resets):
                    raise ValueError("同一组局部修正须保持顶点数量，不能跨越 --reset 切点。")
                for f in range(prev + 1, index):
                    value = before + (points - before) * ((f - prev) / (index - prev))
                    work.setdefault(f, []).append((op, value, blur))
            work.setdefault(index, []).append((op, points, blur))
            prev, before = index, points
    return work


def patch_alpha(alpha, changes):
    for op, points, blur in changes:
        h, w = alpha.shape
        coords = np.rint(points * [w - 1, h - 1]).astype(np.int32)
        mask = cv2.fillPoly(np.zeros_like(alpha), [coords], 255, lineType=cv2.LINE_AA)
        if blur:
            mask = cv2.GaussianBlur(mask, (0, 0), blur)
        if op == "erase":
            alpha = cv2.min(alpha, 255 - mask)
        else:
            alpha = cv2.max(alpha, mask)
    return alpha


def save_png(path, image):
    ok, encoded = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    if not ok:
        raise OSError(f"PNG 编码失败 {path}")
    with path.open("xb") as file:
        file.write(encoded.tobytes())


def sample(frame, alpha, index):
    h, w = frame.shape[:2]
    scale = min(1, 400 / max(w, h))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    thumb = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    matte = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    squares = np.indices(matte.shape).astype(np.int32) // 18
    checker = ((squares[0] + squares[1]) % 2) * 160 + 50
    pixels = thumb * matte[..., None] + (checker * (1 - matte))[..., None]
    result = cv2.copyMakeBorder(pixels.astype(np.uint8), 28, 0, 0, 0, cv2.BORDER_CONSTANT)
    return cv2.putText(result, f"{index:06d}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX,
                       0.55, (255, 255, 255), 1, cv2.LINE_AA)


def extract(args):
    if not args.master.is_file():
        raise FileNotFoundError(f"找不到剪辑母片 {args.master}")
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        raise FileExistsError(f"请选新目录或空目录，保留已有文件。{args.output}")
    if args.check:
        if args.check.exists() or args.check.suffix.lower() != ".png":
            raise ValueError("--check 需要一个尚不存在的 .png 路径")
        if args.check.resolve().is_relative_to(args.output.resolve()):
            raise ValueError("抽帧检查图请保存在遮罩目录外。")
    cv2.setNumThreads(2)
    cap = cv2.VideoCapture(str(args.master.resolve()))
    try:
        if not cap.isOpened():
            raise ValueError("无法解码母片。先转为标准 H.264 恒帧率 MP4。")
        if cap.get(cv2.CAP_PROP_ORIENTATION_META) % 360:
            raise ValueError("请先将旋转方向烘焙进母片像素并移除旋转标签。")
        n = round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = round(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if min(n, width, height) <= 0:
            raise ValueError("母片帧数或宽高无效。")
        if any(index >= n for index in args.reset):
            raise ValueError(f"--reset 帧号超出 0 至 {n - 1}。")
        patches = read_patches(args.patches, n, args.reset)
        ratio = args.ratio or min(1, 512 / max(width, height))
        infer = green_key if args.green else rvm_inference(args.model, ratio)
        args.output.mkdir(parents=True, exist_ok=True)
        inspect = {0, n // 2, n - 1, *sorted(args.reset)[:3]} if args.check else set()
        strip = []
        empty = 0
        for index in range(n):
            ok, frame = cap.read()
            if not ok or frame.shape[:2] != (height, width):
                raise ValueError(f"第 {index} 帧缺失或变尺寸，预期共 {n} 帧。")
            alpha = infer(frame, index == 0 or index in args.reset)
            alpha = patch_alpha(alpha, patches.get(index, ()))
            empty += int(alpha.max() < 32)
            save_png(args.output / f"{index:06d}.png", alpha)
            if index in inspect:
                strip.append(sample(frame, alpha, index))
        if cap.read()[0]:
            raise ValueError(f"实际帧数超过容器声明的 {n} 帧，请重新规范化母片。")
        if args.check:
            args.check.parent.mkdir(parents=True, exist_ok=True)
            save_png(args.check, np.hstack(strip))
        print(f"输出 {n} 帧，{width}×{height}，编号 000000–{n - 1:06d}。")
        if empty:
            print(f"注意，有 {empty} 帧遮罩接近全黑。核对这些帧是否应有真人。", file=sys.stderr)
    finally:
        cap.release()


if __name__ == "__main__":
    try:
        extract(arguments())
    except Exception as error:
        raise SystemExit(f"抠像未完成。{error} 请勿使用未完成的序列。") from error
