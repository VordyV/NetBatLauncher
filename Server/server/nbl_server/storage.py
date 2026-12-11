import asyncio
import hashlib
import os
import shutil
import stat
import traceback
import uuid
import zipfile
from datetime import datetime, timezone
from enum import IntEnum
from pathlib import Path, PurePosixPath
from typing import Callable

import aiofiles
import httpx
from tortoise.models import Model

from .models import FileManifestModel, FileModel, StorageTaskModel
from .storage_task_status import StorageTaskStatus

_CHUNK_SIZE = 1024 * 1024
_STORAGE_DIR = Path(os.getenv("STORAGE_DIR") or "storage").expanduser().resolve()


class StorageObjectType(IntEnum):
	path = 0
	url = 1


class StorageObject:
	def __init__(self, type: StorageObjectType, value: str):
		self.type = type
		self.value = value


class StorageTask:
	def __init__(self, ident: str, task: asyncio.Task | None = None):
		self.ident = ident
		self.task = task
		self.status = StorageTaskStatus.Pending
		self.progress = 0.0
		self.error: str | None = None
		self.updated_at = datetime.now(timezone.utc)
		self.target: Model | None = None
		self.manifest: FileManifestModel | None = None
		self.target_lock = asyncio.Lock()

	def touch(self) -> None:
		self.updated_at = datetime.now(timezone.utc)


class Storage:
	name: str
	object_type: StorageObjectType = StorageObjectType.path
	_tasks: dict[str, StorageTask] = {}

	@classmethod
	def get_task(cls, ident: str) -> StorageTask | None:
		return cls._tasks.get(ident)

	@classmethod
	def _make_ident(cls, tracking_id: str | None = None) -> str:
		if tracking_id is None:
			return os.urandom(16).hex()
		try:
			return uuid.UUID(hex=tracking_id).hex
		except (ValueError, TypeError, AttributeError) as exc:
			raise ValueError("Invalid storage task identifier") from exc

	@classmethod
	def _extract(cls, path_sender: str | Path, path_target: str | Path, progress: Callable[[int, int], None] | None = None) -> None:
		root = Path(path_target).resolve()
		root.mkdir(parents=True, exist_ok=True)
		with zipfile.ZipFile(path_sender, "r") as archive:
			infos = [info for info in archive.infolist() if not info.is_dir()]
			total_size = sum(info.file_size for info in infos)
			extracted = 0
			for info in infos:
				member = PurePosixPath(info.filename.replace("\\", "/"))
				if member.is_absolute() or not member.parts or any(part in ("", ".", "..") for part in member.parts):
					raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")
				mode = info.external_attr >> 16
				if stat.S_ISLNK(mode):
					raise ValueError(f"Symbolic links are not allowed in ZIP archives: {info.filename}")
				destination = (root / Path(*member.parts)).resolve()
				if destination != root and root not in destination.parents:
					raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")
				destination.parent.mkdir(parents=True, exist_ok=True)
				with archive.open(info, "r") as source, open(destination, "wb") as target:
					while chunk := source.read(_CHUNK_SIZE):
						target.write(chunk)
						extracted += len(chunk)
						if progress:
							progress(extracted, total_size)
			if not infos:
				raise ValueError("ZIP archive does not contain any files")
			if progress:
				progress(total_size, total_size)

	@classmethod
	async def _set_status(cls, task_info: StorageTask, task_model: StorageTaskModel, status: StorageTaskStatus) -> None:
		task_info.status = status
		task_info.touch()
		task_model.status = status
		await task_model.save()

	@classmethod
	async def _store_directory(
		cls,
		path: str | Path,
		manifest: FileManifestModel,
		task_info: StorageTask,
		added_files: list[FileModel] | None = None,
	) -> None:
		files = sorted(file for file in Path(path).rglob("*") if file.is_file())
		if not files:
			raise ValueError("No files were found in the extracted archive")

		local_paths = [file.relative_to(path).as_posix() for file in files]
		if len(local_paths) != len(set(local_paths)):
			raise ValueError("ZIP archive contains duplicate file paths")
		existing_paths = {
			value for value in await FileModel.filter(manifest=manifest).values_list("local_path", flat=True)
			if value
		}
		duplicates = existing_paths.intersection(local_paths)
		if duplicates:
			duplicate = sorted(duplicates)[0]
			raise ValueError(f"File path already exists in this manifest: {duplicate}")

		total_size = sum(file.stat().st_size for file in files)
		stored_size = 0
		for file_path, local_path in zip(files, local_paths):
			file_size = file_path.stat().st_size
			file_base = stored_size
			def on_progress(copied: int) -> None:
				task_info.progress = min(1.0, (file_base + copied) / total_size) if total_size else 1.0
				task_info.touch()
			stored_file = await cls.add_from_path(
				file_path, file_path.name, local_path, manifest, on_progress
			)
			if added_files is not None:
				added_files.append(stored_file)
			stored_size += file_size
			task_info.progress = min(1.0, stored_size / total_size) if total_size else 1.0
			task_info.touch()

	@classmethod
	async def _rollback_added_files(cls, files: list[FileModel]) -> None:
		for file in reversed(files):
			try:
				await cls.on_remove(file.ident)
			finally:
				await file.delete()

	@classmethod
	async def _cleanup_manifest(cls, manifest: FileManifestModel) -> None:
		for file in await FileModel.filter(manifest=manifest).all():
			try:
				await cls.on_remove(file.ident)
			finally:
				await file.delete()
		await manifest.delete()

	@classmethod
	def _release_task(cls, ident: str, task_info: StorageTask) -> None:
		task_info.target = None
		task_info.manifest = None
		task_info.task = None
		if cls._tasks.get(ident) is task_info:
			cls._tasks.pop(ident, None)

	@classmethod
	async def _start_directory_task(
		cls,
		ident: str,
		path: str | Path,
		archive_path: str | Path | None = None,
		target: Model | None = None,
		cleanup_path: bool = False,
		manifest: FileManifestModel | None = None,
	) -> str:
		created_manifest = manifest is None
		if manifest is None:
			manifest = await FileManifestModel.create(ident=ident)
		else:
			manifest = await FileManifestModel.get_or_none(id=manifest.id)
			if manifest is None:
				raise ValueError("File manifest does not exist")

		try:
			task_model = await StorageTaskModel.create(ident=ident, status=StorageTaskStatus.Pending)
		except Exception:
			if created_manifest:
				await manifest.delete()
			raise
		task_info = StorageTask(ident)
		task_info.target = target
		task_info.manifest = manifest
		cls._tasks[ident] = task_info

		async def worker() -> None:
			added_files: list[FileModel] = []
			try:
				if archive_path is not None:
					await cls._set_status(task_info, task_model, StorageTaskStatus.Extraction)
					def on_extract_progress(done: int, total: int) -> None:
						task_info.progress = min(1.0, done / total) if total else 1.0
						task_info.touch()
					await asyncio.to_thread(cls._extract, archive_path, path, on_extract_progress)
				await cls._set_status(task_info, task_model, StorageTaskStatus.UploadStorage)
				task_info.progress = 0.0
				task_info.touch()
				await cls._store_directory(path, manifest, task_info, added_files)
				task_info.manifest = manifest
				async with task_info.target_lock:
					if task_info.target is not None:
						task_info.target.file_manifest_id = manifest.id
						await task_info.target.save(update_fields=["file_manifest_id"])
					task_info.progress = 1.0
					await cls._set_status(task_info, task_model, StorageTaskStatus.Done)
			except asyncio.CancelledError:
				task_info.error = "Task was cancelled"
				task_model.error = task_info.error
				await cls._set_status(task_info, task_model, StorageTaskStatus.Cancelled)
				await cls._rollback_added_files(added_files)
				if created_manifest:
					await manifest.delete()
			except Exception as exc:
				task_info.error = str(exc)
				task_model.error = task_info.error[:255]
				task_model.traceback = traceback.format_exc()
				await cls._set_status(task_info, task_model, StorageTaskStatus.Error)
				await cls._rollback_added_files(added_files)
				if created_manifest:
					await manifest.delete()
			finally:
				if archive_path is not None:
					try:
						Path(archive_path).unlink(missing_ok=True)
					except OSError:
						pass
				if cleanup_path:
					await asyncio.to_thread(shutil.rmtree, path, True)
				cls._release_task(ident, task_info)

		task_info.task = asyncio.create_task(worker(), name=f"storage:{ident}")
		return ident

	@classmethod
	async def add_files(cls, filename: str | Path, target: Model | None = None, tracking_id: str | None = None) -> str:
		archive_path = Path(filename)
		if not archive_path.is_file():
			raise FileNotFoundError(f"File '{archive_path}' does not exist")
		ident = cls._make_ident(tracking_id)
		if await StorageTaskModel.filter(ident=ident).exists():
			raise ValueError("A storage task with this identifier already exists")
		work_dir = _STORAGE_DIR / ident
		return await cls._start_directory_task(ident, work_dir, archive_path, target, cleanup_path=True)

	@classmethod
	async def add_files_via_path(cls, path: str | Path) -> str:
		ident = cls._make_ident()
		if await StorageTaskModel.filter(ident=ident).exists():
			raise ValueError("A storage task with this identifier already exists")
		return await cls._start_directory_task(ident, path)

	@classmethod
	async def add_files_via_link(cls, url: str) -> str:
		ident = cls._make_ident()
		base_dir = _STORAGE_DIR / ident
		archive_path = base_dir / "temp.zip"
		files_dir = base_dir / "files"
		manifest = await FileManifestModel.create(ident=ident)
		try:
			task_model = await StorageTaskModel.create(ident=ident, status=StorageTaskStatus.Pending)
		except Exception:
			await manifest.delete()
			raise
		task_info = StorageTask(ident)
		cls._tasks[ident] = task_info

		async def worker() -> None:
			try:
				base_dir.mkdir(parents=True, exist_ok=True)
				await cls._set_status(task_info, task_model, StorageTaskStatus.Downloading)
				async with httpx.AsyncClient(timeout=None) as client:
					async with client.stream("GET", url) as response:
						response.raise_for_status()
						total = int(response.headers.get("Content-Length", 0))
						downloaded = 0
						async with aiofiles.open(archive_path, "wb") as file:
							async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
								await file.write(chunk)
								downloaded += len(chunk)
								task_info.progress = min(1.0, downloaded / total) if total else 0.0
								task_info.touch()
				await cls._set_status(task_info, task_model, StorageTaskStatus.IntegrityCheck)
				if not zipfile.is_zipfile(archive_path):
					raise ValueError("This is not a ZIP archive or the file is corrupted")
				await cls._set_status(task_info, task_model, StorageTaskStatus.Extraction)
				def on_extract_progress(done: int, total: int) -> None:
					task_info.progress = min(1.0, done / total) if total else 1.0
					task_info.touch()
				await asyncio.to_thread(cls._extract, archive_path, files_dir, on_extract_progress)
				await cls._set_status(task_info, task_model, StorageTaskStatus.UploadStorage)
				task_info.progress = 0.0
				await cls._store_directory(files_dir, manifest, task_info)
				task_info.manifest = manifest
				task_info.progress = 1.0
				await cls._set_status(task_info, task_model, StorageTaskStatus.Done)
			except asyncio.CancelledError:
				task_info.error = "Task was cancelled"
				task_model.error = task_info.error
				await cls._set_status(task_info, task_model, StorageTaskStatus.Cancelled)
				await cls._cleanup_manifest(manifest)
			except Exception as exc:
				task_info.error = str(exc)
				task_model.error = task_info.error[:255]
				task_model.traceback = traceback.format_exc()
				await cls._set_status(task_info, task_model, StorageTaskStatus.Error)
				await cls._cleanup_manifest(manifest)
			finally:
				await asyncio.to_thread(shutil.rmtree, base_dir, True)
				cls._release_task(ident, task_info)

		task_info.task = asyncio.create_task(worker(), name=f"storage:{ident}")
		return ident

	@classmethod
	async def bind_target(cls, ident: str, target: Model) -> None:
		task_info = cls.get_task(ident)
		if not task_info:
			raise RuntimeError(f"Storage task '{ident}' is not available in this process")
		async with task_info.target_lock:
			if task_info.status == StorageTaskStatus.Done and task_info.manifest is not None:
				target.file_manifest_id = task_info.manifest.id
				await target.save(update_fields=["file_manifest_id"])
			else:
				task_info.target = target

	@classmethod
	async def sha256_file(cls, filepath: str | Path, chunk_size: int = _CHUNK_SIZE) -> str:
		def calculate() -> str:
			digest = hashlib.sha256()
			with open(filepath, "rb") as file:
				while chunk := file.read(chunk_size):
					digest.update(chunk)
			return digest.hexdigest()
		return await asyncio.to_thread(calculate)

	@classmethod
	async def add_from_path(cls, filepath: str | Path, filename: str, local_path: str | None, manifest: FileManifestModel | None, progress: Callable[[int], None] | None = None) -> FileModel:
		ident = os.urandom(24).hex()
		try:
			url, checksum = await cls.on_add_from_path(filepath, ident, progress)
			return await FileModel.create(ident=ident, size=Path(filepath).stat().st_size, storage=cls.name, path=url, checksum_sha256=checksum, manifest=manifest, filename=filename, local_path=local_path)
		except Exception as exc:
			await cls.on_remove(ident)
			raise RuntimeError(f"File '{filename}' could not be added to storage: {exc}") from exc

	@classmethod
	async def add(cls, data: bytes | str, filename: str, local_path: str | None, manifest: FileManifestModel | None) -> FileModel:
		ident = os.urandom(24).hex()
		try:
			url = await cls.on_add(data, ident)
			return await FileModel.create(ident=ident, size=len(data), storage=cls.name, path=url, checksum_sha256=await cls.sha256_file(url), manifest=manifest, filename=filename, local_path=local_path)
		except Exception as exc:
			await cls.on_remove(ident)
			raise RuntimeError(f"File '{filename}' could not be added to storage: {exc}") from exc

	@classmethod
	async def remove_files(cls, manifest: FileManifestModel) -> None:
		for file in await FileModel.filter(manifest=manifest).all():
			await cls.on_remove(file.ident)
			await file.delete()

	@classmethod
	async def remove(cls, ident: str) -> bool:
		file = await FileModel.get_or_none(ident=ident)
		if not file: return False
		removed = await cls.on_remove(ident)
		await file.delete()
		return removed

	@classmethod
	async def physical_exists(cls, ident: str) -> bool:
		return await cls.on_physical_exists(ident)

	@classmethod
	async def on_add(cls, data: bytes | str, ident: str) -> str:
		raise NotImplementedError

	@classmethod
	async def on_add_from_path(cls, filepath: str | Path, ident: str, progress: Callable[[int], None] | None = None) -> tuple[str, str]:
		raise NotImplementedError

	@classmethod
	async def on_remove(cls, ident: str) -> bool:
		raise NotImplementedError

	@classmethod
	async def on_physical_exists(cls, ident: str) -> bool:
		raise NotImplementedError

	@classmethod
	async def add_files_to_manifest(cls, filename: str | Path, manifest: FileManifestModel | int, tracking_id: str | None = None) -> str:
		archive_path = Path(filename)
		if not archive_path.is_file():
			raise FileNotFoundError(f"File '{archive_path}' does not exist")

		manifest_id = manifest.id if isinstance(manifest, FileManifestModel) else int(manifest)
		existing_manifest = await FileManifestModel.get_or_none(id=manifest_id)
		if existing_manifest is None:
			raise ValueError("File manifest does not exist")

		ident = cls._make_ident(tracking_id)
		if await StorageTaskModel.filter(ident=ident).exists():
			raise ValueError("A storage task with this identifier already exists")

		work_dir = _STORAGE_DIR / ident
		return await cls._start_directory_task(
			ident,
			work_dir,
			archive_path=archive_path,
			cleanup_path=True,
			manifest=existing_manifest,
		)


class LocalStorage(Storage):
	name = "local"
	object_type = StorageObjectType.path
	dir = str(_STORAGE_DIR)

	@classmethod
	async def on_add(cls, data: bytes | str, ident: str) -> str:
		path = Path(cls.dir) / ident
		path.parent.mkdir(parents=True, exist_ok=True)
		async with aiofiles.open(path, "wb") as file:
			await file.write(data)
		return str(path)

	@classmethod
	async def on_add_from_path(cls, filepath: str | Path, ident: str, progress: Callable[[int], None] | None = None) -> tuple[str, str]:
		path = Path(cls.dir) / ident
		path.parent.mkdir(parents=True, exist_ok=True)
		digest = hashlib.sha256()
		copied = 0
		try:
			async with aiofiles.open(filepath, "rb") as source, aiofiles.open(path, "wb") as target:
				while chunk := await source.read(_CHUNK_SIZE):
					await target.write(chunk)
					digest.update(chunk)
					copied += len(chunk)
					if progress:
						progress(copied)
		except Exception:
			path.unlink(missing_ok=True)
			raise
		return str(path), digest.hexdigest()

	@classmethod
	async def on_remove(cls, ident: str) -> bool:
		path = Path(cls.dir) / ident
		if not path.exists():
			return False
		path.unlink()
		return True

	@classmethod
	async def on_physical_exists(cls, ident: str) -> bool:
		path = Path(cls.dir) / ident
		return path.exists()