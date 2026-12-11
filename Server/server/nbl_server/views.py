from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from .language import Language
from .schemes import (
	Game, GameClient, GameClients, GameDisclaimer, GameMap, GameMapInfo,
	GameMapMode, GameMaps, GameMod, GameMods, GameServers, Games,
	GameMapSize, ManifestFileData, ManifestTask, NewsResponse,
	PermanentNotificationResponse, ResponseFile, ResponseGameFilesManifest,
)
from .server_status import ServerStatus
from .services import ManifestInfo
from .storage import StorageObjectType

router = APIRouter(prefix="/api")


class Context:
	def __init__(self, request: Request):
		self.request = request
		self.core = request.app.state.core


async def ctx(request: Request) -> Context:
	return Context(request)


CtxField = Annotated[Context, Depends(ctx)]
GameIdField = Annotated[str, Query(min_length=1, max_length=64)]
GameClientIdField = Annotated[str, Query(min_length=1, max_length=64)]
GameModIdField = Annotated[str, Query(min_length=1, max_length=64)]
GameMapIdField = Annotated[str, Query(min_length=1, max_length=64)]
ManifestTaskIdField = Annotated[str, Query(min_length=32, max_length=32)]
ClientVersionField = Annotated[str, Query(max_length=8)]
ClientIdField = Annotated[str, Query(min_length=32, max_length=32)]
UserOsField = Annotated[str, Query(max_length=16)]
ManifestSessionIdField = Annotated[str, Query(min_length=32, max_length=32)]
PageLimitField = Annotated[int, Query(ge=1, le=200, description="Maximum number of items to return (1-200)")]
PageOffsetField = Annotated[int, Query(ge=0, le=1000000, description="Number of items to skip")]


def build_manifest_response(request: Request, manifest: ManifestInfo, session_id: str | None) -> ResponseGameFilesManifest:
	return ResponseGameFilesManifest(
		ident=manifest.ident,
		files=[
			ResponseFile(
				ident=file.ident,
				checksum_sha256=file.checksum_sha256,
				url=str(request.url_for("storage_download", file_id=file.ident)),
				path=file.path,
				size=file.size,
			)
			for file in manifest.files
		],
		size=manifest.size,
		session_id=session_id,
	)


def _image_url(request: Request, image) -> str | None:
	if not image:
		return None
	try:
		return str(request.url_for("admin:file", storage=image.storage, path=image.key))
	except (AttributeError, KeyError, ValueError):
		return None


def build_game_map_response(request: Request, item: GameMapInfo) -> GameMap:
	return GameMap(
		mapid=item.mapid,
		name=item.name,
		author=item.author,
		version=item.version,
		files=item.files,
		default=item.default,
		preview=_image_url(request, item.preview),
		description=item.description,
		tags=item.tags,
		modes=[
			GameMapMode(
				mode=mode.mode,
				sizes=[GameMapSize(size=size.size, preview=_image_url(request, size.preview)) for size in mode.sizes],
			)
			for mode in item.modes
		],
	)


@router.get("/games/files/manifest", description="Get the list of game files and links to download them")
async def games_files_manifest(ctx: CtxField, gameid: GameIdField, install: bool = False, clientversion: ClientVersionField = None, clientid: ClientIdField = None, useros: UserOsField = None) -> ResponseGameFilesManifest:
	manifest = await ctx.core.file_manifest_service.get_for_game(gameid)
	if not manifest:
		raise HTTPException(status_code=404, detail="Game files manifest does not exist")
	session_id = None
	if install:
		session_id = await ctx.core.manifest_download_session_service.create(
			manifest.id,
			client_version=clientversion,
			client_id=clientid,
			user_os=useros,
			possible_vpn=False,
		)
	return build_manifest_response(ctx.request, manifest, session_id)


@router.get("/games/files/manifest/endsession")
async def games_files_manifest_end_session(ctx: CtxField, msid: ManifestSessionIdField):
	if not await ctx.core.manifest_download_session_service.complete(msid):
		raise HTTPException(status_code=404, detail="Manifest download session does not exist or is already completed")
	return Response(status_code=204)


@router.get("/games/clients/files/manifest", description="Get the list of game client files and links to download them")
async def games_clients_files_manifest(ctx: CtxField, gameid: GameIdField, clientid: GameClientIdField) -> ResponseGameFilesManifest:
	manifest = await ctx.core.file_manifest_service.get_for_client(gameid, clientid)
	if not manifest:
		raise HTTPException(status_code=404, detail="Game client files manifest does not exist")
	return build_manifest_response(ctx.request, manifest, "")


@router.get("/games/mods/files/manifest", description="Get the list of game mod files and links to download them")
async def games_mods_files_manifest(ctx: CtxField, gameid: GameIdField, modid: GameModIdField) -> ResponseGameFilesManifest:
	manifest = await ctx.core.file_manifest_service.get_for_mod(gameid, modid)
	if not manifest:
		raise HTTPException(status_code=404, detail="Game mod files manifest does not exist")
	return build_manifest_response(ctx.request, manifest, "")


@router.get("/games/maps/files/manifest", description="Get the files and download links for a map belonging to a game mod")
async def games_maps_files_manifest(ctx: CtxField, gameid: GameIdField, modid: GameModIdField, mapid: GameMapIdField) -> ResponseGameFilesManifest:
	manifest = await ctx.core.file_manifest_service.get_for_map(gameid, modid, mapid)
	if not manifest:
		raise HTTPException(status_code=404, detail="Game map files manifest does not exist")
	return build_manifest_response(ctx.request, manifest, "")


@router.get("/storage/download/{file_id}", name="storage_download", description="Download a file by its id")
async def storage_download(ctx: CtxField, file_id: str):
	file = await ctx.core.file_service.get_download(file_id)
	if not file:
		return Response(status_code=404)
	if file.storage != ctx.core.storage.name:
		raise HTTPException(status_code=501, detail=f"Storage backend '{file.storage}' is not configured")
	if ctx.core.storage.object_type == StorageObjectType.path:
		return FileResponse(file.path, filename=file.filename)
	if ctx.core.storage.object_type == StorageObjectType.url:
		return RedirectResponse(url=file.path)
	raise HTTPException(status_code=501, detail="This storage type is not supported for downloads")


@router.get("/games/servers", description="Get the list of game servers for the game or game client")
async def games_servers(ctx: CtxField, gameid: GameIdField, clientid: GameClientIdField | None = None, limit: PageLimitField = 50, offset: PageOffsetField = 0) -> GameServers:
	result, _ = await ctx.core.game_server_service.get_page(gameid, limit, offset, clientid)
	return result


@router.get("/games/mods")
async def games_mods(ctx: CtxField, gameid: GameIdField, limit: PageLimitField = 50, offset: PageOffsetField = 0) -> GameMods:
	result, _ = await ctx.core.game_mod_service.get_page(gameid, limit, offset)
	return result


@router.get("/games/mod")
async def games_mod(ctx: CtxField, gameid: GameIdField, modid: GameModIdField) -> GameMod:
	return await ctx.core.game_mod_service.get(gameid, modid)


@router.get("/games/clients", description="Get the list of clients for the game")
async def games_clients(ctx: CtxField, gameid: GameIdField) -> GameClients:
	return await ctx.core.game_client_service.get_all(gameid)


@router.get("/games/client")
async def games_client(ctx: CtxField, gameid: GameIdField, clientid: GameClientIdField) -> GameClient:
	return await ctx.core.game_client_service.get(gameid, clientid)


@router.get("/games", description="Get the list of games")
async def games(ctx: CtxField) -> Games:
	return await ctx.core.game_service.get_all()


@router.get("/game")
async def game_read(ctx: CtxField, gameid: GameIdField) -> Game:
	return await ctx.core.game_service.get(gameid)


@router.get("/storage/tasks")
async def storage_manifest(ctx: CtxField, manifestid: ManifestTaskIdField) -> ManifestTask:
	task = await ctx.core.storage_task_service.get(manifestid, ctx.core.storage)
	if not task:
		raise HTTPException(status_code=404, detail="Storage task does not exist")
	return task


@router.get("/heartbeat")
async def heartbeat(ctx: CtxField) -> ServerStatus:
	raise Exception()
	return ctx.core.status


@router.head("/status")
async def status(ctx: CtxField):
	return Response(status_code=200)


@router.get("/games/disclaimers")
async def games_disclaimers(ctx: CtxField, gameid: GameIdField, langcode: Language = Language.en) -> GameDisclaimer:
	disclaimer = await ctx.core.game_disclaimer_service.get(gameid, langcode)
	if not disclaimer:
		raise HTTPException(status_code=404, detail="Game disclaimer does not exist")
	return disclaimer


@router.get("/games/servers/numplayers")
async def games_servers_num_players(ctx: CtxField, gameid: GameIdField, clientid: GameClientIdField) -> int:
	return ctx.core.player_count.get((gameid, clientid), 0)


@router.get("/games/servers/numplayers/all")
async def games_servers_num_players_all(ctx: CtxField) -> int:
	return sum(ctx.core.player_count.values())


@router.get("/news", response_model=list[NewsResponse], description="Get news for the selected language")
async def news_read(ctx: CtxField, langcode: Language = Language.en, limit: PageLimitField = 50, offset: PageOffsetField = 0) -> list[NewsResponse]:
	news, _ = await ctx.core.news_service.get_page(langcode, limit, offset)
	return [
		NewsResponse(
			id=item.id,
			title=item.title,
			text=item.text,
			account_name=item.account_name,
			created_at=item.created_at,
			modified=item.modified,
			image=str(ctx.request.url_for("admin:file", storage=item.image.storage, path=item.image.key)) if item.image else None,
		)
		for item in news
	]


@router.get("/games/maps", description="Get the list of maps for a game mod (requires gameid and modid)")
async def games_maps(ctx: CtxField, gameid: GameIdField, modid: GameModIdField, default_only: bool = False, limit: PageLimitField = 50, offset: PageOffsetField = 0) -> GameMaps:
	maps, _ = await ctx.core.game_map_service.get_page(gameid, modid, limit, offset, default_only)
	return GameMaps(maps=[build_game_map_response(ctx.request, item) for item in maps.maps])


@router.get("/games/map", description="Get game map information (requires gameid, modid and mapid)")
async def games_map_read(ctx: CtxField, gameid: GameIdField, modid: GameModIdField, mapid: GameMapIdField, langcode: Language = Language.en) -> GameMap:
	item = await ctx.core.game_map_service.get(gameid, modid, mapid, langcode)
	return build_game_map_response(ctx.request, item)


@router.get("/notifications", response_model=list[PermanentNotificationResponse], description="Get permanent banner notifications for the selected language")
async def permanent_notifications_read(ctx: CtxField, langcode: Language = Language.en) -> list[PermanentNotificationResponse]:
	return await ctx.core.permanent_notification_service.get_all(langcode)