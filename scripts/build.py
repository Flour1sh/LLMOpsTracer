"""Build a Windows onedir distribution with an external CPU inference runtime."""

import argparse
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
NAME = "LingShuTracer"


def copy_inference_runtime(dest):
    """Keep lazy imports and source inspection available to torch and transformers."""
    pending = ["torch", "transformers"]
    visited = set()
    while pending:
        package = pending.pop()
        normalized = canonicalize_name(package)
        if normalized in visited:
            continue
        visited.add(normalized)
        dist = metadata.distribution(package)
        for item in dist.files or []:
            if (
                item.is_absolute()
                or ".." in item.parts
                or "__pycache__" in item.parts
                or item.suffix == ".pyc"
            ):
                continue
            src = Path(dist.locate_file(item))
            if src.is_file():
                out = dest / item
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out)
        for text in dist.requires or []:
            req = Requirement(text)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                pending.append(req.name)
    # The external packages dynamically import standard-library modules.
    stdlib = Path(sysconfig.get_path("stdlib"))
    shutil.copytree(
        stdlib,
        dest / "stdlib",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(
            "site-packages",
            "__pycache__",
            "*.pyc",
            "test",
            "tests",
            "idlelib",
            "turtledemo",
            "ensurepip",
        ),
    )
    dlls = Path(sys.base_prefix) / "DLLs"
    if dlls.is_dir():
        shutil.copytree(dlls, dest / "DLLs", dirs_exist_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, help="另附已下载的外置模型")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("Windows 构建需在 Windows 执行")
    import tempfile

    previous = ROOT / "build"
    previous.mkdir(exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="release-", dir=previous))
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        NAME,
        "--specpath",
        "build",
        "--workpath",
        "build/cache",
        "--distpath",
        str(staging),
        "--add-data",
        f"{ROOT / 'config.example.json'};.",
        "--add-data",
        f"{ROOT / 'datasets/sample_extraction.json'};datasets",
        "--collect-data",
        "qfluentwidgets",
        "--hidden-import",
        "matplotlib.backends.backend_qtagg",
        "--hidden-import",
        "unittest.mock",
        "--collect-data",
        "tzdata",
        "--exclude-module",
        "torch",
        "--exclude-module",
        "transformers",
        "--exclude-module",
        "tkinter",
        str(ROOT / "main.py"),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    folder = staging / NAME
    copy_inference_runtime(folder / "_internal" / "inference")
    if args.model_dir:
        shutil.copytree(
            args.model_dir,
            folder / "models" / "Qwen2.5-0.5B-Instruct",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".cache"),
        )
    shutil.copy2(ROOT / "README.md", folder / "运行说明.md")
    shutil.copy2(ROOT / "datasets/demo.sqlite3", folder / "demo.sqlite3")
    shutil.copytree(ROOT / "docs", folder / "docs", dirs_exist_ok=True)
    target = ROOT / "dist" / NAME
    target.parent.mkdir(exist_ok=True)
    old = staging / "prior-release"
    if target.exists():
        target.rename(old)
    try:
        folder.rename(target)
    except OSError:
        if old.exists():
            old.rename(target)
        raise
    print(target / (NAME + ".exe"))


if __name__ == "__main__":
    main()
