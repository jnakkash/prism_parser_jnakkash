"""Typed Prism errors; each carries a machine code and a CLI exit code."""


class PrismError(ValueError):
    code = "prism_error"
    exit_code = 1

    def __init__(self, message: str, *, path: str | None = None):
        super().__init__(message)
        self.path = path


class InvalidArchiveError(PrismError):
    code = "invalid_archive"
    exit_code = 3


class MalformedDocumentError(PrismError):
    code = "malformed_document"
    exit_code = 3


class UnsupportedOperationError(PrismError):
    code = "unsupported_operation"
    exit_code = 4


class ExportError(PrismError):
    code = "export_error"
    exit_code = 5
