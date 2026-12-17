
import logging
import threading


_toaster = None
_notification_lock = threading.Lock()


def _show_notification(title: str, message: str):
    """Windows通知を表示する。通知失敗は呼び出し元へ伝播させない。"""

    global _toaster

    try:
        from windows_toasts import Toast, WindowsToaster

        with _notification_lock:

            if _toaster is None:
                _toaster = WindowsToaster("PDF Intelligent Sorter")

            toast = Toast(
                text_fields=[
                    title,
                    message
                ]
            )

            _toaster.show_toast(toast)

    except Exception:
        logging.exception("Windows通知の表示に失敗しました。")


def notify_success(file_name: str):
    """PDFのコピー成功通知。"""

    _show_notification(
        "PDF振り分け完了",
        f"{file_name} をコピーしました。"
    )


def notify_error(file_name: str):
    """PDF処理エラー通知。"""

    _show_notification(
        "PDF処理エラー",
        f"{file_name} の処理に失敗しました。ログを確認してください。"
    )
