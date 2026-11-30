"""User callables may take the model rng as one extra trailing positional argument."""
import functools
import inspect

_POSITIONAL = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


def _count(fn) -> int:
    """Required positional parameters of `fn` (defaults do not count, so the loop-capture idiom
    `lambda k=k: ...` never receives the rng); -1 when unknown or open-ended (*args)."""
    if isinstance(fn, type):
        return -1  # a class used as a factory: never guess its constructor's arguments
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return -1
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        return -1
    return sum(p.kind in _POSITIONAL and p.default is p.empty for p in params)


_cached = functools.lru_cache(maxsize=4096)(_count)


def takes_rng(fn, n) -> bool:
    """True if `fn` normally called with `n` arguments accepts an (n+1)th: the rng."""
    try:
        k = _cached(fn)
    except TypeError:  # unhashable callable object
        k = _count(fn)
    return k >= n + 1


def call(fn, n, *args, rng):
    """fn(*args) or fn(*args, rng), by fn's arity. `n` == len(args)."""
    return fn(*args, rng) if takes_rng(fn, n) else fn(*args)
