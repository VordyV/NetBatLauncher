from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action, route
from starlette_admin.exceptions import FormValidationError, ActionFailed
from starlette.responses import Response, RedirectResponse
from tessellock.services import AccountService
from tessellock.models import AccountPermissionsModel, AccountModel, AccountGroupsModel, AccountSessionModel
from tortoise import Model
from datetime import datetime
from .ap_view import APView, InlineModelView, CustomAPView
from tessellock.sadaps import SadapsBanMethod
from starlette_admin.auth import login_not_required
import httpx

class RegisterAPView(CustomAPView):

	permission_read: str | None = None

	add_to_menu = False
	path = "/register"

	@route("", methods=["GET", "POST"], name="register")
	@login_not_required
	async def index(self, request: Request) -> Response:
		login_url = str(request.url_for("admin:login"))

		if getattr(request.state, "admin_user", None) or not self.core.settings.get("general").REGISTER_ACTIVITY:
			return RedirectResponse(login_url, status_code=303)

		api_url = str(request.url_for("on_auth_register"))

		if request.method == "GET":
			return self.templates.TemplateResponse(request=request, name="register.html", context={"values": {}, "errors": {}, "login_url": login_url, "sk": self.core.cloudflare_turnstile_site_key})

		form = await request.form()

		if not await self._verify_turnstile(token=form.get("cf-turnstile-response"), ip_address=request.client.host):
			return self.templates.TemplateResponse(
				request=request,
				name="register.html",
				context={
					"values": {},
					"errors": {"general": "Invalid CAPTCHA. Please try again."},
					"login_url": login_url,
					"sk": self.core.cloudflare_turnstile_site_key
				},
				status_code=422,
			)

		values = {
			"name": str(form.get("name", "")).strip(),
			"email": str(form.get("email", "")).strip(),
		}

		errors = {}

		if form.get("password") != form.get("repassword"):
			errors["repassword"] = "Passwords do not match"

		if errors:
			return self.templates.TemplateResponse(
				request=request,
				name="register.html",
				context={
					"values": values,
					"errors": errors,
					"login_url": login_url,
					"sk": self.core.cloudflare_turnstile_site_key
				},
				status_code=422,
			)

		payload = {
			**values,
			"password": form.get("password"),
		}

		async with httpx.AsyncClient() as client:
			response = await client.post(api_url, json=payload)

		if response.is_success:
			return RedirectResponse(login_url, status_code=303)

		try:
			result = response.json()
		except ValueError:
			result = {}

		detail = result.get("detail")

		if response.status_code == 422 and isinstance(detail, list):
			for error in detail:
				location = error.get("loc", [])
				field = location[-1] if location else None
				message = error.get("msg", "Invalid value")

				if field in ("name", "email", "password"):
					errors[field] = message
				else:
					errors["general"] = message

		elif isinstance(detail, str):
			errors["general"] = detail
		else:
			errors["general"] = "Registration failed. Please try again."

		return self.templates.TemplateResponse(
			request=request,
			name="register.html",
			context={
				"values": values,
				"errors": errors,
				"login_url": login_url,
				"sk": self.core.cloudflare_turnstile_site_key
			},
			status_code=422 if response.status_code == 422 else 400,
		)

	async def _verify_turnstile(self, token: str, ip_address: str) -> bool:
		async with httpx.AsyncClient() as client:
			response = await client.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", json={"secret": self.core.cloudflare_turnstile_secret_key, "response": token, "remoteip": ip_address})
			result = response.json()
			return result.get("success", False)