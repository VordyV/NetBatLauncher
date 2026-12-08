from __future__ import annotations
from abc import ABC
from typing import TYPE_CHECKING, Any, Generic, NoReturn, TypeVar
from uuid import UUID
from tortoise import fields
from tortoise.models import Model
from .service_exceptions import ModelIdentAmbiguousSException, NotFoundSException
if TYPE_CHECKING: from .core import NetBatLauncherServer

ModelT = TypeVar("ModelT", bound=Model)


class Service(ABC):

	def __init__(self, core: NetBatLauncherServer):
		self.core = core


class ModelService(Service, Generic[ModelT]):

	model: type[ModelT]
	not_found_exception: type[NotFoundSException] = NotFoundSException
	ident_field: str | None = "ident"

	def _not_found(self, **filters: Any) -> NoReturn:
		criteria = ", ".join(f"{key}={value}" for key, value in filters.items())
		raise self.not_found_exception(f"Not found {criteria}")

	def _validate_filters(self, filters: dict[str, Any]) -> None:
		for value in filters.values():
			if isinstance(value, Model):
				raise TypeError(f"Pass a foreign-key id instead of a {type(value).__name__} instance")

	async def _find_one(self, **filters: Any) -> ModelT | None:
		self._validate_filters(filters)
		items = await self.model.filter(**filters).limit(2).all()
		if len(items) > 1:
			raise ModelIdentAmbiguousSException(
				f"{self.model.__name__} lookup is ambiguous ({filters!r}); use database id or add a scope"
			)
		return items[0] if items else None

	async def _get_one(self, **filters: Any) -> ModelT:
		item = await self._find_one(**filters)
		if item is None:
			self._not_found(**filters)
		return item

	async def get_by_id(self, model_id: int) -> ModelT:
		return await self._get_one(id=model_id)

	async def get_optional_by_id(self, model_id: int) -> ModelT | None:
		return await self._find_one(id=model_id)

	async def get_by_ident(self, ident: str | UUID, **scope: Any) -> ModelT:
		if self.ident_field is None:
			raise NotImplementedError(f"{self.model.__name__} has no ident field")
		return await self._get_one(**{self.ident_field: ident}, **scope)

	async def get_optional_by_ident(self, ident: str | UUID, **scope: Any) -> ModelT | None:
		if self.ident_field is None:
			raise NotImplementedError(f"{self.model.__name__} has no ident field")
		return await self._find_one(**{self.ident_field: ident}, **scope)

	async def get_by_uuid(self, ident: str | UUID, **scope: Any) -> ModelT:
		item = await self.get_optional_by_uuid(ident, **scope)
		if item is None:
			self._not_found(**{self.ident_field or "ident": ident}, **scope)
		return item

	async def get_optional_by_uuid(self, ident: str | UUID, **scope: Any) -> ModelT | None:
		if self.ident_field is None:
			raise NotImplementedError(f"{self.model.__name__} has no ident field")
		self._validate_filters(scope)
		try:
			value = ident if isinstance(ident, UUID) else UUID(str(ident))
		except (ValueError, TypeError, AttributeError):
			return None
		field = self.model._meta.fields_map[self.ident_field]
		if isinstance(field, fields.UUIDField):
			return await self.get_optional_by_ident(value, **scope)
		item = await self.get_optional_by_ident(value.hex, **scope)
		if item is None and str(value) != value.hex:
			item = await self.get_optional_by_ident(str(value), **scope)
		return item

	async def exists_by_id(self, model_id: int) -> bool:
		return await self.model.filter(id=model_id).exists()

	async def exists_by_ident(self, ident: str | UUID, **scope: Any) -> bool:
		if self.ident_field is None:
			raise NotImplementedError(f"{self.model.__name__} has no ident field")
		filters = {self.ident_field: ident, **scope}
		self._validate_filters(filters)
		return await self.model.filter(**filters).exists()

	async def exists_by_uuid(self, ident: str | UUID, **scope: Any) -> bool:
		if self.ident_field is None:
			raise NotImplementedError(f"{self.model.__name__} has no ident field")
		self._validate_filters(scope)
		try:
			value = ident if isinstance(ident, UUID) else UUID(str(ident))
		except (ValueError, TypeError, AttributeError):
			return False
		field = self.model._meta.fields_map[self.ident_field]
		if isinstance(field, fields.UUIDField):
			filters = {self.ident_field: value, **scope}
			self._validate_filters(filters)
			return await self.model.filter(**filters).exists()
		filters = {self.ident_field: value.hex, **scope}
		self._validate_filters(filters)
		if await self.model.filter(**filters).exists():
			return True
		canonical_filters = {self.ident_field: str(value), **scope}
		return await self.model.filter(**canonical_filters).exists() if str(value) != value.hex else False

	async def create(self, **values: Any) -> ModelT:
		self._validate_values(values)
		return await self.model.create(**values)

	async def update_by_id(self, model_id: int, **values: Any) -> ModelT:
		if not values:
			return await self.get_by_id(model_id)
		self._validate_values(values)
		item = await self.get_by_id(model_id)
		for name, value in values.items():
			setattr(item, name, value)
		await item.save()
		return item

	async def update_by_ident(self, ident: str | UUID, *, scope: dict[str, Any] | None = None, **values: Any) -> ModelT:
		item = await self.get_by_ident(ident, **(scope or {}))
		return await self.update_by_id(item.id, **values)

	async def delete_by_id(self, model_id: int) -> bool:
		return bool(await self.model.filter(id=model_id).delete())

	async def delete_by_ident(self, ident: str | UUID, **scope: Any) -> bool:
		item = await self.get_by_ident(ident, **scope)
		return await self.delete_by_id(item.id)

	async def update_by_uuid(self, ident: str | UUID, *, scope: dict[str, Any] | None = None, **values: Any) -> ModelT:
		item = await self.get_by_uuid(ident, **(scope or {}))
		return await self.update_by_id(item.id, **values)

	async def delete_by_uuid(self, ident: str | UUID, **scope: Any) -> bool:
		item = await self.get_by_uuid(ident, **scope)
		return await self.delete_by_id(item.id)

	def _validate_values(self, values: dict[str, Any]) -> None:
		valid_fields = set(self.model._meta.fields_map) | set(self.model._meta.fields_db_projection)
		for name, value in values.items():
			if name == "id" or name not in valid_fields:
				raise ValueError(f"'{name}' is not an updatable field of {self.model.__name__}")
			if isinstance(value, Model):
				raise TypeError(f"Pass a foreign-key id instead of a {type(value).__name__} instance")
