
from pathlib import Path
import threading
import time
import logging

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


class PdfEventHandler(FileSystemEventHandler):

    def __init__(
        self,
        process_callback,
        stable_seconds: int,
        stable_timeout_seconds: int
    ):
        self.process_callback = process_callback
        self.stable_seconds = stable_seconds
        self.stable_timeout_seconds = stable_timeout_seconds
        self._pending = set()
        self._lock = threading.Lock()

    def _schedule(self, file_path: str):

        path = Path(file_path)

        if path.suffix.lower() != ".pdf" or not path.is_file():
            return

        key = str(path.resolve()).casefold()

        with self._lock:
            if key in self._pending:
                return
            self._pending.add(key)

        threading.Thread(
            target=self._wait_and_process,
            args=(path, key),
            daemon=True
        ).start()

    def _wait_and_process(self, path: Path, key: str):

        try:
            if not self._wait_until_stable(path):
                return

            logging.info("PDF検知・安定確認完了: %s", path.name)
            self.process_callback(path)

        except Exception:
            logging.exception("PDF監視処理エラー: %s", path.name)

        finally:
            with self._lock:
                self._pending.discard(key)

    def _wait_until_stable(self, path: Path) -> bool:

        previous_state = None
        stable_start = None
        wait_start = time.monotonic()

        while True:

            # 最大待機時間を確認
            elapsed = time.monotonic() - wait_start

            if elapsed >= self.stable_timeout_seconds:
                logging.warning(
                    "PDFファイル安定確認タイムアウト: %s / %d秒",
                    path.name,
                    self.stable_timeout_seconds
                )
                return False

            if not path.exists():
                return False

            try:
                stat = path.stat()

                # PDFは0バイトの場合、安定と判断しない
                if stat.st_size == 0:
                    previous_state = None
                    stable_start = None
                    time.sleep(0.5)
                    continue

                current_state = (stat.st_size, stat.st_mtime_ns)

            except OSError:
                time.sleep(0.5)
                continue

            if current_state != previous_state:
                previous_state = current_state
                stable_start = time.monotonic()

            elif time.monotonic() - stable_start >= self.stable_seconds:
                return True

            time.sleep(0.5)

    def on_created(self, event):
        if not event.is_directory:
            self._schedule(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self._schedule(event.dest_path)


class ProcessedEventHandler(FileSystemEventHandler):
    """Processedへの追加・移動イベントだけを処理する。"""

    def __init__(
        self,
        process_callback,
        stable_seconds: int,
        stable_timeout_seconds: int
    ):
        self.process_callback = process_callback
        self.stable_seconds = stable_seconds
        self.stable_timeout_seconds = stable_timeout_seconds
        self._pending = set()
        self._lock = threading.Lock()

    def _schedule(self, file_path: str):

        path = Path(file_path)

        if not path.is_file():
            return

        key = str(path.resolve()).casefold()

        with self._lock:
            if key in self._pending:
                return
            self._pending.add(key)

        threading.Thread(
            target=self._wait_and_process,
            args=(path, key),
            daemon=True
        ).start()

    def _wait_and_process(self, path: Path, key: str):

        try:
            if not self._wait_until_stable(path):
                return

            logging.info(
                "Processedファイル安定確認完了: %s",
                path.name
            )

            self.process_callback(path)

        except Exception:
            logging.exception(
                "Processed監視処理エラー: %s",
                path.name
            )

        finally:
            with self._lock:
                self._pending.discard(key)

    def _wait_until_stable(self, path: Path) -> bool:
        """0バイトファイルも含めて安定確認する。"""

        previous_state = None
        stable_start = None
        wait_start = time.monotonic()

        while True:

            # 最大待機時間を確認
            elapsed = time.monotonic() - wait_start

            if elapsed >= self.stable_timeout_seconds:
                logging.warning(
                    "Processedファイル安定確認タイムアウト: %s / %d秒",
                    path.name,
                    self.stable_timeout_seconds
                )
                return False

            if not path.exists():
                return False

            try:
                stat = path.stat()
                current_state = (stat.st_size, stat.st_mtime_ns)

            except OSError:
                time.sleep(0.5)
                continue

            if current_state != previous_state:
                previous_state = current_state
                stable_start = time.monotonic()

            elif time.monotonic() - stable_start >= self.stable_seconds:
                return True

            time.sleep(0.5)

    def on_created(self, event):
        if not event.is_directory:
            self._schedule(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self._schedule(event.dest_path)


def start_watching(
    watch_folders: list[Path],
    processed_folder: Path,
    pdf_callback,
    processed_callback,
    stable_seconds: int,
    stable_timeout_seconds: int
):
    """Input複数フォルダとProcessedフォルダの監視を開始する。"""

    observers = []
    pdf_handlers = []

    try:
        # Input側の監視
        for watch_folder in watch_folders:

            if not watch_folder.exists():
                raise FileNotFoundError(
                    f"監視対象フォルダが存在しません: {watch_folder}"
                )

            if not watch_folder.is_dir():
                raise NotADirectoryError(
                    f"監視対象がフォルダではありません: {watch_folder}"
                )

            handler = PdfEventHandler(
                pdf_callback,
                stable_seconds,
                stable_timeout_seconds
            )

            observer = Observer()
            observer.schedule(
                handler,
                str(watch_folder),
                recursive=False
            )
            observer.start()

            observers.append(observer)
            pdf_handlers.append(handler)

            logging.info("PDFフォルダ監視開始: %s", watch_folder)

        # Processed側の監視
        processed_handler = ProcessedEventHandler(
            processed_callback,
            stable_seconds,
            stable_timeout_seconds
        )

        processed_observer = Observer()
        processed_observer.schedule(
            processed_handler,
            str(processed_folder),
            recursive=False
        )
        processed_observer.start()

        observers.append(processed_observer)

        logging.info(
            "Processed監視開始（起動時一括処理なし）: %s",
            processed_folder
        )

        # Input側だけ起動時の既存PDFを処理対象にする
        print()
        print("起動時の既存PDFを確認しています...")

        total_existing = 0

        for watch_folder, handler in zip(
            watch_folders,
            pdf_handlers
        ):
            existing_pdfs = [
                path
                for path in watch_folder.iterdir()
                if path.is_file() and path.suffix.lower() == ".pdf"
            ]

            total_existing += len(existing_pdfs)

            logging.info(
                "起動時の既存PDF: %s / %d件",
                watch_folder,
                len(existing_pdfs)
            )

            for pdf_path in existing_pdfs:
                handler._schedule(str(pdf_path))

        print(f"Input側の既存PDF合計: {total_existing}件")

        print()
        print("=" * 60)
        print("フォルダ監視を開始しました")

        for watch_folder in watch_folders:
            print(f"PDF監視: {watch_folder}")

        print(f"Processed監視: {processed_folder}")
        print("Processedは起動後の追加・移動ファイルのみ処理します。")
        print(f"ファイル安定確認タイムアウト: {stable_timeout_seconds}秒")
        print("終了するには Ctrl+C を押してください。")
        print("=" * 60)

        logging.info("すべてのフォルダ監視を開始しました")

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print()
        print("監視終了処理中...")
        logging.info("監視終了要求")

    finally:
        for observer in observers:
            observer.stop()

        for observer in observers:
            observer.join()

        logging.info("すべてのフォルダ監視を終了しました")
        print("監視を終了しました。")
