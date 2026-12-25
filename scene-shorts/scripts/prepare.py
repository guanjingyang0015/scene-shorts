"""Prepare an upright CFR speech master and source-to-edit frame map. Python 3.10+."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

RATE = 48_000
ARESAMPLE = f"aresample={RATE}:async=1:first_pts=0"


def executable():
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as e:
        raise ValueError("请安装带 libx264 的 FFmpeg 或 python -m pip install imageio-ffmpeg") from e


def run(ff, *args):
    # Never interpolate a filename into a shell or FFmpeg filter expression.
    command = []
    for arg in args:
        if arg == "-i":
            command.extend(["-protocol_whitelist", "file"])
        command.append(str(arg))
    result = subprocess.run([ff, "-hide_banner", "-nostdin", "-loglevel", "error",
                             "-xerror", "-nostats", "-n", *command],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        err = result.stderr.decode("utf-8", "replace").strip()
        if "matches no streams" in err:
            raise ValueError("未找到所需音轨或画面。请确认原片有口播音轨，配乐与音效也可以解码。")
        raise ValueError(err or "FFmpeg 解码失败")
    return result.stdout


def local(path):
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise ValueError(f"未找到本地素材 {p}")
    return p


def inspect(ff, path, temp, fps_filter=None):
    # Count decoded video frames and actual audio samples. No ffprobe needed.
    # Keep the original inter-stream offset via the common zero PTS origin.
    vf = ["-vf", fps_filter] if fps_filter else []
    log = run(ff, "-progress", "pipe:1", "-abort_on", "empty_output_stream",
              "-i", path, "-map", "0:V:0", *vf, "-fps_mode", "passthrough",
              "-f", "null", "-", "-map", "0:a:0", "-af", ARESAMPLE,
              "-ac", "1", "-f", "s16le", temp)
    counts = re.findall(rb"(?m)^frame=\s*(\d+)", log)
    audio_samples = temp.stat().st_size // 2
    if not counts or int(counts[-1]) < 1 or audio_samples < 1:
        raise ValueError("原片必须含有可解码的画面与口播音轨")
    return int(counts[-1]), audio_samples


def parse_cuts(value, available):
    if value is None:
        return [(0, available)]
    ranges = []
    for item in value.split(","):
        if not re.fullmatch(r"[0-9]+:[0-9]+", item.strip()):
            raise ValueError("--cuts 格式应为 0:55,82:130，单位是整帧")
        a, b = map(int, item.split(":"))
        if not (0 <= a < b <= available) or (ranges and a < ranges[-1][1]):
            raise ValueError(f"剪辑段应按时间递增且不重叠，原片共有 {available} 帧，错误段 {item}")
        ranges.append((a, b))
    return ranges


def edit(args, folder):
    src = local(args.source)
    ff = executable()
    fps, w = args.fps, args.width
    if not 1 <= fps <= 120 or RATE % fps:
        raise ValueError("--fps 应为能整除 48000 的正整数，最大 120")
    if w < 18 or w % 18:
        raise ValueError("--width 应为正数且为 18 的倍数，如 360、720 或 1080")
    if not all(-90 <= v <= 0 for v in (args.music_db, args.effect_db)):
        raise ValueError("配乐及音效的相对增益须在 -90 至 0 dB 之间")
    h, spf = w * 16 // 9, RATE // fps
    norm = f"fps=fps={fps}:start_time=0:round=near"
    available, samples = inspect(ff, src, folder / "input.pcm", norm)
    cuts = parse_cuts(args.cuts, available)
    mapping, frames = [], 0
    for a, b in cuts:
        mapping.append({"source": [a, b], "output": [frames, frames + b - a]})
        frames += b - a
    needed = cuts[-1][1] * spf
    if needed - samples > max(spf, 1024):
        raise ValueError(f"选段结尾超过原声音轨，请将结尾前移至第 {samples // spf} 帧或先校准素材")
    total = frames * spf
    tracks = []
    if args.music:
        tracks.append((local(args.music), 0, args.music_db, True))
    for spec in args.effect:
        when, sep, path = spec.partition("=")
        try:
            point = Decimal(when)
        except InvalidOperation as e:
            raise ValueError("--effect 的起点应为十进制秒数") from e
        if not sep or not point.is_finite() or not 0 <= point < Decimal(frames) / fps:
            raise ValueError("--effect 格式为 秒数=本地文件，起点应在成片内")
        start = int((point * RATE).to_integral_value())
        if start >= total:
            raise ValueError("音效起点已超出成片")
        tracks.append((local(path), start, args.effect_db, False))
    inputs = ["-i", src]
    for path, *_ in tracks:
        run(ff, "-abort_on", "empty_output_stream", "-i", path, "-map", "0:a:0",
            "-t", "0.1", "-f", "null", "-")
        inputs.extend(["-i", path])

    # Let the decoder apply display rotation. Crop after normalizing time;
    # dropping frames with select avoids retaining many full-frame branches.
    select = "+".join(f"between(n,{a},{b-1})" for a, b in cuts)
    filters = [
        f"[0:V:0]{norm},select='{select}',setpts=N/({fps}*TB),"
        "crop=w='min(iw,ih*9/16/sar)':h='min(ih,iw*16/9*sar)',"
        f"scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p[v]",
        f"[0:a:0]{ARESAMPLE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={args.voice_db}dB,apad=whole_len={needed},asplit={len(cuts)}" +
        "".join(f"[a{i}]" for i in range(len(cuts)))
    ]
    for i, (a, b) in enumerate(cuts):
        filters.append(f"[a{i}]atrim=start_sample={a*spf}:end_sample={b*spf},asetpts=N/SR/TB[p{i}]")
    filters.append("".join(f"[p{i}]" for i in range(len(cuts))) +
                   f"concat=n={len(cuts)}:v=0:a=1,asetpts=N/SR/TB[voice]")
    out_audio = "[voice]"
    if tracks:
        for i, (_, start, gain, is_music) in enumerate(tracks, 1):
            fade = min(total // 4, RATE // 3)
            end_fade = f"afade=t=out:ss={total-fade}:ns={fade}," if is_music else ""
            filters.append(
                f"[{i}:a:0]asetpts=PTS-STARTPTS,aresample={RATE},"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=end_sample={total-start},"
                f"{end_fade}volume={gain}dB,adelay={start}S:all=1[extra{i}]")
        filters.append("[voice]" + "".join(f"[extra{i}]" for i in range(1, len(tracks)+1)) +
                       f"amix=inputs={1+len(tracks)}:duration=first:normalize=0,"
                       "alimiter=limit=0.79:level=0:latency=1,"
                       f"atrim=end_sample={total},asetpts=N/SR/TB[mix]")
        out_audio = "[mix]"
    result = folder / "master.mp4"
    run(ff, *inputs, "-filter_complex", ";".join(filters), "-map", "[v]", "-map", out_audio,
        "-map_metadata", "-1", "-map_chapters", "-1", "-r", fps, "-fps_mode", "cfr",
        "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", RATE, "-ac", "2", "-movflags", "+faststart", result)
    count, audio = inspect(ff, result, folder / "verify.pcm")
    if count != frames or abs(audio - total) > 1024:
        raise ValueError(f"转码长度异常，应为 {frames} 帧和 {total} 采样，实得 {count} 帧和 {audio} 采样")
    data = {"fps": fps, "width": w, "height": h, "source_frames": available, "frames": frames,
            "audio_rate": RATE, "cuts": mapping, "reset": [seg["output"][0] for seg in mapping[1:]]}
    meta = folder / "master.cuts.json"
    meta.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return result, meta, data


def main():
    p = argparse.ArgumentParser(description="把本地口播素材剪成竖屏母版，另存帧映射。")
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--fps", type=int, default=25)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--cuts", help="规范化原片的半开帧区间，如 0:55,82:130")
    p.add_argument("--music", help="已有授权的背景音乐，单次播放")
    p.add_argument("--effect", action="append", default=[], help="成片秒数=已有授权的本地音效文件，可重复")
    p.add_argument("--music-db", type=float, default=-23)
    p.add_argument("--voice-db", type=float, default=0, help="人声相对衰减 dB，范围 -30 至 0")
    p.add_argument("--effect-db", type=float, default=-15)
    args = p.parse_args()
    if not -30 <= args.voice_db <= 0:
        p.error("--voice-db 取值须在 -30 到 0 之间")
    dst = Path(args.output).expanduser().absolute()
    try:
        if dst.suffix.lower() != ".mp4":
            raise ValueError("输出文件名须以 .mp4 结尾")
        sidecar = dst.with_suffix(".cuts.json")
        if any(f.exists() or f.is_symlink() for f in (dst, sidecar)):
            raise ValueError("输出或帧映射已存在，请另取文件名")
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dst.parent, prefix="prepare-") as tmp:
            video, meta, data = edit(args, Path(tmp))
            # Exclusive creation even if another process wrote the destination meanwhile.
            written = []
            try:
                for source, target in ((video, dst), (meta, sidecar)):
                    with source.open("rb") as inp, target.open("xb") as out:
                        written.append(target)
                        shutil.copyfileobj(inp, out)
            except BaseException:
                for path in written:
                    path.unlink(missing_ok=True)
                raise
        print(f"{data['frames']} frames @ {data['fps']} fps, reset={data['reset']}")
    except (OSError, ValueError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
