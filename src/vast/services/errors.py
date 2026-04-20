"""Map exceptions to safe, user-visible job error messages (details logged server-side)."""


def public_job_error_message(exc: BaseException) -> str:
    """Short message safe to expose on `Job.error` via the API."""
    if isinstance(exc, ValueError):
        return str(exc)
    if isinstance(exc, RuntimeError):
        return "audio processing failed"
    if isinstance(exc, OSError):
        return "file or storage error"
    return "processing failed"
