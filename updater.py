import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile


def parse_ver(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", v)]
    return tuple(nums) if nums else (0,)


def fetch_latest_release(repo: str, current_version: str) -> tuple[str | None, str | None]:
    """Zwraca (tag, dl_url) jeśli dostępna nowsza wersja niż current_version, inaczej (None, None)."""
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(api_url, headers={"User-Agent": "PoE2-Helper-Updater"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        rel = json.loads(resp.read().decode("utf-8"))
    tag = str(rel.get("tag_name", "")).strip()
    if not tag:
        raise RuntimeError("Brak wydań (Releases) w repozytorium.")
    if parse_ver(tag) <= parse_ver(current_version):
        return None, None

    dl_url = None
    for asset in rel.get("assets", []):
        if str(asset.get("name", "")).lower().endswith(".zip"):
            dl_url = asset.get("browser_download_url")
            break
    if not dl_url:
        dl_url = rel.get("zipball_url")
    if not dl_url:
        raise RuntimeError("Wydanie nie zawiera pliku ZIP.")
    return tag, dl_url


def download_and_prepare_update(app_dir: str, dl_url: str, entry_script: str) -> None:
    upd_dir = os.path.join(app_dir, "_update_tmp")
    if os.path.isdir(upd_dir):
        shutil.rmtree(upd_dir, ignore_errors=True)
    os.makedirs(upd_dir, exist_ok=True)
    zip_path = os.path.join(upd_dir, "update.zip")

    req = urllib.request.Request(dl_url, headers={"User-Agent": "PoE2-Helper-Updater"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(zip_path, "wb") as out:
        shutil.copyfileobj(resp, out)

    ext_dir = os.path.join(upd_dir, "ext")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(ext_dir)

    entries = os.listdir(ext_dir)
    src_dir = ext_dir
    if len(entries) == 1 and os.path.isdir(os.path.join(ext_dir, entries[0])):
        src_dir = os.path.join(ext_dir, entries[0])

    bat_path = os.path.join(app_dir, "_apply_update.bat")
    launch_cmd = (
        f'start "" "{sys.executable}"'
        if getattr(sys, "frozen", False)
        else f'start "" "{sys.executable}" "{os.path.abspath(entry_script)}"'
    )
    bat = f"""@echo off
timeout /t 2 /nobreak >nul
robocopy "{src_dir}" "{app_dir}" /E /IS /IT /R:1 /W:1 /MT:4 /XF config.json overlay.log _apply_update.bat /XD runes trade_session scan_logs _update_tmp >nul
rmdir /s /q "{upd_dir}"
{launch_cmd}
del "%~f0"
"""
    with open(bat_path, "w", encoding="utf-8") as bf:
        bf.write(bat)

    subprocess.Popen(["cmd", "/c", bat_path], creationflags=subprocess.CREATE_NO_WINDOW)
