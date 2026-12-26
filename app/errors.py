BAD_INPUT = {"error": "invalid_input", "message": "That input has characters or values that cannot be stored."}
OUR_FAULT = {"error": "temporarily_unavailable",
             "message": "Something went wrong on our side. Check your cart and orders, then try again."}


class DomainError(Exception):
    """A request we understood and refused. `code` is stable for programs, `message` is for people."""

    def __init__(self, code: str, message: str, status: int = 409, **details):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details

    def as_dict(self) -> dict:
        return {"error": self.code, "message": self.message, **self.details}
