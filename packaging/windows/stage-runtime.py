"""Stage the Windows Python and the wheels used by the worker."""
from importlib.metadata import distribution
from pathlib import Path
from shutil import copy2, copytree, ignore_patterns
import py_compile
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo


def parser_archive(source, output, prefix=""):
    """Build import-only archives from packaged code. No user input or runtime cache."""
    with TemporaryDirectory() as scratch, ZipFile(output, "x") as archive:
        compiled = Path(scratch) / "module.pyc"
        for module in sorted(source.rglob("*.py")):
            relative = module.relative_to(source)
            if relative.parts[0] == "site-packages":
                continue
            name = prefix + relative.as_posix()
            py_compile.compile(str(module), cfile=str(compiled), dfile=name,
                               doraise=True, optimize=0,
                               invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            archive.writestr(ZipInfo(name + "c"), compiled.read_bytes())
        if not archive.namelist():
            raise ValueError("No parser modules found")


def runtime_packages():
    requirements = Path(__file__).with_name("runtime-requirements.txt")
    for line in requirements.read_text(encoding="utf-8").splitlines():
        pin = line.split("#", 1)[0].strip()
        if not pin:
            continue
        name, _, version = pin.partition("==")
        if not name or not version:
            raise ValueError(f"Invalid runtime dependency in {requirements.name}: {pin}")
        yield name, version


def stage_runtime(destination: Path) -> None:
    base = Path(sys.base_prefix)
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    destination.mkdir()
    for filename in ("python.exe", "python3.dll", f"python{version}.dll", "LICENSE.txt"):
        copy2(base / filename, destination / filename)

    copytree(base / "DLLs", destination / "DLLs",
             ignore=ignore_patterns("*.lib", "*.pdb", "_test*"))
    lib = destination / "Lib"
    copytree(base / "Lib", lib, ignore=ignore_patterns(
        "__pycache__", "site-packages", "test", "tests", "idlelib", "ensurepip", "venv"
    ))

    for name, version_pin in runtime_packages():
        package = distribution(name)
        if package.version != version_pin:
            raise ValueError(f"Staging requires {name}=={version_pin}, found {package.version}")
        package_root = Path(package.locate_file("")).resolve()
        for entry in package.files or ():
            source = Path(package.locate_file(entry)).resolve()
            if not source.is_relative_to(package_root) or source.suffix == ".pyc":
                continue
            relative = source.relative_to(package_root)
            if name == "opencv-python-headless" and relative.name.startswith("opencv_videoio_ffmpeg"):
                # Omnora video tools use the separate, licensed FFmpeg process.
                continue
            target = lib / "site-packages" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(source, target)
        print(f"{package.metadata['Name']}=={package.version}")

    parser_archive(lib, destination / "parser-stdlib.zip")
    parser_archive(lib / "site-packages/pypdf", destination / "parser-pypdf.zip", "pypdf/")
    (destination / f"python{version}._pth").write_text(
        ".\nLib\nDLLs\nLib/site-packages\n../worker\n", encoding="ascii"
    )


if __name__ == "__main__":
    stage_runtime(Path(sys.argv[1]))
