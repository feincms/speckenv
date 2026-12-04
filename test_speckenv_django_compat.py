"""
Feeds the output of speckenv_django into an actual Django installation. Skipped
when Django isn't installed, use e.g. ``tox -e py313-dj61`` to run the tests.
"""

import os
import shutil
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from types import ModuleType
from unittest import TestCase, mock, skipUnless

from speckenv_django import (
    django_cache_url,
    django_database_url,
    django_email_url,
    django_mailer_url,
    django_storage_url,
)


try:
    import django
except ImportError:  # pragma: no cover
    django = None

VERSION = django.VERSION if django else (0,)
HAS_POSTGRES = bool(find_spec("psycopg"))
HAS_REDIS = bool(find_spec("redis"))
SETTINGS_MODULE = "speckenv_django_compat_settings"

TMP_DIR = Path(tempfile.mkdtemp())


def setUpModule():
    if not django:
        return

    settings = ModuleType(SETTINGS_MODULE)
    settings.SECRET_KEY = "secret"
    settings.USE_TZ = True
    settings.INSTALLED_APPS = []
    settings.DATABASES = {
        "default": django_database_url("sqlite://:memory:"),
        "absolute": django_database_url(f"sqlite:///{TMP_DIR}/db.sqlite3"),
        "postgres": django_database_url(
            "postgres://us%40er:pa%23ss@db.example.com:6543/example?conn_max_age=60"
        ),
    }
    settings.CACHES = {
        "default": django_cache_url("locmem://speckenv"),
        "dummy": django_cache_url("dummy://"),
        "redis": django_cache_url(
            "redis://user:pass@10.0.0.1:6379,10.0.0.2:6380/2"
            "?key_prefix=example&socket_timeout=2&health_check_interval=30"
        ),
        # Nothing listens on port 1
        "tolerant": django_cache_url(
            "redis://127.0.0.1:1/?socket_connect_timeout=1",
            tolerate_outages=True,
        ),
    }

    if VERSION >= (6, 1):
        # The EMAIL_* settings are deprecated
        settings.MAILERS = {
            "default": django_mailer_url(
                "submission://us%40er:pa%23ss@smtp.example.com?timeout=5"
            ),
            "ssl": django_mailer_url(
                "smtp://smtp.example.com:465?ssl&ssl_certfile=/etc/cert.pem"
            ),
            "console": django_mailer_url("console://"),
            "locmem": django_mailer_url("locmem://"),
        }
    else:
        for key, value in django_email_url(
            "submission://us%40er:pa%23ss@smtp.example.com"
            "?timeout=5&_default_from_email=from@example.com"
        ).items():
            setattr(settings, key, value)

    settings.STORAGES = {
        "default": django_storage_url("file:media/", base_dir=TMP_DIR),
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }

    sys.modules[SETTINGS_MODULE] = settings
    os.environ["DJANGO_SETTINGS_MODULE"] = SETTINGS_MODULE
    django.setup()


def tearDownModule():
    if django:
        from django.db import connections

        connections.close_all()
    shutil.rmtree(TMP_DIR, ignore_errors=True)


@skipUnless(django, "Django isn't installed")
class DatabaseTest(TestCase):
    def test_sqlite(self):
        from django.db import connections

        for alias in ["default", "absolute"]:
            with self.subTest(alias=alias), connections[alias].cursor() as cursor:
                cursor.execute("SELECT 1")
                self.assertEqual(cursor.fetchone(), (1,))

        self.assertTrue((TMP_DIR / "db.sqlite3").exists())

    @skipUnless(HAS_POSTGRES, "psycopg isn't installed")
    def test_postgres(self):
        from django.db import connections

        connection = connections["postgres"]
        params = connection.get_connection_params()
        # Django < 4.2 uses "database"
        self.assertEqual(params.get("dbname", params.get("database")), "example")
        self.assertEqual(params["user"], "us@er")
        self.assertEqual(params["password"], "pa#ss")
        self.assertEqual(params["host"], "db.example.com")
        self.assertEqual(params["port"], "6543")
        self.assertEqual(connection.settings_dict["CONN_MAX_AGE"], 60)


@skipUnless(django, "Django isn't installed")
class CacheTest(TestCase):
    def test_locmem(self):
        from django.core.cache import caches

        cache = caches["default"]
        cache.set("key", "value")
        self.assertEqual(cache.get("key"), "value")

        cache = caches["dummy"]
        cache.set("key", "value")
        self.assertIsNone(cache.get("key"))

    @skipUnless(HAS_REDIS, "redis isn't installed")
    def test_redis(self):
        from django.core.cache import caches

        cache = caches["redis"]
        self.assertEqual(
            cache._servers,
            ["redis://user:pass@10.0.0.1:6379", "redis://user:pass@10.0.0.2:6380"],
        )
        self.assertEqual(cache.make_key("key"), "example:1:key")

        # Instantiating a connection validates the options without connecting
        for write in [True, False]:
            pool = cache._cache._get_connection_pool(write=write)
            connection = pool.make_connection()
            self.assertEqual(int(connection.db), 2)
            self.assertEqual(connection.username, "user")
            self.assertEqual(connection.password, "pass")
            self.assertEqual(connection.socket_timeout, 2)
            self.assertEqual(connection.health_check_interval, 30)

    @skipUnless(HAS_REDIS, "redis isn't installed")
    def test_redis_version(self):
        import speckenv_django_cache

        speckenv_django_cache._check_redis_version("8.0.0")
        speckenv_django_cache._check_redis_version("8.2.1b1")
        with self.assertRaisesRegex(ImportError, "redis-py 8.0 or newer"):
            speckenv_django_cache._check_redis_version("7.4.0")

    @skipUnless(HAS_REDIS, "redis isn't installed")
    def test_redis_tolerate_outages(self):
        from django.core.cache import caches
        from redis.exceptions import AuthenticationError, ConnectionError

        import speckenv_django_cache

        # Shared by the whole process, don't leak into other tests
        self.addCleanup(speckenv_django_cache._down_until.clear)
        # Only the module's clock, redis-py's timeouts keep the real one
        patcher = mock.patch.object(speckenv_django_cache, "time")
        clock = patcher.start()
        self.addCleanup(patcher.stop)
        clock.monotonic.return_value = 1000.0

        cache = caches["tolerant"]
        self.assertIsInstance(cache, speckenv_django_cache.RedisCache)
        with self.assertLogs("speckenv_django_cache", "WARNING"):
            self.assertEqual(cache.get("key", "default"), "default")
        # Within RETRY_AFTER, without trying (and logging) again
        with self.assertNoLogs("speckenv_django_cache"):
            self.assertIsNone(cache.get("key"))
            self.assertEqual(cache.get_many(["a", "b"]), {})
            self.assertFalse(cache.has_key("key"))
            self.assertFalse(cache.add("key", 1))
            self.assertIsNone(cache.set("key", 1))
            self.assertEqual(cache.set_many({"a": 1, "b": 2}), ["a", "b"])
            self.assertFalse(cache.touch("key"))
            self.assertEqual(cache.get_or_set("key", 42), 42)
        for method, args in [
            (cache.delete, ["key"]),
            (cache.delete_many, [["a", "b"]]),
            (cache.incr, ["key"]),
        ]:
            with (
                self.subTest(method=method.__name__),
                self.assertRaises(ConnectionError),
            ):
                method(*args)

        # Shared with the other threads' instances, not with other servers
        with self.assertNoLogs("speckenv_django_cache"):
            self.assertIsNone(caches.create_connection("tolerant").get("key"))
        other = speckenv_django_cache.RedisCache(
            "redis://127.0.0.1:2", {"OPTIONS": {"socket_connect_timeout": 1}}
        )
        with self.assertLogs("speckenv_django_cache", "WARNING"):
            self.assertIsNone(other.get("key"))

        # Not tried again until RETRY_AFTER has passed
        retry_at = 1000.0 + speckenv_django_cache.RETRY_AFTER
        clock.monotonic.return_value = retry_at - 0.1
        with self.assertNoLogs("speckenv_django_cache"):
            self.assertIsNone(cache.get("key"))
        clock.monotonic.return_value = retry_at
        with self.assertLogs("speckenv_django_cache", "WARNING"):
            self.assertFalse(cache.add("key", 1))

        # A wrong password isn't an outage
        clock.monotonic.return_value = retry_at + speckenv_django_cache.RETRY_AFTER
        with (
            mock.patch.object(
                cache._cache, "get", side_effect=AuthenticationError("Wrong")
            ),
            self.assertRaises(AuthenticationError),
        ):
            cache.get("key")


@skipUnless(django, "Django isn't installed")
@skipUnless(VERSION < (6, 1), "The EMAIL_* settings are deprecated")
class EmailTest(TestCase):
    def test_email(self):
        from django.conf import settings
        from django.core.mail import get_connection
        from django.core.mail.backends.smtp import EmailBackend

        backend = get_connection()
        self.assertIsInstance(backend, EmailBackend)
        self.assertEqual(backend.host, "smtp.example.com")
        self.assertEqual(backend.port, 587)
        self.assertEqual(backend.username, "us@er")
        self.assertEqual(backend.password, "pa#ss")
        self.assertTrue(backend.use_tls)
        self.assertFalse(backend.use_ssl)
        self.assertEqual(backend.timeout, 5)
        self.assertEqual(settings.DEFAULT_FROM_EMAIL, "from@example.com")


@skipUnless(django, "Django isn't installed")
@skipUnless(VERSION >= (6, 1), "MAILERS requires Django 6.1")
class MailerTest(TestCase):
    def test_smtp(self):
        from django.core.mail import mailers
        from django.core.mail.backends.smtp import EmailBackend

        mailer = mailers["default"]
        self.assertIsInstance(mailer, EmailBackend)
        self.assertEqual(mailer.host, "smtp.example.com")
        self.assertEqual(mailer.port, 587)
        self.assertEqual(mailer.username, "us@er")
        self.assertEqual(mailer.password, "pa#ss")
        self.assertTrue(mailer.use_tls)
        self.assertFalse(mailer.use_ssl)
        self.assertEqual(mailer.timeout, 5)

        mailer = mailers["ssl"]
        self.assertEqual(mailer.port, 465)
        self.assertTrue(mailer.use_ssl)
        self.assertFalse(mailer.use_tls)
        self.assertEqual(mailer.ssl_certfile, "/etc/cert.pem")

    def test_optionless(self):
        from django.core.mail import mailers
        from django.core.mail.backends import console, locmem

        self.assertIsInstance(mailers["console"], console.EmailBackend)
        self.assertIsInstance(mailers["locmem"], locmem.EmailBackend)


@skipUnless(django, "Django isn't installed")
class StorageTest(TestCase):
    def test_file(self):
        from django.core.files.base import ContentFile
        from django.core.files.storage import FileSystemStorage, storages

        storage = storages["default"]
        self.assertIsInstance(storage, FileSystemStorage)
        self.assertEqual(Path(storage.location), TMP_DIR / "media")

        name = storage.save("hello.txt", ContentFile(b"Hello"))
        self.assertEqual((TMP_DIR / "media" / name).read_bytes(), b"Hello")

    @skipUnless(find_spec("storages"), "django-storages isn't installed")
    def test_s3(self):
        """django-storages accepts the options; an upload goes out without
        the checksum S3-compatible services refuse (stopped before it's
        sent)"""
        from django.core.files.base import ContentFile
        from storages.backends.s3 import S3Storage

        storage = S3Storage(
            **django_storage_url(
                "s3://key:secret@objects.example.org/bucket/media/"
                # Overwriting: saving doesn't ask the bucket first
                "?querystring_expire=600&file_overwrite=True"
            )["OPTIONS"]
        )
        self.assertEqual(storage.location, "media")
        self.assertEqual(storage.querystring_expire, 600)
        client = storage.connection.meta.client
        sent = []

        class StoppedError(Exception):
            pass

        def capture(request, **kwargs):
            sent.append({k.lower(): v for k, v in request.headers.items()})
            raise StoppedError

        client.meta.events.register("before-send.s3.PutObject", capture)
        with self.assertRaises(StoppedError):
            storage.save("hello.txt", ContentFile(b"Hello"))
        self.assertTrue(sent)
        self.assertFalse([h for h in sent[0] if h.startswith("x-amz-checksum-")])
        self.assertNotIn("x-amz-sdk-checksum-algorithm", sent[0])
