# Contributing to AnyFile Desk

Thank you for helping improve **AnyFile Desk**!

## Ways to Contribute
- **Report Bugs:** Open a [Bug Report](https://github.com/NoobNo3/anyfile-desk/issues/new?template=bug_report.md) with your Windows version, file type, and steps to reproduce.
- **Suggest Features:** Open a [Feature Request](https://github.com/NoobNo3/anyfile-desk/issues/new?template=feature_request.md).
- **Submit Pull Requests:** Fork the repo, create a feature branch, test locally, and open a PR.

## Local Development Setup
1. Clone your fork:
   ```bat
   git clone https://github.com/NoobNo3/anyfile-desk.git
   cd anyfile-desk
   ```
2. Double-click **`RUN_APP.bat`** to automatically create `.venv`, install `requirements.txt`, fetch FFmpeg & qpdf into `vendor\bin\`, and launch the app.
3. Run the test suite before submitting a PR:
   ```powershell
   .venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

## Engine & License Rules
To keep AnyFile Desk lightweight and legally clean:
- **No AGPL dependencies** (e.g., avoid PyMuPDF / Ghostscript).
- Keep third-party executables out of git (`vendor/bin/` is gitignored and fetched automatically).
- Update `THIRD_PARTY_LICENSES.txt` if you introduce any new library or CLI engine.
