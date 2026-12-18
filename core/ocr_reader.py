
import logging
import time
import threading
import queue
from concurrent.futures import Future
from pathlib import Path

import pymupdf
from rapidocr import RapidOCR


# ============================================================
# OCRエンジン
# ============================================================

_engine_init_started = time.perf_counter()
_ocr_engine = RapidOCR()
_engine_init_seconds = time.perf_counter() - _engine_init_started


# ============================================================
# OCR専用キュー
# ============================================================

_ocr_queue = queue.Queue()

_worker_lock = threading.Lock()
_worker_started = False

# OCR呼び出し回数
# この変数はOCRワーカーだけが操作する
_ocr_call_count = 0


def _ocr_worker():
    """OCR要求をキューから取り出して順番に実行する。"""

    global _ocr_call_count

    logging.info("OCR専用ワーカー開始")

    while True:

        task = _ocr_queue.get()
        future = None

        try:
            image_bytes, pdf_name, page_number, future = task

            # 初回推論かどうか
            is_first_call = (_ocr_call_count == 0)
            _ocr_call_count += 1

            # OCR実行
            ocr_started = time.perf_counter()

            ocr_result = _ocr_engine(image_bytes)

            ocr_seconds = time.perf_counter() - ocr_started

            # OCR内部の処理時間を取得
            elapse_list = getattr(
                ocr_result,
                "elapse_list",
                None
            ) if ocr_result is not None else None

            if (
                isinstance(elapse_list, (list, tuple))
                and len(elapse_list) >= 3
                and all(
                    isinstance(value, (int, float))
                    for value in elapse_list[:3]
                )
            ):
                detection_seconds = float(elapse_list[0])
                classification_seconds = float(elapse_list[1])
                recognition_seconds = float(elapse_list[2])

                internal_total = (
                    detection_seconds
                    + classification_seconds
                    + recognition_seconds
                )

                other_seconds = max(
                    0.0,
                    ocr_seconds - internal_total
                )

                logging.info(
                    "OCR内部時間: %s / %dページ目 / "
                    "Detection=%.3f秒 / "
                    "Classification=%.3f秒 / "
                    "Recognition=%.3f秒 / "
                    "その他=%.3f秒",
                    pdf_name,
                    page_number,
                    detection_seconds,
                    classification_seconds,
                    recognition_seconds,
                    other_seconds
                )

            else:
                logging.warning(
                    "OCR内部時間を取得できませんでした: %s / %dページ目",
                    pdf_name,
                    page_number
                )

            # 初回推論か通常推論かを記録
            logging.info(
                "OCR推論区分: %s / %dページ目 / %s",
                pdf_name,
                page_number,
                "初回推論（モデル初期化を含む可能性あり）"
                if is_first_call
                else "通常推論"
            )

            # 呼び出し元へ結果を返す
            if future is not None and not future.done():
                future.set_result((
                    ocr_result,
                    ocr_seconds
                ))

        except Exception as e:

            logging.exception(
                "OCRワーカー処理エラー"
            )

            # 呼び出し元へ例外を返す
            if future is not None and not future.done():
                future.set_exception(e)

        finally:
            _ocr_queue.task_done()


def _start_ocr_worker():
    """OCR専用ワーカーを一度だけ起動する。"""

    global _worker_started

    with _worker_lock:

        if _worker_started:
            return

        worker = threading.Thread(
            target=_ocr_worker,
            name="OCREngineWorker",
            daemon=True
        )

        worker.start()
        _worker_started = True

        logging.info("OCR専用ワーカー起動要求")


def _submit_ocr(
    image_bytes: bytes,
    pdf_name: str,
    page_number: int
):
    """OCR要求をキューに登録し、結果を待つ。"""

    _start_ocr_worker()

    future = Future()

    queued_at = time.perf_counter()

    _ocr_queue.put((
        image_bytes,
        pdf_name,
        page_number,
        future
    ))

    logging.info(
        "OCRキュー登録: %s / %dページ目 / 待機件数=%d",
        pdf_name,
        page_number,
        _ocr_queue.qsize()
    )

    # OCRワーカーから結果が返るまで待つ
    ocr_result, ocr_seconds = future.result()

    wait_seconds = (
        time.perf_counter() - queued_at - ocr_seconds
    )

    return (
        ocr_result,
        ocr_seconds,
        max(0.0, wait_seconds)
    )


# ============================================================
# PDF OCR処理
# ============================================================

def extract_pdf_text_ocr(
    pdf_path: str | Path,
    keywords: list[str] | None = None
) -> str:
    """
    画像主体のPDFからOCRで文字情報を抽出する。

    ・原本PDFは変更しない
    ・ページごとの画像生成時間とOCR時間を記録する
    ・OCR内部の3段階の処理時間を記録する
    ・初回推論と通常推論を区別する
    ・OCRエンジンを専用キューで直列実行する
    ・指定キーワードのいずれか1つを検出したらOCRを終了する
    """

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(
            f"PDFが見つかりません: {path}"
        )

    results = []

    total_started = time.perf_counter()
    processed_pages = 0

    # キーワードが指定されていない場合は全ページ処理
    search_keywords = [
        keyword
        for keyword in (keywords or [])
        if isinstance(keyword, str) and keyword
    ]

    with pymupdf.open(path) as document:

        total_pages = len(document)

        logging.info(
            "OCR開始: %s / 全%dページ",
            path.name,
            total_pages
        )

        logging.info(
            "OCRエンジン生成時間: %.4f秒",
            _engine_init_seconds
        )

        for page_number, page in enumerate(document, start=1):

            page_started = time.perf_counter()

            # ------------------------------------------------
            # PDFページを画像化
            # ------------------------------------------------

            render_started = time.perf_counter()

            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False
            )

            image_bytes = pix.tobytes("png")

            render_seconds = (
                time.perf_counter() - render_started
            )

            # ------------------------------------------------
            # OCR要求をキューに登録
            # ------------------------------------------------

            ocr_result, ocr_seconds, wait_seconds = _submit_ocr(
                image_bytes,
                path.name,
                page_number
            )

            # ------------------------------------------------
            # OCR結果を文字列化
            # ------------------------------------------------

            page_text = []

            if ocr_result is not None and ocr_result.txts:
                page_text = ocr_result.txts

            page_text_string = "\n".join(page_text)

            results.append(
                f"\n--- {page_number}ページ ---\n"
                + page_text_string
            )

            processed_pages += 1

            page_seconds = (
                time.perf_counter() - page_started
            )

            logging.info(
                "OCRページ処理時間: %s / %dページ目 / "
                "画像生成=%.2f秒 / "
                "キュー待機=%.2f秒 / "
                "OCR=%.2f秒 / "
                "合計=%.2f秒",
                path.name,
                page_number,
                render_seconds,
                wait_seconds,
                ocr_seconds,
                page_seconds
            )

            # ------------------------------------------------
            # OR条件：いずれかのキーワードが見つかったら終了
            # ------------------------------------------------

            if search_keywords:

                accumulated_text = "\n".join(results)

                found_keywords = [
                    keyword
                    for keyword in search_keywords
                    if keyword in accumulated_text
                ]

                if found_keywords:

                    total_seconds = (
                        time.perf_counter() - total_started
                    )

                    logging.info(
                        "OCR途中終了（キーワード検出）: %s / "
                        "%dページ処理 / 検出=%s / 合計=%.2f秒",
                        path.name,
                        processed_pages,
                        ", ".join(found_keywords),
                        total_seconds
                    )

                    return "\n".join(results)

    # --------------------------------------------------------
    # 全ページ処理完了
    # --------------------------------------------------------

    total_seconds = time.perf_counter() - total_started

    logging.info(
        "OCR全ページ処理完了: %s / %dページ処理 / 合計=%.2f秒",
        path.name,
        processed_pages,
        total_seconds
    )

    return "\n".join(results)
