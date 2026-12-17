
from pathlib import Path
import pymupdf


def extract_pdf_text(pdf_path: str | Path) -> str:
    """
    PDFファイルから文字情報を抽出する。
    原本ファイルは変更しない。
    """

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(f"PDFが見つかりません: {path}")

    if path.suffix.lower() != ".pdf":
        raise ValueError(f"PDFファイルではありません: {path}")

    text_parts = []

    try:
        with pymupdf.open(path) as document:
            for page_number, page in enumerate(document, start=1):
                page_text = page.get_text("text")

                text_parts.append(
                    f"\n--- {page_number}ページ ---\n{page_text}"
                )

    except Exception as e:
        raise RuntimeError(f"PDF読み込みエラー: {e}") from e

    return "\n".join(text_parts)
