
from pathlib import Path
import json
import re
import shutil

from core.pdf_reader import extract_pdf_text
from core.ocr_reader import extract_pdf_text_ocr


# ==========================================
# 基本設定
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"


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

    input_folder = config.get("input_folder", "Input")
    output_folder = config.get("output_folder", "Output")
    min_text_length = config.get("min_text_length", 10)

    if not isinstance(input_folder, str) or not input_folder.strip():
        raise ValueError("input_folderの設定が正しくありません。")

    if not isinstance(output_folder, str) or not output_folder.strip():
        raise ValueError("output_folderの設定が正しくありません。")

    if (
        not isinstance(min_text_length, int)
        or isinstance(min_text_length, bool)
        or min_text_length < 0
    ):
        raise ValueError("min_text_lengthは0以上の整数にしてください。")

    input_dir = (BASE_DIR / input_folder).resolve()
    output_dir = (BASE_DIR / output_folder).resolve()

    if input_dir == output_dir:
        raise ValueError("InputとOutputに同じフォルダは指定できません。")

    return {
        "keywords": keywords,
        "input_dir": input_dir,
        "output_dir": output_dir,
        "min_text_length": min_text_length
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

def is_duplicate(
    source: Path,
    destination_dir: Path
) -> bool:
    """Outputに同名ファイルが存在するか確認する。"""

    target_name = source.name.casefold()

    return any(
        path.name.casefold() == target_name
        for path in destination_dir.iterdir()
        if path.is_file()
    )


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
    input_dir = config["input_dir"]
    output_dir = config["output_dir"]
    min_text_length = config["min_text_length"]

    print(f"検索対象: {', '.join(keywords)}")
    print(f"入力先: {input_dir}")
    print(f"出力先: {output_dir}")

    # フォルダ作成
    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # PDF一覧取得
    pdf_files = sorted(
        path for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )

    if not pdf_files:
        print("InputフォルダにPDFファイルがありません。")
        return

    # 処理件数
    matched_count = 0
    unmatched_count = 0
    duplicate_count = 0
    error_count = 0

    # ======================================
    # PDFごとの処理
    # ======================================

    for pdf_path in pdf_files:

        print()
        print("-" * 60)
        print(f"対象: {pdf_path.name}")

        try:

            # Outputに同名ファイルがあればスキップ
            if is_duplicate(pdf_path, output_dir):

                print("スキップ: Outputに同名ファイルがあります。")
                duplicate_count += 1
                continue

            # PDF読み取り
            text = read_pdf(
                pdf_path,
                min_text_length
            )

            # 検索文字列の確認
            found_keywords = [
                keyword
                for keyword in keywords
                if keyword in text
            ]

            # 該当する場合はコピー
            if found_keywords:

                destination = output_dir / pdf_path.name

                shutil.copy2(
                    pdf_path,
                    destination
                )

                print(f"該当文字列: {', '.join(found_keywords)}")
                print(f"コピー先: {destination.name}")

                matched_count += 1

            else:

                print("該当する文字列はありません。")
                unmatched_count += 1

        except Exception as e:

            print(f"エラー: {e}")
            error_count += 1

    # ======================================
    # 処理結果
    # ======================================

    print()
    print("=" * 60)
    print("処理結果")
    print(f"処理ファイル数: {len(pdf_files)}")
    print(f"コピー成功: {matched_count}")
    print(f"非該当: {unmatched_count}")
    print(f"重複スキップ: {duplicate_count}")
    print(f"エラー: {error_count}")
    print("=" * 60)


if __name__ == "__main__":
    main()
