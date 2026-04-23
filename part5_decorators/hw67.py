import json
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import Any, ParamSpec, Protocol, TypeVar, cast
from urllib.request import urlopen

INVALID_CRITICAL_COUNT = "Breaker count must be positive integer!"
INVALID_RECOVERY_TIME = "Breaker recovery time must be positive integer!"
VALIDATIONS_FAILED = "Invalid decorator args."
TOO_MUCH = "Too much requests, just wait."


P = ParamSpec("P")
R_co = TypeVar("R_co", covariant=True)


class CallableWithMeta(Protocol[P, R_co]):
    __name__: str
    __module__: str

    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> R_co: ...


class BreakerError(Exception):
    def __init__(self, func_name: str, block_time: datetime):
        super().__init__(TOO_MUCH)
        self.func_name = func_name
        self.block_time = block_time


class CircuitBreaker:
    def __init__(
        self,
        critical_count: int = 5,
        time_to_recover: int = 30,
        triggers_on: type[Exception] = Exception,
    ):
        validation_errors: list[ValueError] = []

        if not self._is_positive_int(critical_count):
            validation_errors.append(ValueError(INVALID_CRITICAL_COUNT))

        if not self._is_positive_int(time_to_recover):
            validation_errors.append(ValueError(INVALID_RECOVERY_TIME))

        if not isinstance(triggers_on, type) or not issubclass(triggers_on, Exception):
            validation_errors.append(ValueError("Breaker trigger must be an exception type!"))

        if validation_errors:
            raise ExceptionGroup(VALIDATIONS_FAILED, validation_errors)

        self._critical_count = critical_count
        self._time_to_recover = time_to_recover
        self._triggers_on = triggers_on

        self._failed_streak = 0
        self._blocked_at: datetime | None = None
        self._blocked_until: datetime | None = None

    def __call__(self, func: CallableWithMeta[P, R_co]) -> CallableWithMeta[P, R_co]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R_co:
            now = datetime.now(UTC)
            func_name = f"{func.__module__}.{func.__name__}"
            self._enforce_block_policy(now, func_name)
            return self._call_with_breaker(func, func_name, *args, **kwargs)

        return cast("CallableWithMeta[P, R_co]", wrapper)

    def _call_with_breaker(
        self,
        func: CallableWithMeta[..., R_co],
        func_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> R_co:
        try:
            result = func(*args, **kwargs)
        except self._triggers_on as error:
            self._failed_streak += 1
            if self._failed_streak < self._critical_count:
                raise
            breaker_error = self._activate_block(func_name)
            raise breaker_error from error
        else:
            self._failed_streak = 0
            return result

    def _is_positive_int(self, value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value > 0

    def _clear_block_state(self) -> None:
        self._blocked_at = None
        self._blocked_until = None
        self._failed_streak = 0

    def _activate_block(self, func_name: str) -> BreakerError:
        blocked_at = datetime.now(UTC)
        self._blocked_at = blocked_at
        self._blocked_until = blocked_at + timedelta(seconds=self._time_to_recover)
        self._failed_streak = 0
        return BreakerError(func_name, blocked_at)

    def _enforce_block_policy(self, now: datetime, func_name: str) -> None:
        blocked_until = self._blocked_until
        blocked_at = self._blocked_at
        if blocked_until is None or blocked_at is None:
            return
        if now >= blocked_until:
            self._clear_block_state()
            return
        raise BreakerError(func_name, blocked_at)


circuit_breaker = CircuitBreaker(5, 30, Exception)


# @circuit_breaker
def get_comments(post_id: int) -> Any:
    """
    Получает комментарии к посту

    Args:
        post_id (int): Идентификатор поста

    Returns:
        list[dict[int | str]]: Список комментариев
    """
    response = urlopen(f"https://jsonplaceholder.typicode.com/comments?postId={post_id}")
    return json.loads(response.read())


if __name__ == "__main__":
    comments = get_comments(1)
