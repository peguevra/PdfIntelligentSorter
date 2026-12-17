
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

    # 多重登録を防止
    if logger.handlers:
        return

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # ファイル出力
    file_handler = RotatingFileHandler(
        LOG_DIR / "pdf_sorter.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    # コンソール出力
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

    watch_folder = config.get("watch_folder", "Input")
    output_folder = config.get("output_folder", "Output")

    if not isinstance(watch_folder, str) or not watch_folder.strip():
        raise ValueError("watch_folderの設定が正しくありません。")

    if not isinstance(output_folder, str) or not output_folder.strip():
        raise ValueError("output_folderの設定が正しくありません。")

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

    watch_dir = resolve_folder(watch_folder)
    output_dir = resolve_folder(output_folder)

    if watch_dir == output_dir:
        raise ValueError(
            "監視対象フォルダと出力先フォルダを同じ場所にはできません。"
        )

    return {
        "keywords": keywords,
        "watch_dir": watch_dir,
        "output_dir": output_dir,
        "min_text_length": min_text_length,
        "stable_seconds": stable_seconds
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
        # コピー先に同名ファイルがある場合
        if is_duplicate(pdf_path, output_dir):
            print("スキップ: Outputに同名ファイルがあります。")
            logging.info(
                "処理スキップ（同名ファイルあり）: %s",
                pdf_path.name
            )
            return

        # PDF読み取り
        text = read_pdf(
            pdf_path,
            min_text_length,
            keywords
        )

        # キーワード検索
        found_keywords = [
            keyword
            for keyword in keywords
            if keyword in text
        ]

        if not found_keywords:
            print("該当する文字列はありません。")
            logging.info(
                "該当なし: %s",
                pdf_path.name
            )
            return

        # コピー直前に再確認
        if is_duplicate(pdf_path, output_dir):
            print("スキップ: コピー先に同名ファイルが作成されました。")
            logging.info(
                "コピー直前に同名ファイルを検出: %s",
                pdf_path.name
            )
            return

        # コピー
        destination = output_dir / pdf_path.name
        shutil.copy2(pdf_path, destination)

        print(f"該当文字列: {', '.join(found_keywords)}")
        print(f"コピー成功: {destination}")

        logging.info(
            "コピー成功: %s / 該当キーワード: %s",
            pdf_path.name,
            ", ".join(found_keywords)
        )

        # コピー成功通知
        notify_success(pdf_path.name)

    except Exception as e:
        print(f"PDF処理エラー: {pdf_path.name} / {e}")

        logging.exception(
            "PDF処理エラー: %s",
            pdf_path.name
        )

        # エラー通知
        notify_error(pdf_path.name)


def main():
    setup_logging()

    print("=" * 60)
    print("PDF Intelligent Sorter")
    print("=" * 60)

    logging.info("========================================")
    logging.info("PDF Intelligent Sorter 起動")

    try:
        config = load_config()

    except Exception as e:
        print(f"設定エラー: {e}")
        logging.exception("設定エラー")
        return

    keywords = config["keywords"]
    watch_dir = config["watch_dir"]
    output_dir = config["output_dir"]
    min_text_length = config["min_text_length"]
    stable_seconds = config["stable_seconds"]

    print(f"検索対象: {', '.join(keywords)}")
    print(f"監視対象: {watch_dir}")
    print(f"出力先: {output_dir}")

    logging.info("検索対象: %s", ", ".join(keywords))
    logging.info("監視対象: %s", watch_dir)
    logging.info("出力先: %s", output_dir)

    try:
        output_dir.mkdir(parents=True, exist_ok=True)

    except Exception:
        logging.exception("出力先フォルダ作成エラー")
        print("出力先フォルダを作成できませんでした。")
        return

    if not watch_dir.exists():
        print(f"監視対象フォルダが存在しません: {watch_dir}")
        logging.error("監視対象フォルダが存在しません: %s", watch_dir)
        return

    if not watch_dir.is_dir():
        print(f"監視対象がフォルダではありません: {watch_dir}")
        logging.error("監視対象がフォルダではありません: %s", watch_dir)
        return

    def callback(pdf_path: Path):
        process_pdf(
            pdf_path,
            keywords,
            output_dir,
            min_text_length
        )

    try:
        start_watching(
            watch_dir,
            callback,
            stable_seconds
        )

    except Exception:
        logging.exception("監視エラー")
        print("監視中にエラーが発生しました。")

    finally:
        logging.info("PDF Intelligent Sorter 終了")
        logging.info("========================================")


if __name__ == "__main__":
    main()
