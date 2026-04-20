from vast.services.errors import public_job_error_message


def test_public_job_error_valueerror_passthrough():
    assert public_job_error_message(ValueError("bad input")) == "bad input"


def test_public_job_error_runtimeerror_generic():
    msg = public_job_error_message(RuntimeError("secret stack trace"))
    assert msg == "audio processing failed"


def test_public_job_error_unknown_generic():
    assert public_job_error_message(KeyError("x")) == "processing failed"
