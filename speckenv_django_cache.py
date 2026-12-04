"""
A Redis cache backend which treats an unreachable Redis server as a cache miss
instead of raising. Configured with
``django_cache_url(..., tolerate_outages=True)``.
"""

import logging
import time
from functools import wraps

import redis
from django.core.cache.backends.redis import RedisCache as DjangoRedisCache
from redis.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConnectionError,
    TimeoutError,
)


def _check_redis_version(version):
    """An outage only counts once redis-py raises. A server which went away
    without closing its connections makes redis-py before 8.0 block in the
    socket read for many minutes, it had no default timeouts."""
    if int(version.split(".")[0]) < 8:
        raise ImportError(
            f"speckenv_django_cache requires redis-py 8.0 or newer, found"
            f" {version}. Install speckenv[redis]."
        )


_check_redis_version(redis.__version__)

logger = logging.getLogger("speckenv_django_cache")

# Once a call has failed, don't try again for this many seconds. Otherwise
# every cache access in a request waits for its own connect timeout while the
# server is down.
RETRY_AFTER = 5

# Until when the servers of a LOCATION are considered down. Django creates a
# cache instance per thread; shared, only one thread per process waits for a
# connect timeout when the server goes away.
_down_until = {}


def _tolerant(fallback):
    def decorator(method):
        @wraps(method)
        def wrapper(self, *args, **kwargs):
            servers = tuple(self._servers)
            if time.monotonic() < _down_until.get(servers, 0):
                return fallback(*args, **kwargs)
            try:
                return method(self, *args, **kwargs)
            except (AuthenticationError, AuthorizationError):
                # Connection errors, but a wrong configuration, not an outage
                raise
            except (ConnectionError, TimeoutError) as exc:
                _down_until[servers] = time.monotonic() + RETRY_AFTER
                logger.warning(
                    "Cache unavailable, %s() treated as a miss: %s",
                    method.__name__,
                    exc,
                )
                return fallback(*args, **kwargs)

        return wrapper

    return decorator


def _get_fallback(key, default=None, version=None):
    return default


class RedisCache(DjangoRedisCache):
    """
    Reads return the default, ``set()`` drops the value, ``add()``,
    ``touch()`` and ``has_key()`` return ``False``.

    ``delete()``, ``delete_many()``, ``incr()``, ``decr()`` and ``clear()``
    still raise: a lost invalidation would leave a stale entry behind once
    the server is back (Redis may persist its data), and a counter that
    silently stays at zero (e.g. for rate limiting) is worse than an error.
    The same applies to a ``set()`` meant to replace an outdated value;
    delete such keys instead of overwriting them.
    """

    get = _tolerant(_get_fallback)(DjangoRedisCache.get)
    get_many = _tolerant(lambda *a, **kw: {})(DjangoRedisCache.get_many)
    has_key = _tolerant(lambda *a, **kw: False)(DjangoRedisCache.has_key)
    add = _tolerant(lambda *a, **kw: False)(DjangoRedisCache.add)
    set = _tolerant(lambda *a, **kw: None)(DjangoRedisCache.set)
    set_many = _tolerant(lambda data, *a, **kw: list(data))(DjangoRedisCache.set_many)
    touch = _tolerant(lambda *a, **kw: False)(DjangoRedisCache.touch)
