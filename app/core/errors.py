class Error(Exception):
    """A problem the person can understand. The message is English and gets translated on display."""

    def __init__(self, message: str, status: int = 400, **values: object):
        super().__init__(message)
        self.message, self.status, self.values = message, status, values


class LoginRequired(Exception):
    pass


class VisitOver(Exception):
    """The demo visitor's area was erased."""
