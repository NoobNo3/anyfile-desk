from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from src.config import format_bytes
from src.engines.audio_engine import process_audio
from src.engines.base import ConversionResult
from src.engines.doc_engine import process_document
from src.engines.image_engine import merge_images_to_pdf, process_image
from src.engines.pdf_engine import merge_pdfs, process_pdf
from src.engines.video_engine import process_video


class ConversionWorker(QThread):
    progress = Signal(int, str)
    finished_all = Signal(bool, list, str)  # success, list[Path], summary_message

    def __init__(
        self,
        files: list[Path],
        category: str,
        options: dict,
        custom_output_dir: Path | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.files = files
        self.category = category
        self.options = options
        self.custom_output_dir = custom_output_dir
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def _out_dir_for(self, file_path: Path) -> Path:
        return self.custom_output_dir if self.custom_output_dir else file_path.parent

    def run(self):
        if not self.files:
            self.finished_all.emit(False, [], "No files in queue.")
            return

        # Special multi-file merge modes
        if self.category == "image" and self.options.get("mode") == "merge_to_pdf":
            out_dir = self._out_dir_for(self.files[0])
            res = merge_images_to_pdf(
                self.files,
                out_dir,
                progress_cb=lambda p, m: self.progress.emit(p, m),
                cancel_event=self.cancel_event,
            )
            self._emit_single_result(res)
            return

        if self.category == "pdf" and self.options.get("mode") == "merge":
            out_dir = self._out_dir_for(self.files[0])
            res = merge_pdfs(
                self.files,
                out_dir,
                progress_cb=lambda p, m: self.progress.emit(p, m),
                cancel_event=self.cancel_event,
            )
            self._emit_single_result(res)
            return

        # Standard per-file batch loop
        total = len(self.files)
        all_outputs: list[Path] = []
        total_in = 0
        total_out = 0
        errors: list[str] = []

        for idx, file_path in enumerate(self.files):
            if self.cancel_event.is_set():
                self.finished_all.emit(False, all_outputs, "Cancelled by user.")
                return

            prefix = f"[{idx + 1}/{total}] {file_path.name}: " if total > 1 else ""

            def cb(pct: int, msg: str, _idx=idx, _prefix=prefix):
                overall = int(((_idx + (pct / 100.0)) / total) * 100)
                self.progress.emit(min(99, overall), f"{_prefix}{msg}")

            out_dir = self._out_dir_for(file_path)

            if self.category == "video":
                res = process_video(file_path, out_dir, self.options, cb, self.cancel_event)
            elif self.category == "audio":
                res = process_audio(file_path, out_dir, self.options, cb, self.cancel_event)
            elif self.category == "image":
                res = process_image(file_path, out_dir, self.options, cb, self.cancel_event)
            elif self.category == "pdf":
                res = process_pdf(file_path, out_dir, self.options, cb, self.cancel_event)
            elif self.category == "document":
                res = process_document(file_path, out_dir, self.options, cb, self.cancel_event)
            else:
                res = ConversionResult(False, message=f"Unsupported category: {self.category}")

            if self.cancel_event.is_set():
                self.finished_all.emit(False, all_outputs, "Cancelled by user.")
                return

            if res.success:
                all_outputs.extend(res.output_paths)
                total_in += res.input_bytes
                total_out += res.output_bytes
            else:
                errors.append(f"{file_path.name}: {res.message}")

        if errors and not all_outputs:
            self.finished_all.emit(False, [], errors[0])
            return

        self.progress.emit(100, "Done!")
        saved_pct = ""
        if total_in > 0 and total_out > 0 and total_out < total_in:
            reduction = ((total_in - total_out) / total_in) * 100.0
            saved_pct = f" ({reduction:.0f}% smaller)"

        if total == 1 and all_outputs:
            msg = f"Done! Saved {all_outputs[0].name} — {format_bytes(total_out)}{saved_pct}"
        else:
            msg = f"Done! Processed {total - len(errors)}/{total} files — {format_bytes(total_out)}{saved_pct}"
            if errors:
                msg += f" ({len(errors)} failed)"

        self.finished_all.emit(True, all_outputs, msg)

    def _emit_single_result(self, res: ConversionResult):
        if res.success and res.output_paths:
            self.progress.emit(100, "Done!")
            msg = f"Done! Saved {res.output_paths[0].name} — {format_bytes(res.output_bytes)}"
            self.finished_all.emit(True, res.output_paths, msg)
        else:
            self.finished_all.emit(False, [], res.message or "Operation failed.")
