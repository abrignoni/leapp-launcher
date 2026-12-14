One window that opens the LEAPPs, gets them and updates them.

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
notarized by Apple. On a Mac, Get and Update open the LEAPP's release page in the browser.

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
