# PyInstaller settings for the launcher. packaging/build.py runs this file.
# One file on Windows, an .app on a Mac.

import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]

import licenses
from build import ICON, LICENCES, NUMBERS, PROGRAM
from launcher import NAME, VERSION

a = Analysis([str(ROOT / "launch.py")], pathex=[str(ROOT)],
             datas=[(str(ROOT / "launcher" / "images"), "launcher/images")])
a.binaries = licenses.without_system_runtime(a.binaries)
licenses.collect((a.pure, a.scripts, a.binaries, a.datas), ROOT, LICENCES, f"{NAME} {VERSION}")
a.datas += [(f"LICENSES/{text.name}", str(text), "DATA") for text in LICENCES.iterdir()]
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name=PROGRAM, console=False, upx=False)
    BUNDLE(COLLECT(exe, a.binaries, a.datas, name=PROGRAM, upx=False), name=f"{PROGRAM}.app",
           icon=str(ICON), bundle_identifier="org.leapps.launcher", version=VERSION,
           info_plist={"CFBundleVersion": VERSION, "NSHighResolutionCapable": True})
else:
    from PyInstaller.utils.win32 import versioninfo as vi

    numbers = (*NUMBERS, 0, 0, 0)[:4]
    words = {"CompanyName": "Alexis Brignoni", "FileDescription": NAME, "FileVersion": VERSION,
             "InternalName": NAME, "LegalCopyright": "MIT License", "OriginalFilename": f"{PROGRAM}.exe",
             "ProductName": NAME, "ProductVersion": VERSION}
    EXE(pyz, a.scripts, a.binaries, a.datas, name=PROGRAM, console=False, upx=False, icon=str(ICON),
        version=vi.VSVersionInfo(
            ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
            kids=[vi.StringFileInfo([vi.StringTable("040904b0", [
                vi.StringStruct(key, value) for key, value in words.items()])]),
                  vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])])]))
