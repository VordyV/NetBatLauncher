from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action, route
from starlette_admin.exceptions import FormValidationError, ActionFailed
from starlette.responses import Response, RedirectResponse
from tessellock.services import AccountService
from tessellock.models import AccountPermissionsModel, AccountModel, AccountGroupsModel, AccountSessionModel
from tortoise import Model
from datetime import datetime
from .ap_view import APView, InlineModelView, CustomAPView


class DashboardAPView(CustomAPView):

	permission_read: str = "dashboard.read"

	menu_label = "Dashboard"

	@route("")
	async def index(self, request: Request) -> Response:
		requests_per_minute = await self.core.sadaps.get_requests_per_minute()
		requests_over_last_hour = await self.core.sadaps.get_requests_over_last_hour()
		accounts = await self.core.account_service._count()
		sessions = await self.core.account_session_service._count()
		online = await self.core.account_session_service.online()
		return self.templates.TemplateResponse(request=request, name="dashboard.html", context={
			"requests_per_minute": requests_per_minute,
			"requests_over_last_hour": requests_over_last_hour,
			"accounts": accounts,
			"sessions": sessions,
			"online": online
		})