"""Download a Hugging Face embedding model into a plain local directory (no symlinks).

Usage:
    python scripts/download_model.py \\
        --model microsoft/harrier-oss-v1-270m \\
        --output ./models/harrier-oss-v1-270m
"""

from __future__ import annotations

import argparse
import inspect
import sys
from pathlib import Path


def _folder_stats(root: Path) -> tuple[int, float]:
    files = [p for p in root.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files)
    return len(files), total_bytes / (1024 * 1024)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Download an embedding model locally without symlinks for USB/offline deployment."
        )
    )
    parser.add_argument(
        "--model",
        default="microsoft/harrier-oss-v1-270m",
        help="Hugging Face model repository ID (default: microsoft/harrier-oss-v1-270m)",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Destination local folder path for the model files.",
    )
    parser.add_argument(
        "--revision",
        default=None,
        help="Optional branch, tag, or commit hash.",
    )
    args = parser.parse_args()

    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print(
            "ERROR: huggingface_hub is not installed. Install it via: "
            "pip install huggingface_hub",
            file=sys.stderr,
        )
        return 1

    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    kwargs: dict[str, object] = {
        "repo_id": args.model,
        "local_dir": str(output_dir),
    }
    if args.revision:
        kwargs["revision"] = args.revision

    sig_params = inspect.signature(snapshot_download).parameters
    if "local_dir_use_symlinks" in sig_params:
        kwargs["local_dir_use_symlinks"] = False

    print(f"Downloading '{args.model}' -> '{output_dir}' ...")
    snapshot_download(**kwargs)

    has_config = (output_dir / "config.json").is_file()
    has_modules = (output_dir / "modules.json").is_file()
    if not (has_config or has_modules):
        print(
            "ERROR: Download completed but neither config.json nor modules.json was found "
            f"in {output_dir}.",
            file=sys.stderr,
        )
        return 1

    count, size_mb = _folder_stats(output_dir)
    print(f"Done: {count} files, {size_mb:.1f} MB saved to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
