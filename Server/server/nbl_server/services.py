from .models import *
from .schemes import *
from .language import Language
from .service_exceptions import *
from ipaddress import IPv4Address
from dataclasses import dataclass
from zoneinfo import ZoneInfo
from .service import Service
import asyncio
import bcrypt
import datetime
import os
import uuid


def now():
	return datetime.datetime.now(ZoneInfo(os.getenv("TIMEZONE", "Europe/Moscow")))


async def _fetch_page(query, order_by: tuple[str, ...], limit: int | None, offset: int):
	total = await query.count()
	query = query.order_by(*order_by)
	if offset:
		query = query.offset(offset)
	if limit is not None:
		query = query.limit(limit)
	return await query.all(), total

@dataclass
class Account:
	name: str
	permissions: list[str]
	operator: bool
	session_id: int


class GameService(Service):

	async def get_from_ident(self, ident: str) -> GameModel:
		game = await GameModel.get_or_none(ident=ident)
		if not game: raise GameNotFoundSException(f"Game '{ident}' not found")
		return game

	def _schema(self, game: GameModel, default_mod: GameModModel | None = None, reference_client: GameClientModel | None = None, default_maps: list[GameMapInfo] | None = None) -> Game:
		return Game(ident=game.ident, name=game.name, short_name=game.short_name, files=game.file_manifest_id is not None, default_mod_id=default_mod.ident if default_mod else None, reference_client_id=reference_client.ident if reference_client else None, default_maps=[map.mapid for map in default_maps] if default_maps else None)

	async def get(self, ident: str) -> Game:
		game = await self.get_from_ident(ident)
		default_mod = await GameModModel.get_or_none(game=game, default=True)
		reference_client = await GameClientModel.get_or_none(game=game, reference=True)
		default_maps = await self.core.game_map_service.get_default_by_game_ids([game.id])
		return self._schema(game, default_mod, reference_client, default_maps.get(game.id, []))

	async def get_all(self) -> Games:
		games = await GameModel.all()
		default_mods = await GameModModel.filter(default=True).all()
		reference_clients = await GameClientModel.filter(reference=True).all()
		mods_by_game = {mod.game_id: mod for mod in default_mods}
		clients_by_game = {client.game_id: client for client in reference_clients}
		return Games(games=[self._schema(game, mods_by_game.get(game.id), clients_by_game.get(game.id)) for game in games])

	async def get_page(self, limit: int | None, offset: int = 0) -> tuple[Games, int]:
		games, total = await _fetch_page(GameModel.all(), ("name", "id"), limit, offset)
		if not games:
			return Games(games=[]), total
		game_ids = [game.id for game in games]
		default_mods = await GameModModel.filter(game_id__in=game_ids, default=True).all()
		reference_clients = await GameClientModel.filter(game_id__in=game_ids, reference=True).all()
		default_maps = await self.core.game_map_service.get_default_by_game_ids(game_ids)
		mods_by_game = {mod.game_id: mod for mod in default_mods}
		clients_by_game = {client.game_id: client for client in reference_clients}
		return Games(games=[self._schema(game, mods_by_game.get(game.id), clients_by_game.get(game.id), default_maps.get(game.id)) for game in games]), total


class GameClientService(Service):

	async def get_from_ident(self, game: GameModel, ident: str) -> GameClientModel:
		client = await GameClientModel.get_or_none(game=game, ident=ident)
		if not client: raise GameClientNotFoundSException(f"Game client '{ident}' not found in game '{game.ident}'")
		return client

	def _schema(self, client: GameClientModel) -> GameClient:
		return GameClient(ident=client.ident, name=client.name, short_name=client.short_name, files=client.file_manifest_id is not None, reference=client.reference, ms_address=client.master_server_address, ms_enckey=client.master_server_enctypex_key)

	async def get(self, game: GameModel, ident: str) -> GameClient:
		return self._schema(await self.get_from_ident(game, ident))

	async def get_page(self, game: GameModel | None, limit: int | None, offset: int = 0) -> tuple[GameClients, int]:
		query = GameClientModel.filter(game=game) if game else GameClientModel.all()
		clients, total = await _fetch_page(query, ("name", "id"), limit, offset)
		return GameClients(clients=[self._schema(client) for client in clients], gameid=game.ident if game else None), total

	async def get_all(self, game: GameModel | None = None) -> GameClients:
		result, _ = await self.get_page(game, limit=None, offset=0)
		return result


class GameModService(Service):

	async def get_from_ident(self, game: GameModel, ident: str) -> GameModModel:
		mod = await GameModModel.get_or_none(game=game, ident=ident)
		if not mod: raise GameModNotFoundSException(f"Game mod '{ident}' not found in game '{game.ident}'")
		return mod

	def _schema(self, mod: GameModModel) -> GameMod:
		return GameMod(modid=mod.ident, name=mod.name, version=mod.version, developer=mod.developer, files=mod.file_manifest_id is not None, default=mod.default)

	async def get(self, game: GameModel, ident: str) -> GameMod:
		return self._schema(await self.get_from_ident(game, ident))

	async def get_page(self, game: GameModel, limit: int | None, offset: int = 0) -> tuple[GameMods, int]:
		mods, total = await _fetch_page(
			GameModModel.filter(game=game), ("-default", "name", "id"), limit, offset
		)
		return GameMods(mods=[self._schema(mod) for mod in mods]), total

	async def get_all(self, game: GameModel) -> GameMods:
		result, _ = await self.get_page(game, limit=None, offset=0)
		return result


class GameServerService(Service):

	def _schema(self, server: GameServerModel, client: GameClientModel) -> GameServerData:
		return GameServerData(address=server.address, query_port=server.query_port, name=server.name, clientid=client.ident)

	async def get_page(self, target: GameModel | GameClientModel, limit: int | None, offset: int = 0) -> tuple[GameServers, int]:
		query = GameServerModel.filter(client__game=target) if isinstance(target, GameModel) else GameServerModel.filter(client=target)
		total = await query.count()
		query = query.select_related("client").order_by("name", "address", "query_port", "id")
		if offset:
			query = query.offset(offset)
		if limit is not None:
			query = query.limit(limit)
		servers = await query.all()
		return GameServers(servers=[self._schema(server, server.client) for server in servers]), total

	async def get_all(self, target: GameModel | GameClientModel) -> GameServers:
		clients = await GameClientModel.filter(game=target).all() if isinstance(target, GameModel) else [target]
		servers = []
		for client in clients:
			servers.extend(self._schema(server, client) for server in await GameServerModel.filter(client=client).all())
		return GameServers(servers=servers)

	async def add(self, client_id: int | str, address: str, query_port: int, name: str) -> GameServerData:
		if isinstance(client_id, int):
			client = await GameClientModel.get_or_none(id=client_id)
		else:
			clients = await GameClientModel.filter(ident=client_id).all()

			if len(clients) > 1:
				raise GameClientIdentAmbiguousSException(f"Game client ident '{client_id}' is not unique; use its database ID instead")

			client = clients[0] if clients else None

		if not client: raise GameClientNotFoundSException(f"Game client '{client_id}' not found")

		if await GameServerModel.filter(client=client, address=address, query_port=query_port).exists():
			raise GameServerAddressPortDuplSException(f"Game server '{address}:{query_port}' already exists for client '{client.ident}'")

		#if await GameServerModel.filter(client=client, name=name).exists():
		#	raise GameServerNameDuplSException(f"Game server '{name}' already exists for client '{client.ident}'")

		server = await GameServerModel.create(ident=uuid.uuid4().hex, client=client, address=address, query_port=query_port, name=name)
		return self._schema(server, client)


class FileManifestService(Service):

	async def get_from_id(self, ident: int) -> FileManifestModel:
		manifest = await FileManifestModel.get_or_none(id=ident)
		if not manifest: raise ManifestNotFoundSException(f"Manifest '{ident}' not found")
		return manifest

	async def get_files(self, manifest: FileManifestModel) -> tuple[list[ManifestFileData], int]:
		files, size = [], 0
		for file in await FileModel.filter(manifest=manifest).all():
			size += file.size
			files.append(ManifestFileData(ident=file.ident, checksum_sha256=file.checksum_sha256, path=file.local_path or "", size=file.size))
		return files, size

	async def get_for_game(self, game: GameModel) -> FileManifestModel | None:
		return await self.get_from_id(game.file_manifest_id) if game.file_manifest_id is not None else None

	async def get_for_client(self, client: GameClientModel) -> FileManifestModel | None:
		return await self.get_from_id(client.file_manifest_id) if client.file_manifest_id is not None else None

	async def get_for_mod(self, mod: GameModModel) -> FileManifestModel | None:
		return await self.get_from_id(mod.file_manifest_id) if mod.file_manifest_id is not None else None

	async def get_for_map(self, game_map: GameMapModel) -> FileManifestModel | None:
		return await self.get_from_id(game_map.file_manifest_id) if game_map.file_manifest_id is not None else None


class FileService(Service):

	async def get_download(self, ident: str) -> FileDownloadData | None:
		file = await FileModel.get_or_none(ident=ident)
		if not file: return None
		return FileDownloadData(filename=file.filename, path=file.path, storage=file.storage)


class ManifestDownloadSessionService(Service):

	async def create(self, manifest: FileManifestModel, client_version: str | None = None, client_id: str | None = None, user_os: str | None = None, possible_vpn: bool = False) -> str:
		session = await ManifestFileDownloadSession.create(manifest=manifest, client_version=client_version, client_id=client_id, os=user_os, completed=False, possible_vpn=possible_vpn)
		return session.ident.hex

	async def complete(self, ident: str) -> bool:
		try: session_uuid = uuid.UUID(hex=ident)
		except (ValueError, TypeError): return False
		session = await ManifestFileDownloadSession.get_or_none(ident=session_uuid)
		if not session or session.completed: return False
		session.completed = True
		session.completed_on = now()
		await session.save()
		return True


class StorageTaskService(Service):

	async def get(self, ident: str, storage) -> ManifestTask | None:
		model = await StorageTaskModel.get_or_none(ident=ident)
		if not model: return None
		task = storage.get_task(ident)
		progress = float(task.progress) if task else (1.0 if model.status == StorageTaskStatus.Done else 0.0)
		last_activity = task.updated_at if task else model.created_at
		error = task.error if task and task.error else model.error
		return ManifestTask(id=model.ident, status=model.status.value, progress=progress, error=error, last_activity=last_activity)


class GameDisclaimerService(Service):

	async def get(self, game: GameModel, langcode: Language = Language.en) -> GameDisclaimer | None:
		text = await GameMLTextModel.get_or_none(game=game, lang_code=langcode)
		return GameDisclaimer(text=text.text) if text else None


class NewsService(Service):

	def _schema(self, translation: NewsMLTextModel) -> NewsData:
		news = translation.news
		image = None
		if isinstance(news.image, dict):
			storage, key = news.image.get("storage"), news.image.get("key")
			if storage and key: image = NewsImageData(storage=str(storage), key=str(key))
		return NewsData(id=news.ident.hex, title=translation.title, text=translation.text, account_name=news.account_name, created_at=news.created_at, modified=news.modified, image=image)

	async def get_page(self, langcode: Language, limit: int | None, offset: int = 0) -> tuple[list[NewsData], int]:
		query = NewsMLTextModel.filter(lang_code=langcode)
		total = await query.count()
		query = query.select_related("news").order_by("-news__created_at", "-news__id", "-id")
		if offset:
			query = query.offset(offset)
		if limit is not None:
			query = query.limit(limit)
		translations = await query.all()
		return [self._schema(item) for item in translations], total

	async def get_all(self, langcode: Language = Language.en) -> list[NewsData]:
		result, _ = await self.get_page(langcode, limit=None, offset=0)
		return result


class GameMapService(Service):

	@staticmethod
	def _preview(image: dict | None) -> NewsImageData | None:
		if not isinstance(image, dict): return None
		storage, key = image.get("storage"), image.get("key")
		return NewsImageData(storage=str(storage), key=str(key)) if storage and key else None

	def _schema(self, game_map: GameMapModel, mode_sizes: list[GameMapModeSizeModel], description: str | None = None) -> GameMapInfo:
		modes: dict[str, list[GameMapSizeInfo]] = {}
		for item in mode_sizes:
			modes.setdefault(item.mode, []).append(GameMapSizeInfo(size=item.size, preview=self._preview(item.preview)))
		return GameMapInfo(
			mapid=game_map.ident,
			name=game_map.name,
			author=game_map.author,
			version=game_map.version,
			files=game_map.file_manifest_id is not None,
			default=game_map.default,
			preview=self._preview(game_map.preview),
			description=description,
			tags=game_map.tags or [],
			modes=[GameMapModeInfo(mode=mode, sizes=sizes) for mode, sizes in sorted(modes.items())],
		)

	async def get_from_ident(self, game_mod: GameModModel, ident: str) -> GameMapModel:
		game_map = await GameMapModel.get_or_none(game_mod=game_mod, ident=ident)
		if not game_map:
			raise GameMapNotFoundSException(
				f"Game map '{ident}' not found in mod '{game_mod.ident}'"
			)
		return game_map

	async def get(self, game_mod: GameModModel, ident: str, langcode: Language = Language.en) -> GameMapInfo:
		game_map = await self.get_from_ident(game_mod, ident)
		mode_sizes = await GameMapModeSizeModel.filter(game_map=game_map).order_by("mode", "size").all()
		description = await MapDescriptionMLTextModel.get_or_none(map=game_map, lang_code=langcode)
		return self._schema(game_map, mode_sizes, description.text if description else None)

	async def get_page(self, game_mod: GameModModel, default_only: bool, limit: int | None, offset: int = 0) -> tuple[GameMapsInfo, int]:
		query = GameMapModel.filter(game_mod=game_mod)
		if default_only:
			query = query.filter(default=True)
		maps, total = await _fetch_page(query, ("-default", "name", "id"), limit, offset)
		if not maps:
			return GameMapsInfo(maps=[]), total
		mode_sizes = await GameMapModeSizeModel.filter(game_map_id__in=[item.id for item in maps]).order_by("mode", "size", "id").all()
		by_map: dict[int, list[GameMapModeSizeModel]] = {}
		for item in mode_sizes:
			by_map.setdefault(item.game_map_id, []).append(item)
		return GameMapsInfo(maps=[self._schema(item, by_map.get(item.id, [])) for item in maps]), total

	async def get_all(self, game_mod: GameModModel, default_only: bool = False) -> GameMapsInfo:
		result, _ = await self.get_page(game_mod, default_only, limit=None, offset=0)
		return result

	async def get_default_by_mod_ids(self, mod_ids: list[int]) -> dict[int, list[GameMapInfo]]:
		if not mod_ids:
			return {}

		maps = await GameMapModel.filter(game_mod_id__in=mod_ids, default=True).order_by("game_mod_id", "name", "id").all()
		if not maps:
			return {}

		map_ids = [item.id for item in maps]
		mode_sizes = await GameMapModeSizeModel.filter(game_map_id__in=map_ids).order_by("mode", "size", "id").all()

		sizes_by_map: dict[int, list[GameMapModeSizeModel]] = {}
		for item in mode_sizes:
			sizes_by_map.setdefault(item.game_map_id, []).append(item)

		result: dict[int, list[GameMapInfo]] = {}
		for item in maps:
			result.setdefault(item.game_mod_id, []).append(self._schema(item, sizes_by_map.get(item.id, [])))
		return result


class PermanentNotificationService(Service):

	async def get_all(self, langcode: Language = Language.en) -> list[PermanentNotificationResponse]:
		translations = await PermanentNotificationMLTextModel.filter(
			lang_code=langcode
		).select_related("notification").all()
		translations.sort(key=lambda item: item.notification.created_at, reverse=True)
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