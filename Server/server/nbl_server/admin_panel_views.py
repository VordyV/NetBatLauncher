from tessellock.admin_panel_views.ap_view import APView, InlineModelView
from starlette_admin.fields import *
from starlette_admin import CustomView, StatWidget, RowWidget, HtmlWidget
from .models import FileManifestModel, StorageTaskModel, FileModel, GameModModel, GameClientModel, GameMLTextModel, NewsMLTextModel
from tessellock.models import AccountModel
from starlette_admin.storage import LocalStorage
from starlette.exceptions import HTTPException
from starlette_admin.flash import flash
from .storage_task_status import StorageTaskStatus
from starlette_admin.exceptions import ActionFailed
from starlette_admin.actions import row_action
from .language import Language
from starlette_admin.exceptions import FormValidationError
import os


_MAX_ARCHIVE_SIZE = 6 * 1024 ** 3

_temp_storage = LocalStorage(base_dir=os.getenv("STORAGE_DIR"), name="temp")

async def _get_manifest_ident(request, obj):
	manifest = await FileManifestModel.get_or_none(id=obj.file_manifest_id)
	return manifest.ident if manifest else ""

async def _getter_sts_status(request: Request, obj):
	return obj.status.name

class GameAPView(APView):

	permission_read = "games.read"
	permission_create = "games.create"
	permission_edit = "games.update"
	permission_delete = "games.delete"
	action_permissions: dict[str, str] = {}

	class GameDisclaimerTextInline(InlineModelView):

		model = GameMLTextModel
		fk_attr = "game"
		fields = [EnumField("lang_code", enum=Language, label="Language", required=True), TinyMCEEditorField("text", label="Text", required=True, version_tinymce="6.4", toolbar="undo redo | formatselect | bold italic backcolor forecolor fontsize | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | removeformat | link unlink", extra_options={"plugins": ["link", "lists", "autolink"], "default_link_target": "_blank", "link_assume_external_targets": True})]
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
		FileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
	]

	inlines = [GameDisclaimerTextInline]

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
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

		#flash(request,f"A storage task '{ident}' was created", category="info")

class StorageTaskAPView(APView):

	permission_read = "storage.tasks.read"
	action_permissions: dict[str, str] = {}

	menu_label = "Storage tasks"

	@staticmethod
	async def _getter_status(request, obj):
		return obj.status.name

	fields = [
		StringField("ident", label="ID", copy_to_clipboard=True),
		StringField("status", label="Status", getter=_getter_status),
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


class GameClientAPView(APView):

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

	fields = [
		HasOne("game", key="game-model"),
		StringField("ident", label="ID", required=True),
		StringField("name", label="Name", required=True, copy_to_clipboard=True),
		StringField("short_name", label="Short name", required=True, copy_to_clipboard=True),
		BooleanField("reference", label="Reference", exclude_from_create=True, exclude_from_edit=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		BooleanField("has_file_manifest", label="Files added", getter=_getter_has_file_manifest, read_only=True, exclude_from_create=True, exclude_from_edit=True),
		StringField("file_manifest", label="Manifest ID", getter=_get_manifest_ident, copy_to_clipboard=True, exclude_from_create=True, exclude_from_edit=True, exclude_from_list=True),
		FileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
		StringField("master_server_address", label="Master server address", exclude_from_list=True),
		StringField("master_server_enctypex_key", label="Master server key", exclude_from_list=True),
	]

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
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


class GameModAPView(APView):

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
		FileField("file", label="Game files", storage=_temp_storage, upload_folder="temp", accept=".zip", max_size=_MAX_ARCHIVE_SIZE, exclude_from_list=True, exclude_from_detail=True),
	]

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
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
		HasOne("game", key="game-model"),
		HasOne("client", key="game-client-model"),
		StringField("ident", label="ID", required=True, copy_to_clipboard=True),
		StringField("name", label="Name", required=True),
		DateTimeField("created_at", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("modified", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		StringField("address", label="IP address", exclude_from_list=True),
		IntegerField("query_port", label="Query port", exclude_from_list=True),
	]


class GameServerDataAPView(APView):

	permission_read = "gameserverdata.read"
	action_permissions: dict[str, str] = {}

	menu_label = "Game server data"

	fields = [
		"client",
		StringField("name", label="Name"),
		IPAddressField("address", label="IP Address"),
		IntegerField("query_port", label="Query port"),
		DateTimeField("created_at", label="Added on"),
	]

	def can_create(self, request: Request) -> bool: return False
	def can_edit(self, request: Request) -> bool: return False
	def can_delete(self, request: Request) -> bool: return False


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

	fields = [
		StringField("ident", label="ID", exclude_from_edit=True, exclude_from_create=True),
		HasOne("account", key="account-model", label="Account", exclude_from_edit=True, exclude_from_create=True),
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