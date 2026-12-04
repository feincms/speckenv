import ast
from pathlib import Path
from urllib import parse


__all__ = [
    "django_cache_url",
    "django_database_url",
    "django_email_url",
    "django_mailer_url",
    "django_storage_url",
]


INTERESTING_DATABASE_BACKENDS = {
    "postgres": "django.db.backends.postgresql",
    "postgis": "django.contrib.gis.db.backends.postgis",
    "sqlite": "django.db.backends.sqlite3",
    # Not really but I'm feeling generous:
    "mysql": "django.db.backends.mysql",
}


def _unquote(value):
    return parse.unquote(value) if value else value


def django_database_url(s, /):
    url = parse.urlparse(s)
    qs = dict(parse.parse_qsl(url.query))

    if url.scheme == "sqlite":
        # sqlite:///relative.db, sqlite:////absolute.db, sqlite://:memory:
        config = {
            "ENGINE": INTERESTING_DATABASE_BACKENDS[url.scheme],
            "NAME": _unquote(url.path[1:]) or ":memory:",
            "USER": "",
            "PASSWORD": "",
            "HOST": "",
            "PORT": "",
        }
    else:
        config = {
            "ENGINE": INTERESTING_DATABASE_BACKENDS[url.scheme],
            "NAME": _unquote(url.path.strip("/")),
            "USER": _unquote(url.username or ""),
            "PASSWORD": _unquote(url.password or ""),
            "HOST": _unquote(url.hostname or ""),
            "PORT": str(url.port) if url.port else "",
        }

    if conn_max_age := qs.get("conn_max_age"):
        config["CONN_MAX_AGE"] = int(conn_max_age)

    return config


def _redis_cache_url(url, qs):
    # Everything except key_prefix is passed on to redis-py's connection pool,
    # e.g. socket_timeout=2&health_check_interval=30&socket_keepalive=True
    options = {
        key: _try_eval(value) for key, value in qs.items() if key != "key_prefix"
    }
    if db := url.path.strip("/"):
        options["db"] = db

    # Credentials apply to all replicas
    userinfo, _, hosts = url.netloc.rpartition("@")
    userinfo = f"{userinfo}@" if userinfo else ""
    locations = [f"redis://{userinfo}{host}" for host in hosts.split(",")]

    return {
        # No need to set hiredis; redis-py automatically selects hiredis
        # if it's available
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": locations[0] if len(locations) == 1 else locations,
        "KEY_PREFIX": qs.get("key_prefix", ""),
        "OPTIONS": options,
    }


def _locmem_cache_url(url, qs):
    return {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": url.netloc,
        "KEY_PREFIX": qs.get("key_prefix", ""),
    }


INTERESTING_CACHE_BACKENDS = {
    "redis": _redis_cache_url,
    "hiredis": _redis_cache_url,
    "locmem": _locmem_cache_url,
    "dummy": lambda *a: {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
}


def django_cache_url(s, /, *, tolerate_outages=False):
    url = parse.urlparse(s)
    qs = dict(parse.parse_qsl(url.query))
    config = INTERESTING_CACHE_BACKENDS[url.scheme](url, qs)
    # The other backends don't have connection errors
    if tolerate_outages and url.scheme in {"redis", "hiredis"}:
        config["BACKEND"] = "speckenv_django_cache.RedisCache"
    return config


INTERESTING_MAIL_BACKENDS = {
    "smtp": "django.core.mail.backends.smtp.EmailBackend",
    "submission": "django.core.mail.backends.smtp.EmailBackend",
    "locmem": "django.core.mail.backends.locmem.EmailBackend",
    "console": "django.core.mail.backends.console.EmailBackend",
    "dummy": "django.core.mail.backends.dummy.EmailBackend",
}


def _smtp_options(url, qs):
    options = {
        "host": url.hostname,
        "port": url.port,
        "username": _unquote(url.username or ""),
        "password": _unquote(url.password or ""),
        "use_tls": False,
        "use_ssl": False,
        "timeout": None,
    }

    if url.scheme == "smtp":
        options["host"] = url.hostname or "localhost"
        options["port"] = url.port or 25
    if url.scheme == "submission":
        options["use_tls"] = True
        options["port"] = url.port or 587
    if "ssl" in qs:
        options["use_ssl"] = True
        options["use_tls"] = False
    if "tls" in qs:
        options["use_ssl"] = False
        options["use_tls"] = True
    if timeout := qs.get("timeout"):
        options["timeout"] = int(timeout)
    return options


def django_email_url(s, /):
    url = parse.urlparse(s)
    qs = dict(parse.parse_qsl(url.query, keep_blank_values=True))
    options = _smtp_options(url, qs)

    config = {
        "EMAIL_BACKEND": INTERESTING_MAIL_BACKENDS[url.scheme],
        "EMAIL_HOST_USER": options["username"],
        "EMAIL_HOST_PASSWORD": options["password"],
        "EMAIL_HOST": options["host"],
        "EMAIL_PORT": options["port"],
        "EMAIL_TIMEOUT": options["timeout"],
        "EMAIL_USE_SSL": options["use_ssl"],
        "EMAIL_USE_TLS": options["use_tls"],
    }

    if email := qs.get("_default_from_email"):
        config["DEFAULT_FROM_EMAIL"] = email
    if email := qs.get("_server_email"):
        config["SERVER_EMAIL"] = email
    return config


def _smtp_mailer_url(url, qs):
    options = _smtp_options(url, qs)
    for key in ("ssl_keyfile", "ssl_certfile"):
        if value := qs.get(key):
            options[key] = value
    return {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": options,
    }


def _optionless_mailer_url(backend):
    return lambda url, qs: {"BACKEND": backend, "OPTIONS": {}}


INTERESTING_MAILER_BACKENDS = {
    "smtp": _smtp_mailer_url,
    "submission": _smtp_mailer_url,
    "locmem": _optionless_mailer_url("django.core.mail.backends.locmem.EmailBackend"),
    "console": _optionless_mailer_url("django.core.mail.backends.console.EmailBackend"),
    "dummy": _optionless_mailer_url("django.core.mail.backends.dummy.EmailBackend"),
}


def django_mailer_url(s, /, *, backend=None):
    url = parse.urlparse(s)
    qs = dict(parse.parse_qsl(url.query, keep_blank_values=True))

    if "_server_email" in qs:
        raise ValueError(
            "_server_email cannot be part of a MAILERS entry,"
            " set SERVER_EMAIL separately."
        )

    config = INTERESTING_MAILER_BACKENDS[url.scheme](url, qs)
    # Only supported by custom backends, Django rejects it otherwise
    if email := qs.get("_default_from_email"):
        config["OPTIONS"]["default_from_email"] = email
    if backend:
        config["BACKEND"] = backend
    return config


def _file_storage_url(url, qs, *, base_dir):
    return {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": base_dir / _unquote(url.path), "base_url": None} | qs,
    }


def _s3_bucket_name_location_from_path(path):
    path = _unquote(path.strip("/")).split("/")
    return {
        "bucket_name": path[0],
        "location": "/".join(path[1:]),
    }


def _try_eval(value):
    try:
        return ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return value


def _s3_client_config(**kwargs):
    """Checksums only where an operation requires one: botocore 1.36 and
    later add a CRC32 checksum to every upload, sent chunked, and
    S3-compatible services which don't know it refuse uploads"""
    # Only for S3 URLs: speckenv doesn't depend on botocore
    from botocore.config import Config  # noqa: PLC0415

    return Config(
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        **kwargs,
    )


# django-s3-storage's options (speckenv 6) with a plain counterpart in
# django-storages; the others are translated in _s3_compat()
_S3_RENAMED = {
    "aws_region": "region_name",
    "aws_access_key_id": "access_key",
    "aws_secret_access_key": "secret_key",
    "aws_session_token": "session_token",
    "aws_s3_bucket_name": "bucket_name",
    "aws_s3_key_prefix": "location",
    "aws_s3_endpoint_url": "endpoint_url",
    "aws_s3_gzip": "gzip",
    "aws_s3_signature_version": "signature_version",
    "aws_s3_addressing_style": "addressing_style",
    "aws_s3_file_overwrite": "file_overwrite",
    "aws_s3_use_threads": "use_threads",
}
_S3_CONFIG = {
    "aws_s3_connect_timeout": "connect_timeout",
    "aws_s3_max_pool_connections": "max_pool_connections",
}
_S3_COMBINED = {
    "aws_s3_bucket_auth",
    "aws_s3_max_age_seconds",
    "aws_s3_public_url",
    "aws_s3_reduced_redundancy",
    "aws_s3_encrypt_key",
    "aws_s3_kms_encryption_key_id",
}


def _s3_compat(qs):
    """django-s3-storage's options as django-storages' and the client's
    config; those without a counterpart raise a ``ValueError``"""
    unknown = sorted(
        key
        for key in qs
        if key.startswith("aws_")
        and key not in _S3_RENAMED.keys() | _S3_CONFIG.keys() | _S3_COMBINED
    )
    if unknown:
        raise ValueError(
            f"S3 storage URLs configure django-storages since speckenv 7, these"
            f" django-s3-storage options have no counterpart: {unknown}"
        )
    options, config, parameters = {}, {}, {}
    for key, value in qs.items():
        if key in _S3_RENAMED:
            options[_S3_RENAMED[key]] = value
        elif key in _S3_CONFIG:
            config[_S3_CONFIG[key]] = value
    public = qs.get("aws_s3_bucket_auth") is False
    if "aws_s3_bucket_auth" in qs:
        # Private: presigned URLs; public: plain URLs and a public ACL
        options["querystring_auth"] = not public
        if public:
            options["default_acl"] = "public-read"
    if "aws_s3_max_age_seconds" in qs:
        # The presigned URLs' expiry and the files' Cache-Control
        seconds = qs["aws_s3_max_age_seconds"]
        options["querystring_expire"] = seconds
        privacy = "public" if public else "private"
        parameters["CacheControl"] = f"{privacy}, max-age={seconds}"
    if url := qs.get("aws_s3_public_url"):
        public_url = parse.urlparse(url)
        options["custom_domain"] = (public_url.netloc + public_url.path).rstrip("/")
        options["url_protocol"] = f"{public_url.scheme or 'https'}:"
    if qs.get("aws_s3_reduced_redundancy"):
        parameters["StorageClass"] = "REDUCED_REDUNDANCY"
    if key := qs.get("aws_s3_encrypt_key"):
        parameters["ServerSideEncryption"] = key if isinstance(key, str) else "AES256"
    if key_id := qs.get("aws_s3_kms_encryption_key_id"):
        parameters["ServerSideEncryption"] = "aws:kms"
        parameters["SSEKMSKeyId"] = key_id
    if parameters:
        options["object_parameters"] = parameters
    return options, config


def _s3_storage_url(url, qs, *, base_dir):
    qs = {key: _try_eval(value) for key, value in qs.items()}
    compat, config = _s3_compat(qs)
    parts = _unquote(url.netloc).rsplit("@", 1)[-1].split(".")
    options = {
        "access_key": _unquote(url.username or ""),
        "secret_key": _unquote(url.password or ""),
        "location": _unquote(url.path.strip("/")),
        # As with django-s3-storage (speckenv 6); django-storages' default
        # overwrites files of the same name
        "file_overwrite": False,
    }
    if parts[-2:] == ["amazonaws", "com"]:
        options["region_name"] = parts[-3]
        if parts[0] == "s3":
            options |= _s3_bucket_name_location_from_path(url.path)
        else:
            options["bucket_name"] = ".".join(parts[:-4])
    else:
        # Assume another S3 service
        options["endpoint_url"] = "https://" + ".".join(parts)
        options |= _s3_bucket_name_location_from_path(url.path)

    options |= compat | {
        key: value for key, value in qs.items() if not key.startswith("aws_")
    }
    # django-storages ignores these options when it gets a client config;
    # SigV4 as with django-s3-storage (speckenv 6), botocore presigns with
    # SigV2 otherwise
    config["signature_version"] = options.pop("signature_version", "s3v4")
    if style := options.pop("addressing_style", None):
        config["s3"] = {"addressing_style": style}
    if proxies := options.pop("proxies", None):
        config["proxies"] = proxies
    return {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": options | {"client_config": _s3_client_config(**config)},
    }


INTERESTING_STORAGE_BACKENDS = {
    "file": _file_storage_url,
    "s3": _s3_storage_url,
}


def django_storage_url(s, /, base_dir=None):
    if base_dir is None:
        base_dir = Path.cwd().resolve()
    url = parse.urlparse(s)
    qs = dict(parse.parse_qsl(url.query))
    return INTERESTING_STORAGE_BACKENDS[url.scheme](url, qs, base_dir=base_dir)
