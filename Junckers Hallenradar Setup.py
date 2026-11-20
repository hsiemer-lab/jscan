"""Install Junckers Hallenradar into a per-user application directory."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import venv


NAME = "Junckers Hallenradar"
BUNDLE_ID = "local.junckers.hallenradar"
PROGRAM_FILES = (
    "hallenradar.py", "hallenradar_fenster.py", "hallenradar_crm.py",
    "hallenradar_crm_fenster.py", "hallenradar_design.py", "hallenradar_sharepoint.py", "requirements.txt",
    "icons/Junckers Logo.png",
    *(f"icons/{NAME}.{extension}" for extension in ("png", "ico", "icns")),
)


def install_directory(platform, home):
    if platform == "darwin":
        return home / "Applications" / NAME
    if platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return local / NAME
    if platform.startswith("linux"):
        data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        return data_home / NAME
    raise RuntimeError("Dieses Betriebssystem wird vom Installationsprogramm nicht unterstützt.")


def verify_project_folder(path):
    try:
        state = json.loads((path / "bestand.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(state, dict) and isinstance(state.get("projects"), dict)


def migrate_projects(source, target, explicit_source):
    data = target / "hallenradar-daten"
    if explicit_source is not None:
        candidates = (explicit_source,)
    else:
        candidates = (source / "hallenradar-daten", source.parent / "hallenradar-daten")
    old = next((candidate for candidate in candidates if verify_project_folder(candidate)), None)
    if old is None:
        if explicit_source is not None:
            raise RuntimeError(f"In {explicit_source} fehlt ein lesbarer Projektbestand.")
        return
    if (data / "bestand.json").exists():
        print(f"Vorhandener Projektbestand bleibt erhalten: {data}", flush=True)
        migrate_crm(old, data)
        return
    print(f"Projektbestand wird übernommen: {old}", flush=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="migration-") as directory:
        copy = Path(directory) / data.name
        shutil.copytree(old, copy, ignore=shutil.ignore_patterns("crm.sqlite3*"))
        migrate_crm(old, copy)
        if not data.exists():
            copy.replace(data)
            return
        # Publish the state file after all related reports and translations.
        for entry in sorted(copy.iterdir(), key=lambda item: item.name == "bestand.json"):
            destination = data / entry.name
            if not destination.exists():
                entry.replace(destination)


def migrate_crm(old, data):
    source = old / "crm.sqlite3"
    target = data / source.name
    if not source.is_file() or target.exists():
        return
    with tempfile.TemporaryDirectory(dir=data, prefix="crm-migration-") as directory:
        snapshot = Path(directory) / source.name
        snapshot.touch(mode=0o600)
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as existing:
            with closing(sqlite3.connect(snapshot)) as copy:
                existing.backup(copy)
        try:
            os.link(snapshot, target)
        except FileExistsError:
            return
    print(f"CRM-Verlauf wird übernommen: {target}", flush=True)


def write_launcher(target, python, platform):
    interpreter = python.relative_to(target)
    if platform == "win32":
        path = target / f"{NAME} starten.cmd"
        script = (
            '@echo off\nsetlocal\n'
            'cd /d "%~dp0"\n'
            f'"{interpreter}" "hallenradar.py" --fenster %*\n'
            'if errorlevel 1 pause\n'
        )
    else:
        extension = "command" if platform == "darwin" else "sh"
        path = target / f"{NAME} starten.{extension}"
        script = (
            '#!/bin/sh\nset -eu\n'
            'cd -- "$(dirname -- "$0")"\n'
            f'exec {shlex.quote("./" + interpreter.as_posix())} "hallenradar.py" --fenster "$@"\n'
        )
    path.write_text(script, encoding="utf-8")
    if platform != "win32":
        path.chmod(0o755)
    return path


def make_app_icon(target, python, launcher, platform, home):
    icon_dir = target / "icons"
    program = target / "hallenradar.py"
    if platform == "darwin":
        bundle = home / "Applications" / f"{NAME}.app"
        info = bundle / "Contents" / "Info.plist"
        if bundle.exists() and (
            not info.is_file() or plistlib.loads(info.read_bytes()).get("CFBundleIdentifier") != BUNDLE_ID
        ):
            raise RuntimeError(f"Unter {bundle} liegt bereits eine andere App.")
        executable = bundle / "Contents" / "MacOS" / "start"
        resources = bundle / "Contents" / "Resources"
        executable.parent.mkdir(parents=True, exist_ok=True)
        resources.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon_dir / f"{NAME}.icns", resources / f"{NAME}.icns")
        executable.write_text(
            "#!/bin/sh\nexec " + " ".join(map(shlex.quote, (str(python), str(program), "--fenster"))) + "\n",
            encoding="utf-8",
        )
        executable.chmod(0o755)
        info.write_bytes(plistlib.dumps({
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleName": NAME,
            "CFBundleDisplayName": NAME,
            "CFBundlePackageType": "APPL",
            "CFBundleExecutable": "start",
            "CFBundleIconFile": f"{NAME}.icns",
            "CFBundleVersion": "3",
            "CFBundleShortVersionString": "2.1",
        }))
        return bundle

    if platform == "win32":
        env = {
            **os.environ,
            "JUNCKERS_NAME": NAME,
            "JUNCKERS_PYTHON": str(python.with_name("pythonw.exe")),
            "JUNCKERS_PROGRAM": str(program),
            "JUNCKERS_INSTALL_DIR": str(target),
            "JUNCKERS_ICON": str(icon_dir / f"{NAME}.ico"),
        }
        command = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @('DesktopDirectory', 'Programs')) {
    $directory = [Environment]::GetFolderPath($folder)
    if (-not $directory) { continue }
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $shortcut = $shell.CreateShortcut((Join-Path $directory ($env:JUNCKERS_NAME + '.lnk')))
    $shortcut.TargetPath = $env:JUNCKERS_PYTHON
    $shortcut.Arguments = '"' + $env:JUNCKERS_PROGRAM + '" --fenster'
    $shortcut.WorkingDirectory = $env:JUNCKERS_INSTALL_DIR
    $shortcut.IconLocation = $env:JUNCKERS_ICON + ',0'
    $shortcut.Description = $env:JUNCKERS_NAME
    $shortcut.Save()
}
"""
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], check=True, env=env
        )
        return None

    data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    desktop = data_home / "applications" / f"{BUNDLE_ID}.desktop"
    desktop.parent.mkdir(parents=True, exist_ok=True)
    # Escape Exec for its quoting rules and then for the desktop file's string parser.
    command = str(launcher).replace("%", "%%")
    command = "".join("\\" + char if char in '\\"$`' else char for char in command)
    command = command.replace("\\", "\\\\")
    icon = str(icon_dir / f"{NAME}.png").replace("\\", "\\\\")
    desktop.write_text(
        f'[Desktop Entry]\nType=Application\nName={NAME}\nExec="{command}"\n'
        f'Icon={icon}\nTerminal=false\nCategories=Office;\n',
        encoding="utf-8",
    )
    return desktop


def install(source, target, *, launch=True, existing_data=None):
    for name in PROGRAM_FILES:
        if not (source / name).is_file():
            raise RuntimeError(f"Datei fehlt: {name}. Bitte entpacke das gesamte Installationspaket.")
    if existing_data is not None and not verify_project_folder(existing_data):
        raise RuntimeError(f"In {existing_data} fehlt ein lesbarer Projektbestand.")

    tk_check = (
        "import sys, tkinter; "
        "sys.exit(sys.platform == 'darwin' and tkinter.TkVersion < 8.6)"
    )
    subprocess.run([sys.executable, "-c", tk_check], check=True)
    target.mkdir(parents=True, exist_ok=True)
    env = target / ".venv"
    python_entry = Path("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    python = env / python_entry
    if sys.platform == "darwin" and python.is_file() and subprocess.run(
        [str(python), "-c", tk_check], check=False
    ).returncode:
        # Keep the previous runtime intact until a new runtime and its packages are ready.
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        env = target / f".venv-{version}-mac"
        python = env / python_entry
    if not python.is_file() or not (env / "pyvenv.cfg").is_file():
        print("Python-Umgebung wird eingerichtet …", flush=True)
        venv.EnvBuilder(with_pip=True).create(env)
    print("Programmpakete werden installiert …", flush=True)
    subprocess.run(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(source / "requirements.txt")],
        check=True,
    )
    subprocess.run([str(python), "-c", "import tkinter, keyring, openpyxl, tzdata"], check=True)
    subprocess.run([str(python), "-c", tk_check], check=True)

    for name in PROGRAM_FILES:
        if source != target:
            with tempfile.TemporaryDirectory(dir=target, prefix="update-") as directory:
                copy = Path(directory) / Path(name).name
                shutil.copy2(source / name, copy)
                destination = target / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                copy.replace(destination)
    migrate_projects(source, target, existing_data)
    launcher = write_launcher(target, python, sys.platform)
    icon = make_app_icon(target, python, launcher, sys.platform, Path.home())
    print(f"Junckers Hallenradar ist installiert. Startdatei:\n{launcher}", flush=True)
    if icon:
        print(f"App-Symbol: {icon}", flush=True)
    else:
        print("App-Symbol auf dem Desktop und im Startmenü.", flush=True)
    if launch:
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/open", str(icon)], check=True)
        else:
            executable = python.with_name("pythonw.exe") if sys.platform == "win32" else python
            subprocess.Popen([str(executable), str(target / "hallenradar.py"), "--fenster"], cwd=target)
    return launcher


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ordner", type=Path, help="Alternativer Installationsordner.")
    parser.add_argument("--daten", type=Path, help="Vorhandener hallenradar-daten-Ordner zur Übernahme.")
    parser.add_argument("--ohne-start", action="store_true", help="Nur installieren.")
    args = parser.parse_args()
    if sys.version_info < (3, 9):
        parser.error("Junckers Hallenradar benötigt Python 3.9 oder neuer mit Tkinter.")
    source = Path(__file__).resolve().parent
    try:
        target = (args.ordner or install_directory(sys.platform, Path.home())).expanduser().resolve()
        install(source, target, launch=not args.ohne_start, existing_data=args.daten)
    except subprocess.CalledProcessError:
        print(
            "Installation fehlgeschlagen. Prüfe die Meldung oben. Für Junckers Hallenradar "
            "sind Python mit Tkinter sowie eine Internetverbindung zur Paketinstallation erforderlich.",
            file=sys.stderr,
        )
        return 1
    except (OSError, RuntimeError, sqlite3.Error) as error:
        print(f"Installation fehlgeschlagen: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
