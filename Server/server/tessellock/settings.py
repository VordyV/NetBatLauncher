import pydantic
from typing import Annotated, Literal
from enum import Enum

class SettingsSection(pydantic.BaseModel): pass

class Settings(SettingsSection):
	DEFAULT_GROUP: int | None = pydantic.Field(
		default=None,
		description="Group assigned to new accounts",
		json_schema_extra={"widget": "select", "options_provider": "models.PermissionGroupModel"}
	)

	REGISTER_ACTIVITY: bool = pydantic.Field(
		default=False,
		description="Allow creating new accounts via the public registration page"
	)

	'''
	SERVER_MODE: Literal["normal", "maintenance"] = pydantic.Field(
		default="normal",
		description="Server operating mode"
	)

	MAINTENANCE_MESSAGE: str = pydantic.Field(
		default="",
		description="Message displayed during maintenance",
		json_schema_extra={"widget": "textarea"}
	)
	'''