from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import BinaryIO, Protocol
from urllib.parse import urlsplit
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.views.decorators.debug import sensitive_variables


class StorageUnavailable(Exception):
    def __init__(self):
        super().__init__("Файловое хранилище недоступно. Попробуйте позже.")


class ObjectNotFound(Exception):
    pass


class IFileStorage(Protocol):
    def put(self, key: str, stream: BinaryIO) -> None:
        """Сохранить содержимое потока с поддержкой seek() и tell()."""

    def get(self, key: str) -> AbstractContextManager[BinaryIO]: ...

    def delete(self, key: str) -> None: ...

    def list(self, prefix: str = "") -> Iterator[str]: ...

    def older_than(self, cutoff) -> Iterator[list[str]]: ...


def new_file_key() -> str:
    return uuid4().hex


@contextmanager
def translate_s3_errors(*, reading=False):
    try:
        yield
    except ClientError as error:
        if reading and error.response.get("Error", {}).get("Code") in {"NoSuchKey", "NotFound", "404"}:
            raise ObjectNotFound("Файл не найден.") from error
        raise StorageUnavailable() from error
    except BotoCoreError as error:
        raise StorageUnavailable() from error


class S3Storage:
    def __init__(self, client, bucket: str):
        self._client = client
        self._bucket = bucket

    def put(self, key: str, stream: BinaryIO) -> None:
        with translate_s3_errors():
            self._client.put_object(Bucket=self._bucket, Key=key, Body=stream)

    @contextmanager
    def get(self, key: str):
        with translate_s3_errors(reading=True):
            body = self._client.get_object(Bucket=self._bucket, Key=key)["Body"]
            try:
                yield body
            finally:
                body.close()

    def delete(self, key: str) -> None:
        with translate_s3_errors():
            self._client.delete_object(Bucket=self._bucket, Key=key)

    def list(self, prefix: str = "") -> Iterator[str]:
        with translate_s3_errors():
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
                for item in page.get("Contents", []):
                    yield item["Key"]

    def older_than(self, cutoff):
        with translate_s3_errors():
            pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket)
            for page in pages:
                yield [item["Key"] for item in page.get("Contents", []) if item["LastModified"] < cutoff]


@sensitive_variables()
def storage_from_environment() -> IFileStorage:
    values = [os.environ.get(name) for name in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET")]
    if not all(values):
        raise StorageUnavailable()
    endpoint, access_key, secret_key, bucket = values
    try:
        address = urlsplit(endpoint)
        if address.scheme not in {"http", "https"} or not address.hostname or address.username is not None:
            raise StorageUnavailable()
        address.port
    except ValueError as error:
        raise StorageUnavailable() from error
    with translate_s3_errors():
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=2,
                read_timeout=4,
                retries={"total_max_attempts": 1},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
    return S3Storage(client, bucket)
