
from pathlib import Path
import json
import re
import shutil
import logging
from logging.handlers import RotatingFileHandler

from core.pdf_reader import extract_pdf_text
from core.ocr_reader import extract_pdf_text_ocr
from core.file_watcher import start_watching
from core.notifier import notify_success, notify_error


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_DIR = BASE_DIR / "Logs"


def setup_logging():
    """ログ出力を設定する。"""

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    if logger.handlers:
        return

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    file_handler = RotatingFileHandler(
        LOG_DIR / "pdf_sorter.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)


def resolve_folder(folder_path: str) -> Path:
    path = Path(folder_path)

    if not path.is_absolute():
        path = BASE_DIR / path

    return path.resolve()


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"設定ファイルがありません: {CONFIG_PATH}"
        )

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as file:
            config = json.load(file)

    except json.JSONDecodeError as e:
        raise ValueError(
            f"設定ファイルのJSON形式が正しくありません: {e}"
        ) from e

    keywords = config.get("search_keywords")

    if not isinstance(keywords, list) or not keywords:
        raise ValueError(
            "search_keywordsには1つ以上の検索文字列を設定してください。"
        )

    keywords = [
        keyword.strip()
        for keyword in keywords
        if isinstance(keyword, str) and keyword.strip()
    ]

    if not keywords:
        raise ValueError("有効な検索文字列がありません。")

    watch_folders = config.get("watch_folders")

    if not isinstance(watch_folders, list) or not watch_folders:
        raise ValueError(
            "watch_foldersには1つ以上の監視フォルダを設定してください。"
        )

    watch_dirs = []

    for folder in watch_folders:
        if not isinstance(folder, str) or not folder.strip():
            raise ValueError(
                "watch_foldersの各項目には有効なフォルダパスを指定してください。"
            )

        watch_dirs.append(resolve_folder(folder))

    # 重複した監視フォルダを除外
    unique_watch_dirs = []
    seen_paths = set()

    for folder in watch_dirs:
        key = str(folder).casefold()

        if key not in seen_paths:
            seen_paths.add(key)
            unique_watch_dirs.append(folder)

    watch_dirs = unique_watch_dirs

    processed_folder = config.get("processed_folder", "Processed")
    output_folder = config.get("output_folder", "Output")

    if not isinstance(processed_folder, str) or not processed_folder.strip():
        raise ValueError("processed_folderの設定が正しくありません。")

    if not isinstance(output_folder, str) or not output_folder.strip():
        raise ValueError("output_folderの設定が正しくありません。")

    processed_dir = resolve_folder(processed_folder)
    output_dir = resolve_folder(output_folder)

    min_text_length = config.get("min_text_length", 10)

    if (
        not isinstance(min_text_length, int)
        or isinstance(min_text_length, bool)
        or min_text_length < 0
    ):
        raise ValueError(
            "min_text_lengthは0以上の整数にしてください。"
        )

    stable_seconds = config.get("file_stable_seconds", 3)

    if (
        not isinstance(stable_seconds, (int, float))
        or isinstance(stable_seconds, bool)
        or stable_seconds < 1
    ):
        raise ValueError(
            "file_stable_secondsは1以上にしてください。"
        )

    stable_timeout_seconds = config.get(
        "file_stable_timeout_seconds",
        300
    )

    if (
        not isinstance(stable_timeout_seconds, int)
        or isinstance(stable_timeout_seconds, bool)
        or stable_timeout_seconds < 1
    ):
        raise ValueError(
            "file_stable_timeout_secondsは1以上の整数にしてください。"
        )

    # 各フォルダの重複・競合を防止
    all_dirs = watch_dirs + [processed_dir, output_dir]
    normalized_dirs = [str(path).casefold() for path in all_dirs]

    if len(normalized_dirs) != len(set(normalized_dirs)):
        raise ValueError(
            "Input・Processed・Outputの各フォルダは別々の場所にしてください。"
        )

    return {
        "keywords": keywords,
        "watch_dirs": watch_dirs,
        "processed_dir": processed_dir,
        "output_dir": output_dir,
        "min_text_length": min_text_length,
        "stable_seconds": stable_seconds,
        "stable_timeout_seconds": stable_timeout_seconds
    }


def read_pdf(
    pdf_path: Path,
    min_text_length: int,
    keywords: list[str]
) -> str:
    text = extract_pdf_text(pdf_path)

    actual_text = re.sub(
        r"---\s*\d+ページ\s*---",
        "",
        text
    ).strip()

    if len(actual_text) >= min_text_length:
        print("読み取り方法: テキスト抽出")
        logging.info("読み取り方法: テキスト抽出 / %s", pdf_path.name)
        return text

    print("読み取り方法: OCR")
    logging.info("読み取り方法: OCR / %s", pdf_path.name)

    return extract_pdf_text_ocr(
        pdf_path,
        keywords
    )


def is_duplicate(source: Path, destination_dir: Path) -> bool:
    target_name = source.name.casefold()

    return any(
        path.name.casefold() == target_name
        for path in destination_dir.iterdir()
        if path.is_file()
    )


def process_pdf(
    pdf_path: Path,
    keywords: list,
    output_dir: Path,
    min_text_length: int
):
    print(f"対象: {pdf_path.name}")
    logging.info("PDF処理開始: %s", pdf_path.name)

    try:
        if is_duplicate(pdf_path, output_dir):
            print("スキップ: Outputに同名ファイルがあります。")
            logging.info(
                "処理スキップ（同名ファイルあり）: %s",
                pdf_path.name
            )
            return

        text = read_pdf(
            pdf_path,
            min_text_length,
            keywords
        )

        # OR条件：いずれか1つのキーワードが含まれていれば対象
        found_keywords = [
            keyword
            for keyword in keywords
            if keyword in text
        ]

        if not found_keywords:
            print("該当する文字列はありません。")
            logging.info("該当なし: %s", pdf_path.name)
            return

        if is_duplicate(pdf_path, output_dir):
            print("スキップ: コピー先に同名ファイルが作成されました。")
            logging.info(
                "コピー直前に同名ファイルを検出: %s",
                pdf_path.name
            )
            return

        destination = output_dir / pdf_path.name
        shutil.copy2(pdf_path, destination)

        print(f"該当文字列: {', '.join(found_keywords)}")
        print(f"コピー成功: {destination}")

        logging.info(
            "コピー成功: %s / 該当キーワード: %s",
            pdf_path.name,
            ", ".join(found_keywords)
        )

        notify_success(pdf_path.name)

    except Exception:
        print(f"PDF処理エラー: {pdf_path.name}")
        logging.exception("PDF処理エラー: %s", pdf_path.name)
        notify_error(pdf_path.name)


def process_processed_file(
    processed_path: Path,
    watch_dirs: list[Path]
):
    """
    Processedに追加されたファイルと同名のファイルを
    全Inputフォルダから削除する。

    Processed側のファイル自体は削除しない。
    """

    logging.info(
        "Processedファイル検知: %s",
        processed_path.name
    )

    print()
    print("=" * 60)
    print(f"Processed検知: {processed_path.name}")
    print("=" * 60)

    deleted_count = 0
    found_count = 0

    target_name = processed_path.name.casefold()

    for watch_dir in watch_dirs:
        try:
            if not watch_dir.exists():
                logging.warning(
                    "削除検索スキップ（フォルダなし）: %s",
                    watch_dir
                )
                continue

            # 直下のみ検索。サブフォルダは対象外。
            for source_path in watch_dir.iterdir():

                if not source_path.is_file():
                    continue

                if source_path.name.casefold() != target_name:
                    continue

                found_count += 1

                try:
                    source_path.unlink()
                    deleted_count += 1

                    logging.info(
                        "同名ファイル削除成功: %s",
                        source_path
                    )

                    print(f"削除: {source_path}")

                except Exception:
                    logging.exception(
                        "同名ファイル削除失敗: %s",
                        source_path
                    )

        except Exception:
            logging.exception(
                "削除検索エラー: %s",
                watch_dir
            )

    if found_count == 0:
        logging.info(
            "同名ファイルなし: %s",
            processed_path.name
        )
        print("同名ファイルは見つかりませんでした。")

    else:
        logging.info(
            "Processed処理完了: %s / 検出=%d件 / 削除=%d件",
            processed_path.name,
            found_count,
            deleted_count
        )

        print(
            f"処理完了: 検出 {found_count}件 / 削除 {deleted_count}件"
        )


def main():
    setup_logging()

    print("=" * 60)
    print("PDF Intelligent Sorter")
    print("=" * 60)

    logging.info("========================================")
    logging.info("PDF Intelligent Sorter 起動")

    try:
        config = load_config()

    except Exception:
        print("設定エラーが発生しました。")
        logging.exception("設定エラー")
        return

    keywords = config["keywords"]
    watch_dirs = config["watch_dirs"]
    processed_dir = config["processed_dir"]
    output_dir = config["output_dir"]
    min_text_length = config["min_text_length"]
    stable_seconds = config["stable_seconds"]
    stable_timeout_seconds = config["stable_timeout_seconds"]

    print(f"検索対象: {', '.join(keywords)}")

    logging.info("検索対象: %s", ", ".join(keywords))

    for watch_dir in watch_dirs:
        print(f"監視対象: {watch_dir}")
        logging.info("監視対象: %s", watch_dir)

    print(f"Processed: {processed_dir}")
    print(f"出力先: {output_dir}")
    print(f"ファイル安定確認タイムアウト: {stable_timeout_seconds}秒")

    logging.info("Processed: %s", processed_dir)
    logging.info("出力先: %s", output_dir)
    logging.info(
        "ファイル安定確認タイムアウト: %d秒",
        stable_timeout_seconds
    )

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        processed_dir.mkdir(parents=True, exist_ok=True)

    except Exception:
        logging.exception("フォルダ作成エラー")
        print("必要なフォルダを作成できませんでした。")
        return

    for watch_dir in watch_dirs:

        if not watch_dir.exists():
            print(f"監視対象フォルダが存在しません: {watch_dir}")
            logging.error(
                "監視対象フォルダが存在しません: %s",
                watch_dir
            )
            return

        if not watch_dir.is_dir():
            print(f"監視対象がフォルダではありません: {watch_dir}")
            logging.error(
                "監視対象がフォルダではありません: %s",
                watch_dir
            )
            return

    def pdf_callback(pdf_path: Path):
        process_pdf(
            pdf_path,
            keywords,
            output_dir,
            min_text_length
        )

    def processed_callback(processed_path: Path):
        process_processed_file(
            processed_path,
            watch_dirs
        )

    try:
        start_watching(
            watch_dirs,
            processed_dir,
            pdf_callback,
            processed_callback,
            stable_seconds,
            stable_timeout_seconds
        )

    except Exception:
        logging.exception("監視エラー")
        print("監視中にエラーが発生しました。")

    finally:
        logging.info("PDF Intelligent Sorter 終了")
        logging.info("========================================")


if __name__ == "__main__":
    main()
