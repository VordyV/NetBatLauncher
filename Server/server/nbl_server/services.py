from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo
import os
import uuid
from .language import Language
from .chronicle_types import (
    CreateGameClientChronicleType, UpdateGameClientChronicleType,
    DeleteGameClientChronicleType, SetGameClientReferenceChronicleType,
    CreateGameModChronicleType, UpdateGameModChronicleType,
    DeleteGameModChronicleType, SetGameModDefaultChronicleType,
    CreateGameServerChronicleType, UpdateGameServerChronicleType,
    DeleteGameServerChronicleType, CreateManifestDownloadSessionChronicleType,
    CompleteManifestDownloadSessionChronicleType, SetGameDisclaimerChronicleType,
    DeleteGameDisclaimerChronicleType, SetNewsTranslationChronicleType,
    DeleteNewsTranslationChronicleType, CreateGameMapChronicleType,
    UpdateGameMapChronicleType, DeleteGameMapChronicleType,
    SetGameMapDefaultChronicleType, SetGameMapDescriptionChronicleType,
    DeleteGameMapDescriptionChronicleType, SetGameMapModeSizeChronicleType,
    DeleteGameMapModeSizeChronicleType, SetPermanentNotificationTranslationChronicleType,
    DeletePermanentNotificationTranslationChronicleType,
)
from .models import (
	FileManifestModel, FileModel, GameClientModel, GameMapModeSizeModel,
	GameMapModel, GameMLTextModel, GameModModel, GameModel, GameServerModel,
	ManifestFileDownloadSession, MapDescriptionMLTextModel, NewsMLTextModel,
	NewsModel, PermanentNotificationMLTextModel, PermanentNotificationModel,
	StorageTaskModel,
)
from .schemes import (
	FileDownloadData, Game, GameClient, GameClients, GameDisclaimer,
	GameMapInfo, GameMapModeInfo, GameMapSizeInfo, GameMapsInfo, GameMod,
	GameMods, GameServerData, GameServers, Games, ManifestFileData,
	ManifestTask, NewsData, NewsImageData, PermanentNotificationResponse,
)
from .service import ModelService
from .service_exceptions import (
	GameClientNotFoundSException, GameMapNotFoundSException,
	GameModNotFoundSException, GameNotFoundSException,
	GameServerAddressPortDuplSException, ManifestNotFoundSException,
	ModelIdentAmbiguousSException,
)
from .storage_task_status import StorageTaskStatus
from loguru import logger


def _now() -> datetime:
	return datetime.now(ZoneInfo(os.getenv("TIMEZONE", "Europe/Moscow")))

async def _fetch_page(query: Any, order_by: tuple[str, ...], limit: int | None, offset: int) -> tuple[list[Any], int]:
	total = await query.count()
	query = query.order_by(*order_by)
	if offset:
		query = query.offset(offset)
	if limit is not None:
		query = query.limit(limit)
	return await query.all(), total


@dataclass(frozen=True)
class ManifestInfo:
	id: int
	ident: str
	files: list[ManifestFileData]
	size: int


@dataclass(frozen=True)
class GameClientMonitoringInfo:
	game_ident: str
	ident: str
	master_server_address: str | None
	master_server_enctypex_key: str | None


class GameService(ModelService[GameModel]):
	model = GameModel
	not_found_exception = GameNotFoundSException

	def _schema(self, ident: str, name: str, short_name: str, file_manifest_id: int | None,
		default_mod_ident: str | None = None, reference_client_ident: str | None = None,
		default_maps: list[GameMapInfo] | None = None) -> Game:
		return Game(
			ident=ident,
			name=name,
			short_name=short_name,
			files=file_manifest_id is not None,
			default_mod_id=default_mod_ident,
			reference_client_id=reference_client_ident,
			default_maps=[item.mapid for item in default_maps] if default_maps else None,
		)

	async def get(self, ident: str) -> Game:
		game = await self.get_by_ident(ident)
		default_mods = await GameModModel.filter(game_id=game.id, default=True).limit(2).all()
		reference_clients = await GameClientModel.filter(game_id=game.id, reference=True).limit(2).all()
		if len(default_mods) > 1 or len(reference_clients) > 1:
			raise ModelIdentAmbiguousSException(f"Game '{ident}' has multiple default mods or reference clients")
		default_mod = default_mods[0] if default_mods else None
		reference_client = reference_clients[0] if reference_clients else None
		default_maps = {}
		if default_mod:
			default_maps = await self.core.game_map_service.get_default_by_mod_ids([default_mod.id])
		return self._schema(
			game.ident, game.name, game.short_name, game.file_manifest_id,
			default_mod.ident if default_mod else None,
			reference_client.ident if reference_client else None,
			default_maps.get(default_mod.id) if default_mod else None,
		)

	async def get_all(self) -> Games:
		games = await GameModel.all().order_by("name", "id")
		if not games:
			return Games(games=[])
		game_ids = [item.id for item in games]
		default_mods = await GameModModel.filter(game_id__in=game_ids, default=True).all()
		reference_clients = await GameClientModel.filter(game_id__in=game_ids, reference=True).all()
		mods_by_game = {}
		clients_by_game = {}
		for item in default_mods:
			if item.game_id in mods_by_game:
				raise ModelIdentAmbiguousSException(f"Game id {item.game_id} has multiple default mods")
			mods_by_game[item.game_id] = item
		for item in reference_clients:
			if item.game_id in clients_by_game:
				raise ModelIdentAmbiguousSException(f"Game id {item.game_id} has multiple reference clients")
			clients_by_game[item.game_id] = item
		maps_by_mod = await self.core.game_map_service.get_default_by_mod_ids([item.id for item in default_mods])
		return Games(games=[
			self._schema(
				game.ident, game.name, game.short_name, game.file_manifest_id,
				mods_by_game[game.id].ident if game.id in mods_by_game else None,
				clients_by_game[game.id].ident if game.id in clients_by_game else None,
				maps_by_mod.get(mods_by_game[game.id].id) if game.id in mods_by_game else None,
			)
			for game in games
		])

	async def get_page(self, limit: int | None, offset: int = 0) -> tuple[Games, int]:
		games, total = await _fetch_page(GameModel.all(), ("name", "id"), limit, offset)
		if not games:
			return Games(games=[]), total
		game_ids = [game.id for game in games]
		default_mods = await GameModModel.filter(game_id__in=game_ids, default=True).all()
		reference_clients = await GameClientModel.filter(game_id__in=game_ids, reference=True).all()
		mods_by_game = {}
		clients_by_game = {}
		for item in default_mods:
			if item.game_id in mods_by_game:
				raise ModelIdentAmbiguousSException(f"Game id {item.game_id} has multiple default mods")
			mods_by_game[item.game_id] = item
		for item in reference_clients:
			if item.game_id in clients_by_game:
				raise ModelIdentAmbiguousSException(f"Game id {item.game_id} has multiple reference clients")
			clients_by_game[item.game_id] = item
		maps_by_mod = await self.core.game_map_service.get_default_by_mod_ids([item.id for item in default_mods])
		return Games(games=[
			self._schema(
				game.ident, game.name, game.short_name, game.file_manifest_id,
				mods_by_game[game.id].ident if game.id in mods_by_game else None,
				clients_by_game[game.id].ident if game.id in clients_by_game else None,
				maps_by_mod.get(mods_by_game[game.id].id) if game.id in mods_by_game else None,
			)
			for game in games
		]), total


class GameClientService(ModelService[GameClientModel]):
	model = GameClientModel
	not_found_exception = GameClientNotFoundSException

	async def get_by_game_ident(self, game_ident: str, client_ident: str) -> GameClientModel:
		return await self.get_by_ident(client_ident, game__ident=game_ident)

	def _schema(self, ident: str, name: str, short_name: str, file_manifest_id: int | None,
		reference: bool, master_server_address: str | None,
		master_server_enctypex_key: str | None) -> GameClient:
		return GameClient(
			ident=ident,
			name=name,
			short_name=short_name,
			files=file_manifest_id is not None,
			reference=reference,
			ms_address=master_server_address,
			ms_enckey=master_server_enctypex_key,
		)

	async def get(self, game_ident: str, client_ident: str) -> GameClient:
		item = await self.get_by_game_ident(game_ident, client_ident)
		return self._schema(
			item.ident, item.name, item.short_name, item.file_manifest_id, item.reference,
			item.master_server_address, item.master_server_enctypex_key,
		)

	async def create_for_game(self, game_ident: str, ident: str, name: str, short_name: str,
		reference: bool = False, master_server_address: str | None = None,
		master_server_enctypex_key: str | None = None, file_manifest_id: int | None = None) -> GameClientModel:
		game = await self.core.game_service.get_by_ident(game_ident)
		client = await self.create(
			game_id=game.id,
			ident=ident,
			name=name,
			short_name=short_name,
			reference=False,
			master_server_address=master_server_address,
			master_server_enctypex_key=master_server_enctypex_key,
			file_manifest_id=file_manifest_id,
		)
		logger.debug(
			"Game client created: game_ident={}, client_ident={}, name={}, reference={}, file_manifest_id={}",
			game_ident, ident, name, reference, file_manifest_id,
		)
		self.core.tsl.chronicle_service.add(CreateGameClientChronicleType(
			game_ident=game_ident, client_ident=ident, name=name, short_name=short_name,
			reference=client.reference, master_server_address=master_server_address,
			master_server_enctypex_key_set=master_server_enctypex_key is not None,
			file_manifest_id=file_manifest_id, initiator="SYSTEM",
		))
		return await self.set_reference(game_ident, ident) if reference else client

	async def update_for_game(self, game_ident: str, client_ident: str, **values: Any) -> GameClientModel:
		client = await self.get_by_game_ident(game_ident, client_ident)
		updated = await self.update_by_id(client.id, **values)
		logger.debug("Game client updated: game_ident={}, client_ident={}, updated_fields={}", game_ident, client_ident, sorted(values))
		self.core.tsl.chronicle_service.add(UpdateGameClientChronicleType(
			game_ident=game_ident, client_ident=client_ident,
			new_name=values.get("name"), new_short_name=values.get("short_name"),
			new_master_server_address=values.get("master_server_address"),
			master_server_enctypex_key_changed=(values["master_server_enctypex_key"] != client.master_server_enctypex_key) if "master_server_enctypex_key" in values else None,
			new_reference=values.get("reference"), new_file_manifest_id=values.get("file_manifest_id"),
			initiator="SYSTEM",
		))
		return updated

	async def delete_for_game(self, game_ident: str, client_ident: str) -> bool:
		client = await self.get_by_game_ident(game_ident, client_ident)
		deleted = await self.delete_by_id(client.id)
		logger.debug("Game client deleted: game_ident={}, client_ident={}, deleted={}", game_ident, client_ident, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameClientChronicleType(
				game_ident=game_ident, client_ident=client_ident, initiator="SYSTEM",
			))
		return deleted

	async def set_reference(self, game_ident: str, client_ident: str, reference: bool = True) -> GameClientModel:
		client = await self.get_by_game_ident(game_ident, client_ident)
		if reference:
			await GameClientModel.filter(game_id=client.game_id).update(reference=False)
		updated = await self.update_by_id(client.id, reference=reference)
		logger.info("Game client reference status changed: game_ident={}, client_ident={}, reference={}", game_ident, client_ident, reference)
		self.core.tsl.chronicle_service.add(SetGameClientReferenceChronicleType(
			game_ident=game_ident, client_ident=client_ident, reference=reference, initiator="SYSTEM",
		))
		return updated

	async def get_page(self, limit: int | None, offset: int = 0, game_ident: str | None = None) -> tuple[GameClients, int]:
		if game_ident is None:
			query = GameClientModel.all()
		else:
			game = await self.core.game_service.get_by_ident(game_ident)
			query = GameClientModel.filter(game_id=game.id)
		clients, total = await _fetch_page(query, ("name", "id"), limit, offset)
		return GameClients(
			gameid=game_ident,
			clients=[
				self._schema(
					item.ident, item.name, item.short_name, item.file_manifest_id, item.reference,
					item.master_server_address, item.master_server_enctypex_key,
				)
				for item in clients
			],
		), total

	async def get_all(self, game_ident: str | None = None) -> GameClients:
		result, _ = await self.get_page(limit=None, offset=0, game_ident=game_ident)
		return result

	async def get_all_for_monitoring(self) -> list[GameClientMonitoringInfo]:
		clients = await GameClientModel.all().select_related("game").order_by("game_id", "id")
		return [
			GameClientMonitoringInfo(
				game_ident=item.game.ident,
				ident=item.ident,
				master_server_address=item.master_server_address,
				master_server_enctypex_key=item.master_server_enctypex_key,
			)
			for item in clients
		]


class GameModService(ModelService[GameModModel]):
	model = GameModModel
	not_found_exception = GameModNotFoundSException

	async def get_by_game_ident(self, game_ident: str, mod_ident: str) -> GameModModel:
		return await self.get_by_ident(mod_ident, game__ident=game_ident)

	def _schema(self, ident: str, name: str, version: str, developer: str, file_manifest_id: int | None, default: bool) -> GameMod:
		return GameMod(
			modid=ident,
			name=name,
			version=version,
			developer=developer,
			files=file_manifest_id is not None,
			default=default,
		)

	async def get(self, game_ident: str, mod_ident: str) -> GameMod:
		item = await self.get_by_game_ident(game_ident, mod_ident)
		return self._schema(item.ident, item.name, item.version, item.developer, item.file_manifest_id, item.default)

	async def create_for_game(self, game_ident: str, ident: str, name: str, version: str,
		developer: str, default: bool = False, file_manifest_id: int | None = None) -> GameModModel:
		game = await self.core.game_service.get_by_ident(game_ident)
		mod = await self.create(
			game_id=game.id,
			ident=ident,
			name=name,
			version=version,
			developer=developer,
			default=False,
			file_manifest_id=file_manifest_id,
		)
		logger.debug("Game mod created: game_ident={}, mod_ident={}, name={}, version={}, default={}, file_manifest_id={}", game_ident, ident, name, version, default, file_manifest_id)
		self.core.tsl.chronicle_service.add(CreateGameModChronicleType(
			game_ident=game_ident, mod_ident=ident, name=name, version=version,
			developer=developer, default=mod.default, file_manifest_id=file_manifest_id,
			initiator="SYSTEM",
		))
		return await self.set_default(game_ident, ident) if default else mod

	async def update_for_game(self, game_ident: str, mod_ident: str, **values: Any) -> GameModModel:
		mod = await self.get_by_game_ident(game_ident, mod_ident)
		updated = await self.update_by_id(mod.id, **values)
		logger.debug("Game mod updated: game_ident={}, mod_ident={}, updated_fields={}", game_ident, mod_ident, sorted(values))
		self.core.tsl.chronicle_service.add(UpdateGameModChronicleType(
			game_ident=game_ident, mod_ident=mod_ident,
			new_ident=values.get("ident"), new_name=values.get("name"),
			new_version=values.get("version"), new_developer=values.get("developer"),
			new_default=values.get("default"), new_file_manifest_id=values.get("file_manifest_id"),
			initiator="SYSTEM",
		))
		return updated

	async def delete_for_game(self, game_ident: str, mod_ident: str) -> bool:
		mod = await self.get_by_game_ident(game_ident, mod_ident)
		deleted = await self.delete_by_id(mod.id)
		logger.debug("Game mod deleted: game_ident={}, mod_ident={}, deleted={}", game_ident, mod_ident, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameModChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, initiator="SYSTEM",
			))
		return deleted

	async def set_default(self, game_ident: str, mod_ident: str, default: bool = True) -> GameModModel:
		mod = await self.get_by_game_ident(game_ident, mod_ident)
		if default:
			await GameModModel.filter(game_id=mod.game_id).update(default=False)
		updated = await self.update_by_id(mod.id, default=default)
		logger.info("Game mod default status changed: game_ident={}, mod_ident={}, default={}", game_ident, mod_ident, default)
		self.core.tsl.chronicle_service.add(SetGameModDefaultChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, default=default, initiator="SYSTEM",
		))
		return updated

	async def get_page(self, game_ident: str, limit: int | None, offset: int = 0) -> tuple[GameMods, int]:
		game = await self.core.game_service.get_by_ident(game_ident)
		mods, total = await _fetch_page(
			GameModModel.filter(game_id=game.id), ("-default", "name", "id"), limit, offset
		)
		return GameMods(mods=[
			self._schema(item.ident, item.name, item.version, item.developer, item.file_manifest_id, item.default)
			for item in mods
		]), total

	async def get_all(self, game_ident: str) -> GameMods:
		result, _ = await self.get_page(game_ident, limit=None, offset=0)
		return result


class GameServerService(ModelService[GameServerModel]):
	model = GameServerModel

	def _schema(self, address: str, query_port: int, name: str | None, client_ident: str) -> GameServerData:
		return GameServerData(address=address, query_port=query_port, name=name, clientid=client_ident)

	async def get_by_client_ident(self, game_ident: str, client_ident: str, server_ident: str) -> GameServerModel:
		return await self.get_by_ident(
			server_ident,
			client__game__ident=game_ident,
			client__ident=client_ident,
		)

	def _query(self, game_ident: str, client_ident: str | None = None) -> Any:
		query = GameServerModel.filter(client__game__ident=game_ident)
		if client_ident is not None:
			query = query.filter(client__ident=client_ident)
		return query

	async def get_page(self, game_ident: str, limit: int | None, offset: int = 0, client_ident: str | None = None) -> tuple[GameServers, int]:
		query = self._query(game_ident, client_ident)
		total = await query.count()
		query = query.select_related("client").order_by("name", "address", "query_port", "id")
		if offset:
			query = query.offset(offset)
		if limit is not None:
			query = query.limit(limit)
		servers = await query.all()
		return GameServers(servers=[self._schema(item.address, item.query_port, item.name, item.client.ident) for item in servers]), total

	async def get_all(self, game_ident: str, client_ident: str | None = None) -> GameServers:
		servers = await self._query(game_ident, client_ident).select_related("client").order_by("name", "address", "query_port", "id").all()
		return GameServers(servers=[self._schema(item.address, item.query_port, item.name, item.client.ident) for item in servers])

	async def create_for_client(self, game_ident: str, client_ident: str, address: str, query_port: int, name: str) -> GameServerModel:
		client = await self.core.game_client_service.get_by_game_ident(game_ident, client_ident)
		if await GameServerModel.filter(client_id=client.id, address=address, query_port=query_port).exists():
			logger.warning("Game server creation rejected: game_ident={}, client_ident={}, address={}, query_port={}, reason=already_exists", game_ident, client_ident, address, query_port)
			raise GameServerAddressPortDuplSException(
				f"Game server '{address}:{query_port}' already exists for client '{client_ident}'"
			)
		server = await self.create(
			ident=uuid.uuid4().hex,
			client_id=client.id,
			address=address,
			query_port=query_port,
			name=name,
		)
		logger.debug("Game server created: game_ident={}, client_ident={}, address={}, query_port={}, name={}", game_ident, client_ident, address, query_port, name)
		self.core.tsl.chronicle_service.add(CreateGameServerChronicleType(
			game_ident=game_ident, client_ident=client_ident, server_ident=server.ident,
			address=address, query_port=query_port, name=name, initiator="SYSTEM",
		))
		return server

	async def update_for_client(self, game_ident: str, client_ident: str, server_ident: str, **values: Any) -> GameServerModel:
		server = await self.get_by_client_ident(game_ident, client_ident, server_ident)
		updated = await self.update_by_id(server.id, **values)
		logger.debug("Game server updated: game_ident={}, client_ident={}, server_ident={}, updated_fields={}", game_ident, client_ident, server_ident, sorted(values))
		self.core.tsl.chronicle_service.add(UpdateGameServerChronicleType(
			game_ident=game_ident, client_ident=client_ident, server_ident=server_ident,
			new_address=values.get("address"), new_query_port=values.get("query_port"),
			new_name=values.get("name"), initiator="SYSTEM",
		))
		return updated

	async def delete_for_client(self, game_ident: str, client_ident: str, server_ident: str) -> bool:
		server = await self.get_by_client_ident(game_ident, client_ident, server_ident)
		deleted = await self.delete_by_id(server.id)
		logger.debug("Game server deleted: game_ident={}, client_ident={}, server_ident={}, deleted={}", game_ident, client_ident, server_ident, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameServerChronicleType(
				game_ident=game_ident, client_ident=client_ident, server_ident=server_ident,
				initiator="SYSTEM",
			))
		return deleted


class FileManifestService(ModelService[FileManifestModel]):
	model = FileManifestModel
	not_found_exception = ManifestNotFoundSException

	async def _get_files(self, manifest_id: int) -> tuple[list[ManifestFileData], int]:
		files, size = [], 0
		for item in await FileModel.filter(manifest_id=manifest_id).order_by("id").all():
			size += item.size
			files.append(ManifestFileData(
				ident=item.ident,
				checksum_sha256=item.checksum_sha256,
				path=item.local_path or "",
				size=item.size,
			))
		return files, size

	async def get_files(self, manifest_id: int) -> tuple[list[ManifestFileData], int]:
		await self.get_by_id(manifest_id)
		return await self._get_files(manifest_id)

	async def _get_manifest_info(self, manifest_id: int) -> ManifestInfo:
		manifest = await self.get_by_id(manifest_id)
		files, size = await self._get_files(manifest_id)
		return ManifestInfo(id=manifest.id, ident=manifest.ident, files=files, size=size)

	async def get_for_game(self, game_ident: str) -> ManifestInfo | None:
		game = await self.core.game_service.get_by_ident(game_ident)
		return await self._get_manifest_info(game.file_manifest_id) if game.file_manifest_id is not None else None

	async def get_for_client(self, game_ident: str, client_ident: str) -> ManifestInfo | None:
		client = await self.core.game_client_service.get_by_game_ident(game_ident, client_ident)
		manifest_id = client.file_manifest_id
		return await self._get_manifest_info(manifest_id) if manifest_id is not None else None

	async def get_for_mod(self, game_ident: str, mod_ident: str) -> ManifestInfo | None:
		mod = await self.core.game_mod_service.get_by_game_ident(game_ident, mod_ident)
		manifest_id = mod.file_manifest_id
		return await self._get_manifest_info(manifest_id) if manifest_id is not None else None

	async def get_for_map(self, game_ident: str, mod_ident: str, map_ident: str) -> ManifestInfo | None:
		game_map = await self.core.game_map_service.get_by_path(game_ident, mod_ident, map_ident)
		manifest_id = game_map.file_manifest_id
		return await self._get_manifest_info(manifest_id) if manifest_id is not None else None


class FileService(ModelService[FileModel]):
	model = FileModel

	async def get_download(self, ident: str) -> FileDownloadData | None:
		item = await self.get_optional_by_ident(ident)
		if not item or not await self.core.storage.physical_exists(item.ident):
			return None
		return FileDownloadData(filename=item.filename, path=item.path, storage=item.storage)


class ManifestDownloadSessionService(ModelService[ManifestFileDownloadSession]):
	model = ManifestFileDownloadSession

	async def create(self, manifest_id: int, client_version: str | None = None,
		client_id: str | None = None, user_os: str | None = None,
		possible_vpn: bool = False) -> str:
		session = await super().create(
			manifest_id=manifest_id,
			client_version=client_version,
			client_id=client_id,
			os=user_os,
			completed=False,
			possible_vpn=possible_vpn,
		)
		logger.debug("Manifest download session created: session_id={}, manifest_id={}, client_id={}, client_version={}, user_os={}, possible_vpn={}", session.ident.hex, manifest_id, client_id, client_version, user_os, possible_vpn)
		self.core.tsl.chronicle_service.add(CreateManifestDownloadSessionChronicleType(
			session_id=session.ident.hex, manifest_id=manifest_id, client_version=client_version,
			client_id=client_id, user_os=user_os, possible_vpn=possible_vpn, initiator="SYSTEM",
		))
		return session.ident.hex

	async def complete(self, ident: str) -> bool:
		session = await self.get_optional_by_uuid(ident)
		if not session or session.completed:
			logger.debug("Manifest download session completion skipped: session_id={}, reason={}", ident, "not_found" if not session else "already_completed")
			return False
		await self.update_by_id(session.id, completed=True, completed_on=_now())
		logger.debug("Manifest download session completed: session_id={}, manifest_id={}", ident, session.manifest_id)
		self.core.tsl.chronicle_service.add(CompleteManifestDownloadSessionChronicleType(
			session_id=session.ident.hex, manifest_id=session.manifest_id, initiator="SYSTEM",
		))
		return True


class StorageTaskService(ModelService[StorageTaskModel]):
	model = StorageTaskModel

	async def get(self, ident: str, storage: Any) -> ManifestTask | None:
		model = await self.get_optional_by_ident(ident)
		if not model:
			return None
		task = storage.get_task(ident)
		progress = float(task.progress) if task else (1.0 if model.status == StorageTaskStatus.Done else 0.0)
		last_activity = task.updated_at if task else model.created_at
		error = task.error if task and task.error else model.error
		return ManifestTask(id=model.ident, status=model.status.value, progress=progress, error=error, last_activity=last_activity)


class GameDisclaimerService(ModelService[GameMLTextModel]):
	model = GameMLTextModel
	ident_field = None

	async def get(self, game_ident: str, langcode: Language = Language.en) -> GameDisclaimer | None:
		await self.core.game_service.get_by_ident(game_ident)
		translation = await GameMLTextModel.filter(game__ident=game_ident, lang_code=langcode).first()
		return GameDisclaimer(text=translation.text) if translation else None

	async def set_text(self, game_ident: str, langcode: Language, text: str) -> GameMLTextModel:
		game = await self.core.game_service.get_by_ident(game_ident)
		translation = await GameMLTextModel.get_or_none(game_id=game.id, lang_code=langcode)
		if translation:
			translation.text = text
			await translation.save()
			logger.debug("Game disclaimer translation updated: game_ident={}, language={}, text_length={}", game_ident, langcode, len(text))
			self.core.tsl.chronicle_service.add(SetGameDisclaimerChronicleType(
				game_ident=game_ident, langcode=langcode, text=text, initiator="SYSTEM",
			))
			return translation
		translation = await GameMLTextModel.create(game_id=game.id, lang_code=langcode, text=text)
		logger.debug("Game disclaimer translation created: game_ident={}, language={}, text_length={}", game_ident, langcode, len(text))
		self.core.tsl.chronicle_service.add(SetGameDisclaimerChronicleType(
			game_ident=game_ident, langcode=langcode, text=text, initiator="SYSTEM",
		))
		return translation

	async def delete_text(self, game_ident: str, langcode: Language) -> bool:
		game = await self.core.game_service.get_by_ident(game_ident)
		deleted = bool(await GameMLTextModel.filter(game_id=game.id, lang_code=langcode).delete())
		logger.debug("Game disclaimer translation deleted: game_ident={}, language={}, deleted={}", game_ident, langcode, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameDisclaimerChronicleType(
				game_ident=game_ident, langcode=langcode, initiator="SYSTEM",
			))
		return deleted


class NewsService(ModelService[NewsModel]):
	model = NewsModel

	def _schema(self, ident: UUID, title: str, text: str, account_name: str,
		created_at: datetime, modified: datetime, image_data: dict | None) -> NewsData:
		image = None
		if isinstance(image_data, dict):
			storage, key = image_data.get("storage"), image_data.get("key")
			if storage and key:
				image = NewsImageData(storage=str(storage), key=str(key))
		return NewsData(
			id=ident.hex,
			title=title,
			text=text,
			account_name=account_name,
			created_at=created_at,
			modified=modified,
			image=image,
		)

	async def get_page(self, langcode: Language, limit: int | None, offset: int = 0) -> tuple[list[NewsData], int]:
		query = NewsMLTextModel.filter(lang_code=langcode)
		total = await query.count()
		query = query.select_related("news").order_by("-news__created_at", "-news__id", "-id")
		if offset:
			query = query.offset(offset)
		if limit is not None:
			query = query.limit(limit)
		translations = await query.all()
		return [
			self._schema(item.news.ident, item.title, item.text, item.news.account_name, item.news.created_at, item.news.modified, item.news.image)
			for item in translations
		], total

	async def get_all(self, langcode: Language = Language.en) -> list[NewsData]:
		result, _ = await self.get_page(langcode, limit=None, offset=0)
		return result

	async def set_translation(self, news_ident: str | UUID, langcode: Language, title: str, text: str) -> NewsMLTextModel:
		news = await self.get_by_uuid(news_ident)
		translation = await NewsMLTextModel.get_or_none(news_id=news.id, lang_code=langcode)
		if translation:
			translation.title = title
			translation.text = text
			await translation.save()
			logger.debug("News translation updated: news_id={}, language={}, title_length={}, text_length={}", news.ident.hex, langcode, len(title), len(text))
			self.core.tsl.chronicle_service.add(SetNewsTranslationChronicleType(
				news_ident=news.ident.hex, langcode=langcode, title=title, text=text, initiator="SYSTEM",
			))
			return translation
		translation = await NewsMLTextModel.create(news_id=news.id, lang_code=langcode, title=title, text=text)
		logger.debug("News translation created: news_id={}, language={}, title_length={}, text_length={}", news.ident.hex, langcode, len(title), len(text))
		self.core.tsl.chronicle_service.add(SetNewsTranslationChronicleType(
			news_ident=news.ident.hex, langcode=langcode, title=title, text=text, initiator="SYSTEM",
		))
		return translation

	async def delete_translation(self, news_ident: str | UUID, langcode: Language) -> bool:
		news = await self.get_by_uuid(news_ident)
		deleted = bool(await NewsMLTextModel.filter(news_id=news.id, lang_code=langcode).delete())
		logger.debug("News translation deleted: news_id={}, language={}, deleted={}", news.ident.hex, langcode, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteNewsTranslationChronicleType(
				news_ident=news.ident.hex, langcode=langcode, initiator="SYSTEM",
			))
		return deleted


class GameMapService(ModelService[GameMapModel]):
	model = GameMapModel
	not_found_exception = GameMapNotFoundSException

	@staticmethod
	def _preview(image: dict | None) -> NewsImageData | None:
		if not isinstance(image, dict):
			return None
		storage, key = image.get("storage"), image.get("key")
		return NewsImageData(storage=str(storage), key=str(key)) if storage and key else None

	def _schema(self, ident: str, name: str, author: str, version: str, file_manifest_id: int | None,
		default: bool, preview: dict | None, tags: list[str] | None,
		mode_sizes: list[tuple[str, int, dict | None]], description: str | None = None) -> GameMapInfo:
		modes: dict[str, list[GameMapSizeInfo]] = {}
		for mode, size, size_preview in mode_sizes:
			modes.setdefault(mode, []).append(GameMapSizeInfo(size=size, preview=self._preview(size_preview)))
		return GameMapInfo(
			mapid=ident,
			name=name,
			author=author,
			version=version,
			files=file_manifest_id is not None,
			default=default,
			preview=self._preview(preview),
			description=description,
			tags=tags or [],
			modes=[GameMapModeInfo(mode=mode, sizes=sizes) for mode, sizes in sorted(modes.items())],
		)

	async def get_by_path(self, game_ident: str, mod_ident: str, map_ident: str) -> GameMapModel:
		return await self._get_one(
			game_mod__game__ident=game_ident,
			game_mod__ident=mod_ident,
			ident=map_ident,
		)

	async def get(self, game_ident: str, mod_ident: str, map_ident: str, langcode: Language = Language.en) -> GameMapInfo:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		mode_sizes_by_map = await self.core.game_map_mode_size_service.get_by_map_ids([game_map.id])
		mode_sizes = mode_sizes_by_map.get(game_map.id, [])
		description = await MapDescriptionMLTextModel.get_or_none(map_id=game_map.id, lang_code=langcode)
		return self._schema(
			game_map.ident, game_map.name, game_map.author, game_map.version,
			game_map.file_manifest_id, game_map.default, game_map.preview, game_map.tags,
			[(item.mode, item.size, item.preview) for item in mode_sizes],
			description.text if description else None,
		)

	async def create_for_mod(self, game_ident: str, mod_ident: str, ident: str, name: str,
		author: str, version: str, default: bool = False, preview: dict | None = None,
		tags: list[str] | None = None, file_manifest_id: int | None = None) -> GameMapModel:
		mod = await self.core.game_mod_service.get_by_game_ident(game_ident, mod_ident)
		game_map = await self.create(
			game_mod_id=mod.id,
			ident=ident,
			name=name,
			author=author,
			version=version,
			default=False,
			preview=preview,
			tags=tags or [],
			file_manifest_id=file_manifest_id,
		)
		logger.debug("Game map created: game_ident={}, mod_ident={}, map_ident={}, name={}, version={}, default={}, file_manifest_id={}", game_ident, mod_ident, ident, name, version, default, file_manifest_id)
		self.core.tsl.chronicle_service.add(CreateGameMapChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, map_ident=ident, name=name,
			author=author, version=version, default=game_map.default, preview=preview,
			tags=tags or [], file_manifest_id=file_manifest_id, initiator="SYSTEM",
		))
		return await self.set_default(game_ident, mod_ident, ident) if default else game_map

	async def update_by_path(self, game_ident: str, mod_ident: str, map_ident: str, **values: Any) -> GameMapModel:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		updated = await self.update_by_id(game_map.id, **values)
		logger.debug("Game map updated: game_ident={}, mod_ident={}, map_ident={}, updated_fields={}", game_ident, mod_ident, map_ident, sorted(values))
		self.core.tsl.chronicle_service.add(UpdateGameMapChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
			new_ident=values.get("ident"), new_name=values.get("name"),
			new_author=values.get("author"), new_version=values.get("version"),
			new_default=values.get("default"), new_preview=values.get("preview"),
			new_tags=values.get("tags"), new_file_manifest_id=values.get("file_manifest_id"),
			initiator="SYSTEM",
		))
		return updated

	async def delete_by_path(self, game_ident: str, mod_ident: str, map_ident: str) -> bool:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		deleted = await self.delete_by_id(game_map.id)
		logger.debug("Game map deleted: game_ident={}, mod_ident={}, map_ident={}, deleted={}", game_ident, mod_ident, map_ident, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameMapChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident, initiator="SYSTEM",
			))
		return deleted

	async def get_description(self, game_ident: str, mod_ident: str, map_ident: str, langcode: Language = Language.en) -> str | None:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		translation = await MapDescriptionMLTextModel.get_or_none(map_id=game_map.id, lang_code=langcode)
		return translation.text if translation else None

	async def set_default(self, game_ident: str, mod_ident: str, map_ident: str, default: bool = True) -> GameMapModel:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		if default:
			await GameMapModel.filter(game_mod_id=game_map.game_mod_id).update(default=False)
		updated = await self.update_by_id(game_map.id, default=default)
		logger.info("Game map default status changed: game_ident={}, mod_ident={}, map_ident={}, default={}", game_ident, mod_ident, map_ident, default)
		self.core.tsl.chronicle_service.add(SetGameMapDefaultChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
			default=default, initiator="SYSTEM",
		))
		return updated

	async def set_description(self, game_ident: str, mod_ident: str, map_ident: str,
		langcode: Language, text: str) -> MapDescriptionMLTextModel:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		translation = await MapDescriptionMLTextModel.get_or_none(map_id=game_map.id, lang_code=langcode)
		if translation:
			translation.text = text
			await translation.save()
			logger.debug("Game map description updated: game_ident={}, mod_ident={}, map_ident={}, language={}, text_length={}", game_ident, mod_ident, map_ident, langcode, len(text))
			self.core.tsl.chronicle_service.add(SetGameMapDescriptionChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
				langcode=langcode, text=text, initiator="SYSTEM",
			))
			return translation
		translation = await MapDescriptionMLTextModel.create(map_id=game_map.id, lang_code=langcode, text=text)
		logger.debug("Game map description created: game_ident={}, mod_ident={}, map_ident={}, language={}, text_length={}", game_ident, mod_ident, map_ident, langcode, len(text))
		self.core.tsl.chronicle_service.add(SetGameMapDescriptionChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
			langcode=langcode, text=text, initiator="SYSTEM",
		))
		return translation

	async def delete_description(self, game_ident: str, mod_ident: str, map_ident: str, langcode: Language) -> bool:
		game_map = await self.get_by_path(game_ident, mod_ident, map_ident)
		deleted = bool(await MapDescriptionMLTextModel.filter(map_id=game_map.id, lang_code=langcode).delete())
		logger.debug("Game map description deleted: game_ident={}, mod_ident={}, map_ident={}, language={}, deleted={}", game_ident, mod_ident, map_ident, langcode, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameMapDescriptionChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
				langcode=langcode, initiator="SYSTEM",
			))
		return deleted

	async def get_page(self, game_ident: str, mod_ident: str, limit: int | None,
		offset: int = 0, default_only: bool = False) -> tuple[GameMapsInfo, int]:
		mod = await self.core.game_mod_service.get_by_game_ident(game_ident, mod_ident)
		query = GameMapModel.filter(game_mod_id=mod.id)
		if default_only:
			query = query.filter(default=True)
		maps, total = await _fetch_page(query, ("-default", "name", "id"), limit, offset)
		if not maps:
			return GameMapsInfo(maps=[]), total
		by_map = await self.core.game_map_mode_size_service.get_by_map_ids([item.id for item in maps])
		return GameMapsInfo(maps=[
			self._schema(
				item.ident, item.name, item.author, item.version, item.file_manifest_id,
				item.default, item.preview, item.tags,
				[(size.mode, size.size, size.preview) for size in by_map.get(item.id, [])],
			)
			for item in maps
		]), total

	async def get_all(self, game_ident: str, mod_ident: str, default_only: bool = False) -> GameMapsInfo:
		result, _ = await self.get_page(game_ident, mod_ident, limit=None, offset=0, default_only=default_only)
		return result

	async def get_default_by_mod_ids(self, mod_ids: list[int]) -> dict[int, list[GameMapInfo]]:
		if not mod_ids:
			return {}
		maps = await GameMapModel.filter(game_mod_id__in=mod_ids, default=True).order_by("game_mod_id", "name", "id").all()
		if not maps:
			return {}
		map_ids = [item.id for item in maps]
		sizes_by_map = await self.core.game_map_mode_size_service.get_by_map_ids(map_ids)
		result: dict[int, list[GameMapInfo]] = {}
		for item in maps:
			result.setdefault(item.game_mod_id, []).append(self._schema(
				item.ident, item.name, item.author, item.version, item.file_manifest_id,
				item.default, item.preview, item.tags,
				[(size.mode, size.size, size.preview) for size in sizes_by_map.get(item.id, [])],
			))
		return result


class GameMapModeSizeService(ModelService[GameMapModeSizeModel]):
	model = GameMapModeSizeModel
	ident_field = None

	async def get_for_map_id(self, map_id: int) -> list[GameMapModeSizeModel]:
		await self.core.game_map_service.get_by_id(map_id)
		return await GameMapModeSizeModel.filter(game_map_id=map_id).order_by("mode", "size", "id").all()

	async def get_for_map(self, game_ident: str, mod_ident: str, map_ident: str) -> list[GameMapModeSizeModel]:
		game_map = await self.core.game_map_service.get_by_path(game_ident, mod_ident, map_ident)
		return await GameMapModeSizeModel.filter(game_map_id=game_map.id).order_by("mode", "size", "id").all()

	async def get_by_map_ids(self, map_ids: list[int]) -> dict[int, list[GameMapModeSizeModel]]:
		if not map_ids:
			return {}
		items = await GameMapModeSizeModel.filter(game_map_id__in=map_ids).order_by("game_map_id", "mode", "size", "id").all()
		result: dict[int, list[GameMapModeSizeModel]] = {}
		for item in items:
			result.setdefault(item.game_map_id, []).append(item)
		return result

	async def set_size(self, game_ident: str, mod_ident: str, map_ident: str,
		mode: str, size: int, preview: dict | None = None) -> GameMapModeSizeModel:
		game_map = await self.core.game_map_service.get_by_path(game_ident, mod_ident, map_ident)
		item = await self._find_one(game_map_id=game_map.id, mode=mode, size=size)
		if item:
			updated = await self.update_by_id(item.id, preview=preview)
			logger.debug("Game map size updated: game_ident={}, mod_ident={}, map_ident={}, mode={}, size={}", game_ident, mod_ident, map_ident, mode, size)
			self.core.tsl.chronicle_service.add(SetGameMapModeSizeChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
				mode=mode, size=size, preview=preview, initiator="SYSTEM",
			))
			return updated
		created = await self.create(game_map_id=game_map.id, mode=mode, size=size, preview=preview)
		logger.debug("Game map size created: game_ident={}, mod_ident={}, map_ident={}, mode={}, size={}", game_ident, mod_ident, map_ident, mode, size)
		self.core.tsl.chronicle_service.add(SetGameMapModeSizeChronicleType(
			game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
			mode=mode, size=size, preview=preview, initiator="SYSTEM",
		))
		return created

	async def delete_size(self, game_ident: str, mod_ident: str, map_ident: str, mode: str, size: int) -> bool:
		game_map = await self.core.game_map_service.get_by_path(game_ident, mod_ident, map_ident)
		item = await self._find_one(game_map_id=game_map.id, mode=mode, size=size)
		deleted = await self.delete_by_id(item.id) if item else False
		logger.debug("Game map size deletion completed: game_ident={}, mod_ident={}, map_ident={}, mode={}, size={}, deleted={}", game_ident, mod_ident, map_ident, mode, size, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeleteGameMapModeSizeChronicleType(
				game_ident=game_ident, mod_ident=mod_ident, map_ident=map_ident,
				mode=mode, size=size, initiator="SYSTEM",
			))
		return deleted


class PermanentNotificationService(ModelService[PermanentNotificationModel]):
	model = PermanentNotificationModel
	ident_field = None

	async def set_translation(self, notification_id: int, langcode: Language, text: str) -> PermanentNotificationMLTextModel:
		await self.get_by_id(notification_id)
		translation = await PermanentNotificationMLTextModel.get_or_none(notification_id=notification_id, lang_code=langcode)
		if translation:
			translation.text = text
			await translation.save()
			logger.debug("Permanent notification translation updated: notification_id={}, language={}, text_length={}", notification_id, langcode, len(text))
			self.core.tsl.chronicle_service.add(SetPermanentNotificationTranslationChronicleType(
				notification_id=notification_id, langcode=langcode, text=text, initiator="SYSTEM",
			))
			return translation
		translation = await PermanentNotificationMLTextModel.create(notification_id=notification_id, lang_code=langcode, text=text)
		logger.debug("Permanent notification translation created: notification_id={}, language={}, text_length={}", notification_id, langcode, len(text))
		self.core.tsl.chronicle_service.add(SetPermanentNotificationTranslationChronicleType(
			notification_id=notification_id, langcode=langcode, text=text, initiator="SYSTEM",
		))
		return translation

	async def delete_translation(self, notification_id: int, langcode: Language) -> bool:
		await self.get_by_id(notification_id)
		deleted = bool(await PermanentNotificationMLTextModel.filter(notification_id=notification_id, lang_code=langcode).delete())
		logger.debug("Permanent notification translation deleted: notification_id={}, language={}, deleted={}", notification_id, langcode, deleted)
		if deleted:
			self.core.tsl.chronicle_service.add(DeletePermanentNotificationTranslationChronicleType(
				notification_id=notification_id, langcode=langcode, initiator="SYSTEM",
			))
		return deleted

	async def get_all(self, langcode: Language = Language.en) -> list[PermanentNotificationResponse]:
		translations = await PermanentNotificationMLTextModel.filter(
			lang_code=langcode
		).select_related("notification").order_by("-notification__created_at", "-notification__id").all()
		return [
			PermanentNotificationResponse(
				id=item.notification.id,
				text=item.text,
				is_critical=item.notification.is_critical,
				created_at=item.notification.created_at,
				modified=item.notification.modified,
			)
			for item in translations
		]