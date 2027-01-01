from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action
from tessellock.services import AccountService
from tessellock.models import PermissionGroupModel, GroupPermissionsModel
from starlette_admin.exceptions import FormValidationError
from datetime import datetime
from .ap_view import APView, InlineModelView


_types = {
	1: "Registered",
	2: "Created a new session",
	3: "Deleted session",
	4: "Updated account data",
	5: "Deleted account",
	6: "Changed account password",
	7: "Added account to a group",
	8: "Removed account from group",
	9: "Added a permission to account",
	10: "Removed a permission from account",
	11: "Made account an operator",
	12: "Revoked operator status from account",
	13: "Enabled account",
	14: "Disabled account",
	15: "Created a group",
	16: "Updated group data",
	17: "Deleted group",
	18: "Added a permission to group",
	19: "Removed a permission from group",
	20: "Enabled group",
	21: "Disabled group",
	100: "Created a game client",
	101: "Updated game client data",
	102: "Deleted a game client",
	103: "Changed game client reference status",
	104: "Created a game mod",
	105: "Updated game mod data",
	106: "Deleted a game mod",
	107: "Changed game mod default status",
	108: "Created a game server",
	109: "Updated game server data",
	110: "Deleted a game server",
	111: "Created a manifest download session",
	112: "Completed a manifest download session",
	113: "Set game disclaimer translation",
	114: "Deleted game disclaimer translation",
	115: "Set news translation",
	116: "Deleted news translation",
	117: "Created a game map",
	118: "Updated game map data",
	119: "Deleted a game map",
	120: "Changed game map default status",
	121: "Set game map description",
	122: "Deleted game map description",
	123: "Set game map mode/size",
	124: "Deleted game map mode/size",
	125: "Set permanent notification translation",
	126: "Deleted permanent notification translation",
}

async def _getter_type(request, obj):
	return _types.get(obj.type, str(obj.type))

class ChronicleAPView(APView):

	permission_read: str = "chronicle.read"
	action_permissions: dict[str, str] = {}

	menu_label = "Chronicle"
	fields_default_sort = [("dt_created", True)]

	fields = [
		StringField("uuid", label="ID", copy_to_clipboard=True),
		StringField("type", getter=_getter_type, label="Type"),
		DateTimeField("dt_created", label="Creation time"),
		JSONField("args", label="Args", exclude_from_list=True),
	]

	def can_edit(self, request: Request) -> bool:
		return False

	def can_create(self, request: Request) -> bool:
		return False

	def can_delete(self, request: Request) -> bool:
		return False

	def can_import(self, request: Request) -> bool:
		return False

	def can_export(self, request: Request) -> bool:
		return False