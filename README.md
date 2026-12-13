# LEAPP Launcher

One window that opens the LEAPPs: iLEAPP, ALEAPP, RLEAPP, VLEAPP, DLEAPP and GLEAPP. Each one stays
its own program with its own releases. The launcher changes nothing in them.

## What it does

- **Open a tool.** A colored tile opens that LEAPP in its own window. Closing the launcher does not
  stop it.
- **Get a tool (Windows).** Downloads the latest portable release from that tool's GitHub page, checks
  it against the SHA-256 GitHub publishes for the file, and puts it in the LEAPPs folder. A file that
  does not match is deleted. On a Mac, Get opens the release page in the browser.
- **Update a tool.** Check for updates asks GitHub for the latest version of the LEAPPs on this
  computer. A tile with a newer release gets an Update button, which works like Get. Only the tool's own
  files are replaced: anything else in its folder stays.
- **Recent reports.** Lists reports the LEAPPs recorded and opens them in LAVA. This is the history the
  LEAPPs already share. It is off until someone turns it on, and turning it on also makes the LEAPPs
  remember recent file and folder paths on that computer.

## Going online

Only when Get, Update, Check for updates or a release page is clicked, and only to GitHub. Nothing is
checked in the background. Checking for updates downloads no file. For a
computer with no internet, copy the tools into the LEAPPs folder: `ileapp.exe` can be in that folder
or in a folder directly inside it.

The LEAPPs folder starts as `LEAPPs` in the user's home folder. Settings changes it.

## What it does not do

- It does not parse anything, and it does not pass evidence to a LEAPP. Choose the evidence in the
  LEAPP's own window.
- It does not check LAVA or itself for updates.
- It does not remove an older copy someone put in another folder. It uses the newest copy it finds.
- GLEAPP 2026.5.9 and earlier do not record their reports in the shared history, so those are not in the
  list.
- It does not support Linux yet.

A file saved by Get does not carry the "downloaded from the internet" mark a browser adds on Windows, so
Windows may not show its usual warning before it runs. The checksum shows the file is the one GitHub has
for that release.

## Run from source

Python 3.12 with Tk.

    python -m pip install -r requirements.txt
    python launch.py

## Test and build

    python -m unittest discover -s tests -t .
    python -m tests.walk_window
    python -m pip install pyinstaller==6.22.3
    python packaging/build.py

The tests use a stand-in for GitHub and a private settings folder, so they add no downloads to the real
counts and do not touch the history on the computer.

## License

MIT. See [LICENSE](LICENSE).
