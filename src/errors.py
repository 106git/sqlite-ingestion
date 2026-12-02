"""Safe public errors: never include HTTP bodies, bearer values or delta URLs."""


class AgentError(Exception):
    """An actionable, safe-to-display application failure."""


class ConfigError(AgentError):
    pass


class AuthError(AgentError):
    pass


class GraphError(AgentError):
    def __init__(self, status: int | None, message: str):
        self.status = status
        super().__init__(message)


class DataError(AgentError):
    pass
