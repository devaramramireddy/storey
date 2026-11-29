class FormulaError(Exception):
    """A problem in the user's formula. `message` is plain English; `start`/`end`
    are character offsets into the original text, for inline highlighting."""

    def __init__(self, message: str, start: int = 0, end: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.start = start
        self.end = start + 1 if end is None else end
