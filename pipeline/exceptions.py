"""Custom exceptions for the waste log system."""


class WasteLogError(Exception):
    """Base class for every error raised by this project."""


class DataSourceError(WasteLogError):
    """The input file is missing or cannot be read."""


class ValidationError(WasteLogError):
    """A row broke a validation rule. Carries the field and the reason."""

    def __init__(self, field, reason, row_no=None):
        self.field = field
        self.reason = reason
        self.row_no = row_no
        super().__init__(f"row {row_no}: {field}: {reason}")
