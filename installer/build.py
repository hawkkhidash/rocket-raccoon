"""PyInstaller packaging script creating a portable Windows RocketRaccoon.exe bundle."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def ensure_ico_asset(assets_dir: Path) -> Path:
    """Generate a crisp multi-resolution rocket_icon.ico via Pillow if missing."""
    ico_path = assets_dir / "rocket_icon.ico"
    if ico_path.exists():
        return ico_path

    from PIL import Image, ImageDraw

    assets_dir.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (256, 256), (18, 21, 30, 255))
    draw = ImageDraw.Draw(img)
    # Outer cyber ring
    draw.ellipse((14, 14, 242, 242), outline=(0, 212, 255, 255), width=10)
    # Ears
    draw.polygon([(52, 102), (78, 42), (108, 82)], fill=(42, 50, 68, 255), outline=(255, 107, 43, 255))
    draw.polygon([(204, 102), (178, 42), (148, 82)], fill=(42, 50, 68, 255), outline=(255, 107, 43, 255))
    # Face visor
    draw.ellipse((58, 86, 198, 194), fill=(27, 32, 45, 255), outline=(0, 212, 255, 255), width=6)
    # Mask patches & glowing eyes
    draw.ellipse((74, 114, 120, 150), fill=(14, 16, 22, 255))
    draw.ellipse((136, 114, 182, 150), fill=(14, 16, 22, 255))
    draw.ellipse((90, 124, 108, 142), fill=(0, 212, 255, 255))
    draw.ellipse((148, 124, 166, 142), fill=(255, 107, 43, 255))
    draw.polygon([(118, 158), (138, 158), (128, 172)], fill=(237, 242, 247, 255))

    img.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
    return ico_path


def build() -> int:
    root = Path(__file__).resolve().parent.parent
    assets_dir = root / "ui" / "assets"
    ico_path = ensure_ico_asset(assets_dir)

    dist_dir = root / "dist"
    build_dir = root / "build"
    out_app_dir = dist_dir / "RocketRaccoon"
    preserve_backup = root / "build" / "_preserve_runtime"
    preserve_names = ("database", "models", "screenshots", ".env")

    # Preserve user runtime data (API key secrets, SQLite memory, Vosk model) across rebuilds
    if out_app_dir.exists():
        if preserve_backup.exists():
            shutil.rmtree(preserve_backup, ignore_errors=True)
        preserve_backup.mkdir(parents=True, exist_ok=True)
        for name in preserve_names:
            src_item = out_app_dir / name
            if src_item.exists():
                dst_item = preserve_backup / name
                try:
                    shutil.move(str(src_item), str(dst_item))
                except OSError:
                    if src_item.is_dir():
                        shutil.copytree(src_item, dst_item)
                    else:
                        shutil.copy2(src_item, dst_item)

    # Exclude bloated Qt modules not used by Rocket so the bundle stays lean on 8GB laptops
    excludes = [
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DAnimation",
        "PySide6.Qt3DExtras",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQml",
        "PySide6.QtMultimedia",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtPdf",
        "tkinter",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "RocketRaccoon",
        "--icon",
        str(ico_path),
        "--add-data",
        f"{assets_dir};ui/assets",
        "--add-data",
        f"{root / '.env.example'};.",
        "--hidden-import",
        "win32com.client",
        "--hidden-import",
        "pythoncom",
        "--hidden-import",
        "pycaw.pycaw",
        "--hidden-import",
        "mss",
        "--hidden-import",
        "mss.windows",
        "--hidden-import",
        "comtypes.client",
        "--collect-all",
        "vosk",
    ]
    for mod in excludes:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(root / "main.py"))

    print("Running PyInstaller:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(root))
    if res.returncode != 0:
        return res.returncode

    # Ensure .env.example and preserved user data are restored alongside executable
    if out_app_dir.exists():
        shutil.copy2(root / ".env.example", out_app_dir / ".env.example")
        if preserve_backup.exists():
            for item in preserve_backup.iterdir():
                dst = out_app_dir / item.name
                try:
                    if dst.exists():
                        if dst.is_dir():
                            shutil.rmtree(dst, ignore_errors=True)
                        else:
                            dst.unlink(missing_ok=True)
                    shutil.move(str(item), str(dst))
                except OSError:
                    if item.is_dir():
                        shutil.copytree(item, dst, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dst)
        print(f"Build succeeded! Portable Windows app ready at: {out_app_dir / 'RocketRaccoon.exe'}")

    # Clean intermediate build dir if desired? Keep spec/build neat
    if build_dir.exists():
        shutil.rmtree(build_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
