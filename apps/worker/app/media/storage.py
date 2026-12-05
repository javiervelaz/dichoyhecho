"""Cloudflare R2 (API compatible con S3). Credenciales solo desde .env del VPS."""

import asyncio
import re
from pathlib import Path

import boto3
from botocore.config import Config


def account_from(value: str) -> str:
    """Acepta el ID de cuenta o la URL del endpoint S3 que muestra Cloudflare."""
    value = value.strip()
    m = re.search(r"([0-9a-f]{32})", value)
    return m.group(1) if m else value


class R2:
    def __init__(self, account_id: str, access_key_id: str, secret_access_key: str, bucket: str):
        if not (account_id and access_key_id and secret_access_key):
            raise RuntimeError("Faltan credenciales de R2 en .env (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, "
                               "R2_SECRET_ACCESS_KEY)")
        self.bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{account_from(account_id)}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
            config=Config(retries={"max_attempts": 3, "mode": "standard"}),
        )

    async def upload(self, path: Path, key: str, content_type: str) -> None:
        await asyncio.to_thread(self._s3.upload_file, str(path), self.bucket, key,
                                ExtraArgs={"ContentType": content_type})

    async def exists(self, key: str) -> bool:
        try:
            await asyncio.to_thread(self._s3.head_object, Bucket=self.bucket, Key=key)
            return True
        except self._s3.exceptions.ClientError:
            return False
