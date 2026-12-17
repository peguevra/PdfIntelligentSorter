
from pathlib import Path
from core.ocr_reader import extract_pdf_text_ocr


def main():

    input_dir = Path("Input")
    pdf_files = list(input_dir.glob("*.pdf"))

    if not pdf_files:
        print("InputフォルダにPDFファイルがありません。")
        return

    for pdf_path in pdf_files:

        print("=" * 60)
        print(f"OCR対象: {pdf_path.name}")

        try:
            text = extract_pdf_text_ocr(pdf_path)

            print(text)
            print("\n抽出文字数:", len(text))

        except Exception as e:
            print(f"OCRエラー: {e}")


if __name__ == "__main__":
    main()
