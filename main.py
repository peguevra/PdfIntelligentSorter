
from pathlib import Path
import re
import shutil

from core.pdf_reader import extract_pdf_text
from core.ocr_reader import extract_pdf_text_ocr


# ==========================================
# 設定
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

INPUT_DIR = BASE_DIR / "Input"
OUTPUT_DIR = BASE_DIR / "Output"

SEARCH_WORD = "新山"

# テキスト抽出結果がこの文字数未満ならOCRを実行
MIN_TEXT_LENGTH = 10


# ==========================================
# PDF読み取り
# ==========================================

def read_pdf(pdf_path: Path) -> str:
    """通常のテキスト抽出を試し、必要ならOCRを実行する。"""

    text = extract_pdf_text(pdf_path)

    # ページ番号などの区切り文字を除外して判定
    actual_text = re.sub(
        r"---\s*\d+ページ\s*---",
        "",
        text
    ).strip()

    if len(actual_text) >= MIN_TEXT_LENGTH:
        print("読み取り方法: テキスト抽出")
        return text

    print("読み取り方法: OCR")
    return extract_pdf_text_ocr(pdf_path)


# ==========================================
# コピー処理
# ==========================================

def copy_without_overwrite(source: Path, destination_dir: Path) -> Path:
    """同名ファイルを上書きせずにコピーする。"""

    destination = destination_dir / source.name

    number = 1

    while destination.exists():
        destination = destination_dir / (
            f"{source.stem} ({number}){source.suffix}"
        )
        number += 1

    shutil.copy2(source, destination)

    return destination


# ==========================================
# メイン処理
# ==========================================

def main():

    print("=" * 60)
    print("PDF Intelligent Sorter")
    print(f"検索文字列: {SEARCH_WORD}")
    print("=" * 60)

    INPUT_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)

    pdf_files = sorted(
        path for path in INPUT_DIR.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )

    if not pdf_files:
        print("InputフォルダにPDFファイルがありません。")
        return

    matched_count = 0
    unmatched_count = 0
    error_count = 0

    for pdf_path in pdf_files:

        print()
        print("-" * 60)
        print(f"対象: {pdf_path.name}")

        try:
            text = read_pdf(pdf_path)

            if SEARCH_WORD in text:

                copied_path = copy_without_overwrite(
                    pdf_path,
                    OUTPUT_DIR
                )

                print(f"該当: {SEARCH_WORD} を発見")
                print(f"コピー先: {copied_path.name}")

                matched_count += 1

            else:
                print(f"非該当: {SEARCH_WORD} は見つかりませんでした")
                unmatched_count += 1

        except Exception as e:
            print(f"エラー: {e}")
            error_count += 1

    print()
    print("=" * 60)
    print("処理結果")
    print(f"処理ファイル数: {len(pdf_files)}")
    print(f"該当ファイル数: {matched_count}")
    print(f"非該当ファイル数: {unmatched_count}")
    print(f"エラー数: {error_count}")
    print("=" * 60)


if __name__ == "__main__":
    main()
