# Code Signing Policy & Verification

## Why Windows SmartScreen Shows a Warning Today

Official **AnyFile Desk** Windows releases are built transparently from public source code using **GitHub Actions** (`windows-latest`).

Because AnyFile Desk is a free, community-maintained open-source project without a commercial code-signing certificate yet, Windows Defender SmartScreen may display:

> *"Windows protected your PC — Microsoft Defender SmartScreen prevented an unrecognized app from starting."*

This warning appears on unsigned `.exe` downloads from the internet and does **not** mean the installer contains malware. To install safely:

1. Download only from the official [GitHub Releases](https://github.com/NoobNo3/anyfile-desk/releases) page.
2. Verify the installer's **SHA-256 checksum** against the hash printed in the release notes:
   ```powershell
   Get-FileHash .\AnyFileDesk-Installer-vX.Y.Z-x64.exe -Algorithm SHA256
   ```
3. When SmartScreen appears, click **More info** → **Run anyway**.

Once installed, future updates launched through **About → Check for updates** install silently from inside the app.

## Free Open-Source Code Signing Policy (SignPath Foundation Ready)

To permanently eliminate SmartScreen warnings while staying 100% free and open source, AnyFile Desk follows the open-source code signing standards required by **SignPath Foundation**:

* **Source Transparency:** Every release artifact is compiled directly from unmodified commits on the public `main` branch via GitHub Actions.
* **Zero Malicious Behavior:** AnyFile Desk runs 100% offline, contains no ads or telemetry, never uploads user files, and provides a clean Windows uninstaller.
* **Bundled Third-Party Binaries:** Official upstream open-source binaries (`FFmpeg` by GyanD/codexffmpeg under GPL-3.0 and `qpdf` under Apache-2.0) are downloaded verbatim during CI builds and documented in `THIRD_PARTY_LICENSES.txt`.
* **Signing Approval:** Once approved for free open-source code signing via SignPath Foundation, release signing will require maintainer approval with multi-factor authentication enabled on GitHub.

## Privacy Policy

AnyFile Desk does **not** collect, transmit, or sell personal data. Network requests are made **only** when checking GitHub Releases for app updates (which can be disabled anytime in **About**).
