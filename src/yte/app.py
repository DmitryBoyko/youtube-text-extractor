"""Single-window Tkinter UI."""

from __future__ import annotations

import queue
import sys
import threading
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from yte import __version__
from yte.errors import Cancelled, ExtractorError, NoSpeech, TrackDownloadFailed
from yte.jobs import JobResult, run_job, write_txt
from yte.phases import JobHooks, stamp
from yte.langs import display_lang
from yte.models import LanguageOption, TextResult, VideoInfo
from yte.clipboard import copy_all_from, copy_from, install_clipboard_shortcuts, on_control_key, select_all
from yte.paths import temp_root
from yte.youtube import fetch_info, looks_like_youtube_url, normalize_url

POLL_MS = 80
FETCH_DELAY_MS = 450


def _enable_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class ExtractorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("YouTube Text Extractor")
        self.minsize(760, 560)
        self.geometry("900x680")
        self.result_queue: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.busy = False
        self.closing = False
        self.info: VideoInfo | None = None
        self.current_url = ""
        self.last_video_id: str | None = None
        self.last_video_path: Path | None = None
        self.text_result: TextResult | None = None
        self.meta_dir = tempfile.TemporaryDirectory(dir=temp_root(), prefix="meta_")
        self.retry_partial: tuple[LanguageOption, Path, JobResult] | None = None
        self._fetch_after: str | None = None
        self.option_by_label: dict[str, LanguageOption] = {}
        self.all_labels: list[str] = []
        self._build()
        self.url_var.trace_add("write", self._url_changed)
        install_clipboard_shortcuts(self)
        self._poll_after = self.after(POLL_MS, self._poll)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 4}
        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True)

        url_row = ttk.Frame(root)
        url_row.pack(fill=tk.X, **pad)
        ttk.Label(url_row, text="Ссылка на ролик").pack(side=tk.LEFT)
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(url_row, textvariable=self.url_var)
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.load_btn = ttk.Button(url_row, text="Загрузить сведения", command=self._load_info)
        self.load_btn.pack(side=tk.RIGHT)
        self.url_entry.bind("<Return>", lambda _e: self._load_info())
        self.url_entry.bind("<KeyRelease>", self._on_url_typed)
        self.url_entry.bind("<<Paste>>", self._on_paste)

        self.title_var = tk.StringVar(value="Вставьте ссылку YouTube — название появится здесь.")
        ttk.Label(root, textvariable=self.title_var, wraplength=860).pack(fill=tk.X, **pad)

        lang_row = ttk.Frame(root)
        lang_row.pack(fill=tk.X, **pad)
        ttk.Label(lang_row, text="Язык текста").pack(side=tk.LEFT)
        self.lang_var = tk.StringVar()
        self.lang_combo = ttk.Combobox(lang_row, textvariable=self.lang_var, state="disabled")
        self.lang_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.lang_combo.bind("<KeyRelease>", self._filter_langs)
        self.lang_combo.bind("<<ComboboxSelected>>", lambda _e: self._restore_lang_list())

        action = ttk.Frame(root)
        action.pack(fill=tk.X, **pad)
        self.save_video_var = tk.BooleanVar(value=False)
        self.save_video_chk = ttk.Checkbutton(action, text="Также сохранить видео", variable=self.save_video_var)
        self.save_video_chk.pack(side=tk.LEFT)
        self.get_btn = ttk.Button(action, text="Получить текст", command=self._get_text, state=tk.DISABLED)
        self.get_btn.pack(side=tk.LEFT, padx=8)
        self.cancel_btn = ttk.Button(action, text="Отмена", command=self._cancel, state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.LEFT)
        self.retry_btn = ttk.Button(action, text="Повторить", command=self._retry, state=tk.DISABLED)
        self.retry_btn.pack(side=tk.LEFT, padx=8)

        self.stage_var = tk.StringVar(value="")
        ttk.Label(root, textvariable=self.stage_var).pack(fill=tk.X, **pad)
        self.progress = ttk.Progressbar(root, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=10, pady=(0, 6))

        meta = ttk.Frame(root)
        meta.pack(fill=tk.X, **pad)
        self.meta_var = tk.StringVar(value="")
        ttk.Label(meta, textvariable=self.meta_var, font=("Segoe UI", 10, "bold")).pack(anchor="w")

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)

        text_frame = ttk.Frame(self.notebook)
        text_tools = ttk.Frame(text_frame)
        text_tools.pack(fill=tk.X, pady=(2, 4))
        self.copy_all_btn = ttk.Button(text_tools, text="Копировать всё", command=self._copy, state=tk.DISABLED)
        self.copy_all_btn.pack(side=tk.LEFT)
        self.copy_sel_btn = ttk.Button(
            text_tools, text="Копировать выделенное", command=self._copy_selection, state=tk.DISABLED
        )
        self.copy_sel_btn.pack(side=tk.LEFT, padx=8)
        ttk.Label(text_tools, text="Ctrl+C · правая кнопка мыши").pack(side=tk.LEFT, padx=8)

        text_body = ttk.Frame(text_frame)
        text_body.pack(fill=tk.BOTH, expand=True)
        self.text = tk.Text(text_body, wrap=tk.WORD, font=("Segoe UI", 11), undo=False)
        self.text._yte_readonly = True  # type: ignore[attr-defined]
        self.text.bind("<Key>", self._readonly_text_key)
        self.text.bind("<Control-KeyPress>", on_control_key, add="+")
        self.text.bind("<Button-3>", self._text_context_menu)
        scroll = ttk.Scrollbar(text_body, command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._text_menu = tk.Menu(self.text, tearoff=0)
        self._text_menu.add_command(label="Копировать", command=self._copy_selection)
        self._text_menu.add_command(label="Копировать всё", command=self._copy)
        self._text_menu.add_separator()
        self._text_menu.add_command(label="Выделить всё", command=lambda: select_all(self.text))

        log_frame = ttk.Frame(self.notebook)
        self.log_text = tk.Text(
            log_frame,
            wrap=tk.WORD,
            font=("Consolas", 10),
            undo=False,
            background="#1e1e1e",
            foreground="#d4d4d4",
            insertbackground="#d4d4d4",
        )
        self.log_text._yte_readonly = True  # type: ignore[attr-defined]
        self.log_text.bind("<Key>", self._readonly_text_key)
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.notebook.add(text_frame, text="Текст")
        self.notebook.add(log_frame, text="Журнал")
        self._log_tab = log_frame
        self._text_tab = text_frame

        buttons = ttk.Frame(root)
        buttons.pack(fill=tk.X, padx=10, pady=(4, 10))
        self.copy_btn = ttk.Button(buttons, text="Копировать всё", command=self._copy, state=tk.DISABLED)
        self.copy_btn.pack(side=tk.LEFT)
        self.save_txt_btn = ttk.Button(buttons, text="Сохранить TXT", command=self._save_txt, state=tk.DISABLED)
        self.save_txt_btn.pack(side=tk.LEFT, padx=8)
        ttk.Label(buttons, text=f"v{__version__}").pack(side=tk.RIGHT)

    def _readonly_text_key(self, event: tk.Event) -> str | None:
        if int(getattr(event, "state", 0) or 0) & 0x4:
            return None
        if event.keysym in {
            "Left",
            "Right",
            "Up",
            "Down",
            "Home",
            "End",
            "Next",
            "Prior",
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
        }:
            return None
        return "break"

    def _clear_log(self) -> None:
        self.log_text.delete("1.0", tk.END)

    def _append_log(self, line: str) -> None:
        text = line if line.endswith("\n") else line + "\n"
        self.log_text.insert(tk.END, text)
        self.log_text.see(tk.END)

    def _show_log_tab(self) -> None:
        self.notebook.select(self._log_tab)

    def _show_text_tab(self) -> None:
        self.notebook.select(self._text_tab)

    def _on_paste(self, _event=None) -> None:
        self.after(30, self._schedule_fetch)

    def _on_url_typed(self, _event=None) -> None:
        self._schedule_fetch()

    def _schedule_fetch(self) -> None:
        if self._fetch_after:
            self.after_cancel(self._fetch_after)
        self._fetch_after = self.after(FETCH_DELAY_MS, self._maybe_autoload)

    def _url_changed(self, *_args) -> None:
        if normalize_url(self.url_var.get()) == self.current_url:
            return
        self.info = None
        self.current_url = ""
        self.retry_partial = None
        self.lang_var.set("")
        self.lang_combo.configure(values=(), state=tk.DISABLED)
        self.get_btn.configure(state=tk.DISABLED)
        self.retry_btn.configure(state=tk.DISABLED)
        self.title_var.set("Вставьте ссылку YouTube — название появится здесь.")
        self._schedule_fetch()

    def _maybe_autoload(self) -> None:
        url = self.url_var.get().strip()
        if looks_like_youtube_url(url) and normalize_url(url) != self.current_url and not self.busy:
            self._load_info()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        self.load_btn.configure(state=state)
        self.get_btn.configure(state=tk.DISABLED if busy or self.info is None else tk.NORMAL)
        self.url_entry.configure(state=tk.DISABLED if busy else tk.NORMAL)
        self.lang_combo.configure(state="disabled" if busy or self.info is None else "normal")
        self.save_video_chk.configure(state=state)
        self.cancel_btn.configure(state=tk.NORMAL if busy else tk.DISABLED)
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()

    def _load_info(self) -> None:
        url = self.url_var.get().strip()
        if not looks_like_youtube_url(url):
            messagebox.showinfo("Ссылка", "Вставьте обычную ссылку YouTube, youtu.be или Shorts.")
            return
        if self.busy:
            return
        self.cancel_event = threading.Event()
        self.current_url = normalize_url(url)
        self.info = None
        self.retry_partial = None
        self._set_busy(True)
        self._clear_log()
        self._show_log_tab()
        self._append_log(f"{stamp()}  ▶ Загрузка сведений и каталога субтитров")
        self.stage_var.set("Загрузка названия и списка дорожек…")
        self.title_var.set("Загрузка сведений…")
        workdir = Path(self.meta_dir.name)
        thread = threading.Thread(target=self._worker_fetch, args=(self.current_url, workdir), daemon=True)
        thread.start()

    def _worker_fetch(self, url: str, workdir: Path) -> None:
        try:
            info = fetch_info(url, workdir=workdir, cancel=self.cancel_event)
            n_tracks = max(0, len(info.options) - 1)
            self.result_queue.put(
                (
                    "log",
                    f"{stamp()}  ✓ Каталог субтитров — {n_tracks} языков, медиа и модель не загружались",
                )
            )
            self.result_queue.put(("info", info))
        except Cancelled:
            self.result_queue.put(("cancelled", None))
        except ExtractorError as exc:
            self.result_queue.put(("error", exc))
        except Exception as exc:
            self.result_queue.put(("error", ExtractorError(str(exc), stage="загрузка сведений", action="Повторите запрос.")))

    def _apply_info(self, info: VideoInfo) -> None:
        self.info = info
        self.title_var.set(info.title)
        self.all_labels = [opt.label for opt in info.options]
        self.option_by_label = {opt.label: opt for opt in info.options}
        self.lang_combo.configure(values=self.all_labels, state="normal")
        if self.all_labels:
            self.lang_var.set(self.all_labels[0])
        self.get_btn.configure(state=tk.NORMAL)
        if self.last_video_id != info.video_id:
            self.last_video_path = None
            self.last_video_id = info.video_id
        n_tracks = max(0, len(info.options) - 1)
        self.stage_var.set(f"Готово: {n_tracks} языков в списке. Модель и медиа не загружались.")
        self.retry_btn.configure(state=tk.DISABLED)

    def _selected_option(self) -> LanguageOption | None:
        if not self.info:
            return None
        label = self.lang_var.get().strip()
        if label in self.option_by_label:
            return self.option_by_label[label]
        typed = label.casefold()
        if not typed:
            return self.info.options[0]
        matches = [opt for opt in self.info.options if typed in opt.label.casefold()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            messagebox.showinfo("Выбор языка", "Найдено несколько вариантов. Выберите нужную дорожку из списка.")
            return None
        available = ", ".join(opt.label for opt in self.info.options[:8])
        extra = "…" if len(self.info.options) > 12 else ""
        messagebox.showinfo(
            "Языка нет в списке",
            f"«{label}» YouTube для этого ролика не предлагает.\nДоступно, например: {available}{extra}\n"
            "Выберите язык из списка или оставьте «Язык оригинала».",
        )
        return None

    def _filter_langs(self, _event=None) -> None:
        typed = self.lang_var.get().strip().casefold()
        if not typed:
            self.lang_combo.configure(values=self.all_labels)
            return
        filtered = [label for label in self.all_labels if typed in label.casefold()]
        self.lang_combo.configure(values=filtered or self.all_labels)

    def _restore_lang_list(self) -> None:
        self.lang_combo.configure(values=self.all_labels)

    def _get_text(self) -> None:
        if not self.info or self.busy:
            return
        option = self._selected_option()
        if option is None:
            return
        dest_dir: Path | None = None
        if self.save_video_var.get():
            chosen = filedialog.askdirectory(title="Папка для видео")
            if not chosen:
                return
            dest_dir = Path(chosen)
        self._start_job(option, dest_dir)

    def _start_job(self, option: LanguageOption, dest_dir: Path | None, existing_text: TextResult | None = None) -> None:
        self.retry_partial = None
        self.job_option = option
        self.job_destination = dest_dir
        self.cancel_event = threading.Event()
        self._set_busy(True)
        self._clear_log()
        self._show_log_tab()
        self._append_log(f"{stamp()}  Задание: получить текст")
        self.retry_btn.configure(state=tk.DISABLED)
        self.stage_var.set("Запуск…")
        info = self.info
        url = self.current_url
        reuse_video = self.last_video_path if self.last_video_path and self.last_video_id == info.video_id else None
        thread = threading.Thread(
            target=self._worker_job,
            args=(url, option, dest_dir, info, reuse_video, existing_text),
            daemon=True,
        )
        thread.start()

    def _hooks(self) -> JobHooks:
        def progress(msg: str) -> None:
            self.result_queue.put(("stage", msg))

        def log(msg: str) -> None:
            self.result_queue.put(("log", msg))

        def confirm(title: str, msg: str) -> bool:
            box: queue.Queue[bool] = queue.Queue()
            self.result_queue.put(("confirm", (title, msg, box)))
            try:
                return box.get(timeout=600)
            except queue.Empty:
                return False

        def choose(title: str, options: list[str]) -> int | None:
            box: queue.Queue[int | None] = queue.Queue()
            self.result_queue.put(("choose", (title, options, box)))
            try:
                return box.get(timeout=600)
            except queue.Empty:
                return None

        def collision(path: Path) -> Path | None:
            box: queue.Queue[Path | None] = queue.Queue()
            self.result_queue.put(("collision", (path, box)))
            try:
                return box.get(timeout=600)
            except queue.Empty:
                return None

        return JobHooks(progress=progress, log=log, confirm=confirm, choose=choose, collision=collision)

    def _worker_job(
        self,
        url: str,
        option: LanguageOption,
        dest_dir: Path | None,
        info: VideoInfo,
        reuse_video: Path | None,
        existing_text: TextResult | None,
    ) -> None:
        hooks = self._hooks()
        try:
            job = run_job(
                url,
                option,
                save_video=dest_dir is not None,
                dest_dir=dest_dir,
                info=info,
                reuse_video=reuse_video,
                existing_text=existing_text,
                cancel=self.cancel_event,
                hooks=hooks,
            )
            self.result_queue.put(("job", job))
        except TrackDownloadFailed as exc:
            self.result_queue.put(("track_failed", exc))
        except NoSpeech:
            self.result_queue.put(("no_speech", None))
        except Cancelled:
            self.result_queue.put(("cancelled", None))
        except ExtractorError as exc:
            self.result_queue.put(("error", exc))
        except Exception as exc:
            self.result_queue.put(("error", ExtractorError(str(exc), stage="операция", action="Повторите запрос.")))

    def _show_text(self, result: TextResult) -> None:
        self.text_result = result
        lang = display_lang(result.result_lang) if result.result_lang else "не указан"
        spoken = display_lang(result.spoken_lang) if result.spoken_lang else ""
        extra = f" · речь: {spoken}" if spoken and spoken != lang else ""
        self.meta_var.set(f"{result.title}  ·  {lang}{extra}  ·  {result.source_label}")
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", result.text)
        enabled = tk.NORMAL if result.text.strip() else tk.DISABLED
        self.copy_btn.configure(state=enabled)
        self.copy_all_btn.configure(state=enabled)
        self.copy_sel_btn.configure(state=enabled)
        self.save_txt_btn.configure(state=enabled)
        self._show_text_tab()

    def _copy(self) -> None:
        if copy_all_from(self.text):
            self.stage_var.set("Весь текст скопирован в буфер обмена.")
            return
        self.stage_var.set("Нечего копировать.")

    def _copy_selection(self) -> None:
        if copy_from(self.text, all_if_empty=True):
            selected = True
            try:
                sel = self.text.get("sel.first", "sel.last")
                selected = bool(sel)
            except tk.TclError:
                selected = False
            self.stage_var.set("Выделение скопировано." if selected else "Весь текст скопирован в буфер обмена.")
            return
        self._copy()

    def _text_context_menu(self, event: tk.Event) -> None:
        try:
            self._text_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._text_menu.grab_release()

    def _save_txt(self) -> None:
        if not self.text_result:
            return
        initial = self.text_result.txt_name
        path = filedialog.asksaveasfilename(
            title="Сохранить TXT",
            defaultextension=".txt",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
            initialfile=initial,
        )
        if not path:
            return
        dest = Path(path)
        if dest.exists():
            if not messagebox.askyesno("Файл существует", f"Заменить файл?\n{dest.name}\nНет — выбрать другое имя."):
                path = filedialog.asksaveasfilename(
                    title="Новое имя TXT",
                    defaultextension=".txt",
                    filetypes=[("Текстовые файлы", "*.txt")],
                    initialfile=dest.stem + " (1).txt",
                )
                if not path:
                    return
                dest = Path(path)
        try:
            write_txt(self.text_result, dest)
        except OSError as exc:
            messagebox.showerror("Сохранение TXT", str(exc))
            return
        self.stage_var.set(f"Сохранено: {dest}")

    def _cancel(self) -> None:
        if self.busy:
            self.cancel_event.set()
            self.stage_var.set("Отмена…")

    def _retry(self) -> None:
        if self.busy:
            return
        if self.info is None:
            self._load_info()
        elif self.retry_partial:
            option, folder, partial = self.retry_partial
            self.lang_var.set(option.label)
            self._start_job(option, None if partial.video else folder, partial.text)
        else:
            self._get_text()

    def _poll(self) -> None:
        if not self.winfo_exists():
            return
        try:
            while True:
                kind, payload = self.result_queue.get_nowait()
                if self.closing:
                    if kind in {"confirm", "choose", "collision"}:
                        payload[-1].put(None)
                    elif kind not in {"stage", "log"}:
                        self.destroy()
                        return
                    continue
                self._handle(kind, payload)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self._poll_after = self.after(POLL_MS, self._poll)

    def _handle(self, kind: str, payload) -> None:
        if kind == "log":
            self._append_log(str(payload))
            return
        if kind == "stage":
            self.stage_var.set(str(payload))
            return
        if kind == "info":
            self._set_busy(False)
            self._apply_info(payload)
            return
        if kind == "job":
            self._set_busy(False)
            job: JobResult = payload
            if job.video:
                self.last_video_path = job.video.path
                self.last_video_id = self.info.video_id if self.info else None
                self.stage_var.set(f"Видео: {job.video.path.name} ({job.video.note})")
            if job.text:
                self._show_text(job.text)
                extra = f" Видео: {job.video.path}" if job.video else ""
                self.stage_var.set(f"{job.text.source_label}.{extra}")
                self._append_log(f"{stamp()}  Результат: {job.text.source_label}")
                self._show_text_tab()
            if job.errors:
                if self.job_destination is not None:
                    self.retry_partial = (self.job_option, self.job_destination, job)
                messagebox.showwarning("Частичный результат", "\n".join(job.errors) + "\nМожно повторить только неудавшуюся часть.")
                self.retry_btn.configure(state=tk.NORMAL)
            return
        if kind == "track_failed":
            self._set_busy(False)
            exc: TrackDownloadFailed = payload
            self.stage_var.set(str(exc))
            self.retry_btn.configure(state=tk.NORMAL)
            if exc.fallback_label and self.info:
                if messagebox.askyesno("Язык недоступен", f"{exc}\n\n{exc.fallback_label}?"):
                    picked = None
                    if exc.fallback_lang:
                        for opt in self.info.options:
                            if opt.lang and opt.lang.lower() == exc.fallback_lang.lower() and not opt.is_original:
                                picked = opt
                                break
                    if picked is None:
                        picked = self.info.options[0]
                    self.lang_var.set(picked.label)
                    self._get_text()
            else:
                messagebox.showinfo("Язык недоступен", str(exc))
            return
        if kind == "no_speech":
            self._set_busy(False)
            self.stage_var.set("Речь не обнаружена.")
            self._append_log(f"{stamp()}  ✗ Речь не обнаружена")
            messagebox.showinfo("Распознавание", "Речь не обнаружена.")
            return
        if kind == "cancelled":
            self._set_busy(False)
            self.stage_var.set("Операция отменена. Частичный файл не сохранён как готовый.")
            self.retry_btn.configure(state=tk.NORMAL)
            return
        if kind == "error":
            self._set_busy(False)
            exc: ExtractorError = payload
            self.stage_var.set(f"{exc.stage}: {exc}")
            self.retry_btn.configure(state=tk.NORMAL)
            messagebox.showerror("Ошибка", f"Этап: {exc.stage}\n{exc}\n{exc.action or ''}")
            return
        if kind == "confirm":
            title, msg, box = payload
            box.put(messagebox.askyesno(title, msg))
            return
        if kind == "choose":
            title, options, box = payload
            box.put(self._choose_dialog(title, options))
            return
        if kind == "collision":
            path, box = payload
            box.put(self._collision_dialog(path))

    def _choose_dialog(self, title: str, options: list[str]) -> int | None:
        win = tk.Toplevel(self)
        win.title(title)
        win.transient(self)
        win.grab_set()
        ttk.Label(win, text="Выберите звуковую дорожку до распознавания:").pack(padx=12, pady=8)
        var = tk.IntVar(value=0)
        for i, label in enumerate(options):
            ttk.Radiobutton(win, text=label, variable=var, value=i).pack(anchor="w", padx=16)
        chosen = {"v": -1}

        def ok() -> None:
            chosen["v"] = var.get()
            win.destroy()

        def cancel() -> None:
            chosen["v"] = -1
            win.destroy()

        row = ttk.Frame(win)
        row.pack(pady=8)
        ttk.Button(row, text="ОК", command=ok).pack(side=tk.LEFT, padx=6)
        ttk.Button(row, text="Отмена", command=cancel).pack(side=tk.LEFT)
        win.wait_window()
        return None if chosen["v"] < 0 else chosen["v"]

    def _collision_dialog(self, path: Path) -> Path | None:
        if messagebox.askyesno("Файл существует", f"Файл уже есть:\n{path.name}\nСохранить под новым именем?"):
            new_path = filedialog.asksaveasfilename(
                title="Имя видеофайла",
                initialdir=str(path.parent),
                initialfile=path.stem + " (1)" + path.suffix,
                defaultextension=path.suffix,
            )
            return Path(new_path) if new_path else None
        return None

    def destroy(self) -> None:
        if self._fetch_after:
            self.after_cancel(self._fetch_after)
        self.meta_dir.cleanup()
        poll = getattr(self, "_poll_after", None)
        if poll is not None:
            try:
                self.after_cancel(poll)
            except tk.TclError:
                pass
            self._poll_after = None
        super().destroy()

    def _on_close(self) -> None:
        if self.busy:
            self.closing = True
            self.cancel_event.set()
            self.withdraw()
            return
        self.destroy()


def main() -> None:
    _enable_dpi()
    app = ExtractorApp()
    app.mainloop()
