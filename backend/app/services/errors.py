"""Domain errors raised by services. The REST and MCP layers translate them."""


class DomainError(Exception):
    code = "error"
    http_status = 400

    def __init__(self, message: str = "", **details):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.details = details


class NotFound(DomainError):
    code = "not_found"
    http_status = 404


class Forbidden(DomainError):
    code = "forbidden"
    http_status = 403


class Conflict(DomainError):
    code = "conflict"
    http_status = 409


class Invalid(DomainError):
    code = "invalid"
    http_status = 422


class Unauthenticated(DomainError):
    code = "unauthenticated"
    http_status = 401


class RateLimited(DomainError):
    code = "rate_limited"
    http_status = 429
