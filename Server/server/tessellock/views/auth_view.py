from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, Response
from ipaddress import ip_address
from tessellock.view_context import UVC, VC
from tessellock.schemes import *
from tessellock.sadaps import Sadaps
from datetime import timedelta
from tessellock.view_exceptions import RegUnavailableVException
from tessellock.view_exceptions import InvalidCfTurnstileVException


auth_router = APIRouter(prefix="/auth")

@auth_router.post("/register", dependencies=[])
async def on_auth_register(ctx: UVC, data: RegisterRequest):
	if not ctx.core.settings.get("general").REGISTER_ACTIVITY: raise RegUnavailableVException()
	if ctx.core.cloudflare_turnstile_site_key and not await ctx.core.account_service.verify_turnstile(token=data.cf_turnstile, ip_address=ctx.request.client.host): raise InvalidCfTurnstileVException()
	await ctx.core.account_service.create(name=data.name, email=data.email, password=data.password, is_operator=False)

@auth_router.post("/login", dependencies=[])
async def on_auth_login(ctx: UVC, data: LoginRequest) -> AccountSession:
	user_agent = ctx.request.headers.get("user-agent", "")
	addr = ip_address(ctx.request.client.host)

	aid = await ctx.core.account_service.authenticate(data.name_or_email, data.password, addr, user_agent)

	token = await ctx.core.account_service.authorize(aid, addr, user_agent)
	return AccountSession(access_token=token)

@auth_router.post("/logout", dependencies=[])
async def on_auth_logout(ctx: VC):
	await ctx.core.account_session_service.delete(ctx.session_id, initiator=ctx.account_id)