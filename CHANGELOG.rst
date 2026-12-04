==========
Change log
==========

Next version
~~~~~~~~~~~~

8.1 (2026-12-04)
~~~~~~~~~~~~~~~~

- ``tolerate_outages`` requires redis-py 8.0 or newer, available as the
  ``speckenv[redis]`` extra. It relies on socket timeouts to notice a server
  which went away without closing its connections, and redis-py before 8.0
  has no default timeouts.

8.0 (2026-12-04)
~~~~~~~~~~~~~~~~

- Added ``django_cache_url(..., tolerate_outages=True)``: Redis caches use the
  ``speckenv_django_cache.RedisCache`` backend which treats an unreachable
  server as an empty cache instead of raising, except for deletions and
  counters.
- Stopped testing against Django 3.2, 4.0 and 4.2, which aren't supported
  anymore; the generated settings are tested against Django 5.2 and newer.

7.1 (2026-11-26)
~~~~~~~~~~~~~~~~

- Fixed S3 storage URLs presigning with SigV2: django-storages ignores
  ``signature_version``, ``addressing_style`` and ``proxies`` when it gets a
  client config, so they are passed in the client config now. The signature
  version defaults to ``s3v4``, as with django-s3-storage (speckenv 6).

7.0 (2026-11-22)
~~~~~~~~~~~~~~~~

- **Backwards incompatible** (a major version): S3 storage URLs configure
  `django-storages <https://django-storages.readthedocs.io/>`__'s
  ``storages.backends.s3.S3Storage`` instead of django-s3-storage, with
  django-storages' option names (``access_key``, ``secret_key``,
  ``bucket_name``, ``location``, ``endpoint_url``, ``region_name``, and
  its names in the query string). django-s3-storage's names (``aws_...``)
  in the query string keep working, translated (``aws_s3_bucket_auth=False``
  is ``querystring_auth=False`` with a ``public-read`` ACL,
  ``aws_s3_max_age_seconds`` the presigned URLs' expiry and the
  ``Cache-Control``, …); those without a counterpart (``aws_s3_metadata``,
  the content disposition and language) raise a ``ValueError``. Files of the
  same name aren't overwritten (``file_overwrite=False``), as before.
- S3 uploads only send checksums where an operation requires one
  (``request_checksum_calculation="when_required"``): botocore 1.36 and
  later add a CRC32 checksum to every upload, sent chunked, which many
  S3-compatible services refuse with ``InvalidArgument``.
- Documented ``django_storage_url`` in the README.
- Dropped support for Python 3.9.

6.5 (2026-10-26)
~~~~~~~~~~~~~~~~

- Fixed absolute paths in sqlite database URLs: ``sqlite:////var/db.sqlite3``
  is absolute, ``sqlite:///db.sqlite3`` relative. Also added support for
  in-memory databases using ``sqlite://:memory:``.
- Applied credentials of Redis cache URLs to all replicas, not just the first.
- Allowed ``?ssl`` and ``?tls`` without a value in email and mailer URLs;
  they were silently ignored before.
- Added tests which load the generated settings into Django 3.2 up to
  Django's main branch.

6.4 (2026-10-21)
~~~~~~~~~~~~~~~~

- Passed query string parameters of Redis cache URLs (except ``key_prefix``)
  on to redis-py's connection pool as ``OPTIONS``, e.g. ``socket_timeout``,
  ``socket_connect_timeout`` and ``health_check_interval``.
- Added Python 3.15.


6.3 (2026-10-01)
~~~~~~~~~~~~~~~~

- Added Python 3.13, 3.14 to the CI.
- Added ``django_mailer_url`` for configuring entries of the ``MAILERS``
  setting introduced in Django 6.1.
- Updated the pre-commit hooks.


6.2 (2024-02-01)
~~~~~~~~~~~~~~~~

- Implemented a way to specify relative folders when using ``file:`` URLs with
  ``django_storage_url``.
- Added Python 3.12 to the CI.
- Added support for replicas to ``django_cache_url``.


6.1 (2023-11-09)
~~~~~~~~~~~~~~~~

- Made the storage URL parsing more flexible and handle more cases.


6.0 (2023-11-08)
~~~~~~~~~~~~~~~~

- Switched from black to the ruff formatter.
- Updated the pre-commit hooks.
- Added an experimental ``django_storage_url`` utility to ``speckenv_django``
  which allows configuring the bundled file system storage and also a storage
  using `django-s3-storage <https://github.com/etianen/django-s3-storage/>`__'s
  `S3Storage` backend.
- Dropped support for Python 3.8.


5.0 (2023-08-15)
~~~~~~~~~~~~~~~~

- **Backwards incompatible for edge cases:** Changed the ``.env`` file parser
  to NOT strip quotes from keys and values. This fixes the probably unexpected
  behavior where ``VALUE="42"`` produced an integer instead of a string. This
  only affects you if e.g. you added a quoted value to an ``.env`` file where
  you didn't want a string but the interpreted value. (E.g. ``COUNT="3"``).
  Just remove the quotes and you'll be good.
- Added Python 3.11 to the matrix.
- Upgraded to hatchling and ruff.


`4.0`_ (2022-08-18)
~~~~~~~~~~~~~~~~~~~

.. _4.0: https://github.com/feincms/speckenv/compare/3.4...4.0

- Allowed warning on missing required keys.
- Changed the code to use ``sys.exit`` with a custom message when encountering
  missing required keys instead of re-raising the exception. You should not use
  ``required=True`` with values which aren't really required (use a sentinel
  value as a default instead for this uncommon use case).


`3.4`_ (2022-08-18)
~~~~~~~~~~~~~~~~~~~

.. _3.4: https://github.com/feincms/speckenv/compare/3.3...3.4

- Added a ``speckenv_django_patch`` module to add bad knock offs of a few
  12factor apps to ``sys.modules``.
- Changed the exception type to ``KeyError`` when a required environment
  variable is missing.
- Allowed passing a warning message which is shown to the user to the ``env()``
  function, not just ``True``.


`3.3`_ (2022-03-19)
~~~~~~~~~~~~~~~~~~~

.. _3.3: https://github.com/feincms/speckenv/compare/3.2...3.3

- Added ``django_email_url`` to the module's ``__all__`` list.
- Documented the methods of the ``speckenv_django`` module.
- Added support for the ``_server_email`` query parameter for email URLs.


`3.2`_ (2022-02-07)
~~~~~~~~~~~~~~~~~~~

.. _3.2: https://github.com/feincms/speckenv/compare/3.1...3.2

- Added support for ``dummy://`` cache URLs.
- Added support for parsing email URLs.


`3.1`_ (2022-02-07)
~~~~~~~~~~~~~~~~~~~

.. _3.1: https://github.com/feincms/speckenv/compare/3.0...3.1

- Added more tests to ``speckenv_django``.
- Introduced ``pre-commit`` to format all the things.
- Added support for ``locmem://`` cache URLs.


`3.0`_ (2022-02-05)
~~~~~~~~~~~~~~~~~~~

.. _3.0: https://github.com/feincms/speckenv/compare/2.0...3.0

- Added type hints.
- Raised the minimum Python version to 3.8.
- Added a ``speckenv_django`` module containing basic and extremely opinionated
  and limited utilities to parse database and cache DSNs into configuration
  dictionaries usable by Django.


`2.0`_ (2021-11-05)
~~~~~~~~~~~~~~~~~~~

.. _2.0: https://github.com/feincms/speckenv/compare/1.4...2.0

- Renamed the main branch to main.
- Switched from Travis CI to GitHub actions.
- Raised the minimum Python version to 3.6. Added 3.10.
- Made all but the first argument to ``env`` (and ``read_speckenv``)
  keyword-only.
- Converted the package to use a declarative setup.


`1.4`_ (2020-09-01)
~~~~~~~~~~~~~~~~~~~

.. _1.4: https://github.com/feincms/speckenv/compare/1.3...1.4

- Raised code coverage to 100%.
- Removed an usage of ``repr()`` to avoid differences between Python 2
  and 3.
- Verified support for Python 3.7, 3.8 and 3.9.


`1.3`_ (2018-10-10)
~~~~~~~~~~~~~~~~~~~

.. _1.3: https://github.com/feincms/speckenv/compare/1.2...1.3

- Reformat the code using black.
- Added a ``warn`` parameter to ``env`` which causes warnings to be
  emitted when a variable isn't set in the environment.


`1.2`_ (2018-04-07)
~~~~~~~~~~~~~~~~~~~

.. _1.2: https://github.com/feincms/speckenv/compare/1.1...1.2

- Added the ``coerce`` parameter to ``env`` to allow coercion of values.


`1.1`_ (2017-07-17)
~~~~~~~~~~~~~~~~~~~

.. _1.1: https://github.com/feincms/speckenv/compare/1.0...1.1

- Added a testsuite and configuration for running the tests on Travis
  CI.
- Added the possibility to override the environment dictionary used (may
  be useful if ``os.environ`` should not be modified)


`1.0`_ (2016-11-24)
~~~~~~~~~~~~~~~~~~~

.. _1.0: https://github.com/feincms/speckenv/commit/98bba642766c

- Initial release!
