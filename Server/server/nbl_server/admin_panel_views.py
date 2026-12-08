from tessellock.admin_panel_views.ap_view import APView, InlineModelView
from starlette_admin.fields import *
from starlette_admin import CustomView, StatWidget, RowWidget, HtmlWidget
from .models import FileManifestModel, StorageTaskModel, FileModel, GameModModel, GameClientModel, GameMLTextModel, NewsMLTextModel, GameMapModeSizeModel, MapDescriptionMLTextModel, GameMapModel, PermanentNotificationModel, PermanentNotificationMLTextModel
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
from uuid import uuid4, UUID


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

	async def parse_form_data(self, request: Request, form_data):
		return None

	async def validate(self, request: Request, value: Any, form_values: dict[str, Any]) -> None:
		return None


class FileUploadAPView(APView):

	upload_scope: str

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._prepare_file_processing(request, action="create")

	async def before_edit(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._prepare_file_processing(request, action="edit")

	async def after_create(self, request: Request, obj: Any) -> None:
		await self._start_file_processing(request, obj)

	async def after_edit(self, request: Request, obj: Any) -> None:
		await self._start_file_processing(request, obj)

	async def _prepare_file_processing(self, request: Request, *, action: str) -> None:
		form = await request.form()
		upload_id = str(form.get("__nbl_upload_id") or "").strip()
		if not upload_id:
			return
		if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
			raise ActionFailed("Upload identifier is invalid")
		manager = getattr(request.app.state, "nbl_upload_manager", None)
		if manager is None:
			raise ActionFailed("Resumable upload service is not initialized")
		try:
			path = await manager.get_completed_path(
				upload_id,
				request.state.admin_user,
				scope=self.upload_scope,
				action=action,
			)
		except HTTPException as exc:
			raise ActionFailed(str(exc.detail)) from exc
		request.state.nbl_archive_path = path
		request.state.nbl_resumable_upload_id = upload_id
		tracking_id = request.headers.get("x-nbl-upload-id", "")
		try:
			tracking_id = UUID(hex=tracking_id).hex
		except (ValueError, TypeError, AttributeError):
			tracking_id = uuid4().hex
		request.state.nbl_upload_tracking_id = tracking_id

	async def _start_file_processing(self, request: Request, obj: Any) -> None:
		path = getattr(request.state, "nbl_archive_path", None)
		if path is None:
			return
		manager = getattr(request.app.state, "nbl_upload_manager", None)
		upload_id = getattr(request.state, "nbl_resumable_upload_id", None)
		try:
			ident = await self.core.storage.add_files(
				path, target=obj, tracking_id=getattr(request.state, "nbl_upload_tracking_id", None)
			)
		except Exception as exc:
			path.unlink(missing_ok=True)
			if manager is not None and upload_id:
				await manager.forget(upload_id, delete_final=True)
			raise ActionFailed(f"Could not queue archive processing: {exc}") from exc
		if manager is not None and upload_id:
			await manager.forget(upload_id, delete_final=False)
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
		display_name = "disclaimers"

	menu_label = "Games"
	upload_scope = "games"
	display_name = "game"

	fields = [
		StringField("ident", label="ID", required=True),
		StringField("name", label="Name", required=True, copy_to_clipboard=True),
		StringField("short_name", label="Short name", required=True, copy_to_clipboard=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=lambda request, obj: obj.file_manifest_id is not None, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		ProgressFileField("file", label="Game files", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, extra={"nbl_upload_scope": "games"}, exclude_from_list=True, exclude_from_detail=True),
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

class FileManifestAPView(APView):

	class FilesInline(InlineModelView):
		model = FileModel
		key = "manifest-files"

		fk_attr = "manifest_id"
		menu_label = "Files"
		display_name = "file"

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

	inlines = [FilesInline]

	fields = [
		StringField("ident", label="ID", read_only=True, copy_to_clipboard=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
	]

	def can_create(self, request: Request) -> bool:
		return False

	async def before_delete(self, request: Request, obj: Any) -> None:
		await self.core.storage.remove_files(obj)


class GameClientAPView(FileUploadAPView):

	permission_read = "gameclients.read"
	permission_create = "gameclients.create"
	permission_edit = "gameclients.update"
	permission_delete = "gameclients.delete"
	action_permissions: dict[str, str] = {"setreference": "gameclients.setreference"}

	menu_label = "Clients"
	display_name = "client"
	upload_scope = "gameclients"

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
		ProgressFileField("file", label="Game files", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, extra={"nbl_upload_scope": "gameclients"}, exclude_from_list=True, exclude_from_detail=True),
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
	display_name = "mod"
	upload_scope = "gamemods"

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
		ProgressFileField("file", label="Game files", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, extra={"nbl_upload_scope": "gamemods"}, exclude_from_list=True, exclude_from_detail=True),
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
	display_name = "server"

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
		display_name = "text"

	menu_label = "News"
	display_name = "news"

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

	class MapDescriptionMLTextInline(InlineModelView):

		model = MapDescriptionMLTextModel
		fk_attr = "map"
		fields = [
			EnumField("lang_code", enum=Language, label="Language", required=True),
			TinyMCEEditorField("text", label="Text", version_tinymce="6.4", toolbar="undo redo | formatselect | bold italic backcolor forecolor fontsize | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | removeformat | link unlink", extra_options={"plugins": ["link", "lists", "autolink"], "default_link_target": "_blank", "link_assume_external_targets": True})
		]
		extra = 0
		menu_label = "Map descriptions"
		display_name = "map description"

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
		menu_label = "Modes"
		display_name = "mode"

	upload_scope = "gamemaps"
	permission_read = "gamemaps.read"
	permission_create = "gamemaps.create"
	permission_edit = "gamemaps.update"
	permission_delete = "gamemaps.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "Maps"
	display_name = "map"

	@staticmethod
	async def _getter_has_file_manifest(request, obj):
		return obj.file_manifest_id is not None

	@staticmethod
	async def _get_manifest_ident(request, obj):
		manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
		return manifest.ident if manifest else ""

	fields = [
		HasOne("game_mod", key="game-mod-model"),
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
		ProgressFileField("file", label="Map files", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, extra={"nbl_upload_scope": "gamemaps"}, exclude_from_list=True, exclude_from_detail=True),
	]

	inlines = [ModeSizesInline, MapDescriptionMLTextInline]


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
			TinyMCEEditorField("text", label="Banner text", version_tinymce="6.4", toolbar="undo redo | formatselect | bold italic backcolor forecolor fontsize | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | removeformat | link unlink", extra_options={"plugins": ["link", "lists", "autolink"], "default_link_target": "_blank", "link_assume_external_targets": True}),
		]
		extra = 0
		menu_label = "Notification texts"
		display_name = "text"

	menu_label = "Permanent notifications"
	display_name = "notification"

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
		BooleanField("is_critical", label="Critical", help_text="Contains rather important information compared to other notifications. Banner should be displayed in a different style"),
		StringField("text", label="Text preview", getter=_getter_text, exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_create=True, exclude_from_edit=True),
	]

	inlines = [TranslationInline]
