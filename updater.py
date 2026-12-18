import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ALLOWED_DL_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "codeload.github.com",
}


def parse_ver(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", v)]
    return tuple(nums) if nums else (0,)


def _validate_github_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _ALLOWED_DL_HOSTS:
        raise RuntimeError(f"Niedozwolony adres pobierania: {parsed.scheme}://{host}")


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: str) -> None:
    dest_real = os.path.realpath(dest_dir)
    os.makedirs(dest_real, exist_ok=True)
    for info in zf.infolist():
        # Odrzuć symlinki (Unix mode 0o120000) oraz ścieżki wychodzące poza dest_dir (Zip Slip)
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            continue
        target = os.path.realpath(os.path.join(dest_real, info.filename))
        if target != dest_real and not target.startswith(dest_real + os.sep):
            raise RuntimeError(f"Niebezpieczna ścieżka w archiwum ZIP: {info.filename}")
        zf.extract(info, dest_real)


def fetch_latest_release(repo: str, current_version: str) -> tuple[str | None, str | None]:
    """Zwraca (tag, dl_url) jeśli dostępna nowsza wersja niż current_version, inaczej (None, None)."""
    repo = repo.strip()
    if not _REPO_RE.match(repo):
        raise RuntimeError("Niepoprawny format repozytorium GitHub.")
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
    _validate_github_url(str(dl_url))
    return tag, str(dl_url)


def download_and_prepare_update(app_dir: str, dl_url: str, entry_script: str) -> None:
    _validate_github_url(dl_url)
    for p in (app_dir, entry_script):
        if any(ch in p for ch in ('"', "&", "|", ">", "<", "\n", "\r", "%")):
            raise RuntimeError("Ścieżka aplikacji zawiera niedozwolone znaki.")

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
        _safe_extract_zip(zf, ext_dir)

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
