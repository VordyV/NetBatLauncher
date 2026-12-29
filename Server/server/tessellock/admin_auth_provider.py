from __future__ import annotations
from typing import TYPE_CHECKING

from starlette.templating import Jinja2Templates

if TYPE_CHECKING: from tessellock import Tessellock
from starlette_admin.auth import AdminUser, AuthProvider, LoginFailed
from starlette.requests import Request
from starlette.responses import Response
from ipaddress import ip_address
from dataclasses import dataclass, field
from .sadaps import IpBannedSadapsException, ProblemsRedisSadapsException
import traceback


@dataclass(kw_only=True)
class TessellockAdminUser(AdminUser):
	session_id: int
	account_id: int
	account_uuid: str
	permissions: list[str]
	is_op: bool

class TessellockAuthProvider(AuthProvider):

	def __init__(self, core: Tessellock, *args, **kwargs):
		self.__core = core
		super().__init__(*args, **kwargs)

	async def render_login(self, request: Request, templates: Jinja2Templates) -> Response:
		request.state._register = self.__core.settings.get("general").REGISTER_ACTIVITY
		return await super().render_login(request, templates)

	async def login(self, username: str, password: str, remember_me: bool, request: Request) -> None:
		user_agent = request.headers.get("user-agent", "")
		addr = ip_address(request.client.host)
		try:
			aid = await self.__core.account_service.authenticate(name_or_email=username, password=password, ip_address=addr, agent=user_agent, login_admin_panel=True)
			token = await self.__core.account_service.authorize(account_id=aid, ip_address=addr, agent=user_agent)
			request.session["token"] = token
		except IpBannedSadapsException:
			return Response(status_code=403)
			#raise LoginFailed("Attempt rejected, try again later")
		except ProblemsRedisSadapsException:
			raise LoginFailed("Login is impossible. Report the problem to the administrator")
		except Exception:
			traceback.print_exc()
			raise LoginFailed("Invalid username or password")

	async def authenticate(self, request: Request) -> TessellockAdminUser | None:
		token = request.session.get("token")
		if not token: return None
		user_agent = request.headers.get("user-agent", "")
		addr = ip_address(request.client.host)
		try:
			aid, sessid = await self.__core.account_session_service.authenticate(token, login_admin_panel=True)
			acc = await self.__core.account_service.get(account_id=aid)
			perms = await self.__core.account_service.get_permission_codes(account_id=aid)
			return TessellockAdminUser(username=acc.name, session_id=sessid, account_id=aid, permissions=perms, is_op=acc.is_op, account_uuid=acc.id)
		except Exception:
			#traceback.print_exc()
			return None

	async def logout(self, request: Request) -> None:
		admin_user = request.state.admin_user
		token = request.session.get("token")
		if not token: return None
		user_agent = request.headers.get("user-agent", "")
		addr = ip_address(request.client.host)
		try:
			await self.__core.account_session_service.delete(admin_user.session_id, initiator=admin_user.account_uuid)
		except Exception:
			return None
		finally:
			request.session.clear()