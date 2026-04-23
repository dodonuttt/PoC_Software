from minio import Minio

MINIO_CONFIG = {
    "endpoint": "10.21.100.31:9000",
    "access_key": "minioadmin",
    "secret_key": "minioadmin",
    "secure": False
}

BUCKET_NAME = "poc"

def get_minio_client():
    return Minio(
        MINIO_CONFIG["endpoint"],
        access_key=MINIO_CONFIG["access_key"],
        secret_key=MINIO_CONFIG["secret_key"],
        secure=MINIO_CONFIG["secure"]
    )