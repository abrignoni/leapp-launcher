<img src="launcher/images/launcher.png" alt="" width="128">

# LEAPP Launcher

One window that opens the LEAPPs: iLEAPP, ALEAPP, RLEAPP, VLEAPP, DLEAPP and GLEAPP, and LAVA, the
viewer for their reports. Each one stays its own program with its own releases. The launcher opens, gets
and updates them.

## Download

From the [latest release](https://github.com/abrignoni/leapp-launcher/releases/latest):

| Computer | File |
|---|---|
| Windows 10 or 11, 64-bit Intel or AMD | `-windows-x64-portable.zip` |
| Windows 11 on ARM | `-windows-arm64-portable.zip` |
| Mac, Apple silicon | `-macos-arm64.dmg` |
| Mac, Intel | `-macos-x64.dmg` |

**Windows.** Unzip it anywhere and start `LEAPP-Launcher.exe`. There is nothing to install. It is
signed by Alexis Brignoni. Windows may still warn about a new program: check the publisher, then choose
Run, or More info and then Run anyway.
It unpacks itself to the temporary folder each time it starts, so it does not run where a policy forbids
programs there.

**Mac.** Open the disk image and drag the launcher to Applications.

`SHA256SUMS.txt` in the release has the checksum of every file. The LEAPPs do not need the launcher: each
is still on its own release page.

## What it does

- **Open a tool.** A colored tile opens that LEAPP in its own window. Closing the launcher does not
  stop it.
- **Get a tool.** Downloads the latest release from that tool's GitHub page, checks it against the
  SHA-256 GitHub publishes for the file, and puts it in the LEAPPs folder. A file that does not match is
  deleted. On a Mac it takes the app out of the disk image and also asks macOS whether it accepts the app.
- **Update a tool.** Check for updates asks GitHub for the latest version of the LEAPPs and LAVA on
  this computer and of the launcher. A tile with a newer release gets an Update button, which works like Get.
  Only the tool's own files are replaced: anything else in its folder stays. On a Mac the app is replaced
  where it is.
- **LAVA.** Get LAVA and its Update button sit under Recent reports, and work like a LEAPP's, from
  LAVA's own [release page](https://github.com/leapps-org/LAVA-releases/releases/latest). On a Mac the app
  comes out of the disk image like a LEAPP. On Windows LAVA ships as an installer, so the launcher checks
  the installer's signature, then runs it for the current account with no questions. The installer also
  registers `lava://` links and `.lava` files, which a copied folder would not. An installer signed by
  anyone other than Alexis Brignoni is refused. The two installers of LAVA 2026.1.3 were not signed: they
  are recognised by their checksums, and every other unsigned installer is refused. Neither Get nor Update runs while LAVA is open.
- **Recent reports.** Lists reports the LEAPPs recorded and opens them in LAVA. This is the history the
  LEAPPs already share. It is off until someone turns it on, and turning it on also makes the LEAPPs
  remember recent file and folder paths on that computer.

## Going online

Only when Get, Update, Check for updates or a release page is clicked, and only to GitHub. Nothing is
checked in the background. Checking for updates downloads no file. For a
computer with no internet, copy the tools into the LEAPPs folder: on Windows `ileapp.exe` can be in that
folder or in a folder directly inside it.

On Windows the LEAPPs folder starts as `LEAPPs` in the user's home folder. On a Mac it is Applications, or
the Applications folder in the user's home folder when the account cannot write to the shared one. Settings
changes it. On a Mac, apps in Applications are found whichever folder is chosen.

## What it does not do

- It does not parse anything, and it does not pass evidence to a LEAPP. Choose the evidence in the
  LEAPP's own window.
- It does not replace itself. When a newer launcher is out, its button opens the release page.
- It does not remove an older copy someone put in another folder. It uses the newest copy it finds.
- GLEAPP 2026.5.9 and earlier do not record their reports in the shared history, so those are not in the
  list.
- It does not support Linux yet.

A file saved by Get does not carry the "downloaded from the internet" mark a browser adds, so Windows or
macOS may not show its usual warning before it runs. The checksum shows the file is the one GitHub has
for that release.

## Run from source

Python 3.12 or 3.13 with Tk 8.6.

    python -m pip install -r requirements.txt
    python launch.py

## Test and build

    python -m unittest discover -s tests -t .
    python -m tests.walk_window
    python -m pip install -r packaging/requirements-build.txt
    python packaging/build.py
    python packaging/build.py package

The tests use a stand-in for GitHub and a private settings folder, so they add no downloads to the real
counts and do not touch the history on the computer. Build in a clean virtual environment: the build stops
if a package the launcher does not use would ship in it.

## Release

Versions are numbered like the LEAPPs': year, feature release, fix.

Set `VERSION` in `launcher/__init__.py`, then push the tag `v` + that version. GitHub builds every file and
makes a draft release, which a person checks and publishes. A tag stops if the Mac build cannot be signed
and notarized.

## License

MIT. See [LICENSE](LICENSE). Every download has a `LICENSES` folder with the licenses of the other code in
it; on a Mac it is inside the app.
