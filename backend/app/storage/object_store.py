"""S3-compatible Neon Object Storage client (path-style addressing, SigV4)."""

from __future__ import annotations

import asyncio
from typing import Any

import boto3
from botocore.config import Config

from app.config import Settings


class NeonObjectStore:
    """Thin async wrapper around boto3 S3 for Neon Object Storage."""

    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.neon_s3_bucket.strip()
        self.endpoint_url = settings.aws_endpoint_url_s3.strip()
        self.region = settings.aws_region.strip() or "us-east-2"
        self.enabled = settings.object_storage_enabled
        self._client: Any | None = None

        if self.enabled:
            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                region_name=self.region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
                config=Config(
                    s3={"addressing_style": "path"},
                    signature_version="s3v4",
                ),
            )

    def _require_client(self) -> Any:
        if not self.enabled or self._client is None:
            raise RuntimeError("Neon Object Storage is not configured.")
        return self._client

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload raw bytes to the configured Neon bucket and return the object key."""
        client = self._require_client()

        def _put() -> None:
            client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )

        await asyncio.to_thread(_put)
        return key

    async def download_bytes(self, key: str) -> bytes:
        """Download and return object bytes from the configured Neon bucket."""
        client = self._require_client()

        def _get() -> bytes:
            response = client.get_object(Bucket=self.bucket, Key=key)
            body: Any = response["Body"]
            return bytes(body.read())

        return await asyncio.to_thread(_get)

    async def head_object(self, key: str) -> dict[str, Any]:
        """Return sanitized metadata (ContentLength, ContentType, ETag) for an object."""
        client = self._require_client()

        def _head() -> dict[str, Any]:
            response: dict[str, Any] = client.head_object(Bucket=self.bucket, Key=key)
            return {
                "content_length": int(response.get("ContentLength", 0)),
                "content_type": str(response.get("ContentType", "")),
                "etag": str(response.get("ETag", "")).strip('"'),
            }

        return await asyncio.to_thread(_head)

    async def delete_object(self, key: str) -> None:
        """Delete an object from the configured Neon bucket."""
        client = self._require_client()

        def _delete() -> None:
            client.delete_object(Bucket=self.bucket, Key=key)

        await asyncio.to_thread(_delete)
