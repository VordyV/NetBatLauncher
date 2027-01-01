from tessellock.chronicle_types import ChronicleTypeArg
from typing import Any
from .language import Language


# Game clients. The EnctypeX key itself is deliberately never stored in the chronicle.
class CreateGameClientChronicleType(ChronicleTypeArg):
	type: int = 100
	game_ident: str
	client_ident: str
	name: str
	short_name: str
	reference: bool
	master_server_address: str | None
	master_server_enctypex_key_set: bool
	file_manifest_id: int | None


class UpdateGameClientChronicleType(ChronicleTypeArg):
	type: int = 101
	game_ident: str
	client_ident: str
	new_name: str | None
	new_short_name: str | None
	new_master_server_address: str | None
	master_server_enctypex_key_changed: bool | None
	new_reference: bool | None
	new_file_manifest_id: int | None


class DeleteGameClientChronicleType(ChronicleTypeArg):
	type: int = 102
	game_ident: str
	client_ident: str


class SetGameClientReferenceChronicleType(ChronicleTypeArg):
	type: int = 103
	game_ident: str
	client_ident: str
	reference: bool


# Game mods
class CreateGameModChronicleType(ChronicleTypeArg):
	type: int = 104
	game_ident: str
	mod_ident: str
	name: str
	version: str
	developer: str
	default: bool
	file_manifest_id: int | None


class UpdateGameModChronicleType(ChronicleTypeArg):
	type: int = 105
	game_ident: str
	mod_ident: str
	new_ident: str | None
	new_name: str | None
	new_version: str | None
	new_developer: str | None
	new_default: bool | None
	new_file_manifest_id: int | None


class DeleteGameModChronicleType(ChronicleTypeArg):
	type: int = 106
	game_ident: str
	mod_ident: str


class SetGameModDefaultChronicleType(ChronicleTypeArg):
	type: int = 107
	game_ident: str
	mod_ident: str
	default: bool


# Game servers
class CreateGameServerChronicleType(ChronicleTypeArg):
	type: int = 108
	game_ident: str
	client_ident: str
	server_ident: str
	address: str
	query_port: int
	name: str


class UpdateGameServerChronicleType(ChronicleTypeArg):
	type: int = 109
	game_ident: str
	client_ident: str
	server_ident: str
	new_address: str | None
	new_query_port: int | None
	new_name: str | None


class DeleteGameServerChronicleType(ChronicleTypeArg):
	type: int = 110
	game_ident: str
	client_ident: str
	server_ident: str


# Manifest download sessions
class CreateManifestDownloadSessionChronicleType(ChronicleTypeArg):
	type: int = 111
	session_id: str
	manifest_id: int
	client_version: str | None
	client_id: str | None
	user_os: str | None
	possible_vpn: bool


class CompleteManifestDownloadSessionChronicleType(ChronicleTypeArg):
	type: int = 112
	session_id: str
	manifest_id: int


# Game disclaimer translations
class SetGameDisclaimerChronicleType(ChronicleTypeArg):
	type: int = 113
	game_ident: str
	langcode: Language
	text: str


class DeleteGameDisclaimerChronicleType(ChronicleTypeArg):
	type: int = 114
	game_ident: str
	langcode: Language


# News translations
class SetNewsTranslationChronicleType(ChronicleTypeArg):
	type: int = 115
	news_ident: str
	langcode: Language
	title: str
	text: str


class DeleteNewsTranslationChronicleType(ChronicleTypeArg):
	type: int = 116
	news_ident: str
	langcode: Language


# Game maps
class CreateGameMapChronicleType(ChronicleTypeArg):
	type: int = 117
	game_ident: str
	mod_ident: str
	map_ident: str
	name: str
	author: str
	version: str
	default: bool
	preview: dict[str, Any] | None
	tags: list[str]
	file_manifest_id: int | None


class UpdateGameMapChronicleType(ChronicleTypeArg):
	type: int = 118
	game_ident: str
	mod_ident: str
	map_ident: str
	new_ident: str | None
	new_name: str | None
	new_author: str | None
	new_version: str | None
	new_default: bool | None
	new_preview: dict[str, Any] | None
	new_tags: list[str] | None
	new_file_manifest_id: int | None


class DeleteGameMapChronicleType(ChronicleTypeArg):
	type: int = 119
	game_ident: str
	mod_ident: str
	map_ident: str


class SetGameMapDefaultChronicleType(ChronicleTypeArg):
	type: int = 120
	game_ident: str
	mod_ident: str
	map_ident: str
	default: bool


class SetGameMapDescriptionChronicleType(ChronicleTypeArg):
	type: int = 121
	game_ident: str
	mod_ident: str
	map_ident: str
	langcode: Language
	text: str


class DeleteGameMapDescriptionChronicleType(ChronicleTypeArg):
	type: int = 122
	game_ident: str
	mod_ident: str
	map_ident: str
	langcode: Language


# Game map mode / size entries
class SetGameMapModeSizeChronicleType(ChronicleTypeArg):
	type: int = 123
	game_ident: str
	mod_ident: str
	map_ident: str
	mode: str
	size: int
	preview: dict[str, Any] | None


class DeleteGameMapModeSizeChronicleType(ChronicleTypeArg):
	type: int = 124
	game_ident: str
	mod_ident: str
	map_ident: str
	mode: str
	size: int


# Permanent notification translations
class SetPermanentNotificationTranslationChronicleType(ChronicleTypeArg):
	type: int = 125
	notification_id: int
	langcode: Language
	text: str


class DeletePermanentNotificationTranslationChronicleType(ChronicleTypeArg):
	type: int = 126
	notification_id: int
	langcode: Language
