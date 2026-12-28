from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action
from starlette_admin.exceptions import FormValidationError, ActionFailed
from tessellock.services import AccountService
from tessellock.models import AccountPermissionsModel, AccountModel, AccountGroupsModel, AccountSessionModel
from tortoise import Model
from datetime import datetime
from .ap_view import APView, InlineModelView
from tessellock.sadaps import SadapsBanMethod


class SadapsBanlistAPView(APView):

	permission_read: str = "sadaps.banlist.read"
	permission_create: str = "sadaps.banlist.create"
	permission_edit: str = "sadaps.banlist.update"
	permission_delete: str = "sadaps.banlist.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "Banlist"
	display_name = "ban"

	fields = [
		"id",
		StringField("ipv4_address", label="IPv4 address", copy_to_clipboard=True),
		StringField("ipv6_address", label="IPv6 address", copy_to_clipboard=True),
		HasOne("account", label="Account", key="account-model"),
		EnumField("method", enum=SadapsBanMethod, label="Method", required=True),
		StringField("reason", label="Reason", required=True),
		DateTimeField("dt_expiration", label="Expiration")
	]

	async def _before(self, obj: Any):
		if obj.method == SadapsBanMethod.IP_ADDRESS and (not obj.ipv4_address and not obj.ipv6_address):
			raise FormValidationError({"ipv4_address" :"For the method by IP address, the IP address itself is not specified. Add an IPv4 or IPv6"})

		if obj.method == SadapsBanMethod.ACCOUNT and not obj.account:
			raise FormValidationError({"account" :"For the method by account, the account itself is not specified. Select which user you want to ban"})

	async def before_create(self, request: Request, data: dict[str, Any], obj: Any) -> None:
		await self._before(obj)