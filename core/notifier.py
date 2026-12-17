
import logging
import queue
import threading


# 通知要求を受け取るキュー
_notification_queue = queue.Queue()

# 通知専用スレッドの管理
_worker_lock = threading.Lock()
_worker_started = False


def _on_notification_failed(file_name: str):
    """Windows側で通知表示に失敗した場合の処理。"""

    def callback(event_args):
        error_code = getattr(event_args, "error_code", "不明")

        logging.error(
            "Windows通知の表示失敗: %s / HRESULT: %s",
            file_name,
            error_code
        )

    return callback


def _notification_worker():
    """通知要求を順番に処理する専用スレッド。"""

    logging.info("Windows通知専用スレッド開始")

    toaster = None
    Toast = None
    WindowsToaster = None

    while True:
        notification = _notification_queue.get()

        try:
            title, message, file_name = notification

            logging.info(
                "Windows通知送信要求: %s / %s",
                title,
                file_name
            )

            # ライブラリの読み込み
            if Toast is None or WindowsToaster is None:
                from windows_toasts import Toast as ToastClass
                from windows_toasts import WindowsToaster as ToasterClass

                Toast = ToastClass
                WindowsToaster = ToasterClass

            # 通知オブジェクトを初期化
            if toaster is None:
                toaster = WindowsToaster("PDF Intelligent Sorter")

            toast = Toast(
                text_fields=[
                    title,
                    message
                ]
            )

            # Windows側で表示に失敗した場合のコールバック
            toast.on_failed = _on_notification_failed(file_name)

            # Windows通知を送信
            toaster.show_toast(toast)

            logging.info(
                "Windows通知送信API呼び出し完了: %s",
                file_name
            )

        except Exception:
            logging.exception(
                "Windows通知送信処理エラー: %s",
                notification[2] if notification else "不明"
            )

            # 次の通知で通知オブジェクトを再初期化する
            toaster = None

        finally:
            _notification_queue.task_done()


def _start_worker():
    """通知専用スレッドを一度だけ起動する。"""

    global _worker_started

    with _worker_lock:

        if _worker_started:
            return

        worker = threading.Thread(
            target=_notification_worker,
            name="PDFNotificationWorker",
            daemon=True
        )

        worker.start()
        _worker_started = True


def _show_notification(title: str, message: str, file_name: str):
    """通知要求をキューに登録する。"""

    try:
        _start_worker()

        _notification_queue.put(
            (title, message, file_name)
        )

        logging.info(
            "Windows通知キュー登録: %s",
            file_name
        )

    except Exception:
        logging.exception(
            "Windows通知キュー登録エラー: %s",
            file_name
        )


def notify_success(file_name: str):
    """PDFのコピー成功通知。"""

    _show_notification(
        "PDF振り分け完了",
        f"{file_name} をコピーしました。",
        file_name
    )


def notify_error(file_name: str):
    """PDF処理エラー通知。"""

    _show_notification(
        "PDF処理エラー",
        f"{file_name} の処理に失敗しました。ログを確認してください。",
        file_name
    )
