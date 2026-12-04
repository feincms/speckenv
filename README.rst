========
speckenv
========

speckenv because a speck is a synonym for a dot and because Speck is awesome.

Usage
=====

Basic
~~~~~

Read the settings contained in ``./.env`` into ``os.environ``:

.. code-block:: python

    from speckenv import read_speckenv

    read_speckenv()

Note that ``read_speckenv`` uses ``os.environ.setdefault`` to set new values,
which means that if a particular key exists more than once in the file the
first value is retained, not the last.

If the file is named differently or resides in a different path, pass the
full path as first argument to ``read_speckenv``.

Read individual values:

.. code-block:: python

    from speckenv import env

    # Standard usage:
    SETTING1 = env("SETTING1")

    # Fallback if SETTING2 does not exist:
    SETTING2 = env("SETTING2", default="bla")

    # Fail hard if missing:
    SETTING3 = env("SETTING3", required=True)

    # Coerce the value before returning it (coercion is also applied to
    # default values):
    SETTING4 = env(
        "SETTING4",
        coerce=lambda value: date(*(int(part) for part in value.split("-"))),
        default="1970-01-01",
    )

The following values are evaluated as Python literals, therefore coercing
values may be useful less often than you might think::

    BOOL=True  # And False, None etc.
    NUMBER=42
    SWEET_HOME=["localhost", "127.0.0.1"]

Additional whitespace around the equals sign is supported. Empty lines and
lines starting with a ``#`` are ignored::

    THIS_IS_IGNORED
    # COMMENTED_OUT=VALUE
    THIS = WORKS

You shouldn't use comments in lines though. They sometimes work by accident but
it's a bad idea.

If a value looks like a Python type but you want to load it as a string you
have to add quote characters (``"`` or ``'``) around the value or use coercion,
e.g.

.. code-block:: python

   NUMBER_AS_STRING = env("NUMBER", coerce=str)

   # Alternatively, read the value directly from os.environ:
   NUMBER_AS_STRING = os.environ["NUMBER"]


Custom mapping instead of ``os.environ``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

It may be useful to use a mapping separate from ``os.environ``. This is
easily possible by overriding the default mapping argument:

.. code-block:: python

    from speckenv import env, read_speckenv

    mapping = {}
    read_speckenv("file_with_variables.env", mapping=mapping)
    setting1 = env("SETTING1", mapping=mapping)


Django support
==============

speckenv comes with a few utilities for configuring Django using environment
variables. These are all pure functions without any side effects and no
dependency on their environment. They are only bundled with ``speckenv``
because they are useful and because it's convenient to do so.

Many other projects exist which already do this but ``speckenv_django`` is
different in that it only covers interesting settings. Also, the implementation
doesn't add monkey patches to ``urllib.parse``.

speckenv doesn't depend on Django, if you don't want to use Django or the
``speckenv_django`` module you're not paying anything besides a few KiB on the
harddisk.

The generated settings are tested against Django 5.2 up to Django's main
branch. ``MAILERS`` require Django 6.1.


``django_cache_url``
~~~~~~~~~~~~~~~~~~~~

Covers configuring a Redis, locmem or dummy cache backend with optional
authentication credentials. ``redis://`` and ``hiredis://`` are equivalent
since recent enough versions of redis-py automatically select the hiredis
parser if it is available. Query string parameters other than ``key_prefix`` are passed on to
redis-py's connection pool; values are parsed using ``ast.literal_eval`` where
possible. Setting timeouts is a good idea, without them a request may hang for
a long time if the Redis server goes away without closing the connection:
``?socket_connect_timeout=2&socket_timeout=2&health_check_interval=30``.

With ``tolerate_outages=True`` (requires redis-py 8.0+, ``pip install
speckenv[redis]``), an unreachable Redis
server behaves like an empty cache instead of raising. Other URLs are
unaffected. Only operations whose loss causes nothing worse than a later
cache miss are tolerated:

- Reads return the default: ``get()``, ``get_many()``, ``has_key()``.
- Writes don't store anything: ``set()``, ``set_many()``, ``add()``,
  ``touch()``.
- Invalidations and counters still raise: ``delete()``, ``delete_many()``,
  ``incr()``, ``decr()``, ``clear()``. A lost deletion would leave a stale
  entry once the server is back, a lost increment a wrong counter. For the
  same reason, delete outdated keys instead of overwriting them with
  ``set()``.

Only connection errors and timeouts count as an outage; a wrong password or
missing permissions still raise. Each outage is logged as a warning (logger
``speckenv_django_cache``), and for five seconds afterwards the server isn't
tried again by any thread of the process, so a request doesn't wait for one
connect timeout per cache access. ``tolerate_outages`` is an argument instead
of part of the URL because the code using the cache has to be written for it.

An outage is only noticed when redis-py raises. A server which goes away
without closing its connections (e.g. with the node it ran on) only makes
redis-py raise after a timeout: five seconds by default, which is why
redis-py before 8.0, without default timeouts, isn't supported. Set shorter
timeouts in the URL as shown above; they bound how long the first cache access
of an outage waits before it counts as a miss.

.. code-block:: python

    from speckenv import env
    from speckenv_django import django_cache_url

    # CACHE_URL=hiredis://localhost:6379/1/?key_prefix=example_com"
    CACHES = {"default": django_cache_url(env("CACHE_URL", default="locmem://"))}
    # NOTE! locmem:// may be a bad default, but that's up to you really.

    # An unreachable Redis server behaves like an empty cache:
    CACHES = {
        "default": django_cache_url(
            env("CACHE_URL", default="locmem://"), tolerate_outages=True
        )
    }


``django_database_url``
~~~~~~~~~~~~~~~~~~~~~~~

Covers configuring a PostgreSQL, PostGIS or sqlite database engine with
authentication credentials.

.. code-block:: python

    from speckenv import env
    from speckenv_django import django_database_url

    # DATABASE_URL=postgres://localhost:5432/example_com
    # DATABASE_URL=sqlite:///db.sqlite3 (relative path)
    # DATABASE_URL=sqlite:////var/db/example.sqlite3 (absolute path)
    DATABASES = {"default": django_database_url(env("DATABASE_URL", required=True))}


``django_email_url``
~~~~~~~~~~~~~~~~~~~~

Covers configuring an email backend. Known backends are ``smtp://``,
``submission://`` (same as ``smtp://`` but with TLS and a default port of 587),
``locmem://``, ``console://`` and ``dummy:``.

The utility also supports explicitly requesting SSL (``?ssl=true``), TLS
(``?tls=true``), SMTP timeouts (``?timeout=10``), setting a
``DEFAULT_FROM_EMAIL`` address (``?_default_from_email=info@example.com``) and
setting a ``SERVER_EMAIL`` address (``?_server_email=info@example.com``). Note
that since Django uses individual variables instead of a dictionary you have to
pass the return value to ``globals().update()``.

.. code-block:: python

    from speckenv import env
    from speckenv_django import django_email_url

    # EMAIL_URL=smtp://
    if DEBUG:
        globals().update(django_email_url(env("EMAIL_URL", default="console://")))
    else:
        globals().update(django_email_url(env("EMAIL_URL", default="smtp://")))

Django 6.1 deprecated the individual ``EMAIL_*`` settings in favor of the
``MAILERS`` dictionary; use ``django_mailer_url`` below instead when you're
using Django 6.1 or better.


``django_mailer_url``
~~~~~~~~~~~~~~~~~~~~~

Returns an entry for the ``MAILERS`` dictionary introduced in Django 6.1.
Supports the same URLs as ``django_email_url``, and additionally accepts
``?ssl_keyfile=...`` and ``?ssl_certfile=...``. ``SERVER_EMAIL`` isn't a part
of a mailer's configuration, so ``_server_email`` raises a ``ValueError``.
``_default_from_email`` is passed on as a ``default_from_email`` option; Django's
own backends reject it, but custom backends may support it. Use the ``backend``
keyword argument to select such a backend, e.g.
``django_mailer_url(url, backend="email_hosts.backends.EmailHostsBackend")``.

.. code-block:: python

    from speckenv import env
    from speckenv_django import django_mailer_url

    # MAILER_URL=submission://user:password@smtp.example.com
    MAILERS = {
        "default": django_mailer_url(
            env("MAILER_URL", default="console://" if DEBUG else "smtp://")
        )
    }
    DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="webmaster@localhost")


``django_storage_url``
~~~~~~~~~~~~~~~~~~~~~~

Covers one entry of ``STORAGES``: the file system (``file:`` with a path,
relative paths resolved against ``base_dir``) or S3 and S3-compatible
services through `django-storages <https://django-storages.readthedocs.io/>`__
(``s3://ACCESS_KEY:SECRET_KEY@host/bucket/prefix/``). AWS hosts give the
region, other hosts become the ``endpoint_url``. Query string parameters
are django-storages' options, values parsed using ``ast.literal_eval`` where
possible; django-s3-storage's names (``aws_s3_bucket_auth`` and so on, used
before speckenv 7) are translated. Files of the same name aren't overwritten
unless ``?file_overwrite=True``. Uploads only send checksums where an operation requires one:
botocore 1.36 and later add a CRC32 checksum to every upload, which many
S3-compatible services refuse.

.. code-block:: python

    from speckenv_django import django_storage_url

    STORAGES = {
        "default": django_storage_url(
            env("STORAGE_URL", default="file:./media/"), base_dir=BASE_DIR
        ),
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }


Automatically substituting other Django 12factor libraries
==========================================================

speckenv ships a Python module which inserts Python modules named
``dj_database_url``, ``django_cache_url`` and ``dj_email_url`` into
``sys.modules`` (if they do not exist already) which contain basic functions
calling the functions mentioned above. This module is almost guaranteed to NOT
work in an arbitrary environment but it may be useful as a quick solution if
you do want to change the settings module as little as possible when upgrading
your code to Django 4.0 and are already using speckenv. To use it you should
insert the following line at the top of your settings module:

.. code-block:: python

    import speckenv_django_patch  # noqa: isort:skip

    import dj_database_url, django_cache_url, dj_email_url
    DATABASES = dj_database_url.config()
    CACHES = django_cache_url.config()
    globals().update(dj_email_url.config())

You should check the module's code to view defaults; they are adopted from the
libraries which are being substituted, but when you're in doubt better check
twice.
