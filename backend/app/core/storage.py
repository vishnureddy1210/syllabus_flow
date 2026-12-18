import re
import uuid
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx

from app.core.config import settings


class StorageError(RuntimeError):
    """Raised when a Supabase Storage operation fails."""


def sanitize_filename(filename: str) -> str:
    """Return a safe, single-segment filename for object storage keys."""
    base = PurePosixPath(filename.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned or "document"


class StorageService:
    """Async client for Supabase Storage private bucket operations."""

    def __init__(
        self,
        supabase_url: str | None = None,
        service_role_key: str | None = None,
        bucket: str | None = None,
    ) -> None:
        self._supabase_url = (supabase_url if supabase_url is not None else settings.SUPABASE_URL).rstrip("/")
        self._service_role_key = (
            service_role_key if service_role_key is not None else settings.SUPABASE_SERVICE_ROLE_KEY
        )
        self._bucket = bucket if bucket is not None else settings.SUPABASE_STORAGE_BUCKET

    @staticmethod
    def build_original_path(user_id: uuid.UUID | str, document_id: uuid.UUID | str, filename: str) -> str:
        safe_name = sanitize_filename(filename)
        return f"{user_id}/{document_id}/original/{safe_name}"

    @staticmethod
    def build_raw_pages_path(user_id: uuid.UUID | str, document_id: uuid.UUID | str) -> str:
        return f"{user_id}/{document_id}/artifacts/raw_pages.json"

    def _ensure_configured(self) -> None:
        if not self._supabase_url or not self._service_role_key:
            raise StorageError("Supabase Storage is not configured (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY missing)")

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _encode_path(self, path: str) -> str:
        return "/".join(quote(part, safe="") for part in path.strip("/").split("/") if part)

    async def upload_bytes(self, path: str, data: bytes, content_type: str) -> str:
        self._ensure_configured()
        encoded_path = self._encode_path(path)
        url = f"{self._supabase_url}/storage/v1/object/{self._bucket}/{encoded_path}"
        headers = {**self._headers(content_type), "x-upsert": "true"}

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, content=data, headers=headers)
            if response.status_code >= 400:
                raise StorageError(f"Storage upload failed ({response.status_code}): {response.text}")
        return path

    async def download_bytes(self, path: str) -> bytes:
        self._ensure_configured()
        encoded_path = self._encode_path(path)
        url = f"{self._supabase_url}/storage/v1/object/{self._bucket}/{encoded_path}"

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(url, headers=self._headers())
            if response.status_code >= 400:
                raise StorageError(f"Storage download failed ({response.status_code}): {response.text}")
            return response.content

    async def create_signed_url(self, path: str, expires_in: int = 300) -> str:
        self._ensure_configured()
        encoded_path = self._encode_path(path)
        url = f"{self._supabase_url}/storage/v1/object/sign/{self._bucket}/{encoded_path}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                json={"expiresIn": expires_in},
                headers=self._headers("application/json"),
            )
            if response.status_code >= 400:
                raise StorageError(f"Signed URL creation failed ({response.status_code}): {response.text}")
            payload = response.json()

        signed_path = payload.get("signedURL") or payload.get("signedUrl")
        if not signed_path:
            raise StorageError("Supabase Storage did not return a signedURL")
        if signed_path.startswith("http"):
            return signed_path
        if signed_path.startswith("/storage/v1"):
            return f"{self._supabase_url}{signed_path}"
        return f"{self._supabase_url}/storage/v1{signed_path}"

    async def _list_objects_recursive(self, client: httpx.AsyncClient, prefix: str) -> list[str]:
        clean_prefix = prefix.strip("/")
        list_url = f"{self._supabase_url}/storage/v1/object/list/{self._bucket}"
        paths: list[str] = []

        response = await client.post(
            list_url,
            json={"prefix": clean_prefix, "limit": 1000, "offset": 0},
            headers=self._headers("application/json"),
        )
        if response.status_code >= 400:
            raise StorageError(f"Storage list failed ({response.status_code}): {response.text}")

        items = response.json()
        if not isinstance(items, list):
            return paths

        for item in items:
            name = item.get("name")
            if not name:
                continue
            full_path = f"{clean_prefix}/{name}" if clean_prefix else name
            # Supabase list returns id=None for virtual folder entries
            if item.get("id") is None:
                paths.extend(await self._list_objects_recursive(client, full_path))
            else:
                paths.append(full_path)
        return paths

    async def delete_prefix(self, prefix: str) -> int:
        self._ensure_configured()
        async with httpx.AsyncClient(timeout=30.0) as client:
            object_paths = await self._list_objects_recursive(client, prefix)
            if not object_paths:
                return 0
            delete_url = f"{self._supabase_url}/storage/v1/object/{self._bucket}"
            response = await client.request(
                "DELETE",
                delete_url,
                json={"prefixes": object_paths},
                headers=self._headers("application/json"),
            )
            if response.status_code >= 400:
                raise StorageError(f"Storage delete failed ({response.status_code}): {response.text}")
            return len(object_paths)


storage_service = StorageService()
