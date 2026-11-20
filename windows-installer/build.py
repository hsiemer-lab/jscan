"""Build a single offline Windows installer from a verified runtime and wheel set."""
import argparse
import os
from pathlib import Path
import runpy
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
MACHINES = {"amd64": 0x8664, "arm64": 0xAA64}
RUNTIME_FILES = (
    "python.exe", "pythonw.exe", "python313.dll", "vcruntime140.dll", "LICENSE.txt",
    "DLLs/_tkinter.pyd", "DLLs/_sqlite3.pyd", "Lib/tkinter/__init__.py",
    "tcl/tcl8.6/init.tcl", "tcl/tk8.6/tk.tcl",
)


def machine(file):
    with file.open("rb") as binary:
        assert binary.read(2) == b"MZ"
        binary.seek(0x3C)
        offset, = struct.unpack("<I", binary.read(4))
        binary.seek(offset)
        signature, processor = struct.unpack("<4sH", binary.read(6))
        assert signature == b"PE\0\0"
    return processor


def build(args):
    runtime = args.runtime.resolve()
    go = args.go.resolve()
    app = runpy.run_path(str(ROOT / "Junckers Hallenradar Setup.py"))
    wheels = sorted(args.wheels.glob("*.whl"))
    if not wheels:
        raise ValueError("No dependency wheels found")
    for relative in RUNTIME_FILES:
        if not (runtime / relative).is_file():
            raise ValueError(f"Missing runtime file: {relative}")
    if machine(runtime / "pythonw.exe") != MACHINES[args.arch]:
        raise ValueError("The Python runtime does not match the target architecture")

    with TemporaryDirectory(prefix="hallenradar-windows-") as temporary:
        work = Path(temporary)
        source = Path(__file__).with_name("main_windows.go")
        (work / source.name).write_bytes(source.read_bytes())
        payload = work / "payload.zip"
        with ZipFile(payload, "w", ZIP_DEFLATED, compresslevel=6) as archive:
            for file in sorted(runtime.rglob("*")):
                relative = file.relative_to(runtime)
                if file.is_file() and relative.parts[0] not in {"Scripts", "include", "libs"}:
                    archive.write(file, (Path("runtime") / relative).as_posix())
            for name in (
                *app["PROGRAM_FILES"], "Junckers Hallenradar - Anleitung.md",
                "SharePoint und iPhone - Einrichtung.md", "iphone/config.example.json",
            ):
                archive.write(ROOT / name, f"app/{name}")
            archive.write(go.parents[1] / "LICENSE", "Go-LICENSE.txt")
            for wheel in wheels:
                with ZipFile(wheel) as dependency:
                    for item in dependency.infolist():
                        if item.is_dir():
                            continue
                        if item.filename.split("/")[0].endswith(".data"):
                            raise ValueError(f"Unsupported wheel layout: {wheel.name}")
                        archive.writestr("runtime/Lib/site-packages/" + item.filename, dependency.read(item))
        with ZipFile(payload) as archive:
            assert archive.testzip() is None
            assert len(archive.namelist()) == len(set(archive.namelist()))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        build_env = dict(os.environ, GOOS="windows", GOARCH=args.arch, CGO_ENABLED="0",
                         GOCACHE=str(Path(temporary) / "go-cache"), GOTOOLCHAIN="local", GOPROXY="off")
        output = args.output.resolve()
        subprocess.run(
            [str(go), "build", "-trimpath", "-ldflags=-s -w -H=windowsgui", "-o", str(output), source.name],
            check=True, cwd=work, env=build_env,
        )
        assert machine(output) == MACHINES[args.arch]
        # The native executable contains the exact, CRC-checked application archive.
        assert payload.read_bytes() in output.read_bytes()
        print(f"{output}: {output.stat().st_size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=MACHINES, required=True)
    parser.add_argument("--runtime", type=Path, required=True, help="Extracted Astral Windows CPython 3.13 python directory")
    parser.add_argument("--wheels", type=Path, required=True, help="Directory of pure Python wheels including pywin32-ctypes")
    parser.add_argument("--go", type=Path, required=True, help="Path to the Go compiler")
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args())
