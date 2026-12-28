from starlette_admin.fields import *
from starlette_admin import action, ActionSelection, row_action, route
from starlette_admin.exceptions import FormValidationError, ActionFailed
from starlette.responses import Response, RedirectResponse
from tessellock.services import AccountService
from tessellock.models import AccountPermissionsModel, AccountModel, AccountGroupsModel, AccountSessionModel
from tortoise import Model
from datetime import datetime
from .ap_view import APView, InlineModelView, CustomAPView
import typing
from tortoise import Tortoise
import pydantic


def get_field_info(field, value):
	annotation = field.annotation
	args = typing.get_args(annotation)

	if type(None) in args:
		annotation = next(t for t in args if t is not type(None))

	config = field.json_schema_extra or {}
	widget = config.get("widget")
	options = []

	if typing.get_origin(annotation) is typing.Literal:
		widget = "select"
		options = [{"value": v, "label": str(v)} for v in typing.get_args(annotation)]

	elif isinstance(annotation, type) and issubclass(annotation, Enum):
		widget = "select"
		options = [{"value": v.value, "label": v.name} for v in annotation]

	elif widget is None:
		if annotation is str: widget = "text"
		elif annotation is int: widget = "integer"
		elif annotation is float: widget = "float"
		elif annotation is bool: widget = "boolean"

	if isinstance(value, Enum):
		value = value.value

	return {
		"desc": field.description,
		"type": widget,
		"value": value,
		"options": options,
		"null": type(None) in args
	}

class SettingsAPView(CustomAPView):

	permission_read: str = "settings.read"

	menu_label = "Settings"
	path = "/settings"

	@route("", methods=["GET", "POST"])
	async def index(self, request: Request) -> Response:

		save = False
		if request.method == "POST":
			form = await request.form()
			updated = {}
			errors = {}

			for section, settings in self.core.settings.items():
				data = {}

				for option, field in type(settings).model_fields.items():
					key = f"{section}__{option}"
					args = typing.get_args(field.annotation)

					if field.annotation is bool or (bool in args and type(None) not in args):
						values = form.getlist(key)
						data[option] = values[-1] if values else "false"
						continue

					value = form.get(key)

					if value == "" and type(None) in args:
						value = None

					data[option] = value

				try:
					updated[section] = type(settings).model_validate(data)
				except pydantic.ValidationError as exc:
					for error in exc.errors():
						option = error["loc"][0]
						errors[f"{section}__{option}"] = error["msg"]

			if not errors:
				self.core.settings.update(updated)
				await self.core.save_settings()

				return RedirectResponse(str(request.url), status_code=303)

		sections = {}

		for section, settings in self.core.settings.items():
			fields = {}

			for option, field in type(settings).model_fields.items():
				info = get_field_info(field, getattr(settings, option))

				extra = field.json_schema_extra or {}
				provider = extra.get("options_provider")

				if provider:
					info["options"] = await self.get_model_options(provider, request)

				fields[option] = info

			sections[section] = fields

		return self.templates.TemplateResponse(request=request, name="settings.html", context={"sections": sections, "save": save})

	async def get_model_options(self, provider: str, request: Request):
		if "." not in provider:
			raise ValueError(
				f"Invalid options_provider '{provider}'. "
				"Expected format: 'app_label.ModelName'"
			)

		app_label, model_name = provider.rsplit(".", 1)
		model = Tortoise.apps.get_model(app_label, model_name)

		records = await model.all()

		return [
			{
				"value": record.pk,
				"label": record.__admin_repr__(request) if hasattr(record, "__admin_repr__") else str(record)
			}
			for record in records
		]