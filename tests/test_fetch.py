""" Get, against a stand-in for GitHub. """

import os
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from launcher import fetch, programs
from launcher.tools import BY_ID, TOOLS
from tests.fake_github import FakeGitHub, make_zip

ILEAPP = BY_ID["ileapp"]
GOOD = make_zip(["ileapp.exe", "LICENSES/a.txt"])


class GetTest(unittest.TestCase):
    """ Every way a download can end. """

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.folder = Path(home.name) / "tools"

    def run_get(self, server, stop=None, progress=lambda *_: None, arm=False):
        """ Get iLEAPP from the stand-in. """
        return fetch.get(ILEAPP, self.folder, stop or threading.Event(), progress, server.url, arm,
                         "win32")

    def refused(self, words, body=GOOD, **server):
        """ The download fails with these words and leaves nothing. """
        with FakeGitHub(body, **server) as github:
            with self.assertRaisesRegex(fetch.GetError, words):
                self.run_get(github)
        self.assertEqual(self.left(), [])

    def left(self):
        """ What is in the tools folder. """
        return sorted(entry.name for entry in self.folder.iterdir()) if self.folder.exists() else []

    def test_installs_and_is_found(self):
        seen = []
        with FakeGitHub(GOOD) as github:
            self.assertEqual(self.run_get(github, progress=lambda *a: seen.append(a)), "9.1.0")
        self.assertEqual(github.asked, ["/repos/abrignoni/iLEAPP/releases/latest", "/file"])
        self.assertEqual(seen[-1], (len(GOOD), len(GOOD)))
        self.assertEqual(self.left(), ["iLEAPP"])
        found = programs.find(self.folder, "win32")["ileapp"]
        self.assertEqual((found.path.name, found.version), ("ileapp.exe", "9.1.0"))

    def test_gleapp_capital_name(self):
        with FakeGitHub(make_zip(["GLEAPP.exe"]), "GLEAPP-9.1.0-windows-x64-portable.zip") as github:
            fetch.get(BY_ID["gleapp"], self.folder, threading.Event(), lambda *_: None, github.url,
                      True, "win32")
        self.assertIn("gleapp", programs.find(self.folder, "win32"))

    def test_wrong_hash(self):
        self.refused("did not match", digest="wrong")

    def test_no_hash(self):
        for digest in (None, "", "md5:" + "0" * 32, "sha256:short", "sha256:" + "z" * 64):
            self.refused("no checksum", digest=digest)

    def test_unsafe_names(self):
        for name in ("../out.exe", "/out.exe", "..\\out.exe", "C:\\out.exe", "a/../../out.exe"):
            self.refused("not safe", make_zip(["ileapp.exe", name]))
        self.assertFalse((self.folder.parent / "out.exe").exists())

    def test_other_bad_answers(self):
        self.refused("does not hold iLEAPP", make_zip(["other.exe"]))
        self.refused("not a readable zip", b"not a zip")
        self.refused("no download for this computer", name="iLEAPP-9.1.0-macos-arm64.dmg")
        self.refused("ended before", cut=20)
        self.refused("limiting", code=403)
        self.refused("error 404", code=404)

    def test_unreachable(self):
        with self.assertRaisesRegex(fetch.GetError, "could not be reached"):
            fetch.get(ILEAPP, self.folder, threading.Event(), lambda *_: None,
                      "http://127.0.0.1:9", False)

    def test_cancel_keeps_the_old_copy(self):
        with FakeGitHub(GOOD) as github:
            self.run_get(github)
        before = (self.folder / "iLEAPP" / "ileapp.exe").stat().st_ino
        stop = threading.Event()
        with FakeGitHub(make_zip(["ileapp.exe"], 2_000_000), slow=0.02) as github:
            with self.assertRaises(fetch.Cancelled):
                self.run_get(github, stop, lambda *_: stop.set())
        self.assertEqual(self.left(), ["iLEAPP"])
        self.assertEqual((self.folder / "iLEAPP" / "ileapp.exe").stat().st_ino, before)

    def test_update_replaces(self):
        for tag in ("v9.1.0", "v9.2.0"):
            with FakeGitHub(GOOD, tag=tag) as github:
                self.run_get(github)
        self.assertEqual(programs.find(self.folder, "win32")["ileapp"].version, "9.2.0")
        self.assertEqual(self.left(), ["iLEAPP"])

    def test_update_keeps_what_a_person_saved_there(self):
        home = self.folder / "iLEAPP"
        (home / "Case report").mkdir(parents=True)
        (home / "Case report" / "index.html").write_text("mine")
        (home / "notes.txt").write_text("mine")
        for tag in ("v9.1.0", "v9.2.0"):
            with FakeGitHub(GOOD, tag=tag) as github:
                self.run_get(github)
        self.assertEqual((home / "Case report" / "index.html").read_text(), "mine")
        self.assertEqual((home / "notes.txt").read_text(), "mine")
        self.assertEqual(self.left(), ["iLEAPP"])

    def test_latest_version_downloads_nothing(self):
        with FakeGitHub(GOOD) as github:
            self.assertEqual(fetch.latest_version(ILEAPP, github.url), "9.1.0")
        self.assertEqual(github.asked, ["/repos/abrignoni/iLEAPP/releases/latest"])
        with FakeGitHub(GOOD, code=403) as github, self.assertRaisesRegex(fetch.GetError, "limiting"):
            fetch.latest_version(ILEAPP, github.url)
        with FakeGitHub(GOOD, code=404) as github, self.assertRaises(fetch.NoRelease):
            fetch.latest_version(ILEAPP, github.url)
        with self.assertRaisesRegex(fetch.GetError, "could not be reached"):
            fetch.latest_version(ILEAPP, "http://127.0.0.1:9")

    def swap_failing(self, failing):
        """ Update with the numbered moves failing. """
        with FakeGitHub(GOOD) as github:
            self.run_get(github)
        real, calls = fetch._move, []  # pylint: disable=protected-access

        def move(source, target):
            calls.append(1)
            if len(calls) in failing:
                raise PermissionError("in use")
            real(source, target)

        with FakeGitHub(GOOD, tag="v9.2.0") as github, mock.patch.object(fetch, "_move", move):
            with self.assertRaises(fetch.GetError) as caught:
                self.run_get(github)
        return str(caught.exception)

    def test_copy_in_use(self):
        self.assertIn("in use", self.swap_failing({1}))
        self.assertEqual(self.left(), ["iLEAPP"])

    def test_old_copy_comes_back(self):
        for failing in range(1, 7):  # each of the six moves of an update, in turn
            self.setUp()
            self.swap_failing({failing})
            self.assertEqual(programs.find(self.folder, "win32")["ileapp"].version, "9.1.0")
            self.assertEqual(sorted(entry.name for entry in (self.folder / "iLEAPP").iterdir()),
                             ["LICENSES", "ileapp.exe", "launcher-download.json"])
            self.assertEqual(self.left(), ["iLEAPP"])

    def test_old_copy_survives_when_it_cannot_come_back(self):
        self.assertIn("could not be put back", self.swap_failing({4, 6}))
        kept = list(self.folder.glob(".get-*/old/ileapp.exe"))
        self.assertEqual(len(kept), 1)
        os.utime(kept[0].parents[1], (0, 0))
        fetch.clear_abandoned(self.folder)
        self.assertTrue(kept[0].exists())

    def test_windows_waits_for_a_file_held_for_a_moment(self):
        real, calls = os.replace, []

        def move(source, target):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("held")
            real(source, target)

        self.folder.mkdir(parents=True)
        (self.folder / "a").write_text("x")
        with mock.patch.object(fetch.os, "replace", move), mock.patch.object(fetch.time, "sleep"), \
                mock.patch.object(fetch.os, "name", "nt"):
            fetch._move(str(self.folder / "a"), str(self.folder / "b"))  # pylint: disable=protected-access
        self.assertEqual(self.left(), ["b"])

    def test_clears_only_old_work(self):
        self.folder.mkdir(parents=True)
        for name, age in ((".get-old", 2), (".get-new", 0), ("mine", 9)):
            (self.folder / name).mkdir()
            when = time.time() - age * 86400
            os.utime(self.folder / name, (when, when))
        fetch.clear_abandoned(self.folder)
        self.assertEqual(self.left(), [".get-new", "mine"])

    def test_picks_for_arm(self):
        both = {"assets": [{"name": f"iLEAPP-1-windows-{kind}-portable.zip"} for kind in ("x64", "arm64")]}
        both["assets"] += [{"name": f"iLEAPP-1-macos-{kind}.dmg"} for kind in ("x64", "arm64")]
        for system, end in (("win32", "-portable.zip"), ("darwin", ".dmg")):
            for arm, kind in ((True, "arm64"), (False, "x64")):
                name = fetch.pick(both, arm, system)["name"]
                self.assertTrue(kind in name and name.endswith(end), name)
        with self.assertRaisesRegex(fetch.GetError, "no download for this computer"):
            fetch.pick(both, False, "linux")


@unittest.skipUnless(sys.platform == "darwin", "a disk image needs a Mac")
class MacGetTest(unittest.TestCase):
    """ Get and Update from a disk image. The apps are made here, so macOS's own verdict on them is
    replaced, except where it is what is tested. """

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.folder = self.home / "tools"
        self.verdict = mock.patch.object(fetch, "_accepted", return_value=True)
        self.verdict.start()
        self.addCleanup(mock.patch.stopall)

    def tearDown(self):
        mounted = subprocess.run(["/usr/bin/hdiutil", "info"], capture_output=True, text=True,
                                 check=True).stdout
        self.assertNotIn(self.home.name, mounted)

    def app(self, path, version, bundle="org.leapps.iLEAPP"):
        """ An app that holds one program, which waits. """
        (path / "Contents" / "MacOS").mkdir(parents=True)
        (path / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
            {"CFBundleIdentifier": bundle, "CFBundleShortVersionString": version,
             "CFBundleExecutable": "ileapp"}))
        (path / "Contents" / "MacOS" / "ileapp").write_bytes(Path("/bin/sleep").read_bytes())
        (path / "Contents" / "MacOS" / "ileapp").chmod(0o755)
        (path / "Contents" / "link").symlink_to("MacOS")
        return path

    def image(self, version, **more):
        """ A disk image with that app, as a release has. """
        source = Path(tempfile.mkdtemp(dir=self.home))
        self.app(source / "iLEAPP.app", version, **more)
        (source / "Applications").symlink_to("/Applications")
        subprocess.run(["/usr/bin/hdiutil", "create", "-quiet", "-srcfolder", str(source), "-volname",
                        "iLEAPP", "-fs", "HFS+", str(source) + ".dmg"], check=True)
        return Path(str(source) + ".dmg").read_bytes()

    def run_get(self, body, version="9.1.0", here=None, stop=None, **server):
        """ Get iLEAPP from the stand-in. """
        with FakeGitHub(body, "iLEAPP-9.1.0-macos-arm64.dmg", tag=f"v{version}", **server) as github:
            return fetch.get(ILEAPP, self.folder, stop or threading.Event(), lambda *_: None, github.url,
                             True, "darwin", here)

    def left(self, folder=None):
        """ What is in the tools folder. """
        folder = folder or self.folder
        return sorted(entry.name for entry in folder.iterdir()) if folder.exists() else []

    def test_installs_updates_and_is_found(self):
        self.assertEqual(self.run_get(self.image("9.1.0")), "9.1.0")
        self.assertEqual(self.left(), ["iLEAPP.app"])
        here = programs.find_mac([self.folder])["ileapp"]
        self.assertEqual((here.path, here.version), (self.folder / "iLEAPP.app", "9.1.0"))
        self.assertTrue((here.path / "Contents" / "link").is_symlink())
        (self.folder / "mine").mkdir()
        self.run_get(self.image("9.2.0"), "9.2.0", here.path)
        self.assertEqual(self.left(), ["iLEAPP.app", "mine"])
        self.assertEqual(programs.find_mac([self.folder])["ileapp"].version, "9.2.0")

    def test_updates_a_copy_where_it_is(self):
        here = self.app(self.home / "elsewhere" / "iLEAPP old.app", "9.0.0")
        self.run_get(self.image("9.1.0"), here=here)
        self.assertEqual((self.left(), self.left(here.parent)), ([], ["iLEAPP old.app"]))
        self.assertEqual(programs.find_mac([here.parent])["ileapp"].version, "9.1.0")

    def test_an_open_app_is_not_replaced(self):
        here = self.app(self.folder / "iLEAPP.app", "9.0.0")
        program = here / "Contents" / "MacOS" / "ileapp"
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(program)], check=True,
                       capture_output=True)
        with subprocess.Popen([str(program), "60"]) as process:
            try:
                with self.assertRaisesRegex(fetch.GetError, "The app is open"):
                    self.run_get(b"not asked for", here=here)
                body, check, calls = self.image("9.1.0"), fetch._refuse_open, []  # pylint: disable=protected-access

                def opened_later(app):
                    calls.append(app)
                    if len(calls) > 1:
                        check(app)

                with mock.patch.object(fetch, "_refuse_open", opened_later), \
                        self.assertRaisesRegex(fetch.GetError, "The app is open"):
                    self.run_get(body, here=here)
                self.assertIsNone(process.poll())
            finally:
                process.kill()
        self.assertEqual(self.left(), ["iLEAPP.app"])
        self.assertEqual(programs.find_mac([self.folder])["ileapp"].version, "9.0.0")

    def test_refusals_keep_the_older_copy(self):
        here = self.app(self.folder / "iLEAPP.app", "9.0.0")
        good, other = self.image("9.1.0"), self.image("9.1.0", bundle="org.example.other")
        for words, body, server in (("did not match", good, {"digest": "wrong"}),
                                    ("not a readable disk image", b"not one" * 500, {}),
                                    ("does not hold iLEAPP", other, {})):
            with self.assertRaisesRegex(fetch.GetError, words):
                self.run_get(body, here=here, **server)
        self.verdict.stop()  # no one signed this app, and macOS says so itself
        with self.assertRaisesRegex(fetch.GetError, "macOS does not accept"):
            self.run_get(good, here=here)
        self.verdict.start()
        here.parent.chmod(0o555)
        try:
            with self.assertRaisesRegex(fetch.GetError, "may not replace"):
                self.run_get(good, here=here)
        finally:
            here.parent.chmod(0o755)
        self.assertEqual(self.left(), ["iLEAPP.app"])
        self.assertEqual(programs.find_mac([self.folder])["ileapp"].version, "9.0.0")

    def test_cancelled_after_the_download(self):
        stop, body = threading.Event(), self.image("9.1.0")
        real = fetch._unpack_mac  # pylint: disable=protected-access

        def unpack(*args):
            real(*args)
            stop.set()

        with mock.patch.object(fetch, "_unpack_mac", unpack), self.assertRaises(fetch.Cancelled):
            self.run_get(body, stop=stop)
        self.assertEqual(self.left(), [])


class FindTest(unittest.TestCase):
    """ Copies a person put there. A LAVA installed on the computer running the tests is not seen. """

    def setUp(self):
        patch = mock.patch.object(programs, "_lava_windows", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_copied_tools(self):
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            for place in ("iLEAPP-2026.4.0-windows-x64-portable/ileapp.exe", "x/ALEAPP.EXE",
                          "iLEAPP-2026.10.0-windows-x64-portable/ileapp.exe", "dleapp.exe",
                          ".get-1/rleapp.exe", "a/b/vleapp.exe", "x/notes.txt"):
                (home / place).parent.mkdir(parents=True, exist_ok=True)
                (home / place).write_bytes(b"")
            found = programs.find(home, "win32")
        self.assertEqual({key: copy.version for key, copy in found.items()},
                         {"ileapp": "2026.10.0", "aleapp": "", "dleapp": ""})

    def test_damaged_app_does_not_hide_the_others(self):
        with tempfile.TemporaryDirectory() as home:
            for name, data in (("A", b"<?xml version='1.0'?><plist>\x01&"), ("B", b""),
                               ("C", b"bplist00junk"),
                               ("D", b"<?xml version='1.0'?><plist><array/></plist>"),
                               ("E", plistlib.dumps({"CFBundleIdentifier": "org.leapps.iLEAPP",
                                                     "CFBundleShortVersionString": "2026.5.0"}))):
                (Path(home) / f"{name}.app" / "Contents").mkdir(parents=True)
                (Path(home) / f"{name}.app" / "Contents" / "Info.plist").write_bytes(data)
            found = programs.find_mac([Path(home)])
        self.assertEqual({key: copy.version for key, copy in found.items()}, {"ileapp": "2026.5.0"})

    def test_the_program_comes_before_a_renamed_copy(self):
        with tempfile.TemporaryDirectory() as home:
            for name, version in (("LAVA", "2026.1.2"), ("LAVA test build", "2026.1.3-dev")):
                (Path(home) / f"{name}.app" / "Contents").mkdir(parents=True)
                (Path(home) / f"{name}.app" / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
                    {"CFBundleIdentifier": "org.leapp.lava.app", "CFBundleShortVersionString": version}))
            found = programs.find_mac([Path(home)])
        self.assertEqual(found["lava"].path.name, "LAVA.app")

    def test_missing_folder(self):
        self.assertEqual(programs.find(Path("/nowhere/at/all"), "win32"), {})

    def test_environment(self):
        with mock.patch.dict(os.environ, {"TCL_LIBRARY": "x", "_PYI_ARCHIVE_FILE": "x", "KEEP": "y"}):
            clean = programs.clean_environment()
        self.assertNotIn("TCL_LIBRARY", clean)
        self.assertNotIn("_PYI_ARCHIVE_FILE", clean)
        self.assertEqual(clean["KEEP"], "y")

    def test_repositories(self):
        self.assertEqual({tool.repo for tool in TOOLS}, {f"abrignoni/{n}LEAPP" for n in "iARVDG"})


if __name__ == "__main__":
    unittest.main()
