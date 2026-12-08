import os
import uuid
from .storage_task_status import StorageTaskStatus
from tortoise.models import Model
from tortoise import fields
from .language import Language
from html import escape

_PREFIX_MODEL = "nbl"

class MultiLangText(Model):
	id = fields.IntField(primary_key=True)
	lang_code = fields.CharEnumField(Language, unique=True)
	text = fields.TextField()

	class Meta:
		abstract = True

class FileModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, unique=True, index=True)
	filename = fields.CharField(max_length=128)
	local_path = fields.CharField(max_length=255, null=True)
	manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL, related_name="files")
	checksum_sha256 = fields.CharField(max_length=255)
	storage = fields.CharField(max_length=64)
	path = fields.CharField(max_length=255)
	created_at = fields.DatetimeField(db_default=fields.Now())
	size = fields.IntField()

	class Meta:
		table=f"{_PREFIX_MODEL}_file"

	def __admin_repr__(self, request) -> str: return self.ident

class FileManifestModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, unique=True, index=True)
	created_at = fields.DatetimeField(db_default=fields.Now())
	files: fields.ReverseRelation["FileModel"]

	class Meta:
		table=f"{_PREFIX_MODEL}_file_manifest"

	def __admin_repr__(self, request) -> str: return self.ident

class GameModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, unique=True, index=True)
	name = fields.CharField(max_length=128)
	short_name = fields.CharField(max_length=64)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	file_manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL)

	class Meta:
		table=f"{_PREFIX_MODEL}_game"

	def __admin_repr__(self, request) -> str: return self.name

class GameMLTextModel(MultiLangText):
	game = fields.ForeignKeyField("models.GameModel")

	class Meta:
		table=f"{_PREFIX_MODEL}_game_mlt"
		unique_together = (("game", "lang_code"),)

class StorageTaskModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, unique=True, index=True)
	status = fields.IntEnumField(StorageTaskStatus)
	error = fields.CharField(max_length=255, null=True)
	created_at = fields.DatetimeField(db_default=fields.Now())
	traceback = fields.TextField(null=True)

	class Meta:
		table=f"{_PREFIX_MODEL}_storage_task"

class GameClientModel(Model):
	id = fields.IntField(primary_key=True)
	game = fields.ForeignKeyField("models.GameModel", on_delete=fields.CASCADE)
	ident = fields.CharField(max_length=64, index=True)
	name = fields.CharField(max_length=128)
	short_name = fields.CharField(max_length=64)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	file_manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL)
	master_server_address = fields.CharField(max_length=64, null=True)
	master_server_enctypex_key = fields.CharField(max_length=64, null=True)
	reference = fields.BooleanField(default=False)

	class Meta:
		table=f"{_PREFIX_MODEL}_game_client"
		unique_together = (("game", "ident"),)

	async def __admin_repr__(self, request) -> str:
		await self.fetch_related("game")
		return f"{self.game.name} - {self.name}"

class GameServerModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, index=True)
	client = fields.ForeignKeyField("models.GameClientModel", on_delete=fields.CASCADE)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	address = fields.CharField(max_length=15)
	query_port = fields.IntField()
	name = fields.CharField(max_length=128)

	class Meta:
		table=f"{_PREFIX_MODEL}_game_server"
		unique_together = (("client", "address", "query_port"),)

class GameModModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, index=True)
	game = fields.ForeignKeyField("models.GameModel", on_delete=fields.CASCADE)
	name = fields.CharField(max_length=128)
	version = fields.CharField(max_length=16)
	developer = fields.CharField(max_length=128)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	default = fields.BooleanField(default=False)
	file_manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL)

	class Meta:
		table=f"{_PREFIX_MODEL}_game_mod"
		unique_together = (("game", "ident"),)

	def __admin_repr__(self, request) -> str: return f"{self.name}"

class ManifestFileDownloadSession(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.UUIDField(unique=True, default=uuid.uuid4, index=True)
	manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL)
	completed = fields.BooleanField()
	created_at = fields.DatetimeField(db_default=fields.Now())
	completed_on = fields.DatetimeField(null=True)
	country = fields.CharField(max_length=64, null=True)
	city = fields.CharField(max_length=64, null=True)
	possible_vpn = fields.BooleanField()
	client_version = fields.CharField(max_length=8, null=True)
	client_id = fields.CharField(max_length=32, null=True)
	os = fields.CharField(max_length=16, null=True)

	class Meta:
		table=f"{_PREFIX_MODEL}_mfds"

class NewsModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.UUIDField(unique=True, default=uuid.uuid4, index=True)
	account = fields.ForeignKeyField("models.AccountModel", null=True, on_delete=fields.NO_ACTION)
	account_name = fields.CharField(max_length=32)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	image = fields.JSONField(null=True)

	class Meta:
		table=f"{_PREFIX_MODEL}_news"

class NewsMLTextModel(MultiLangText):
	news = fields.ForeignKeyField("models.NewsModel")
	title = fields.CharField(max_length=128)

	class Meta:
		table=f"{_PREFIX_MODEL}_news_mlt"
		unique_together = (("news", "lang_code"),)

	#def __admin_repr__(self, request) -> str: return f"{self.name}"

class GameMapModel(Model):
	id = fields.IntField(primary_key=True)
	ident = fields.CharField(max_length=64, index=True)
	game_mod = fields.ForeignKeyField("models.GameModModel", on_delete=fields.CASCADE, related_name="maps", null=True)
	name = fields.CharField(max_length=128)
	author = fields.CharField(max_length=128)
	version = fields.CharField(max_length=16)
	default = fields.BooleanField(default=False)
	preview = fields.JSONField(null=True)
	tags = fields.JSONField(default=list)
	file_manifest = fields.ForeignKeyField("models.FileManifestModel", null=True, on_delete=fields.SET_NULL)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)
	mode_sizes: fields.ReverseRelation["GameMapModeSizeModel"]

	class Meta:
		table=f"{_PREFIX_MODEL}_game_map"
		unique_together = (("game_mod", "ident"),)

	def __admin_repr__(self, request) -> str: return self.name

class MapDescriptionMLTextModel(MultiLangText):
	map = fields.ForeignKeyField("models.GameMapModel")

	class Meta:
		table=f"{_PREFIX_MODEL}_map_description_mlt"
		unique_together = (("map", "lang_code"),)

class GameMapModeSizeModel(Model):
	id = fields.IntField(primary_key=True)
	game_map = fields.ForeignKeyField("models.GameMapModel", on_delete=fields.CASCADE, related_name="mode_sizes")
	mode = fields.CharField(max_length=32)
	size = fields.IntField()
	preview = fields.JSONField(null=True)

	class Meta:
		table=f"{_PREFIX_MODEL}_game_map_mode_size"
		unique_together = (("game_map", "mode", "size"),)

	def __admin_repr__(self, request) -> str: return f"{self.mode} - {self.size}"

class PermanentNotificationModel(Model):
	id = fields.IntField(primary_key=True)
	is_critical = fields.BooleanField(default=False)
	created_at = fields.DatetimeField(db_default=fields.Now())
	modified = fields.DatetimeField(auto_now=True)

	class Meta:
		table=f"{_PREFIX_MODEL}_perm_notifi"

class PermanentNotificationMLTextModel(MultiLangText):
	notification = fields.ForeignKeyField("models.PermanentNotificationModel")

	class Meta:
		table=f"{_PREFIX_MODEL}_perm_notifi_mlt"
		unique_together = (("notification", "lang_code"),)