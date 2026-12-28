from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action
from tessellock.services import AccountService
from datetime import datetime
from .ap_view import APView
from jinja2 import Template


async def _getter_session_expiration(request, obj):
	state = request.app.state.parent_state
	core = state.tessellock
	return obj.last_access + core.session_expiration

async def _getter_maximum_session_lifetime(request, obj):
	state = request.app.state.parent_state
	core = state.tessellock
	return obj.dt_created + core.maximum_session_lifetime

class AccountSessionAPView(APView):

	permission_read: str = "accounts.sessions.read"
	permission_delete: str = "accounts.sessions.delete"
	action_permissions: dict[str, str] = {}

	menu_label = "Sessions"
	fields_default_sort = [("dt_created", True)]

	detail_template = "account_session_detail.html"

	fields = [
		UUIDField("uuid", label="ID"),
		HasOne("account", label="Account", key="account-model"),
		BooleanField("is_op", label="Operator", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("dt_created", label="Creation time", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("last_access", label="Update time", read_only=True, exclude_from_edit=True, exclude_from_create=True, exclude_from_list=True),
		DateTimeField("session_expiration", getter=_getter_session_expiration, label="Session expiration", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		DateTimeField("maximum_session_lifetime", getter=_getter_maximum_session_lifetime, label="Maximum session lifetime", read_only=True, exclude_from_edit=True, exclude_from_create=True),
		IPAddressField("ip_address", label="IP address", copy_to_clipboard=True, exclude_from_list=True),
		StringField("agent", label="Agent", read_only=True, exclude_from_edit=True, exclude_from_create=True),
	]

	def can_edit(self, request: Request) -> bool:
		return False

	def can_create(self, request: Request) -> bool:
		return False

	def can_import(self, request: Request) -> bool:
		return False

	def can_export(self, request: Request) -> bool:
		return False

	async def serialize(self, obj: Any, request: Request, include_relationships: bool = True, include_select2: bool = False) -> dict[str, Any]:
		data = await super().serialize(
            obj,
            request,
            include_relationships=include_relationships,
            include_select2=include_select2,
        )

		if request.state.action == RequestAction.DETAIL:
			source = await self.core.account_session_service.get_source(obj.id)

			data["source"] = {
				"country": source.country,
				"city": source.city,
				"isp": source.isp,
				"asn": source.asn,
				"is_vpn": source.is_vpn,
				"is_tor": source.is_tor,
				"is_proxy": source.is_proxy,
				"is_datacenter": source.is_datacenter,
				"is_vpn_possible": source.is_vpn or source.is_tor or source.is_proxy or source.is_datacenter
			}

		return data