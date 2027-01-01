from fastapi import FastAPI, Request
from tessellock import Tessellock
from tortoise.contrib.fastapi import RegisterTortoise
from contextlib import asynccontextmanager
from fastapi.responses import JSONResponse
from tortoise import Tortoise
from .views import router
from .services import (
	FileManifestService, FileService, GameClientService, GameDisclaimerService,
	GameMapModeSizeService, GameMapService, GameModService, GameServerService,
	GameService, ManifestDownloadSessionService, NewsService,
	PermanentNotificationService, StorageTaskService,
)
from .service_exceptions import GameServerAddressPortDuplSException, NotFoundSException, ServiceException
from .schemes import GameServers
from .models import *
from .admin_panel_views import GameAPView, FileManifestAPView, StorageTaskAPView, FileAPView, GameModAPView, GameClientAPView, GameServerAPView, NewsAPView, GameMapAPView, PermanentNotificationAPView
from .storage import LocalStorage, Storage
from jinja2 import FileSystemLoader
from pathlib import Path
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler import events
from .game_server_scanner import GameServerScanner
from opengsq.protocols.battlefield2 import Battlefield2
from fastapi.responses import Response
from .server_status import ServerStatus
from .resumable_uploads import ResumableUploadManager, register_resumable_upload_routes
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from loguru import logger
import redis.asyncio as redis
import os
import nbl_server
import ipaddress
import traceback


class NetBatLauncherServer:

	def __init__(self):
		key = os.getenv("KEY")
		self.__timezone = os.getenv("TIMEZONE", "Europe/Moscow")
		self.__app = FastAPI(lifespan=self._lifespan, version=nbl_server.__version__, title="NBL Server", description="API server for the Net Bat Launcher")
		current_dir = Path(__file__).resolve().parent
		self.__redis_pool = redis.ConnectionPool(host=os.getenv("REDIS_HOST", "localhost"), port=int(os.getenv("REDIS_PORT", 6379)), db=int(os.getenv("REDIS_DATABASE", 0)), max_connections=int(os.getenv("REDIS_MAX_CONNS", 10)), decode_responses=True)
		self.__tsl = Tessellock(fa_app=self.__app, redis=self.__redis_pool, secret_key=key, timezone=self.__timezone, additional_template_paths=[FileSystemLoader(os.path.join(current_dir, "resources", "components"))])
		self.__db_url = os.getenv("DB_URL", "sqlite://:memory:")
		self.__game_service = GameService(self)
		self.__game_client_service = GameClientService(self)
		self.__game_mod_service = GameModService(self)
		self.__game_server_service = GameServerService(self)
		self.__file_manifest_service = FileManifestService(self)
		self.__manifest_download_session_service = ManifestDownloadSessionService(self)
		self.__storage_task_service = StorageTaskService(self)
		self.__game_disclaimer_service = GameDisclaimerService(self)
		self.__news_service = NewsService(self)
		self.__file_service = FileService(self)
		self.__game_map_service = GameMapService(self)
		self.__game_map_mode_size_service = GameMapModeSizeService(self)
		self.__permanent_notification_service = PermanentNotificationService(self)
		self.__resumable_uploads = ResumableUploadManager(Path(os.getenv("STORAGE_DIR")).expanduser().resolve())
		self.__task_scheduler = AsyncIOScheduler()
		self.__player_count: dict[tuple[str, str], int] = {}
		self.__status: ServerStatus = ServerStatus.ok
		self.__storages = {
			"local": LocalStorage
		}

		self.__tsl.OP_NAME = os.getenv("OP_NAME", None)
		self.__tsl.OP_PASSWORD = os.getenv("OP_PASSWORD", None)
		self.__tsl.app.include_router(router)

		self.__app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*os.getenv("ALLOWED_HOSTS", "127.0.0.1").replace(" ", "").split(",")])
		self.__app.add_exception_handler(ServiceException, self._service_exception_handler)
		self.__app.add_exception_handler(Exception, self._on_handler_exc)
		self.__app.add_exception_handler(404, self._on_handler_exc_404)

		storage = os.getenv("STORAGE", "local")
		self.__storage: Storage | None = self.__storages.get(storage)
		if not self.__storage: raise Exception(f"Storage '{storage}' does not exist")

		self.__tsl.protection.register_permission("games.read", "Read Games", "Allows viewing game information")
		self.__tsl.protection.register_permission("games.create", "Create Games", "Allows creating games")
		self.__tsl.protection.register_permission("games.update", "Update Games", "Allows editing game information")
		self.__tsl.protection.register_permission("games.delete", "Delete Games", "Allows deleting games")
		self.__tsl.protection.register_permission("storage.tasks.read", "Read Storage Tasks", "Allows viewing storage tasks and their execution details")
		self.__tsl.protection.register_permission("files.read", "Read Files", "Allows viewing stored files and their information")
		self.__tsl.protection.register_permission("filemanifests.read", "Read File Manifests", "Allows viewing file manifests")
		self.__tsl.protection.register_permission("filemanifests.delete", "Delete File Manifests", "Allows deleting file manifests and their contents")
		self.__tsl.protection.register_permission("filemanifests.update", "Update File Manifests", "Allows editing file manifests and their contents")
		self.__tsl.protection.register_permission("gameclients.read", "Read Game Clients", "Allows viewing game clients")
		self.__tsl.protection.register_permission("gameclients.create", "Create Game Clients", "Allows creating game clients")
		self.__tsl.protection.register_permission("gameclients.update", "Update Game Clients", "Allows editing game client information")
		self.__tsl.protection.register_permission("gameclients.delete", "Delete Game Clients", "Allows deleting game clients")
		self.__tsl.protection.register_permission("gameclients.setreference", "Set Reference Client", "Allows setting a game client as the reference client")
		self.__tsl.protection.register_permission("gamemods.read", "Read Game Mods", "Allows viewing game mods")
		self.__tsl.protection.register_permission("gamemods.create", "Create Game Mods", "Allows creating game mods")
		self.__tsl.protection.register_permission("gamemods.update", "Update Game Mods", "Allows editing game mod information")
		self.__tsl.protection.register_permission("gamemods.delete", "Delete Game Mods", "Allows deleting game mods")
		self.__tsl.protection.register_permission("gamemods.setdefault", "Set Default Mod", "Allows setting a game mod as the default mod")
		self.__tsl.protection.register_permission("gameservers.read", "Read Game Servers", "Allows viewing game servers")
		self.__tsl.protection.register_permission("gameservers.create", "Create Game Servers", "Allows adding game servers")
		self.__tsl.protection.register_permission("gameservers.update", "Update Game Servers", "Allows editing game server information")
		self.__tsl.protection.register_permission("gameservers.delete", "Delete Game Servers", "Allows deleting game servers")
		self.__tsl.protection.register_permission("news.read", "Read News", "Allows viewing news")
		self.__tsl.protection.register_permission("news.create", "Create News", "Allows publishing news")
		self.__tsl.protection.register_permission("news.update", "Update News", "Allows editing news")
		self.__tsl.protection.register_permission("news.delete", "Delete News", "Allows deleting news")
		self.__tsl.protection.register_permission("permanentnotifications.read", "Read Permanent Notifications", "Allows viewing permanent banner notifications")
		self.__tsl.protection.register_permission("permanentnotifications.create", "Create Permanent Notifications", "Allows creating permanent banner notifications")
		self.__tsl.protection.register_permission("permanentnotifications.update", "Update Permanent Notifications", "Allows editing permanent banner notifications")
		self.__tsl.protection.register_permission("permanentnotifications.delete", "Delete Permanent Notifications", "Allows deleting permanent banner notifications")
		self.__tsl.protection.register_permission("gamemaps.read", "Read Game Maps", "Allows viewing game maps")
		self.__tsl.protection.register_permission("gamemaps.create", "Create Game Maps", "Allows creating game maps")
		self.__tsl.protection.register_permission("gamemaps.update", "Update Game Maps", "Allows editing game maps")
		self.__tsl.protection.register_permission("gamemaps.delete", "Delete Game Maps", "Allows deleting game maps")

		self.__task_scheduler.add_job(self._on_task_gss, "interval", args=(), minutes=15)
		self.__task_scheduler.add_job(self._on_task_player_count, "interval", args=(), minutes=2)

	@property
	def status(self) -> ServerStatus: return self.__status

	@property
	def app(self) -> FastAPI: return self.__app

	@property
	def tsl(self) -> Tessellock: return self.__tsl

	@property
	def storage(self) -> Storage: return self.__storage

	@property
	def game_service(self) -> GameService: return self.__game_service

	@property
	def game_client_service(self) -> GameClientService: return self.__game_client_service

	@property
	def game_mod_service(self) -> GameModService: return self.__game_mod_service

	@property
	def game_server_service(self) -> GameServerService: return self.__game_server_service

	@property
	def file_manifest_service(self) -> FileManifestService: return self.__file_manifest_service

	@property
	def manifest_download_session_service(self) -> ManifestDownloadSessionService: return self.__manifest_download_session_service

	@property
	def storage_task_service(self) -> StorageTaskService: return self.__storage_task_service

	@property
	def game_disclaimer_service(self) -> GameDisclaimerService: return self.__game_disclaimer_service

	@property
	def news_service(self) -> NewsService: return self.__news_service

	@property
	def file_service(self) -> FileService: return self.__file_service

	@property
	def player_count(self) -> dict[tuple[str, str], int]: return self.__player_count

	@property
	def game_map_service(self) -> GameMapService: return self.__game_map_service

	@property
	def game_map_mode_size_service(self) -> GameMapModeSizeService: return self.__game_map_mode_size_service

	@property
	def permanent_notification_service(self) -> PermanentNotificationService: return self.__permanent_notification_service

	def _is_allowed_game_server_ip(self, value: str) -> bool:
		try:
			address = ipaddress.ip_address(value)
			return (address.version == 4 and address.is_global and not address.is_multicast and not address.is_unspecified)
		except ValueError:
			return False

	async def _on_handler_exc_404(self, request, exc):
		return Response(status_code=404)

	async def _on_handler_exc(self, request, exc):
		user_agent = request.headers.get("user-agent", "")
		addr = request.client.host
		logger.error(f"{request.url.path}: client: {addr} ({user_agent}): {exc}")
		logger.trace("".join(traceback.format_exception(exc)))

	async def _on_task_gss(self):
		clients = await self.game_client_service.get_all_for_monitoring()
		logger.info("Polling master servers to obtain lists of game servers...")
		n_s = 0
		n_c = 0
		n_ss = 0
		for client in clients:
			if not client.master_server_address or not client.master_server_enctypex_key:
				logger.debug(f"Ignoring the MS poll for this game '{client.game_ident}' client '{client.ident}'")
				continue

			logger.debug(f"Polling game '{client.game_ident}' client '{client.ident}'")

			try:
				data = await GameServerScanner.get_server_list(
					host=client.master_server_address,
					port=28910,
					key=client.master_server_enctypex_key,
					timeout=5.0,
				)
				if not data:
					logger.debug(f"Ignoring this client because its MS did not return a list of game servers. There is no data from it.")
					continue
				for serv in data["servers"]:
					ip = serv.get("ip")
					port = serv.get("port")
					name = serv.get("data", {}).get("hostname", "")
					if not ip or not self._is_allowed_game_server_ip(ip):
						logger.debug(f"Ignoring this game server because it has an invalid host. host: {ip}, query port: {port}, name: '{name}'")
						continue
					if not isinstance(port, int) or not 1 <= port <= 65535:
						logger.debug(f"Ignoring this game server because it has an invalid query port. host: {ip}, query port: {port}, name: '{name}'")
						continue
					try:
						await self.game_server_service.create_for_client(
							game_ident=client.game_ident,
							client_ident=client.ident,
							address=ip,
							query_port=port,
							name=name,
						)
						n_s += 1
						logger.info(f"Added new game server. host: {ip}, query port: {port}, name: {name}")
					except GameServerAddressPortDuplSException:
						logger.debug(f"Ignoring this game server because it is already recorded in the DB. host: {ip}, query port: {port}, name: '{name}'")
						n_ss += 1
						continue
					except Exception as err:
						logger.error(f"Failed to add the game server: {err}")
						logger.trace("".join(traceback.format_exception(err)))
						continue
				n_c += 1
			except Exception as err:
				logger.error(f"Failed to poll the master server: {err}")
				logger.trace("".join(traceback.format_exception(err)))
				continue
		logger.info(f"Polling of clients' master servers completed. Polled {n_c} clients and received {n_s} game servers, {n_ss} duplicates skipped")

	async def _on_task_player_count(self):
		logger.info("Polling game clients for the current player count on their game servers...")

		clients = await self.game_client_service.get_all_for_monitoring()
		servers_by_game: dict[str, GameServers] = {}
		for game_ident in {client.game_ident for client in clients}:
			servers_by_game[game_ident] = await self.game_server_service.get_all(game_ident)

		for client in clients:
			num = 0
			servers = servers_by_game[client.game_ident].servers
			for server in servers:
				if server.clientid != client.ident:
					continue

				logger.info(f"Polling of game server {server.address}:{server.query_port} of game '{client.game_ident}' client '{client.ident}'")

				try:
					gs3 = Battlefield2(host=server.address, port=server.query_port, timeout=3.0)
					data = await gs3.get_status()
					num += int(data.info.get("numplayers", 0))
				except TimeoutError:
					logger.error(f"Polling of game server {server.address}:{server.query_port} failed, no response")
					continue
				except Exception as err:
					logger.error(f"Failed to poll the game server {server.address}:{server.query_port}: {err}")
					logger.trace("".join(traceback.format_exception(err)))

			logger.info(f"Game client has {num} players")
			self.__player_count[(client.game_ident, client.ident)] = num

		logger.info("Polling of game clients for the current player count on their game servers has been completed")

	async def _service_exception_handler(self, request: Request, exc: ServiceException) -> JSONResponse:
		status_code = 404 if isinstance(exc, NotFoundSException) else 400
		return JSONResponse(status_code=status_code, content={"detail": str(exc) or "Service error"})

	@asynccontextmanager
	async def _lifespan(self, app: FastAPI):
		logger.info("Starting the server...")
		app.state.core = self

		await RegisterTortoise(db_url=self.__db_url, modules={'models': ['tessellock.models', 'nbl_server.models']}, timezone=self.__timezone)

		# TODO: Replace with migrations at release
		#await Tortoise.generate_schemas(safe=True)

		self.__tsl.admin_panel.add_view(NewsAPView(self, NewsModel, icon="fa-solid fa-newspaper"))
		self.__tsl.admin_panel.add_view(PermanentNotificationAPView(self, PermanentNotificationModel, icon="fa-solid fa-bell"))
		self.__tsl.admin_panel.add_view(GameAPView(self, GameModel, icon="fa-solid fa-dice-d6"))
		self.__tsl.admin_panel.add_view(GameClientAPView(self, GameClientModel, icon="fa-solid fa-chess-rook"))
		self.__tsl.admin_panel.add_view(GameModAPView(self, GameModModel, icon="fa-solid fa-chess-board"))
		self.__tsl.admin_panel.add_view(GameMapAPView(self, GameMapModel, icon="fa-solid fa-map"))
		self.__tsl.admin_panel.add_view(GameServerAPView(self, GameServerModel, icon="fa-solid fa-server"))
		self.__tsl.admin_panel.add_view(FileAPView(self, FileModel, icon="fa-solid fa-file"))
		self.__tsl.admin_panel.add_view(StorageTaskAPView(self, StorageTaskModel, icon="fa-solid fa-list-ul"))
		self.__tsl.admin_panel.add_view(FileManifestAPView(self, FileManifestModel, icon="fa-solid fa-file-contract"))

		await self.__tsl.start()
		self.__task_scheduler.start()
		self.__tsl.admin_panel.app.state.core = self
		register_resumable_upload_routes(self.__tsl.admin_panel.app, self.__resumable_uploads)
		await self.__resumable_uploads.cleanup_expired()
		logger.info("Running")
		yield
		logger.info("Stopping the server...")
		await self.__tsl.stop()
		self.__task_scheduler.shutdown()
		await Tortoise.close_connections()
		logger.info("Stopped")