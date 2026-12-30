class PaintError(ValueError):
    """A request that cannot be done, explained for the one who asked."""


class Needs(PaintError):
    """A request that cannot be done because a program is missing: ``what`` is "prusaslicer" or "claude"."""

    def __init__(self, what: str, message: str):
        super().__init__(message)
        self.what = what
