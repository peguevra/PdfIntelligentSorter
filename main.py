
from pathlib import Path
import json
import re
import shutil

from core.pdf_reader import extract_pdf_text
from core.ocr_reader import extract_pdf_text_ocr
from core.file_watcher import start_watching


# ==========================================
# 基本設定
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"


# ==========================================
# パス解決
# ==========================================

def resolve_folder(folder_path: str) -> Path:

    path = Path(folder_path)

    if not path.is_absolute():
        path = BASE_DIR / path

    return path.resolve()


# ==========================================
# 設定ファイル読み込み
# ==========================================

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
        raise ValueError("min_text_lengthは0以上の整数にしてください。")

    stable_seconds = config.get("file_stable_seconds", 3)

    if (
        not isinstance(stable_seconds, (int, float))
        or isinstance(stable_seconds, bool)
        or stable_seconds < 1
    ):
        raise ValueError("file_stable_secondsは1以上にしてください。")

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


# ==========================================
# PDF読み取り
# ==========================================

def read_pdf(pdf_path: Path, min_text_length: int) -> str:
    """通常のテキスト抽出を試し、必要ならOCRを実行する。"""

    text = extract_pdf_text(pdf_path)

    actual_text = re.sub(
        r"---\s*\d+ページ\s*---",
        "",
        text
    ).strip()

    if len(actual_text) >= min_text_length:
        print("読み取り方法: テキスト抽出")
        return text

    print("読み取り方法: OCR")
    return extract_pdf_text_ocr(pdf_path)


# ==========================================
# 重複ファイル確認
# ==========================================

def is_duplicate(source: Path, destination_dir: Path) -> bool:
    """Outputに同名ファイルが存在するか確認する。"""

    target_name = source.name.casefold()

    return any(
        path.name.casefold() == target_name
        for path in destination_dir.iterdir()
        if path.is_file()
    )


# ==========================================
# PDF処理
# ==========================================

def process_pdf(
    pdf_path: Path,
    keywords: list,
    output_dir: Path,
    min_text_length: int
):
    """PDFを解析し、該当する場合のみOutputへコピーする。"""

    print(f"対象: {pdf_path.name}")

    try:

        # Outputに同名ファイルがあればスキップ
        if is_duplicate(pdf_path, output_dir):
            print("スキップ: Outputに同名ファイルがあります。")
            return

        # PDF読み取り
        text = read_pdf(pdf_path, min_text_length)

        # 検索文字列の確認
        found_keywords = [
            keyword
            for keyword in keywords
            if keyword in text
        ]

        if not found_keywords:
            print("該当する文字列はありません。")
            return

        # コピー直前にも重複確認
        if is_duplicate(pdf_path, output_dir):
            print("スキップ: コピー先に同名ファイルが作成されました。")
            return

        destination = output_dir / pdf_path.name

        shutil.copy2(
            pdf_path,
            destination
        )

        print(f"該当文字列: {', '.join(found_keywords)}")
        print(f"コピー成功: {destination}")

    except Exception as e:
        print(f"PDF処理エラー: {pdf_path.name} / {e}")


# ==========================================
# メイン処理
# ==========================================

def main():

    print("=" * 60)
    print("PDF Intelligent Sorter")
    print("=" * 60)

    # 設定読み込み
    try:
        config = load_config()

    except Exception as e:
        print(f"設定エラー: {e}")
        return

    keywords = config["keywords"]
    watch_dir = config["watch_dir"]
    output_dir = config["output_dir"]
    min_text_length = config["min_text_length"]
    stable_seconds = config["stable_seconds"]

    print(f"検索対象: {', '.join(keywords)}")
    print(f"監視対象: {watch_dir}")
    print(f"出力先: {output_dir}")

    # 出力先フォルダ作成
    try:
        output_dir.mkdir(parents=True, exist_ok=True)

    except Exception as e:
        print(f"出力先フォルダ作成エラー: {e}")
        return

    # 監視対象フォルダ確認
    if not watch_dir.exists():
        print(f"監視対象フォルダが存在しません: {watch_dir}")
        return

    if not watch_dir.is_dir():
        print(f"監視対象がフォルダではありません: {watch_dir}")
        return

    # PDF処理関数を監視機能へ渡す
    def callback(pdf_path: Path):

        process_pdf(
            pdf_path,
            keywords,
            output_dir,
            min_text_length
        )

    # 監視開始
    try:
        start_watching(
            watch_dir,
            callback,
            stable_seconds
        )

    except Exception as e:
        print(f"監視エラー: {e}")


if __name__ == "__main__":
    main()
