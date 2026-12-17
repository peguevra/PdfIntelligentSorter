
from pathlib import Path

import pymupdf
from rapidocr import RapidOCR


# OCRエンジンは一度だけ初期化する
_ocr_engine = RapidOCR()


def extract_pdf_text_ocr(pdf_path: str | Path) -> str:
    """
    画像主体のPDFからOCRで文字情報を抽出する。
    原本PDFは変更しない。
    """

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(f"PDFが見つかりません: {path}")

    results = []

    with pymupdf.open(path) as document:

        for page_number, page in enumerate(document, start=1):

            # PDFページを画像化
            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False
            )

            image_bytes = pix.tobytes("png")

            # OCR実行
            ocr_result = _ocr_engine(image_bytes)

            page_text = []

            if ocr_result is not None and ocr_result.txts:
                page_text = ocr_result.txts

            results.append(
                f"\n--- {page_number}ページ ---\n"
                + "\n".join(page_text)
            )

    return "\n".join(results)
