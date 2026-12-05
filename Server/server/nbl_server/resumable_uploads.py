from __future__ import annotations
import asyncio
import errno
import json
import logging
import os
import re
import secrets
import shutil
import time
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator
import aiofiles
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

logger = logging.getLogger(__name__)

_LOCK_RETRY_ERRNOS = {
    errno.EACCES,
    getattr(errno, "EAGAIN", errno.EACCES),
    getattr(errno, "EDEADLK", errno.EACCES),
}


def _acquire_windows_file_lock(fd: int) -> None:
    """Acquire an exclusive one-byte lock using the Windows standard library."""
    import msvcrt

    # msvcrt.locking locks a byte range starting at the current file position.
    # Ensure byte 0 exists before trying to lock it. Concurrent initial writes
    # are harmless: every process writes the same single NUL byte.
    if os.fstat(fd).st_size == 0:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            os.write(fd, b"\0")
            os.fsync(fd)
        except OSError:
            # Another process may have initialized the lock file concurrently.
            if os.fstat(fd).st_size == 0:
                raise

    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            # LK_LOCK waits for up to ten seconds. Retry contention so the lock
            # remains blocking for as long as the owning operation is active.
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            return
        except OSError as exc:
            if exc.errno not in _LOCK_RETRY_ERRNOS:
                raise
            time.sleep(0.1)


def _release_windows_file_lock(fd: int) -> None:
    import msvcrt

    os.lseek(fd, 0, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _acquire_file_lock(fd: int) -> None:
    """Acquire an inter-process lock on both Windows and POSIX systems."""
    if os.name == "nt":
        _acquire_windows_file_lock(fd)
        return

    import fcntl

    fcntl.flock(fd, fcntl.LOCK_EX)


def _release_file_lock(fd: int) -> None:
    if os.name == "nt":
        _release_windows_file_lock(fd)
        return

    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


MAX_ARCHIVE_SIZE = 6 * 1024**3
CHUNK_SIZE = 8 * 1024**2
SESSION_TTL_SECONDS = 72 * 60 * 60
_UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{32}$")

UPLOAD_PERMISSIONS: dict[str, dict[str, str]] = {
    "games": {"create": "games.create", "edit": "games.update"},
    "gameclients": {"create": "gameclients.create", "edit": "gameclients.update"},
    "gamemods": {"create": "gamemods.create", "edit": "gamemods.update"},
    "gamemaps": {"create": "gamemaps.create", "edit": "gamemaps.update"},
    "filemanifests": {"edit": "filemanifests.update"},
}


class ResumableUploadManager:
    def __init__(
        self,
        storage_dir: str | Path,
        *,
        max_size: int = MAX_ARCHIVE_SIZE,
        chunk_size: int = CHUNK_SIZE,
        session_ttl: int = SESSION_TTL_SECONDS,
    ) -> None:
        self.storage_dir = Path(storage_dir).expanduser().resolve()
        self.sessions_dir = self.storage_dir / ".nbl_resumable"
        # Keep lock files outside individual session directories. Windows does
        # not allow deleting an open lock file, and session cleanup runs while
        # the corresponding lock is held.
        self.locks_dir = self.sessions_dir / ".locks"
        self.temp_dir = self.storage_dir / "temp"
        self.max_size = int(max_size)
        self.chunk_size = int(chunk_size)
        self.session_ttl = int(session_ttl)
        self._local_locks: dict[str, asyncio.Lock] = {}

    @staticmethod
    def _validate_id(upload_id: str) -> str:
        if not _UPLOAD_ID_RE.fullmatch(upload_id or ""):
            raise HTTPException(status_code=400, detail="Invalid upload identifier")
        return upload_id

    @staticmethod
    def _user_id(user: Any) -> str:
        value = getattr(user, "account_uuid", None)
        if not value:
            raise HTTPException(status_code=401, detail="Admin authentication required")
        return str(value)

    @staticmethod
    def _clean_filename(value: Any) -> str:
        raw = str(value or "").replace("\\", "/")
        filename = raw.rsplit("/", 1)[-1].strip()
        filename = "".join(ch for ch in filename if ch >= " " and ch not in "\x7f")
        if not filename or len(filename) > 255:
            raise HTTPException(status_code=400, detail="Invalid filename")
        if not filename.lower().endswith(".zip"):
            raise HTTPException(status_code=400, detail="Only ZIP archives are accepted")
        return filename

    @staticmethod
    def _require_permission(user: Any, scope: str, action: str) -> None:
        permission = UPLOAD_PERMISSIONS.get(scope, {}).get(action)
        if permission is None:
            raise HTTPException(status_code=400, detail="Invalid upload scope or action")
        if not getattr(user, "is_op", False) and permission not in getattr(user, "permissions", []):
            raise HTTPException(status_code=403, detail="You do not have permission to upload files for this action")

    def _session_dir(self, upload_id: str) -> Path:
        return self.sessions_dir / self._validate_id(upload_id)

    def _meta_path(self, upload_id: str) -> Path:
        return self._session_dir(upload_id) / "session.json"

    def _part_path(self, upload_id: str) -> Path:
        return self._session_dir(upload_id) / "payload.part"

    def _final_path(self, upload_id: str) -> Path:
        return self.temp_dir / f"{self._validate_id(upload_id)}.zip"

    @asynccontextmanager
    async def _locked(self, upload_id: str, *, create: bool = False) -> AsyncIterator[None]:
        upload_id = self._validate_id(upload_id)
        directory = self._session_dir(upload_id)
        if create:
            directory.mkdir(parents=True, exist_ok=True)
        elif not directory.is_dir():
            raise HTTPException(status_code=404, detail="Upload session not found")

        local_lock = self._local_locks.setdefault(upload_id, asyncio.Lock())
        async with local_lock:
            self.locks_dir.mkdir(parents=True, exist_ok=True)
            lock_path = self.locks_dir / f"{upload_id}.lock"
            flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0)
            fd = os.open(lock_path, flags, 0o600)
            acquire_task = asyncio.create_task(
                asyncio.to_thread(_acquire_file_lock, fd)
            )
            acquired = False
            try:
                try:
                    # shield prevents request cancellation from cancelling the
                    # asyncio wrapper while its worker thread still owns fd.
                    await asyncio.shield(acquire_task)
                    acquired = True
                except asyncio.CancelledError:
                    # The blocking OS lock cannot be cancelled. Wait for the
                    # worker to finish, release the lock, then propagate cancel.
                    try:
                        await asyncio.shield(acquire_task)
                    except Exception:
                        logger.exception("Could not acquire upload lock during cancellation")
                    else:
                        _release_file_lock(fd)
                    raise

                yield
            finally:
                try:
                    if acquired:
                        _release_file_lock(fd)
                finally:
                    os.close(fd)

    def _write_meta(self, upload_id: str, meta: dict[str, Any]) -> None:
        directory = self._session_dir(upload_id)
        tmp_path = directory / "session.json.tmp"
        with open(tmp_path, "w", encoding="utf-8") as file:
            json.dump(meta, file, ensure_ascii=False, separators=(",", ":"))
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, self._meta_path(upload_id))

    def _read_meta(self, upload_id: str) -> dict[str, Any]:
        try:
            with open(self._meta_path(upload_id), "r", encoding="utf-8") as file:
                meta = json.load(file)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Upload session not found") from exc
        except (OSError, json.JSONDecodeError) as exc:
            logger.exception("Could not read resumable upload metadata for %s", upload_id)
            raise HTTPException(status_code=500, detail="Upload session metadata is damaged") from exc
        if not isinstance(meta, dict):
            raise HTTPException(status_code=500, detail="Upload session metadata is damaged")
        return meta

    def _reconcile(self, upload_id: str, meta: dict[str, Any]) -> dict[str, Any]:
        """Discard bytes written by a chunk that was not committed to metadata."""
        if meta.get("status") != "uploading":
            return meta
        part_path = self._part_path(upload_id)
        final_path = self._final_path(upload_id)
        if not part_path.exists() and final_path.is_file() and final_path.stat().st_size == int(meta.get("size", -1)):
            # Recover a process crash between atomic rename and metadata update.
            meta["offset"] = int(meta["size"])
            meta["status"] = "complete"
            meta["updated_at"] = time.time()
            self._write_meta(upload_id, meta)
            return meta
        actual_size = part_path.stat().st_size if part_path.exists() else 0
        committed = min(max(0, int(meta.get("offset", 0))), actual_size)
        if part_path.exists() and actual_size != committed:
            with open(part_path, "r+b") as file:
                file.truncate(committed)
                file.flush()
                os.fsync(file.fileno())
        if int(meta.get("offset", 0)) != committed:
            meta["offset"] = committed
            meta["updated_at"] = time.time()
            self._write_meta(upload_id, meta)
        return meta

    def _public_state(self, upload_id: str, meta: dict[str, Any]) -> dict[str, Any]:
        return {
            "upload_id": upload_id,
            "filename": meta["filename"],
            "size": meta["size"],
            "offset": meta["offset"],
            "chunk_size": self.chunk_size,
            "status": meta["status"],
        }

    async def create_session(self, request: Request) -> JSONResponse:
        user = self._authenticated_user(request)
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Expected a JSON request") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid upload request")

        scope = str(payload.get("scope") or "")
        action = str(payload.get("action") or "")
        self._require_permission(user, scope, action)
        filename = self._clean_filename(payload.get("filename"))
        try:
            size = int(payload.get("size"))
            last_modified = int(payload.get("last_modified") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid file size or modification time") from exc
        if size <= 0 or size > self.max_size:
            raise HTTPException(status_code=413, detail=f"Archive must be between 1 byte and {self.max_size} bytes")

        resume_id = payload.get("resume_id")
        if resume_id:
            resume_id = self._validate_id(str(resume_id))
            async with self._locked(resume_id):
                meta = self._read_meta(resume_id)
                self._check_owner_and_permission(meta, user, scope=scope, action=action)
                same_file = (
                    meta.get("filename") == filename
                    and int(meta.get("size", -1)) == size
                    and int(meta.get("last_modified", 0)) == last_modified
                )
                if not same_file:
                    raise HTTPException(status_code=409, detail="Resume session belongs to a different file")
                if meta.get("status") == "uploading":
                    meta = self._reconcile(resume_id, meta)
                elif meta.get("status") == "complete":
                    final_path = self._final_path(resume_id)
                    if not final_path.is_file() or final_path.stat().st_size != int(meta["size"]):
                        raise HTTPException(status_code=410, detail="Completed upload file is no longer available")
                else:
                    raise HTTPException(status_code=409, detail="Upload session is no longer resumable")
                return JSONResponse(self._public_state(resume_id, meta))

        await self.cleanup_expired()
        upload_id = secrets.token_hex(16)
        async with self._locked(upload_id, create=True):
            part_path = self._part_path(upload_id)
            with open(part_path, "xb") as file:
                file.flush()
                os.fsync(file.fileno())
            now = time.time()
            meta = {
                "owner": self._user_id(user),
                "scope": scope,
                "action": action,
                "filename": filename,
                "size": size,
                "last_modified": last_modified,
                "offset": 0,
                "status": "uploading",
                "created_at": now,
                "updated_at": now,
            }
            self._write_meta(upload_id, meta)
        return JSONResponse(self._public_state(upload_id, meta), status_code=201)

    def _authenticated_user(self, request: Request) -> Any:
        user = getattr(request.state, "admin_user", None)
        self._user_id(user)
        return user

    def _check_owner_and_permission(
        self,
        meta: dict[str, Any],
        user: Any,
        *,
        scope: str | None = None,
        action: str | None = None,
    ) -> None:
        if meta.get("owner") != self._user_id(user):
            # Do not disclose whether another administrator's upload exists.
            raise HTTPException(status_code=404, detail="Upload session not found")
        actual_scope = str(meta.get("scope") or "")
        actual_action = str(meta.get("action") or "")
        if scope is not None and actual_scope != scope:
            raise HTTPException(status_code=403, detail="Upload session belongs to another admin resource")
        if action is not None and actual_action != action:
            raise HTTPException(status_code=403, detail="Upload session belongs to another form action")
        self._require_permission(user, actual_scope, actual_action)

    async def get_status(self, request: Request) -> JSONResponse:
        user = self._authenticated_user(request)
        upload_id = self._validate_id(request.path_params["upload_id"])
        async with self._locked(upload_id):
            meta = self._read_meta(upload_id)
            self._check_owner_and_permission(meta, user)
            if meta.get("status") == "uploading":
                meta = self._reconcile(upload_id, meta)
            if meta.get("status") == "complete":
                final_path = self._final_path(upload_id)
                if not final_path.is_file() or final_path.stat().st_size != int(meta["size"]):
                    raise HTTPException(status_code=410, detail="Completed upload file is no longer available")
            return JSONResponse(self._public_state(upload_id, meta))

    async def receive_chunk(self, request: Request) -> JSONResponse:
        user = self._authenticated_user(request)
        upload_id = self._validate_id(request.path_params["upload_id"])
        try:
            requested_offset = int(request.headers.get("upload-offset", "-1"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Upload-Offset header") from exc

        async with self._locked(upload_id):
            meta = self._read_meta(upload_id)
            self._check_owner_and_permission(meta, user)
            if meta.get("status") != "uploading":
                raise HTTPException(status_code=409, detail="Upload is not accepting more chunks")
            meta = self._reconcile(upload_id, meta)
            current_offset = int(meta["offset"])
            if requested_offset != current_offset:
                return JSONResponse(
                    {"detail": "Upload offset mismatch", "offset": current_offset},
                    status_code=409,
                )

            total_size = int(meta["size"])
            expected_length = min(self.chunk_size, total_size - current_offset)
            if expected_length <= 0:
                raise HTTPException(status_code=409, detail="Upload is already complete")
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    if int(content_length) != expected_length:
                        raise HTTPException(status_code=400, detail="Chunk has an unexpected Content-Length")
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc

            part_path = self._part_path(upload_id)
            received = 0
            try:
                async with aiofiles.open(part_path, "r+b") as file:
                    await file.seek(current_offset)
                    async for data in request.stream():
                        if not data:
                            continue
                        received += len(data)
                        if received > expected_length:
                            raise HTTPException(status_code=413, detail="Chunk is larger than expected")
                        await file.write(data)
                    if received != expected_length:
                        raise HTTPException(status_code=400, detail="Chunk ended before all bytes arrived")
                    await file.flush()
                    await asyncio.to_thread(os.fsync, file.fileno())
            except BaseException:
                # A disconnected/failed request never advances the committed offset.
                try:
                    async with aiofiles.open(part_path, "r+b") as file:
                        await file.truncate(current_offset)
                        await file.flush()
                        await asyncio.to_thread(os.fsync, file.fileno())
                except OSError:
                    logger.exception("Could not roll back incomplete chunk for upload %s", upload_id)
                raise

            meta["offset"] = current_offset + received
            meta["updated_at"] = time.time()
            self._write_meta(upload_id, meta)
            return JSONResponse({"upload_id": upload_id, "offset": meta["offset"], "size": total_size})

    async def complete(self, request: Request) -> JSONResponse:
        user = self._authenticated_user(request)
        upload_id = self._validate_id(request.path_params["upload_id"])
        async with self._locked(upload_id):
            meta = self._read_meta(upload_id)
            self._check_owner_and_permission(meta, user)
            final_path = self._final_path(upload_id)
            part_path = self._part_path(upload_id)
            if meta.get("status") == "complete":
                if not final_path.is_file() or final_path.stat().st_size != int(meta["size"]):
                    raise HTTPException(status_code=410, detail="Completed upload file is no longer available")
                return JSONResponse(self._public_state(upload_id, meta))

            meta = self._reconcile(upload_id, meta)
            if int(meta["offset"]) != int(meta["size"]):
                raise HTTPException(
                    status_code=409,
                    detail={"message": "Upload is incomplete", "offset": meta["offset"], "size": meta["size"]},
                )
            if not part_path.is_file() or part_path.stat().st_size != int(meta["size"]):
                raise HTTPException(status_code=409, detail="Uploaded file size does not match the session")
            is_zip = await asyncio.to_thread(zipfile.is_zipfile, part_path)
            if not is_zip:
                raise HTTPException(status_code=400, detail="The uploaded file is not a valid ZIP archive")

            self.temp_dir.mkdir(parents=True, exist_ok=True)
            os.replace(part_path, final_path)
            meta["status"] = "complete"
            meta["updated_at"] = time.time()
            self._write_meta(upload_id, meta)
            return JSONResponse(self._public_state(upload_id, meta))

    async def get_completed_path(
        self,
        upload_id: str,
        user: Any,
        *,
        scope: str,
        action: str,
    ) -> Path:
        upload_id = self._validate_id(upload_id)
        async with self._locked(upload_id):
            meta = self._read_meta(upload_id)
            self._check_owner_and_permission(meta, user, scope=scope, action=action)
            if meta.get("status") != "complete":
                raise HTTPException(status_code=409, detail="Archive upload has not been completed")
            path = self._final_path(upload_id)
            if not path.is_file() or path.stat().st_size != int(meta["size"]):
                raise HTTPException(status_code=410, detail="Uploaded archive is no longer available")
            return path

    async def forget(self, upload_id: str, *, delete_final: bool = False) -> None:
        upload_id = self._validate_id(upload_id)
        directory = self._session_dir(upload_id)
        if not directory.exists():
            if delete_final:
                self._final_path(upload_id).unlink(missing_ok=True)
            return
        async with self._locked(upload_id):
            if delete_final:
                self._final_path(upload_id).unlink(missing_ok=True)
            shutil.rmtree(directory, ignore_errors=True)
        self._local_locks.pop(upload_id, None)

    async def cleanup_expired(self) -> None:
        if not self.sessions_dir.exists():
            return
        now = time.time()
        for directory in list(self.sessions_dir.iterdir()):
            if not directory.is_dir() or not _UPLOAD_ID_RE.fullmatch(directory.name):
                continue
            upload_id = directory.name
            async with self._locked(upload_id):
                meta_path = self._meta_path(upload_id)
                try:
                    with open(meta_path, "r", encoding="utf-8") as file:
                        meta = json.load(file)
                    updated_at = float(meta.get("updated_at", meta.get("created_at", 0)))
                except Exception:
                    updated_at = 0
                    meta = {}
                if now - updated_at <= self.session_ttl:
                    continue
                if meta.get("status") == "complete":
                    self._final_path(upload_id).unlink(missing_ok=True)
                shutil.rmtree(directory, ignore_errors=True)
            self._local_locks.pop(upload_id, None)

    @staticmethod
    def _json_error(exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)

    async def create_route(self, request: Request) -> Response:
        try:
            return await self.create_session(request)
        except HTTPException as exc:
            return self._json_error(exc)
        except Exception:
            logger.exception("Could not create resumable upload session")
            return JSONResponse({"detail": "Could not create upload session"}, status_code=500)

    async def status_route(self, request: Request) -> Response:
        try:
            return await self.get_status(request)
        except HTTPException as exc:
            return self._json_error(exc)
        except Exception:
            logger.exception("Could not read resumable upload status")
            return JSONResponse({"detail": "Could not read upload status"}, status_code=500)

    async def chunk_route(self, request: Request) -> Response:
        try:
            return await self.receive_chunk(request)
        except HTTPException as exc:
            return self._json_error(exc)
        except Exception:
            logger.exception("Could not receive resumable upload chunk")
            return JSONResponse({"detail": "Could not write upload chunk"}, status_code=500)

    async def complete_route(self, request: Request) -> Response:
        try:
            return await self.complete(request)
        except HTTPException as exc:
            return self._json_error(exc)
        except Exception:
            logger.exception("Could not finalize resumable upload")
            return JSONResponse({"detail": "Could not finalize upload"}, status_code=500)

    async def cancel_route(self, request: Request) -> Response:
        try:
            user = self._authenticated_user(request)
            upload_id = self._validate_id(request.path_params["upload_id"])
            async with self._locked(upload_id):
                meta = self._read_meta(upload_id)
                self._check_owner_and_permission(meta, user)
                if meta.get("status") == "complete":
                    self._final_path(upload_id).unlink(missing_ok=True)
                shutil.rmtree(self._session_dir(upload_id), ignore_errors=True)
            self._local_locks.pop(upload_id, None)
            return Response(status_code=204)
        except HTTPException as exc:
            return self._json_error(exc)
        except Exception:
            logger.exception("Could not cancel resumable upload")
            return JSONResponse({"detail": "Could not cancel upload"}, status_code=500)


def register_resumable_upload_routes(admin_app: Any, manager: ResumableUploadManager) -> None:
    """Register routes inside starlette-admin's authenticated/CSRF-protected app."""
    if getattr(admin_app.state, "nbl_resumable_upload_routes_registered", False):
        return
    admin_app.router.routes.extend(
        [
            Route("/_nbl_uploads", manager.create_route, methods=["POST"], name="nbl_upload_create"),
            Route("/_nbl_uploads/{upload_id}", manager.status_route, methods=["GET"], name="nbl_upload_status"),
            Route("/_nbl_uploads/{upload_id}/chunks", manager.chunk_route, methods=["PATCH"], name="nbl_upload_chunk"),
            Route("/_nbl_uploads/{upload_id}/complete", manager.complete_route, methods=["POST"], name="nbl_upload_complete"),
            Route("/_nbl_uploads/{upload_id}", manager.cancel_route, methods=["DELETE"], name="nbl_upload_cancel"),
        ]
    )
    admin_app.state.nbl_upload_manager = manager
    admin_app.state.nbl_resumable_upload_routes_registered = True