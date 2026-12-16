import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path


def run(cmd, cwd=None, input_text=None, timeout=120):
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def read_text(args) -> str:
    if args.text:
        return args.text.strip()
    if args.text_file:
        return Path(args.text_file).read_text(encoding="utf-8").strip()
    return sys.stdin.read().strip()


def normalize_text_for_piper(text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""

    clean = re.sub(r"\.{2,}", ",", clean)
    if len(clean) <= 320:
        clean = re.sub(r"\s*[.!?]\s+", ", ", clean)
        clean = re.sub(r"[.!?]\s*$", "", clean)
        clean = re.sub(r"\s*,\s*", ", ", clean)
        clean = re.sub(r"(,\s*){2,}", ", ", clean)
    return clean.strip(" ,")


def build_rvc_input(args, source_audio: Path, output_name: str) -> str:
    formant_enabled = "True" if args.formant else "False"
    return (
        "go infer\n"
        f"{args.rvc_model} {source_audio.as_posix()} {output_name} {args.rvc_index} "
        f"{args.speaker_id} {args.transpose} {args.pitch_method} {args.crepe_hop_length} "
        f"{args.filter_radius} {args.resample_sr} {args.rms_mix_rate} {args.index_rate} "
        f"{args.protect} {args.protect_extra} {formant_enabled} {args.quefrency} {args.timbre}\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="HOMARA local Piper + Mangio/RVC voice wrapper")
    parser.add_argument("--text")
    parser.add_argument("--text-file")
    parser.add_argument("--output", required=True)
    parser.add_argument("--work-dir", default="data/voice")

    parser.add_argument("--piper-exe", required=True)
    parser.add_argument("--piper-model", required=True)
    parser.add_argument("--piper-length-scale", default="1.12")
    parser.add_argument("--piper-noise-scale", default="0.45")
    parser.add_argument("--piper-noise-w-scale", default="0.55")
    parser.add_argument("--piper-sentence-silence", default="0.28")
    parser.add_argument("--piper-volume", default="0.95")

    parser.add_argument("--skip-rvc", action="store_true", help="Write Piper output directly and do not run Mangio/RVC.")
    parser.add_argument("--rvc-root")
    parser.add_argument("--rvc-python", default="runtime/python.exe")
    parser.add_argument("--rvc-model")
    parser.add_argument("--rvc-index")

    parser.add_argument("--speaker-id", default="0")
    parser.add_argument("--transpose", default="8")
    parser.add_argument("--pitch-method", default="crepe")
    parser.add_argument("--crepe-hop-length", default="160")
    parser.add_argument("--filter-radius", default="7")
    parser.add_argument("--resample-sr", default="48000")
    parser.add_argument("--rms-mix-rate", default="0.25")
    parser.add_argument("--index-rate", default="0.75")
    parser.add_argument("--protect", default="0.6")
    parser.add_argument("--protect-extra", default="0.5")
    parser.add_argument("--formant", action="store_true")
    parser.add_argument("--quefrency", default="1.5")
    parser.add_argument("--timbre", default="0.8")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    text = normalize_text_for_piper(read_text(args))
    if not text:
        print("No text supplied", file=sys.stderr)
        return 2

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    work_dir = Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_rvc:
        if not args.rvc_root or not args.rvc_model or not args.rvc_index:
            print("RVC is enabled, but --rvc-root, --rvc-model or --rvc-index is missing.", file=sys.stderr)
            return 2
        rvc_root = Path(args.rvc_root).resolve()
        rvc_python = Path(args.rvc_python)
        if not rvc_python.is_absolute():
            rvc_python = rvc_root / rvc_python
    else:
        rvc_root = None
        rvc_python = None

    run_id = uuid.uuid4().hex
    piper_raw = work_dir / f"piper_raw_{run_id}.wav"
    rvc_input = rvc_root / "audios" / f"homara_piper_{run_id}.wav" if rvc_root else None
    rvc_output_name = f"homara_agata_{run_id}.wav"
    rvc_output = rvc_root / "audio-outputs" / rvc_output_name if rvc_root else None

    piper = run(
        [
            args.piper_exe,
            "--model",
            args.piper_model,
            "--output_file",
            str(piper_raw),
            "--length-scale",
            args.piper_length_scale,
            "--noise-scale",
            args.piper_noise_scale,
            "--noise-w-scale",
            args.piper_noise_w_scale,
            "--sentence-silence",
            args.piper_sentence_silence,
            "--volume",
            args.piper_volume,
        ],
        input_text=text,
        timeout=args.timeout,
    )
    if piper.returncode != 0 or not piper_raw.exists():
        print((piper.stderr or piper.stdout or "Piper failed").strip(), file=sys.stderr)
        return 3

    if args.skip_rvc:
        shutil.copyfile(piper_raw, output)
        try:
            piper_raw.unlink(missing_ok=True)
        except Exception:
            pass
        return 0

    rvc_input.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(piper_raw, rvc_input)

    rvc_command = build_rvc_input(args, rvc_input.relative_to(rvc_root), rvc_output_name)
    rvc = run(
        [str(rvc_python), "infer-web.py", "--pycmd", "runtime/python.exe", "--is_cli"],
        cwd=rvc_root,
        input_text=rvc_command,
        timeout=args.timeout,
    )

    # Mangio's interactive CLI exits with EOFError after successful scripted input.
    if not rvc_output.exists():
        print((rvc.stderr or rvc.stdout or "RVC failed").strip(), file=sys.stderr)
        return 4

    shutil.copyfile(rvc_output, output)

    for path in (piper_raw, rvc_input, rvc_output):
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
