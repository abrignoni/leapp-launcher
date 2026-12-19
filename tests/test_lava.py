""" LAVA: its downloads, its Windows installer and its signature, and the version it records. """

import hashlib
import os
import plistlib
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from launcher import fetch, programs
from launcher.tools import LAVA
from tests.fake_github import FakeGitHub

# The names of LAVA 2026.1.3's files, as its release has them.
RELEASE = {"assets": [{"name": f"LAVA-2026.1.3-{end}"} for end in (
    "Linux_arm64.AppImage", "Linux_x64.AppImage", "Linux_x64.snap", "macOS-Apple_Silicon.dmg",
    "macOS-Mac_Intel.dmg", "Windows_arm64-Setup.exe", "Windows_x64-Setup.exe")] + [
        {"name": "SHA256SUMS.txt"}]}
SETUP = b"MZ" + b"\0" * 300_000
OLD = sorted(fetch.UNSIGNED)[0]  # an unsigned installer of 2026.1.3
OTHER = "ab" * 32
SIGNED = ("Valid", "CN=Alexis Brignoni, O=Alexis Brignoni, L=City, S=st, C=US")
ICON = r"C:\Users\someone\AppData\Local\Programs\LAVA\LAVA.exe"


class PickTest(unittest.TestCase):
    """ The file for this computer, among LAVA's own names. """

    def test_each_computer(self):
        for system, arm, name in (("darwin", True, "macOS-Apple_Silicon.dmg"),
                                  ("darwin", False, "macOS-Mac_Intel.dmg"),
                                  ("win32", True, "Windows_arm64-Setup.exe"),
                                  ("win32", False, "Windows_x64-Setup.exe")):
            self.assertEqual(fetch.pick(RELEASE, arm, system, "lava")["name"], f"LAVA-2026.1.3-{name}")
        with self.assertRaisesRegex(fetch.GetError, "no download for this computer"):
            fetch.pick(RELEASE, False, "linux", "lava")

    def test_arm_takes_the_other_when_there_is_no_arm_build(self):
        intel = {"assets": [a for a in RELEASE["assets"] if "arm64" not in a["name"]
                            and "Apple_Silicon" not in a["name"]]}
        self.assertTrue(fetch.pick(intel, True, "win32", "lava")["name"].endswith("Windows_x64-Setup.exe"))
        self.assertTrue(fetch.pick(intel, True, "darwin", "lava")["name"].endswith("Mac_Intel.dmg"))

    def test_names_do_not_cross(self):
        with self.assertRaises(fetch.GetError):
            fetch.pick(RELEASE, False, "win32")  # a LEAPP finds no zip among LAVA's files
        leapp = {"assets": [{"name": "iLEAPP-1-windows-x64-portable.zip"}]}
        with self.assertRaises(fetch.GetError):
            fetch.pick(leapp, False, "win32", "lava")

    def test_repository(self):
        self.assertEqual(LAVA.repo, "leapps-org/LAVA-releases")


class SignerTest(unittest.TestCase):
    """ Only Alexis Brignoni's signature, and an unsigned installer only from before there was one. """

    def test_names(self):
        for subject, name in ((SIGNED[1], "Alexis Brignoni"),
                              ('CN="Brignoni, Alexis", O=x', "Brignoni, Alexis"),
                              ("O=Alexis Brignoni, CN=Someone Else", "Someone Else"),
                              ("O=Alexis Brignoni", ""), ("", "")):
            self.assertEqual(fetch.common_name(subject), name, subject)

    def test_accepted(self):
        fetch.check_signer(*SIGNED, OTHER)
        fetch.check_signer(*SIGNED, OLD)
        for sha256 in fetch.UNSIGNED:
            fetch.check_signer("NotSigned", "", sha256)
        self.assertEqual(len(fetch.UNSIGNED), 2)

    def test_refused(self):
        for status, subject, sha256, words in (
                ("Valid", "CN=Someone Else, O=Alexis Brignoni", OLD, "someone other"),
                ("Valid", "CN=Not Alexis Brignoni", OTHER, "someone other"),
                ("Valid", "CN=Alexis Brignoni LLC", OTHER, "someone other"),
                ("NotSigned", "", OTHER, "not signed"),
                ("NotSigned", "", OLD.upper(), "not signed"),
                ("HashMismatch", SIGNED[1], OTHER, "HashMismatch"),
                ("NotTrusted", SIGNED[1], OLD, "NotTrusted"),
                ("", "", OLD, "no answer")):
            with self.assertRaisesRegex(fetch.GetError, words):
                fetch.check_signer(status, subject, sha256)

    def test_powershell_gets_the_path_apart_from_the_command(self):
        answer = subprocess.CompletedProcess([], 0, f"{SIGNED[0]}\r\n{SIGNED[1]}\r\n".encode(), b"")
        with mock.patch.object(fetch.subprocess, "run", return_value=answer) as run:
            self.assertEqual(fetch.signature(Path("C:/a b/$(x)'.exe")), SIGNED)
        command, environment = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertNotIn("$(x)", " ".join(command))
        self.assertEqual(environment["LAUNCHER_CHECK"], str(Path("C:/a b/$(x)'.exe")))
        answer = subprocess.CompletedProcess([], 0, b"NotSigned\r\n\r\n", b"")
        with mock.patch.object(fetch.subprocess, "run", return_value=answer):
            self.assertEqual(fetch.signature(Path("x.exe")), ("NotSigned", ""))
        with mock.patch.object(fetch.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 1, b"", b"")), \
                self.assertRaisesRegex(fetch.GetError, "could not check"):
            fetch.signature(Path("x.exe"))


class WindowsGetTest(unittest.TestCase):
    """ Get and Update run LAVA's installer, after its checksum and its signature. Windows' own
    programs are replaced here. """

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.folder = Path(home.name) / "tools"
        self.ran = []
        self.signature = mock.patch.object(fetch, "signature", return_value=SIGNED).start()
        self.running = mock.patch.object(fetch, "_refuse_running_windows").start()
        mock.patch.object(fetch, "_install", lambda setup, tool: self.ran.append(
            (setup.name, setup.read_bytes() == SETUP, tool.name))).start()
        self.addCleanup(mock.patch.stopall)

    def run_get(self, body=SETUP, tag="v2026.1.4", installing=lambda: None, **server):
        """ Get LAVA from the stand-in. """
        with FakeGitHub(body, "LAVA-2026.1.4-Windows_x64-Setup.exe", tag=tag, **server) as github:
            version = fetch.get(LAVA, self.folder, threading.Event(), lambda *_: None, github.url, False,
                                "win32", installing=installing)
        self.assertEqual(github.asked[0], "/repos/leapps-org/LAVA-releases/releases/latest")
        return version

    def left(self):
        """ What is in the tools folder. The installer puts LAVA elsewhere. """
        return sorted(entry.name for entry in self.folder.iterdir()) if self.folder.exists() else []

    def test_runs_the_installer(self):
        told = []
        self.assertEqual(self.run_get(installing=lambda: told.append(1)), "2026.1.4")
        self.assertEqual(self.ran, [("setup.exe", True, "LAVA")])
        self.assertEqual(told, [1])
        self.assertEqual(self.left(), [])
        self.assertEqual(self.running.call_count, 2)  # before the download, and before the installer

    def test_wrong_checksum(self):
        with self.assertRaisesRegex(fetch.GetError, "did not match"):
            self.run_get(digest="wrong")
        self.assertEqual((self.ran, self.left()), ([], []))
        self.signature.assert_not_called()

    def test_another_signer(self):
        self.signature.return_value = ("Valid", "CN=Someone Else")
        with self.assertRaisesRegex(fetch.GetError, "someone other"):
            self.run_get()
        self.assertEqual((self.ran, self.left()), ([], []))

    def test_unsigned_only_when_it_is_a_known_installer(self):
        self.signature.return_value = ("NotSigned", "")
        for tag in ("v2026.1.4", "v2026.1.3", "v1.0.0"):  # whatever the release calls itself
            with self.assertRaisesRegex(fetch.GetError, "not signed"):
                self.run_get(tag=tag)
        self.assertEqual((self.ran, self.left()), ([], []))
        known = fetch.UNSIGNED | {hashlib.sha256(SETUP).hexdigest()}
        with mock.patch.object(fetch, "UNSIGNED", known):
            self.assertEqual(self.run_get(tag="v2026.1.3"), "2026.1.3")
        self.assertEqual(len(self.ran), 1)

    def test_lava_is_open(self):
        self.running.side_effect = fetch.GetError("LAVA is open. Close it and try again.")
        with FakeGitHub(SETUP) as github, self.assertRaisesRegex(fetch.GetError, "LAVA is open"):
            fetch.get(LAVA, self.folder, threading.Event(), lambda *_: None, github.url, False, "win32")
        self.assertEqual((github.asked, self.ran, self.left()), ([], [], []))

    def test_lava_opened_during_the_download(self):
        self.running.side_effect = [None, fetch.GetError("LAVA is open. Close it and try again.")]
        with self.assertRaisesRegex(fetch.GetError, "LAVA is open"):
            self.run_get()
        self.assertEqual((self.ran, self.left()), ([], []))


class WindowsProgramsTest(unittest.TestCase):
    """ What is asked of Windows' own programs. """

    def test_open_lava_is_seen(self):
        listed = '"LAVA.exe","4120","Console","1","210,112 K"\r\n'
        with mock.patch.object(fetch, "_windows", return_value=(0, listed)) as windows, \
                self.assertRaisesRegex(fetch.GetError, "LAVA is open"):
            fetch._refuse_running_windows(LAVA)  # pylint: disable=protected-access
        self.assertIn("IMAGENAME eq LAVA.exe", windows.call_args.args)
        for listed in ("INFO: No tasks are running which match the specified criteria.\r\n",
                       '"LAVA.exe.bak.exe","1","Console","1","1 K"\r\n'):
            with mock.patch.object(fetch, "_windows", return_value=(0, listed)):
                fetch._refuse_running_windows(LAVA)  # pylint: disable=protected-access

    def test_installer_for_this_account_with_no_questions(self):
        for code, failed in ((0, False), (2, True)):
            with mock.patch.object(fetch.subprocess, "run",
                                   return_value=subprocess.CompletedProcess([], code)) as run:
                if failed:
                    with self.assertRaisesRegex(fetch.GetError, r"installer stopped \(code 2\)"):
                        fetch._install(Path("setup.exe"), LAVA)  # pylint: disable=protected-access
                else:
                    fetch._install(Path("setup.exe"), LAVA)  # pylint: disable=protected-access
            self.assertEqual(run.call_args.args[0], ["setup.exe", "/S", "/currentuser"])


class Key:
    """ A registry key of the stand-in. """

    def __init__(self, values=None, **children):
        self.values, self.children = values or {}, children

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        return False


class Registry:
    """ The few calls of winreg that are used, over a tree of keys. """
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "HKCU", "HKLM"

    def __init__(self, **hives):
        self.hives = hives

    def OpenKey(self, parent, name):  # pylint: disable=invalid-name
        """ As winreg. """
        key = self.hives.get(parent) if isinstance(parent, str) else parent
        for part in name.split("\\"):
            if key is None or part not in key.children:
                raise OSError("not there")
            key = key.children[part]
        return key

    def EnumKey(self, key, index):  # pylint: disable=invalid-name
        """ As winreg. """
        names = list(key.children)
        if index >= len(names):
            raise OSError("no more")
        return names[index]

    def QueryValueEx(self, key, name):  # pylint: disable=invalid-name
        """ As winreg. """
        if name not in key.values:
            raise OSError("no value")
        return key.values[name], 1

    def QueryValue(self, hive, name):  # pylint: disable=invalid-name
        """ As winreg: the default value of a key. """
        return self.QueryValueEx(self.OpenKey(hive, name), "")[0]


def uninstall(*entries):
    """ HKCU's uninstall entries, each {"DisplayIcon": ..., "DisplayVersion": ...}. """
    keys = {f"entry{index}": Key(values) for index, values in enumerate(entries)}
    tree = Key()
    node = tree
    for part in programs.UNINSTALL.split("\\"):
        node.children[part] = Key()
        node = node.children[part]
    node.children.update(keys)
    return tree


class VersionTest(unittest.TestCase):
    """ The version LAVA's installer recorded, as it does: DisplayIcon "...\\LAVA.exe,0". """

    def test_the_entry_whose_icon_is_lava(self):
        registry = Registry(HKCU=uninstall(
            {"DisplayIcon": r"C:\Other\other.exe,0", "DisplayVersion": "9.9.9"},
            {"DisplayName": "LAVA 2026.1.1"},
            {"DisplayIcon": ICON.upper() + ",0", "DisplayVersion": "2026.1.2"}))
        self.assertEqual(programs.installed_version(Path(ICON), registry), "2026.1.2")

    def test_quoted_icon_and_none(self):
        registry = Registry(HKCU=uninstall({"DisplayIcon": f'"{ICON}"', "DisplayVersion": "2026.1.3"}))
        self.assertEqual(programs.installed_version(Path(ICON), registry), "2026.1.3")
        self.assertEqual(programs.installed_version(Path(r"C:\LAVA\LAVA.exe"), registry), "")
        self.assertEqual(programs.installed_version(Path(ICON), Registry()), "")

    def test_found_with_its_version(self):
        with tempfile.TemporaryDirectory() as home:
            lava = Path(home, "Programs", "LAVA", "LAVA.exe")
            lava.parent.mkdir(parents=True)
            lava.write_bytes(b"")
            registry = Registry(HKCU=uninstall({"DisplayIcon": f"{lava},0", "DisplayVersion": "2026.1.3"}))
            with mock.patch.dict(sys.modules, {"winreg": registry}), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": home, "PROGRAMFILES": ""}):
                found = programs.find(Path(home, "tools"), "win32")["lava"]
        self.assertEqual((found.path, found.version), (lava, "2026.1.3"))


@unittest.skipUnless(sys.platform == "darwin", "a disk image needs a Mac")
class MacGetTest(unittest.TestCase):
    """ LAVA's disk image, as a LEAPP's. macOS's verdict on an app made here is replaced. """

    def test_installs_and_is_found(self):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.object(fetch, "_accepted", return_value=True):
            home = Path(home)
            source = home / "image"
            app = source / "LAVA.app" / "Contents"
            app.mkdir(parents=True)
            (app / "Info.plist").write_bytes(plistlib.dumps(
                {"CFBundleIdentifier": "org.leapp.lava.app", "CFBundleShortVersionString": "2026.1.4"}))
            subprocess.run(["/usr/bin/hdiutil", "create", "-quiet", "-srcfolder", str(source),
                            "-volname", "LAVA", "-fs", "HFS+", str(home / "lava.dmg")], check=True)
            with FakeGitHub((home / "lava.dmg").read_bytes(), "LAVA-2026.1.4-macOS-Apple_Silicon.dmg",
                            tag="v2026.1.4") as github:
                fetch.get(LAVA, home / "tools", threading.Event(), lambda *_: None, github.url, True,
                          "darwin")
            found = programs.find_mac([home / "tools"])["lava"]
            self.assertEqual((found.path.name, found.version), ("LAVA.app", "2026.1.4"))
            self.assertEqual(sorted(entry.name for entry in (home / "tools").iterdir()), ["LAVA.app"])


if __name__ == "__main__":
    unittest.main()
