One window that opens the LEAPPs and LAVA, gets them and updates them.

## New

- Get and Update work for LAVA too, under Recent reports, and Check for updates includes it. On a Mac LAVA
  comes out of its disk image like a LEAPP. On Windows the launcher runs LAVA's installer for your
  account, after checking that the file matches its published checksum and is signed by Alexis Brignoni.
  An installer that is unsigned or signed by anyone else is refused.
- Get and Update do not run while LAVA is open.

| Computer | File |
|---|---|
| Windows 10 or 11, 64-bit Intel or AMD | `-windows-x64-portable.zip` |
| Windows 11 on ARM | `-windows-arm64-portable.zip` |
| Mac, Apple silicon | `-macos-arm64.dmg` |
| Mac, Intel | `-macos-x64.dmg` |

**Windows.** Unzip it and start `LEAPP-Launcher.exe`.
It is not signed, so Windows may warn about an unknown publisher the first time. Choose Run, or More info and then Run anyway. <!-- unsigned -->
It is signed by Alexis Brignoni. Windows may still warn about a new program: check the publisher, then choose Run, or More info and then Run anyway. <!-- signed -->

**Mac.** Open the disk image and drag the launcher to Applications. It is signed with a Developer ID and
notarized by Apple.

GLEAPP 2026.5.9 and earlier do not appear in Recent reports.

## Check the download

On Windows, in PowerShell:

```powershell
(Get-FileHash -Algorithm SHA256 .\<the file you downloaded>).Hash
```

On a Mac:

```bash
shasum -a 256 <the file you downloaded>
```

Compare the result with the file's line in `SHA256SUMS.txt`.
