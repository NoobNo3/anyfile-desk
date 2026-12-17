# Accessibility Statement for AnyFile Desk

**AnyFile Desk** aims to be usable, clear, and comfortable for everyone on Windows 10 and Windows 11.

## Current Accessibility Support

* **High-Contrast Dark Theme:** Designed with clear foreground-to-background contrast for labels, buttons, progress indicators, and status alerts.
* **Native Qt 6 (PySide6) Controls:** Uses standard desktop widgets (`QPushButton`, `QComboBox`, `QCheckBox`, `QDoubleSpinBox`, `QListWidget`) that work with Windows keyboard navigation (`Tab`, `Shift+Tab`, `Space`, `Enter`, arrow keys) and Windows DPI scaling.
* **Clear Feedback & Tooltips:** Conversion progress, success/error states, and inline `(i)` help estimators provide explicit text feedback instead of relying solely on color.
* **100% Local Processing:** No CAPTCHAs, sign-in walls, or time-limited web sessions.

## Reporting Accessibility Issues

If you encounter any barrier—such as screen-reader labels, keyboard focus order, font scaling, or color contrast issues—please [open an issue](https://github.com/NoobNo3/anyfile-desk/issues/new) with the label `accessibility` and describe:

1. Your Windows version and display scaling (e.g., 125%, 150%)
2. Any assistive technology you use (e.g., Narrator, NVDA, JAWS)
3. The screen or control where you ran into difficulty

We review and prioritize accessibility improvements alongside regular bug fixes.
