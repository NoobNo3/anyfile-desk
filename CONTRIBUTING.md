# Contributing to AnyFile Desk

Thank you for helping improve **AnyFile Desk**!

## Ways to Contribute
- **Report Bugs:** Open a [Bug Report](https://github.com/NoobNo3/anyfile-desk/issues/new?template=bug_report.yml) with your AnyFile Desk version, Windows version, and steps to reproduce.
- **Suggest Features:** Open a [Feature Request](https://github.com/NoobNo3/anyfile-desk/issues/new?template=feature_request.yml).
- **Flag Accessibility Barriers:** Open an [Accessibility Issue](https://github.com/NoobNo3/anyfile-desk/issues/new?template=accessibility.yml).
- **Submit Pull Requests:** Fork the repo, create a feature branch, test locally, and open a PR.

## Local Development Setup
1. Clone your fork:
   ```powershell
   git clone https://github.com/NoobNo3/anyfile-desk.git
   cd anyfile-desk
   ```
2. Run `./scripts/run_dev.ps1` to automatically create `.venv`, install `requirements.txt` + `pdf2docx`, fetch FFmpeg & qpdf into `vendor\bin\`, and launch the app.
3. Run the test suite before submitting a PR:
   ```powershell
   .venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

## Engine & License Rules
To keep AnyFile Desk lightweight, offline, and legally clean:
- **Open-source only:** Any new dependency must be compatible with **GNU AGPL-3.0**.
- Keep third-party executables out of git (`vendor/bin/` is gitignored and fetched automatically).
- Keep local helper `.bat` scripts out of git (`*.bat` is gitignored).
- Update `THIRD_PARTY_LICENSES.txt` if you introduce any new library or CLI engine.
