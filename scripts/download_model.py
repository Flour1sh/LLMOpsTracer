"""Download only the official Qwen weights and tokenizer, outside the bundle."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_mgr import ConfigManager, default_home


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path)
    args = parser.parse_args()
    from huggingface_hub import snapshot_download

    if args.dest:
        target = args.dest
    else:
        config = ConfigManager(default_home())
        target = config.home / config.model("qwen-local")["path"]
    print(f"下载 Qwen2.5-0.5B-Instruct 到 {target}，需联网，预留约 2 GB。", flush=True)
    snapshot_download(
        "Qwen/Qwen2.5-0.5B-Instruct",
        local_dir=target,
        allow_patterns=["*.safetensors", "*.json", "*.txt", "LICENSE"],
        max_workers=2,
    )


if __name__ == "__main__":
    main()
