from tessellock.admin_panel_views.ap_view import APView, InlineModelView
from starlette_admin.fields import *
from starlette_admin import CustomView, StatWidget, RowWidget, HtmlWidget
from .models import FileManifestModel, StorageTaskModel, FileModel, GameModModel, GameClientModel, GameMLTextModel, NewsMLTextModel, GameMapModeSizeModel, GameMapModel, PermanentNotificationModel, PermanentNotificationMLTextModel
from tessellock.models import AccountModel
from starlette_admin.storage import LocalStorage
from starlette.exceptions import HTTPException
from starlette_admin.flash import flash
from .storage_task_status import StorageTaskStatus
from starlette_admin.exceptions import ActionFailed
from starlette_admin.actions import row_action
from pathlib import Path
from .language import Language
from starlette_admin.exceptions import FormValidationError
import os
import re


_MAX_ARCHIVE_SIZE = 6 * 1024 ** 3
_MAX_PREVIEW_SIZE = 8 * 1024 * 1024

_STORAGE_DIR = Path(os.getenv("STORAGE_DIR") or "storage").expanduser().resolve()
_temp_storage = LocalStorage(base_dir=_STORAGE_DIR, name="temp")
_preview_storage = LocalStorage(base_dir=_STORAGE_DIR, name="preview")

async def _get_manifest_ident(request, obj):
	manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
	return manifest.ident if manifest else ""

async def _getter_sts_status(request: Request, obj):
	return obj.status.name

@dataclass
class ProgressFileField(FileField):
	form_template: str = "fields/form/progress_file.html"


class FileUploadAPView(APView):

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		self._prepare_file_processing(request, data)

	async def before_edit(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		self._prepare_file_processing(request, data)

	async def after_create(self, request: Request, obj: Any) -> None:
		await self._start_file_processing(request, obj)

	async def after_edit(self, request: Request, obj: Any) -> None:
		await self._start_file_processing(request, obj)

	@staticmethod
	def _file_info_value(info: Any, key: str) -> Any:
		return info.get(key) if isinstance(info, dict) else getattr(info, key, None)

	def _prepare_file_processing(self, request: Request, data: dict[str, Any]) -> None:
		info = data.get("file")
		if isinstance(info, tuple):
			info = info[0] if info else None
		if isinstance(info, list):
			if not info: return
			if len(info) != 1: raise ActionFailed("Only one archive can be uploaded at a time")
			info = info[0]
		if not info:
			return
		storage = self._file_info_value(info, "storage")
		if storage and storage != _temp_storage.name:
			raise ActionFailed(f"Uploaded archive was saved to unexpected storage '{storage}'")
		key = self._file_info_value(info, "key")
		if not key:
			filename = self._file_info_value(info, "filename")
			if not filename: raise ActionFailed("Uploaded archive metadata does not contain a storage key")
			key = "temp/" + Path(str(filename).replace("\\", "/")).name
		key_path = Path(str(key).replace("\\", "/"))
		root = Path(_temp_storage.base_dir).expanduser().resolve()
		temp_root = (root / "temp").resolve()
		if key_path.is_absolute() or ".." in key_path.parts: raise ActionFailed("Uploaded archive path is invalid")
		path = (root / key_path).resolve()
		if not path.is_relative_to(temp_root): raise ActionFailed("Uploaded archive path is invalid")
		if not path.is_file(): raise ActionFailed("Uploaded archive was not found in temporary storage")
		request.state.nbl_archive_path = path
		request.state.nbl_upload_tracking_id = request.headers.get("x-nbl-upload-id")

	async def _start_file_processing(self, request: Request, obj: Any) -> None:
		path = getattr(request.state, "nbl_archive_path", None)
		if path is None:
			return
		try:
			ident = await self.core.storage.add_files(
				path, target=obj, tracking_id=getattr(request.state, "nbl_upload_tracking_id", None)
			)
		except Exception as exc:
			path.unlink(missing_ok=True)
			raise ActionFailed(f"Could not queue archive processing: {exc}") from exc
		flash(request, f"Archive accepted. Background processing started. Task ID: {ident}", category="info")

class GameAPView(FileUploadAPView):

	permission_read = "games.read"
	permission_create = "games.create"
	permission_edit = "games.update"
	permission_delete = "games.delete"
	action_permissions: dict[str, str] = {}

	class GameDisclaimerTextInline(InlineModelView):

		model = GameMLTextModel
		fk_attr = "game"
		fields = [EnumField("lang_code", enum=Language, label="Language", required=True), TinyMCEEditorField("text", label="Text", version_tinymce="6.4", toolbar="undo redo | formatselect | bold italic backcolor forecolor fontsize | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | removeformat | link unlink", extra_options={"plugins": ["link", "lists", "autolink"], "default_link_target": "_blank", "link_assume_external_targets": True})]
		extra = 0
		menu_label = "Disclaimers"

	menu_label = "Games"

	fields = [
		StringField("ident", label="ID", required=True),
		StringField("name", label="Name", required=True, copy_to_clipboard=True),
		StringField("short_name", label="Short name", required=True, copy_to_clipboard=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=lambda request, obj: obj.file_manifest_id is not None, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		ProgressFileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
	]

	inlines = [GameDisclaimerTextInline]

	"""async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def before_edit(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def _add_files(self, request: Request, data: dict[str, Any], obj: Any):
		file = data.get("file")
		if not file: return
		filename = file.get("filename")

		path = _temp_storage.base_dir / 'temp' / filename
		ident = await self.core.storage.add_files(path)

		storage_task = self.core.storage.get_task(ident)
		await storage_task.task
		task = await StorageTaskModel.get(ident=ident)
		if task.status == StorageTaskStatus.Done:
			manifest = await FileManifestModel.get(ident=ident)
			obj.file_manifest = manifest
			flash(request,f"Files have been added, a manifest '{ident}' has been created", category="success")
		else: flash(request,f"Files was not added: {task.error}", category="error")

		#flash(request,f"A storage task '{ident}' was created", category="info")"""

class StorageTaskAPView(APView):

	permission_read = "storage.tasks.read"
	action_permissions: dict[str, str] = {}
	menu_label = "Storage tasks"
	detail_template = "storage_task_ap_view/detail.html"

	@staticmethod
	async def _getter_status(request, obj):
		return obj.status.name

	@staticmethod
	async def _getter_progress(request, obj):
		state = request.app.state.parent_state
		core = state.core
		task = core.storage.get_task(obj.ident)
		if task: return f"{task.progress:.1%}"
		return "100%" if obj.status == StorageTaskStatus.Done else "—"

	fields = [
		StringField("ident", label="ID", copy_to_clipboard=True),
		StringField("status", label="Status", getter=_getter_status),
		StringField("progress", label="Progress", getter=_getter_progress),
		DateTimeField("created_at", label="Creation time"),
		StringField("error", label="Error", exclude_from_list=True),
		TextAreaField("traceback", label="Traceback", exclude_from_list=True)
	]

	def can_create(self, request: Request) -> bool: return False
	def can_edit(self, request: Request) -> bool: return False
	def can_delete(self, request: Request) -> bool: return False


class FileAPView(APView):

	permission_read = "files.read"
	action_permissions: dict[str, str] = {}

	menu_label = "Files"

	@staticmethod
	async def _getter_size(request, obj):
		size = obj.size
		for unit in ("B", "KB", "MB", "GB"):
			if size < 1024:
				return f"{size:.1f} {unit}" if unit != "Б" else f"{size} {unit}"
			size /= 1024
		return f"{size:.1f} (n)"

	fields = [
		"ident",
		"filename",
		StringField("size", label="Size", getter=_getter_size, disabled=True, read_only=True),
		"checksum_sha256",
		"created_at",
	]

	def can_create(self, request: Request) -> bool: return False
	def can_edit(self, request: Request) -> bool: return False
	def can_delete(self, request: Request) -> bool: return False

class FileManifestAPView(FileUploadAPView):

	class FilesInline(InlineModelView):
		model = FileModel
		key = "manifest-files"

		fk_attr = "manifest_id"

		@staticmethod
		async def _getter_size(request, obj):
			size = obj.size
			for unit in ("B", "KB", "MB", "GB"):
				if size < 1024:
					return f"{size:.1f} {unit}" if unit != "Б" else f"{size} {unit}"
				size /= 1024
			return f"{size:.1f} (n)"

		fields = [
			StringField("filename", label="Name", disabled=True, read_only=True),
			StringField("size", label="Size", getter=_getter_size, disabled=True, read_only=True),
			StringField("local_path", label="Local path", disabled=True, read_only=True),
			StringField("checksum_sha256", label="Checksum sha256", copy_to_clipboard=True, disabled=True, read_only=True),
		]

		allow_delete = True

		async def before_delete(self, request: Request, obj: Any) -> None:
			state = request.app.state.parent_state
			core = state.core
			if await core.storage.remove(obj.ident):
				flash(request,f'File \'{obj.filename}\' deleted',"success")
			else:
				raise ActionFailed(f'Failed to delete file \'{obj.filename}\'')

	permission_read = "filemanifests.read"
	permission_edit = "filemanifests.update"
	permission_delete = "filemanifests.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "File Manifest"

	#inlines = [FilesInline]

	fields = [
		StringField("ident", label="ID", read_only=True, copy_to_clipboard=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		ProgressFileField("file", label="Add files (ZIP)", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True, exclude_from_create=True),
	]

	def can_create(self, request: Request) -> bool:
		return False

	async def before_delete(self, request: Request, obj: Any) -> None:
		await self.core.storage.remove_files(obj)

	async def _start_file_processing(self, request: Request, obj: Any) -> None:
			path = getattr(request.state, "nbl_archive_path", None)
			if path is None:
				return
			try:
				ident = await self.core.storage.add_files_to_manifest(
					path,
					manifest=obj,
					tracking_id=getattr(request.state, "nbl_upload_tracking_id", None),
				)
			except Exception as exc:
				path.unlink(missing_ok=True)
				raise ActionFailed(f"Could not queue files for manifest: {exc}") from exc
			flash(request, f"Files accepted. Background processing started. Task ID: {ident}", category="info")


class GameClientAPView(FileUploadAPView):

	permission_read = "gameclients.read"
	permission_create = "gameclients.create"
	permission_edit = "gameclients.update"
	permission_delete = "gameclients.delete"
	action_permissions: dict[str, str] = {"setreference": "gameclients.setreference"}

	menu_label = "Clients"

	@staticmethod
	async def _getter_has_file_manifest(request, obj):
		return obj.file_manifest_id is not None

	@staticmethod
	async def _get_manifest_ident(request, obj):
		manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
		return manifest.ident if manifest else ""

	@staticmethod
	async def _getter_player_count(request, obj):
		state = request.app.state.parent_state
		core = state.core
		return core.player_count.get(obj.ident, 0)

	fields = [
		HasOne("game", key="game-model"),
		StringField("ident", label="ID", required=True, copy_to_clipboard=True),
		StringField("name", label="Name", required=True),
		StringField("short_name", label="Short name", required=True),
		BooleanField("reference", label="Reference", exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=_getter_has_file_manifest, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		ProgressFileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
		StringField("master_server_address", label="Master server address", exclude_from_list=True),
		StringField("master_server_enctypex_key", label="Master server key", exclude_from_list=True),
		IntegerField("player_count", label="Players", getter=_getter_player_count, exclude_from_edit=True, exclude_from_create=True)
	]

	'''async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def before_edit(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def _add_files(self, request: Request, data: dict[str, Any], obj: Any):
		file = data.get("file")
		if not file: return
		filename = file.get("filename")

		path = _temp_storage.base_dir / 'temp' / filename
		ident = await self.core.storage.add_files(path)

		storage_task = self.core.storage.get_task(ident)
		await storage_task.task
		task = await StorageTaskModel.get(ident=ident)
		if task.status == StorageTaskStatus.Done:
			manifest = await FileManifestModel.get(ident=ident)
			obj.file_manifest = manifest
			flash(request,f"Files have been added, a manifest '{ident}' has been created", category="success")
		else: flash(request,f"Files was not added: {task.error}", category="error")'''

	@row_action(
		name="set_reference",
		text="Set as reference",
		confirmation="Set this client as the reference client for its game?",
		submit_btn_text="Set as reference",
	)
	async def set_reference_row_action(self, request: Request, pk: Any) -> None:
		client = await GameClientModel.get_or_none(id=pk)
		if not client: return

		for c in await GameClientModel.filter(game__id=client.game_id).all():
			if c.reference:
				c.reference = False
				await c.save()
				break

		client.reference = True
		await client.save()


class GameModAPView(FileUploadAPView):

	permission_read = "gamemods.read"
	permission_create = "gamemods.create"
	permission_edit = "gamemods.update"
	permission_delete = "gamemods.delete"
	action_permissions: dict[str, str] = {"set_default": "gamemods.setdefault"}

	menu_label = "Mods"

	@staticmethod
	async def _getter_has_file_manifest(request, obj):
		return obj.file_manifest_id is not None

	@staticmethod
	async def _get_manifest_ident(request, obj):
		manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
		return manifest.ident if manifest else ""

	fields = [
		HasOne("game", key="game-model"),
		StringField("ident", label="ID", required=True),
		StringField("name", label="Name", required=True, copy_to_clipboard=True),
		StringField("version", label="Version", required=True),
		StringField("developer", label="Developer", required=True),
		BooleanField("default", label="Default", exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=_getter_has_file_manifest, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		ProgressFileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
	]

	'''async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def before_edit(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._add_files(request, data, obj)

	async def _add_files(self, request: Request, data: dict[str, Any], obj: Any):
		file = data.get("file")
		if not file: return
		filename = file.get("filename")

		path = _temp_storage.base_dir / 'temp' / filename
		ident = await self.core.storage.add_files(path)

		storage_task = self.core.storage.get_task(ident)
		await storage_task.task
		task = await StorageTaskModel.get(ident=ident)
		if task.status == StorageTaskStatus.Done:
			manifest = await FileManifestModel.get(ident=ident)
			obj.file_manifest = manifest
			flash(request,f"Files have been added, a manifest '{ident}' has been created", category="success")
		else: flash(request,f"Files was not added: {task.error}", category="error")'''

	@row_action(
		name="set_default",
		text="Set as default",
		confirmation="Set this mod as the default mod for its game?",
		submit_btn_text="Set as default",
	)
	async def _set_default_row_action(self, request: Request, pk: Any) -> None:
		mod = await GameModModel.get_or_none(id=pk)
		if not mod: return

		for c in await GameModModel.filter(game__id=mod.game_id).all():
			if c.default:
				c.default = False
				await c.save()
				break

		mod.default = True
		await mod.save()


class GameServerAPView(APView):

	permission_read = "gameservers.read"
	permission_create = "gameservers.create"
	permission_edit = "gameservers.update"
	permission_delete = "gameservers.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "Game servers"

	fields = [
		HasOne("client", key="game-client-model"),
		StringField("ident", label="ID", required=True, copy_to_clipboard=True),
		StringField("name", label="Name", required=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		StringField("address", label="IP address", exclude_from_list=True),
		IntegerField("query_port", label="Query port", exclude_from_list=True),
	]


class NewsAPView(APView):

	permission_read = "news.read"
	permission_create = "news.create"
	permission_edit = "news.update"
	permission_delete = "news.delete"
	action_permissions: dict[str, str] = {}

	class NewsMLTextInline(InlineModelView):

		model = NewsMLTextModel
		fk_attr = "news"
		fields = [
			EnumField("lang_code", enum=Language, label="Language", required=True),
			StringField("title", label="Title", required=True),
			TinyMCEEditorField("text", label="Text", version_tinymce="6.4", toolbar="undo redo | formatselect | bold italic backcolor forecolor fontsize | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | removeformat | link unlink", extra_options={"plugins": ["link", "lists", "autolink"], "default_link_target": "_blank", "link_assume_external_targets": True})
		]
		extra = 0
		menu_label = "Texts"

	menu_label = "News"

	@staticmethod
	async def _getter_title(request, obj):
		txt = await NewsMLTextModel.filter(news_id=obj.id).first()
		return "" if not txt else txt.title

	fields = [
		StringField("ident", label="ID", exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		StringField("title", label="Title", getter=_getter_title, exclude_from_edit=True, exclude_from_create=True),
		HasOne("account", key="account-model", label="Account", exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		StringField("account_name", label="Author", exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
	]

	inlines = [NewsMLTextInline]

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		admin_user = request.state.admin_user
		aid = admin_user.account_id

		if aid == 0:
			obj.account_id = None
			obj.account_name = "OPERATOR"
			return

		acc = await AccountModel.get_or_none(id=aid)

		if not acc:
			raise ActionFailed("The creator's account was not found")

		obj.account_id = acc.id
		obj.account_name = acc.name


@dataclass
class TagsField(TextAreaField):

	async def parse_form_data(self, request: Request, form_data):
		raw = str(form_data.get(self.id) or "")
		tags = []
		for tag in re.split(r"[,;\n]", raw):
			tag = tag.strip()
			if tag and tag.casefold() not in {item.casefold() for item in tags}:
				tags.append(tag)
		return tags

	async def parse_obj(self, request: Request, obj: Any):
		tags = getattr(obj, self.name, None) or []
		return ", ".join(str(tag) for tag in tags)


class GameMapAPView(FileUploadAPView):

	class ModeSizesInline(InlineModelView):
		model = GameMapModeSizeModel
		key = "game-map-mode-sizes"
		fk_attr = "game_map"
		fields = [
			StringField("mode", label="Game mode", required=True, help_text="For example: gpm_cq"),
			IntegerField("size", label="Size", required=True, help_text="For example: 16, 32 or 64"),
			FileField("preview", label="Mode / size preview", storage=_preview_storage, upload_folder="maps/modes", accept="image/png,image/jpeg,image/webp", max_size=_MAX_PREVIEW_SIZE),
		]
		extra = 1
		menu_label = "Modes and sizes"

	upload_scope = "gamemaps"
	permission_read = "gamemaps.read"
	permission_create = "gamemaps.create"
	permission_edit = "gamemaps.update"
	permission_delete = "gamemaps.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "Maps"

	@staticmethod
	async def _getter_has_file_manifest(request, obj):
		return obj.file_manifest_id is not None

	@staticmethod
	async def _get_manifest_ident(request, obj):
		manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
		return manifest.ident if manifest else ""

	fields = [
		HasOne("game", key="game-model"),
		StringField("ident", label="ID", required=True, copy_to_clipboard=True),
		StringField("name", label="Name", required=True, copy_to_clipboard=True),
		StringField("author", label="Author", required=True),
		StringField("version", label="Version", required=True),
		BooleanField("default", label="Default (required download)"),
		FileField("preview", label="Map preview", storage=_preview_storage, upload_folder="maps", accept="image/png,image/jpeg,image/webp", max_size=_MAX_PREVIEW_SIZE, exclude_from_list=True),
		TagsField("tags", label="Tags", help_text="Separate tags with commas or new lines", exclude_from_list=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=_getter_has_file_manifest, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		ProgressFileField(
			"file",
			label="Map files (ZIP)",
			storage=_temp_storage,
			upload_folder="temp",
			accept=".zip",
			max_size=_MAX_ARCHIVE_SIZE,
			extra={"nbl_upload_scope": "gamemaps"},
			exclude_from_list=True,
			exclude_from_detail=True
		),
	]

	inlines = [ModeSizesInline]


class PermanentNotificationAPView(APView):

	permission_read = "permanentnotifications.read"
	permission_create = "permanentnotifications.create"
	permission_edit = "permanentnotifications.update"
	permission_delete = "permanentnotifications.delete"
	action_permissions: dict[str, str] = {}

	class TranslationInline(InlineModelView):
		model = PermanentNotificationMLTextModel
		fk_attr = "notification"
		fields = [
			EnumField("lang_code", enum=Language, label="Language", required=True),
			TextAreaField("text", label="Banner text", required=True),
		]
		extra = 0
		menu_label = "Translations"

	menu_label = "Permanent notifications"

	@staticmethod
	async def _getter_text(request: Request, obj: Any):
		translation = await PermanentNotificationMLTextModel.filter(
			notification_id=obj.id,
			lang_code=Language.en,
		).first()
		if not translation:
			translation = await PermanentNotificationMLTextModel.filter(notification_id=obj.id).first()
		if not translation:
			return "No translations"
		text = translation.text.replace("\n", " ").strip()
		return text if len(text) <= 120 else text[:117] + "..."

	fields = [
		IntegerField("id", label="ID", read_only=True, exclude_from_create=True, exclude_from_edit=True),
		BooleanField("is_critical", label="Critical banner"),
		StringField("text", label="Text preview", getter=_getter_text, exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_create=True, exclude_from_edit=True),
	]

	inlines = [TranslationInline]
