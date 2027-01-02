"""Check GitHub releases and install verified portable updates after EBT exits."""

from dataclasses import dataclass
from filecmp import cmp
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
from shutil import copy2, copyfileobj, rmtree
import stat
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile


REPOSITORY = "CoDrazen/Enshrouded-Base-Transfer"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-beta(?:\.(\d+))?)?", re.ASCII)
BASE_VERSION = "v0.4.3-beta"
STAGE_NAME = ".ebt-update"
MAX_DOWNLOAD = 2 * 1024**3
MAX_UNPACKED = 4 * 1024**3
APP_FILES = frozenset({"ensbase_ui.py", "portable_update.py", "ui_language.py", "LICENSE", "README.md",
                       "START HERE.txt", "run.bat", "run.sh", "Start on Windows.vbs", "Start on Linux.desktop"})
APP_DIRECTORIES = frozenset({"ensbase", "languages", "notices"})
REQUIRED_FILES = APP_FILES | {
    "runtime/windows/python.exe", "runtime/windows/pythonw.exe", "runtime/linux.tar.gz",
}


class UpdateError(OSError):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    size: int = 0
    digest: str = ""

    @property
    def page(self) -> str:
        return f"{RELEASES_URL}/tag/{self.version}"

    @property
    def filename(self) -> str:
        return f"EBT-{self.version}.zip"

    @property
    def download(self) -> str:
        return f"{RELEASES_URL}/download/{self.version}/{self.filename}"


def version_key(tag: str) -> tuple[int, int, int, bool, int] | None:
    match = VERSION.fullmatch(tag)
    if match is None:
        return None
    major, minor, patch, beta_number = match.groups()
    return int(major), int(minor), int(patch), "-beta" not in tag, int(beta_number or 0)


def installed_version(root: Path) -> str:
    try:
        first_lines = (root / "START HERE.txt").read_text(encoding="utf-8-sig").splitlines()[:2]
    except FileNotFoundError:
        return BASE_VERSION
    if len(first_lines) == 2 and first_lines[1].startswith("Version "):
        tag = "v" + first_lines[1].removeprefix("Version ").strip()
        if version_key(tag) is not None:
            return tag
    return BASE_VERSION


def is_portable(root: Path) -> bool:
    return (sys.platform in ("win32", "linux") and not (root / ".git").exists()
            and (root / "START HERE.txt").is_file()
            and (root / "runtime/linux.tar.gz").is_file()
            and (root / "runtime/windows/pythonw.exe").is_file())


class GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        host = target.hostname or ""
        if target.scheme != "https" or not (host in ("github.com", "api.github.com")
                                             or host.endswith(".githubusercontent.com")):
            raise UpdateError("GitHub redirected the update to an unexpected address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_github(url: str, accept: str):
    request = Request(url, headers={"Accept": accept, "User-Agent": "Enshrouded-Base-Transfer"})
    return build_opener(GitHubRedirects()).open(request, timeout=25)


def check_for_update(current: str) -> Release | None:
    current_key = version_key(current)
    if current_key is None:
        raise UpdateError("Unknown installed version.")
    with open_github(RELEASES_API, "application/vnd.github+json") as response:
        try:
            releases = json.loads(response.read(4 * 1024**2))
        except (ValueError, UnicodeError) as exc:
            raise UpdateError("GitHub returned invalid release information.") from exc
    if not isinstance(releases, list):
        raise UpdateError("GitHub returned invalid release information.")

    choices = []
    for entry in releases:
        if not isinstance(entry, dict) or entry.get("draft") is not False:
            continue
        tag = entry.get("tag_name")
        key = version_key(tag) if isinstance(tag, str) else None
        if key is None or key <= current_key:
            continue
        if "-beta" not in current and entry.get("prerelease") is not False:
            continue
        release = Release(tag)
        for asset in entry.get("assets") or ():
            if (not isinstance(asset, dict) or asset.get("name") != release.filename
                    or asset.get("state") != "uploaded"):
                continue
            digest = asset.get("digest") or ""
            size = asset.get("size")
            if (asset.get("browser_download_url") == release.download and type(size) is int
                    and 0 < size <= MAX_DOWNLOAD and isinstance(digest, str)
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                release = Release(tag, size, digest.removeprefix("sha256:"))
            break
        choices.append((key, release))
    return max(choices, default=(None, None), key=lambda choice: choice[0])[1]


def _download(release: Release, archive: Path, progress) -> None:
    if not release.digest or not 0 < release.size <= MAX_DOWNLOAD:
        raise UpdateError("The release ZIP does not have a verified download.")
    digest = sha256()
    size = percent = 0
    with open_github(release.download, "application/octet-stream") as response, archive.open("xb") as output:
        while chunk := response.read(1024**2):
            size += len(chunk)
            if size > release.size:
                raise UpdateError("The download is larger than expected.")
            output.write(chunk)
            digest.update(chunk)
            next_percent = size * 100 // release.size
            if next_percent != percent:
                percent = next_percent
                progress(percent)
    if size != release.size or digest.hexdigest() != release.digest:
        raise UpdateError("The download did not match the release checksum.")


def _archive_path(filename: str, prefix: str) -> PurePosixPath:
    parts = filename.rstrip("/").split("/")
    if (len(parts) < 2 or parts[0] != prefix or any(
            part in ("", ".", "..") or part.endswith((".", " "))
            or any(ord(c) < 32 or c in '\\:<>"|?*' for c in part)
            or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", part.split(".")[0], re.I)
            for part in parts)):
        raise UpdateError("The ZIP contains an invalid file path.")
    return PurePosixPath(*parts[1:])


def _user_file(path) -> bool:
    name = path.name.casefold()
    return name.endswith((".ksd", ".ensbase", ".emberbase", ".emberbase.zip")) or ".ksd." in name


def _app_file(path: PurePosixPath) -> bool:
    return (not _user_file(path) and path.suffix.casefold() != ".ini" and
            (path.as_posix() in APP_FILES or path.parts[0] in APP_DIRECTORIES
             or path.as_posix() == "runtime/linux.tar.gz"
             or path.parts[:2] == ("runtime", "windows")))


def _extract(archive: Path, destination: Path, release: Release) -> None:
    seen = set()
    extracted = set()
    prefix = f"EBT-{release.version}"
    try:
        with ZipFile(archive) as bundle:
            if sum(entry.file_size for entry in bundle.infolist()) > MAX_UNPACKED:
                raise UpdateError("The unpacked update is too large.")
            for entry in bundle.infolist():
                if entry.is_dir() and entry.filename == prefix + "/":
                    continue
                relative = _archive_path(entry.filename, prefix)
                key = relative.as_posix().casefold()
                mode = entry.external_attr >> 16
                if key in seen or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise UpdateError("The ZIP contains a duplicate or unsupported file.")
                seen.add(key)
                if entry.is_dir():
                    continue
                if not _app_file(relative):
                    raise UpdateError("The ZIP contains files outside the portable app.")
                output = destination.joinpath(*relative.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(entry) as source, output.open("xb") as target:
                    copyfileobj(source, target)
                if mode & 0o111 or relative.as_posix() in ("run.sh", "Start on Linux.desktop"):
                    output.chmod(0o755)
                extracted.add(relative.as_posix())
    except BadZipFile as exc:
        raise UpdateError("The downloaded file is not a valid portable ZIP.") from exc
    if not REQUIRED_FILES <= extracted or installed_version(destination) != release.version:
        raise UpdateError("The ZIP does not contain the expected portable release.")


def _filesystem_path(path: Path) -> Path:
    if sys.platform != "win32":
        return path
    # A portable folder plus the staging directory can exceed Win32 MAX_PATH.
    absolute = str(path.absolute())
    if absolute.startswith("\\\\?\\"):
        return Path(absolute)
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def prepare_update(root: Path, release: Release, progress, unpacking) -> Path:
    if not is_portable(root):
        raise UpdateError("Updates can only be installed into a portable copy.")
    available = version_key(release.version)
    if available is None or available <= version_key(installed_version(root)):
        raise UpdateError("This update is no longer newer than the installed version.")
    stage = _filesystem_path(root / STAGE_NAME)
    try:
        stage.mkdir()
    except FileExistsError as exc:
        raise UpdateError(f"An update folder already exists: {stage}") from exc
    try:
        archive = stage / release.filename
        _download(release, archive, progress)
        unpacking()
        _extract(archive, stage / "files", release)
        archive.unlink()
        # Keep the helper runtime outside the files being installed. This also
        # lets it roll back a replace on Windows, where running DLLs are locked.
        worker = stage / "worker"
        worker.mkdir()
        if sys.platform == "win32":
            runtime = root / "runtime/windows"
            # The embedded interpreter and its stdlib extensions live next to python.exe.
            for source in runtime.iterdir():
                if source.is_file() and (source.name == "python.exe" or
                                         source.suffix.casefold() in (".dll", ".pyd", ".zip", "._pth")):
                    copy2(source, worker / source.name)
        else:
            subprocess.run(["tar", "-xzf", str(root / "runtime/linux.tar.gz"), "-C", str(worker)],
                           check=True, capture_output=True)
        copy2(Path(__file__), stage / "worker.py")
        return root / STAGE_NAME
    except Exception:
        discard_prepared_update(stage)
        raise


def discard_prepared_update(stage: Path) -> None:
    rmtree(_filesystem_path(stage), ignore_errors=True)


def launch_installer(stage: Path, arguments: list[str]) -> subprocess.Popen:
    windows = sys.platform == "win32"
    engine = stage / ("worker/python.exe" if windows else "worker/linux/bin/python3")
    return subprocess.Popen([str(engine), "-IB", str(stage / "worker.py"), *arguments], cwd=stage,
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW if windows else 0)


def _check_target(root: Path, relative: Path) -> Path:
    target = root / relative
    for path in (target, *target.parents):
        if path == root:
            break
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise UpdateError("An app file points outside its normal location.")
    return target


def _restart(root: Path, arguments: list[str], ready: Path | None = None) -> None:
    if sys.platform == "win32":
        command = [str(root / "runtime/windows/pythonw.exe"), "-B", str(root / "ensbase_ui.py")]
    else:
        command = ["sh", str(root / "run.sh")]
    environment = os.environ.copy()
    if ready is not None:
        environment["ENSBASE_UPDATE_RESTART"] = "1"
    process = subprocess.Popen([*command, *arguments], cwd=root, env=environment, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if ready is None:
        return
    deadline = monotonic() + 120
    while monotonic() < deadline:
        if ready.exists():
            return
        if process.poll() is not None:
            raise UpdateError("The updated app closed before it was ready.")
        sleep(0.1)
    process.terminate()
    process.wait()
    raise UpdateError("The updated app did not start in time.")


def _result(stage: Path, status: str, details: str = "") -> None:
    temporary = stage / "result.tmp"
    temporary.write_text(json.dumps({"status": status, "details": details}), encoding="utf-8")
    temporary.replace(stage / "result.json")


def install_update(stage: Path, arguments: list[str]) -> None:
    app_root = stage.parent
    stage = _filesystem_path(stage)
    root = stage.parent
    files = stage / "files"
    backup = stage / "previous"
    changed = []
    applied = []
    cached_runtime = root / "runtime/linux"
    previous_runtime = backup / "runtime/linux"
    try:
        _check_target(root, Path("runtime/linux"))
        for source in sorted(path for path in files.rglob("*") if path.is_file()):
            relative = source.relative_to(files)
            target = _check_target(root, relative)
            old = backup / relative if target.exists() else None
            if (old is not None and stat.S_IMODE(source.stat().st_mode) == stat.S_IMODE(target.stat().st_mode)
                    and cmp(source, target, shallow=False)):
                continue
            if old is not None:
                old.parent.mkdir(parents=True, exist_ok=True)
                copy2(target, old)
            changed.append((source, target, old))
        # Retain a list for recovery if the machine stops during installation.
        (stage / "rollback.json").write_text(json.dumps([
            {"file": target.relative_to(root).as_posix(), "had_previous_file": old is not None}
            for _, target, old in changed
        ], indent=2), encoding="utf-8")
        if cached_runtime.is_dir() and any(target == root / "runtime/linux.tar.gz" for _, target, _ in changed):
            if any(_user_file(path) for path in cached_runtime.rglob("*")):
                raise UpdateError("The Linux runtime folder contains saves or base builds.")
            previous_runtime.parent.mkdir(parents=True, exist_ok=True)
            cached_runtime.replace(previous_runtime)
        for source, target, old in changed:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
            applied.append((target, old))
        _restart(app_root, arguments, stage / "ready")
    except Exception as exc:
        rollback_errors = []
        if previous_runtime.exists():
            applied.insert(0, (cached_runtime, previous_runtime))
        for target, old in reversed(applied):
            try:
                if old is None:
                    target.unlink()
                else:
                    old.replace(target)
            except OSError as rollback_error:
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            _result(stage, "restore_failed", "\n".join((str(exc), *rollback_errors)))
        else:
            _result(stage, "rolled_back", str(exc))
            try:
                _restart(app_root, arguments)
            except OSError as restart_error:
                _result(stage, "rolled_back", f"{exc}\n{restart_error}")
    else:
        _result(stage, "updated")


def update_result(root: Path) -> dict | None:
    try:
        stage = _check_target(_filesystem_path(root), Path(STAGE_NAME))
        result = json.loads((stage / "result.json").read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else None
    except (OSError, ValueError):
        return None


def clear_finished_update(root: Path) -> None:
    stage = _filesystem_path(root / STAGE_NAME)
    if (update_result(root) or {}).get("status") in ("updated", "rolled_back"):
        # Delete the marker last so a locked worker file can be retried later.
        marker = stage / "result.json"
        for child in stage.iterdir():
            if child != marker:
                if child.is_dir():
                    rmtree(child)
                else:
                    child.unlink()
        marker.unlink()
        stage.rmdir()


if __name__ == "__main__":
    # EOF from the app's end of the pipe signals that it has fully exited.
    sys.stdin.buffer.read()
    install_update(Path(__file__).resolve().parent, sys.argv[1:])
