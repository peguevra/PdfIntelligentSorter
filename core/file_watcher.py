
from pathlib import Path
import threading
import time
import logging

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


class PdfEventHandler(FileSystemEventHandler):

    def __init__(self, process_callback, stable_seconds: int):
        self.process_callback = process_callback
        self.stable_seconds = stable_seconds

        self._pending = set()
        self._lock = threading.Lock()

    def _schedule(self, file_path: str):

        path = Path(file_path)

        if path.suffix.lower() != ".pdf":
            return

        if not path.is_file():
            return

        key = str(path.resolve()).casefold()

        with self._lock:
            if key in self._pending:
                return

            self._pending.add(key)

        thread = threading.Thread(
            target=self._wait_and_process,
            args=(path, key),
            daemon=True
        )

        thread.start()

    def _wait_and_process(self, path: Path, key: str):

        try:
            if not self._wait_until_stable(path):
                return

            print()
            print("=" * 60)
            print(f"PDF検知: {path.name}")
            print("=" * 60)

            logging.info("PDF検知・安定確認完了: %s", path.name)

            self.process_callback(path)

        except Exception:
            print(f"監視処理エラー: {path.name}")

            logging.exception(
                "監視処理エラー: %s",
                path.name
            )

        finally:
            with self._lock:
                self._pending.discard(key)

    def _wait_until_stable(self, path: Path) -> bool:
        """ファイルサイズと更新日時が一定時間変化しないことを確認する。"""

        previous_state = None
        stable_start = None

        while True:

            if not path.exists():
                return False

            try:
                stat = path.stat()

                if stat.st_size == 0:
                    previous_state = None
                    stable_start = None
                    time.sleep(0.5)
                    continue

                current_state = (
                    stat.st_size,
                    stat.st_mtime_ns
                )

            except OSError:
                time.sleep(0.5)
                continue

            if current_state != previous_state:
                previous_state = current_state
                stable_start = time.monotonic()

            elif (
                stable_start is not None
                and time.monotonic() - stable_start >= self.stable_seconds
            ):
                return True

            time.sleep(0.5)

    def on_created(self, event):
        if not event.is_directory:
            self._schedule(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self._schedule(event.dest_path)


def start_watching(
    watch_folder: Path,
    process_callback,
    stable_seconds: int
):
    """既存PDFの処理と新規PDFの監視を開始する。"""

    if not watch_folder.exists():
        raise FileNotFoundError(
            f"監視対象フォルダが存在しません: {watch_folder}"
        )

    if not watch_folder.is_dir():
        raise NotADirectoryError(
            f"監視対象がフォルダではありません: {watch_folder}"
        )

    handler = PdfEventHandler(
        process_callback,
        stable_seconds
    )

    observer = Observer()

    observer.schedule(
        handler,
        str(watch_folder),
        recursive=False
    )

    observer.start()

    logging.info("フォルダ監視開始: %s", watch_folder)

    print()
    print("起動時の既存PDFを確認しています...")

    existing_pdfs = [
        path
        for path in watch_folder.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    ]

    print(f"既存PDF: {len(existing_pdfs)}件")

    logging.info("起動時の既存PDF: %d件", len(existing_pdfs))

    for pdf_path in existing_pdfs:
        handler._schedule(str(pdf_path))

    print("既存PDFを処理対象に登録しました。")

    print()
    print("=" * 60)
    print("フォルダ監視を開始しました")
    print(f"監視対象: {watch_folder}")
    print("終了するには Ctrl+C を押してください。")
    print("=" * 60)

    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print()
        print("監視終了処理中...")

        logging.info("監視終了要求")

    finally:
        observer.stop()
        observer.join()

        logging.info("フォルダ監視終了")

        print("監視を終了しました。")
