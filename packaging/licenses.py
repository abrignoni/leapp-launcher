"""
The licence texts of the code a build carries, collected from what PyInstaller put in it.

A package is listed when one of its files is in the program. A package nobody expected stops the
build: the computer it runs on had something extra installed. So does a file that cannot be traced.
"""

import os
import platform
import re
import shutil
import sys
from importlib import metadata
from pathlib import Path

EXPECTED = {"pillow", "certifi"}  # what requirements.txt brings into the program
LICENCE = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.I)
# Windows 10 and later always load this from the system, never a program's own copy:
# learn.microsoft.com/cpp/windows/universal-crt-deployment
SYSTEM_RUNTIME = re.compile(r"^(api-ms-win-.+|ucrtbase)\.dll$", re.I)


def without_system_runtime(binaries):
    """ The files to carry, less the Windows runtime every supported Windows has. """
    return [entry for entry in binaries if not SYSTEM_RUNTIME.match(Path(entry[0]).name)]


def _real(path):
    return os.path.normcase(os.path.realpath(str(path)))


def _texts(dist):
    """ {name: file} for the licence files a package ships. """
    return {"-".join(Path(str(entry)).parts[1:]): Path(dist.locate_file(entry))
            for entry in dist.files or []
            if Path(str(entry)).parts[0].endswith(".dist-info") and LICENCE.match(Path(str(entry)).name)}


def _python_text():
    for place in (Path(os.__file__).resolve().parent, Path(sys.base_prefix)):
        if (place / "LICENSE.txt").is_file():
            return place / "LICENSE.txt"
    raise SystemExit("licences: the LICENSE.txt of this Python was not found")


def packages_in(tables, root):
    """ The installed packages with a file in the program, by name. """
    owners = {_real(dist.locate_file(entry)): dist for dist in metadata.distributions()
              for entry in dist.files or []}
    bases = tuple(_real(base) + os.sep for base in {sys.base_prefix, sys.prefix})
    found, unknown = {}, []
    for name, source, *_kind in (entry for table in tables for entry in table):
        if not source or not os.path.isabs(source):
            continue
        source = _real(source)
        if source in owners:
            found[owners[source].metadata["Name"].lower()] = owners[source]
        elif not source.startswith(_real(root) + os.sep) and (
                not source.startswith(bases) or "site-packages" in Path(source).parts):
            unknown.append(name)
    found.pop("pyinstaller", None)  # listed on its own
    if unknown:
        raise SystemExit("licences: where these files came from is not known: " + ", ".join(unknown))
    if set(found) - EXPECTED:
        raise SystemExit("licences: packages this program does not use would ship: "
                         f"{', '.join(sorted(set(found) - EXPECTED))}. Build in a clean environment.")
    return found


def collect(tables, root, out, title):
    """ Write the licences of a build to out, with INDEX.md naming each. """
    found = packages_in(tables, root)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    lines = [f"# Licenses of the code inside {title}", "",
             f"Built on {platform.system()} {platform.machine()}. The launcher's own code is MIT "
             "(LEAPP-Launcher.txt).", ""]
    shutil.copyfile(root / "LICENSE", out / "LEAPP-Launcher.txt")
    for name, dist in sorted({**found, "pyinstaller": metadata.distribution("pyinstaller")}.items()):
        texts = _texts(dist)
        if not texts:
            raise SystemExit(f"licences: {name} ships no licence file")
        saved = []
        for text, source in sorted(texts.items()):
            saved.append(f"{name}-{text.removeprefix('licenses-').removesuffix('.txt')}.txt")
            shutil.copyfile(source, out / saved[-1])
        licence = dist.metadata["License-Expression"] or dist.metadata["License"] or "see its file"
        lines.append(f"- {dist.metadata['Name']} {dist.version}: {licence.splitlines()[0]} ({', '.join(saved)}). "
                     f"Source: https://pypi.org/project/{name}/{dist.version}/#files")
    shutil.copyfile(_python_text(), out / "Python.txt")
    # A Mac's Python leaves the second of these out of its LICENSE.txt, and none has the first.
    for text in ("Tcl-Tk.txt", "Python-included-software.txt"):
        shutil.copyfile(root / "LICENSES" / text, out / text)
    lines += [f"- Python {platform.python_version()} (Python.txt)",
              "- Software inside Python, such as OpenSSL (Python-included-software.txt)", "- Tcl/Tk, which draws the window (Tcl-Tk.txt)",
              "", "PyInstaller packed the program. Its license has an exception for the part it puts in a program.",
              ""]
    (out / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")
