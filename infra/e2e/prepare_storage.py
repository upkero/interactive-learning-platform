"""Create the e2e buckets using the same S3 endpoint as the backend."""

import time

import boto3
from botocore.config import Config
from botocore.exceptions import EndpointConnectionError

from src.app.core.settings.storage import get_storage_settings


def main() -> None:
    settings = get_storage_settings()
    client = boto3.client(
        "s3",
        endpoint_url=settings.endpoint_url,
        aws_access_key_id=settings.access_key_id,
        aws_secret_access_key=settings.secret_access_key.get_secret_value(),
        region_name=settings.region_name,
        config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}),
    )
    for _ in range(30):
        try:
            existing = {bucket["Name"] for bucket in client.list_buckets()["Buckets"]}
            break
        except EndpointConnectionError:
            time.sleep(1)
    else:
        raise RuntimeError(f"S3 service at {settings.endpoint_url} did not start")

    for bucket in (settings.bucket_documents, settings.bucket_images):
        if bucket not in existing:
            client.create_bucket(Bucket=bucket)


if __name__ == "__main__":
    main()
