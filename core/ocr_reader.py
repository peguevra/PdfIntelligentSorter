
import logging
import time
from pathlib import Path

import pymupdf
from rapidocr import RapidOCR


# OCRエンジンは一度だけ初期化する
_ocr_engine = RapidOCR()


def extract_pdf_text_ocr(
    pdf_path: str | Path,
    keywords: list[str] | None = None
) -> str:
    """
    画像主体のPDFからOCRで文字情報を抽出する。

    ・原本PDFは変更しない
    ・ページごとの画像生成時間とOCR時間を記録する
    ・指定されたキーワードをすべて検出したらOCRを終了する
    """

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(f"PDFが見つかりません: {path}")

    results = []
    total_started = time.perf_counter()
    processed_pages = 0

    # キーワードが指定されていない場合は全ページ処理
    search_keywords = [
        keyword for keyword in (keywords or [])
        if isinstance(keyword, str) and keyword
    ]

    with pymupdf.open(path) as document:

        total_pages = len(document)

        logging.info(
            "OCR開始: %s / 全%dページ",
            path.name,
            total_pages
        )

        for page_number, page in enumerate(document, start=1):

            page_started = time.perf_counter()

            # PDFページを画像化
            render_started = time.perf_counter()

            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False
            )

            image_bytes = pix.tobytes("png")

            render_seconds = time.perf_counter() - render_started

            # OCR実行
            ocr_started = time.perf_counter()

            ocr_result = _ocr_engine(image_bytes)

            ocr_seconds = time.perf_counter() - ocr_started

            page_text = []

            if ocr_result is not None and ocr_result.txts:
                page_text = ocr_result.txts

            page_text_string = "\n".join(page_text)

            results.append(
                f"\n--- {page_number}ページ ---\n"
                + page_text_string
            )

            processed_pages += 1

            page_seconds = time.perf_counter() - page_started

            logging.info(
                "OCRページ処理時間: %s / %dページ目 / "
                "画像生成=%.2f秒 / OCR=%.2f秒 / 合計=%.2f秒",
                path.name,
                page_number,
                render_seconds,
                ocr_seconds,
                page_seconds
            )

            # 全キーワードが見つかったか確認
            if search_keywords:
                accumulated_text = "\n".join(results)

                found_keywords = [
                    keyword
                    for keyword in search_keywords
                    if keyword in accumulated_text
                ]

                if len(found_keywords) == len(search_keywords):

                    total_seconds = (
                        time.perf_counter() - total_started
                    )

                    logging.info(
                        "OCR途中終了（全キーワード検出）: %s / "
                        "%dページ処理 / 検出=%s / 合計=%.2f秒",
                        path.name,
                        processed_pages,
                        ", ".join(found_keywords),
                        total_seconds
                    )

                    return "\n".join(results)

    total_seconds = time.perf_counter() - total_started

    logging.info(
        "OCR全ページ処理完了: %s / %dページ処理 / 合計=%.2f秒",
        path.name,
        processed_pages,
        total_seconds
    )

    return "\n".join(results)
