from pydantic import BaseModel
from datetime import datetime

class ResponseFile(BaseModel):
	ident: str
	checksum_sha256: str
	url: str
	path: str
	size: int

class ResponseGameFilesManifest(BaseModel):
	ident: str
	files: list[ResponseFile]
	size: int
	session_id: str | None

class GameServerData(BaseModel):
	address: str
	query_port: int
	name: str | None
	clientid: str

class GameServers(BaseModel):
	servers: list[GameServerData] = []

class GameClient(BaseModel):
	ident: str
	name: str
	short_name: str
	files: bool
	reference: bool
	ms_address: str | None
	ms_enckey: str | None

class GameClients(BaseModel):
	gameid: str | None
	clients: list[GameClient] = []

class Game(BaseModel):
	ident: str
	name: str
	short_name: str
	files: bool
	default_mod_id: str | None
	reference_client_id: str | None
	default_maps: list[str] | None

class Games(BaseModel):
	games: list[Game] = []

class GameMod(BaseModel):
	modid: str
	name: str
	version: str
	developer: str
	files: bool
	default: bool

class GameMods(BaseModel):
	mods: list[GameMod]

class Exchange(BaseModel):
	access_token: str

class AuthCallback(BaseModel):
	otc: str

class ManifestTask(BaseModel):
	id: str
	status: int
	progress: float
	error: str | None
	last_activity: datetime | None = None

class GameDisclaimer(BaseModel):
	text: str

class NewsImageData(BaseModel):
	storage: str
	key: str

class NewsData(BaseModel):
	id: str
	title: str
	text: str
	account_name: str
	created_at: datetime
	modified: datetime
	image: NewsImageData | None = None

class NewsResponse(BaseModel):
	id: str
	title: str
	text: str
	account_name: str
	created_at: datetime
	modified: datetime
	image: str | None = None

class ManifestFileData(BaseModel):
	ident: str
	checksum_sha256: str
	path: str
	size: int

class FileDownloadData(BaseModel):
	filename: str
	path: str
	storage: str

class GameMapSizeInfo(BaseModel):
	size: int
	preview: NewsImageData | None = None

class GameMapModeInfo(BaseModel):
	mode: str
	sizes: list[GameMapSizeInfo] = []

class GameMapInfo(BaseModel):
	mapid: str
	name: str
	author: str
	version: str
	files: bool
	default: bool
	preview: NewsImageData | None = None
	description: str | None = None
	tags: list[str] = []
	modes: list[GameMapModeInfo] = []

class GameMapsInfo(BaseModel):
	maps: list[GameMapInfo] = []

class GameMapSize(BaseModel):
	size: int
	preview: str | None = None

class GameMapMode(BaseModel):
	mode: str
	sizes: list[GameMapSize] = []

class GameMap(BaseModel):
	mapid: str
	name: str
	author: str
	version: str
	files: bool
	default: bool
	preview: str | None = None
	description: str | None = None
	tags: list[str] = []
	modes: list[GameMapMode] = []

class GameMaps(BaseModel):
	maps: list[GameMap] = []

class PermanentNotificationResponse(BaseModel):
	id: int
	text: str
	is_critical: bool
	created_at: datetime
	modified: datetime
