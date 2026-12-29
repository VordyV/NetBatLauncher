import inspect
import os
import traceback
import uuid
from ipaddress import IPv4Address
from hashlib import sha256
from .service import Service, service_exception_handler
from .models import AccountModel, AccountSessionModel, PermissionGroupModel, PermissionModel, GroupPermissionsModel, AccountPermissionsModel, AccountGroupsModel, AccountPermissionsModel, ChronicleModel, SourceAccountSessionModel, SettingsModel
from .schemes import *
from .service_exceptions import *
from tortoise.expressions import Q
from tortoise.exceptions import IntegrityError
import bcrypt
import asyncio
import tortoise.timezone
from datetime import timedelta, datetime
from .chronicle_types import *
from tortoise import fields
import httpx
import pydantic
from .settings import SettingsSection
from tortoise.expressions import RawSQL


class AccountSessionService(Service):

	model = AccountSessionModel
	encodings: str = "ascii"

	async def _gen_hash_token(self, token: str | None = None):
		return await asyncio.to_thread(sha256(token.encode(self.encodings)).hexdigest)

	async def create(self, account_id: int, ip_address: IPv4Address, agent: str, login_admin_panel: bool = False) -> str:
		self.core.logger.debug(f"Creating account session: account_id={account_id}, client_ip={ip_address}, admin_panel_login={login_admin_panel}")
		data_ip = await self._get_data_ip(ip_address)

		acc = await self.core.account_service._get_account(account_id)

		if not acc.is_active:
			self.core.logger.debug(f"Account session creation rejected: account_id={acc.id}, reason=account_disabled, admin_panel_login={login_admin_panel}")
			raise AuthFailedSException()

		await self.core.sadaps.check_ban_account(account_id=acc.id)

		if login_admin_panel and not await self.core.permission_service.has_permission(account_id=acc.id, permission_code="admin.access"):
			self.core.logger.debug(f"Account session creation rejected: account_id={acc.id}, reason=missing_permission, required_permission=admin.access, admin_panel_login={login_admin_panel}")
			raise AccNotFoundSException()

		token = os.urandom(32).hex()
		session = await self._create(account_id=None if account_id == 0 else acc.id, token=await self._gen_hash_token(token), ip_address=str(ip_address), agent=agent, is_op=not bool(account_id))
		source_session = await SourceAccountSessionModel.create(session=session, country=data_ip.country, country_code=data_ip.country_code, city=data_ip.city, risk_score=data_ip.risk_score, is_mobile=data_ip.is_mobile, is_vpn=data_ip.is_vpn, is_tor=data_ip.is_tor, is_proxy=data_ip.is_proxy, is_datacenter=data_ip.is_datacenter, isp=data_ip.isp, asn=data_ip.asn)
		self.core.logger.debug(f"Account session created: account_uuid={acc.uuid.hex}, session_uuid={session.uuid.hex}, client_ip={ip_address}, operator_session={not bool(account_id)}, admin_panel_login={login_admin_panel}")
		self.core.chronicle_service.add(CreateSessionChronicleType(account_id=acc.uuid.hex, ip_address=str(ip_address), agent=agent, session_id=session.uuid.hex, initiator=acc.uuid.hex))
		return token

	async def authenticate(self, token: str, login_admin_panel: bool = False) -> (int, int): # aid, session id (uuid)
		#session = await self._get("token", await self._gen_hash_token(token), null=True)
		session = await self.model.get_or_none(token=await self._gen_hash_token(token)).prefetch_related("account")
		self.core.logger.debug(f"Authenticating account session: session_uuid={session.uuid.hex if session else "unknown"}, admin_panel_login={login_admin_panel}")

		if not session or not getattr(session.account, "is_active", True):
			self.core.logger.debug(f"Account session authentication rejected: session_uuid={session.uuid.hex if session else "unknown"}, reason=session_not_found_or_account_inactive, account_active={getattr(session.account, 'is_active', None) if session else None}, admin_panel_login={login_admin_panel}")
			raise AuthFailedSException()
		if not session.account and (not self.core.OP_NAME or not self.core.OP_PASSWORD):
			self.core.logger.debug(f"Operator session authentication rejected: reason=operator_credentials_not_configured, credentials_configured={bool(self.core.OP_NAME and self.core.OP_PASSWORD)}")
			raise AuthFailedSException()

		await self.core.sadaps.check_ban_account(account_id=session.account_id)

		now = self.core.now()
		if now >= self.core.datetime(session.dt_created) + self.core.maximum_session_lifetime or now >= self.core.datetime(session.last_access) + self.core.session_expiration:
			await session.delete()
			self.core.logger.debug(f"Account session expired and deleted: session_uuid={session.uuid.hex}, account_id={session.account_id}, checked_at={now}, reason=maximum_lifetime_or_inactivity_timeout, maximum_lifetime={self.core.maximum_session_lifetime}, inactivity_timeout={self.core.session_expiration}")
			raise AuthFailedSException()

		if login_admin_panel and getattr(session.account, "id", False) and not await self.core.permission_service.has_permission(account_id=session.account.id, permission_code="admin.access"):
			self.core.logger.debug(f"Admin panel session authentication rejected: session_uuid={session.uuid.hex}, account_id={session.account_id}, reason=missing_permission, required_permission=admin.access")
			raise AccNotFoundSException()
		await self.model.filter(id=session.id).update(last_access=tortoise.timezone.now())
		self.core.logger.debug(f"Account session authenticated successfully: session_uuid={session.uuid.hex}, account_id={session.account_id}, admin_panel_login={login_admin_panel}")
		return (session.account_id if session.account else 0, session.id)

	async def delete(self, session_id: int, initiator: str | int):
		session = await self._get("id", session_id, null=True)
		if not session:
			self.core.logger.debug(f"Account session deletion rejected: session_id={session_id}, reason=session_not_found")
			raise AuthFailedSException()
		await session.delete()
		self.core.chronicle_service.add(DeleteSessionChronicleType(session_id=session.uuid.hex, initiator=initiator))
		self.core.logger.debug(f"Account session deleted: session_uuid={session.uuid.hex}, initiator={initiator}")

	async def delete_all(self, account_id: int, exclude_session_id: int | None = None):
		self.core.logger.debug(f"Account session revocation started: account_id={account_id}, excluded_session_id={exclude_session_id}")
		if not exclude_session_id:
			await self.model.filter(account_id=account_id).delete()
		else:
			await self.model.filter(account_id=account_id).exclude(id=exclude_session_id).delete()

	async def delete_invalid_sessions(self):
		now = self.core.now()
		await AccountSessionModel.filter(Q(dt_created__lte = now - self.core.maximum_session_lifetime) | Q(last_access__lte = now - self.core.session_expiration)).delete()
		self.core.logger.debug(f"Expired account session cleanup completed: maximum_lifetime={self.core.maximum_session_lifetime}, inactivity_timeout={self.core.session_expiration}")

	def __empty_null(self, text: str, default: str) -> str:
		if not text: return default
		return text

	async def _get_data_ip(self, ip_address: IPv4Address) -> None | DataIp:
		self.core.logger.debug(f"Requesting IP metadata: ip_address={ip_address}, provider=api.ipquery.io")
		async with httpx.AsyncClient() as client:
			try:
				r = await client.get(f'https://api.ipquery.io/{ip_address}?format=json')
			except Exception as e:
				self.core.logger.exception(f"IP metadata lookup request failed: ip_address={ip_address}, provider=api.ipquery.io")
				raise
			self.core.logger.debug(f"IP metadata provider responded: ip_address={ip_address}, provider=api.ipquery.io, http_status={r.status_code}")
			if r.status_code != 200:
				self.core.logger.error(f"IP metadata lookup unsuccessful: ip_address={ip_address}, provider=api.ipquery.io, http_status={r.status_code}")
				return None

			try:
				d = r.json()
			except Exception as e:
				self.core.logger.exception(f"IP metadata response parsing failed: ip_address={ip_address}, provider=api.ipquery.io, http_status={r.status_code}")
				raise

			l = d.get("location", {})
			i = d.get("isp", {})
			ri = d.get("risk", {})

			unknown = "unknown"

			return DataIp(
				ip=d.get("ip", unknown),
				country=self.__empty_null(l.get("country"), unknown),
				country_code=self.__empty_null(l.get("country_code"), "--"),
				city=self.__empty_null(l.get("city"), unknown),
				risk_score=ri.get("risk_score", 0),
				is_mobile=ri.get("is_mobile", False),
				is_vpn=ri.get("is_vpn", False),
				is_tor=ri.get("is_tor", False),
				is_proxy=ri.get("is_proxy", False),
				is_datacenter=ri.get("is_datacenter", False),
				isp=self.__empty_null(i.get("isp"), unknown),
				asn=i.get("asn", unknown)
			)

	async def get_source(self, session_id: int) -> DataIp:
		session = await self._get("id", session_id, null=True)
		if not session:
			self.core.logger.debug(f"Session source lookup rejected: session_id={session_id}, reason=session_not_found")
			raise AuthFailedSException()

		source = await SourceAccountSessionModel.get_or_none(session=session)
		self.core.logger.debug(f"Account session IP metadata lookup completed: session_id={session_id}, metadata_found={bool(source)}")
		if not source:
			self.core.logger.debug(f"Account session IP metadata unavailable: session_id={session_id}, reason=metadata_record_not_found")
			raise SourceSessionNotFountSException()

		return DataIp(
			ip=session.ip_address,
			country=source.country,
			country_code=source.country_code,
			city=source.city,
			risk_score=source.risk_score,
			is_mobile=source.is_mobile,
			is_vpn=source.is_vpn,
			is_tor=source.is_tor,
			is_proxy=source.is_proxy,
			is_datacenter=source.is_datacenter,
			isp=source.isp,
			asn=source.asn
		)

	async def online(self) -> int:
		num = 0
		now = self.core.now()
		for last_access in await self.model.filter().all().values_list("last_access", flat=True):
			if now - last_access <= timedelta(minutes=3): num += 1

		return num


class AccountService(Service):

	model = AccountModel
	encodings: str = "ascii"
	_opacc: AccountModel | None = None

	async def get_by_uuid(self, account_uuid: str) -> int:
		self.core.logger.debug(f"Resolving account UUID: account_uuid={account_uuid}")
		try:
			account = await self.model.filter(uuid=uuid.UUID(account_uuid)).first()
			result = account.id if account is not None else None
			if not result: raise AccNotFoundSException(0, f"Record '{account_uuid}' not found")
			self.core.logger.debug(f"Resolved account UUID: account_uuid={account_uuid}, account_id={result}")
			return result
		except NotFoundSException:
			self.core.logger.debug(f"Account lookup returned no record: account_uuid={account_uuid}, reason=account_not_found")
			raise
		except Exception:
			self.core.logger.exception(f"Unexpected error while resolving account UUID: account_uuid={account_uuid}")
			raise

	@service_exception_handler(NotFoundSException, AccNotFoundSException)
	async def _get_account(self, account_id: int) -> AccountModel:
		if account_id == 0:
			if self._opacc: return self._opacc
			now = self.core.now()
			self._opacc = AccountModel.construct(name="OPERATOR", dt_created=now, dt_modified=now, uuid=uuid.uuid4(), is_active=True, is_op=True)
			return self._opacc
		try:
			return await self._get("id", account_id)
		except NotFoundSException:
			self.core.logger.debug(f"Account lookup returned no record: account_id={account_id}, reason=account_not_found")
			raise
		except Exception:
			self.core.logger.exception(f"Unexpected error while resolving account: account_id={account_id}")
			raise

	@staticmethod
	async def get_hash_password(password: str) -> bytes: return await asyncio.to_thread(bcrypt.hashpw, password.encode(AccountService.encodings), bcrypt.gensalt())

	@service_exception_handler(IntegrityError, AccDuplSException)
	async def create(self, name: str, email: str | None, password: str, is_operator: bool) -> Account:
		pwdhash = await self.get_hash_password(password)
		acc = await self._create(name=name, email=email, pwdhash=pwdhash, is_op=is_operator)

		default_group = self.core.settings.get("general").DEFAULT_GROUP
		if default_group is not None:
			if await self.core.group_service.has_group(default_group):
				await self.add_group(acc.id, self.core.settings.DEFAULT_GROUP, initiator=acc.id)

		self.core.chronicle_service.add(RegisterChronicleType(name=name, email=email, initiator=acc.id))
		self.core.logger.info(f"Account created successfully: account_uuid={acc.uuid.hex}, operator_account={is_operator}, initiator_account_id={acc.id}")
		return Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active)

	async def authenticate(self, name_or_email: str, password: str, ip_address: IPv4Address, agent: str, login_admin_panel: bool = False) -> int: # return id of AccountModel
		self.core.logger.debug(f"Starting account authentication: client_ip={ip_address}, admin_panel_login={login_admin_panel}")
		await self.core.sadaps.check_authentication_ip(ip_address=ip_address)
		self.core.logger.debug(f"Account authentication requested: client_ip={ip_address}, admin_panel_login={login_admin_panel}, identifier_provided={bool(name_or_email)}")

		if (self.core.OP_NAME and self.core.OP_PASSWORD) and name_or_email == self.core.OP_NAME and password == self.core.OP_PASSWORD:
			self.core.logger.debug(f"Operator authentication succeeded: client_ip={ip_address}, account_type=operator")
			return 0

		account = await AccountModel.filter(Q(name=name_or_email) | Q(email=name_or_email)).get_or_none()
		self.core.logger.debug(f"Account authentication lookup completed: account_found={bool(account)}, client_ip={ip_address}")
		if not account:
			self.core.logger.warning(f"Account authentication rejected: reason=account_not_found, client_ip={ip_address}, admin_panel_login={login_admin_panel}")
			raise AccNotFoundSException()

		await self.core.sadaps.check_authentication_account(account_id=account.id)

		if login_admin_panel and not await self.core.permission_service.has_permission(account_id=account.id, permission_code="admin.access"):
			self.core.logger.warning(f"Admin panel authentication rejected: account_uuid={account.uuid.hex}, reason=missing_permission, required_permission=admin.access, client_ip={ip_address}")
			raise AccNotFoundSException()
		if not await asyncio.to_thread(bcrypt.checkpw, password.encode(self.encodings), account.pwdhash):
			self.core.logger.warning(f"Account authentication rejected: account_uuid={account.uuid.hex}, reason=invalid_credentials, client_ip={ip_address}, admin_panel_login={login_admin_panel}")
			raise AccNotFoundSException()

		await self.core.sadaps.delete_authentication_attempts_ip(ip_address=ip_address)
		self.core.logger.debug(f"Account authentication succeeded: account_uuid={account.uuid.hex}, client_ip={ip_address}, admin_panel_login={login_admin_panel}")
		return account.id

	async def authorize(self, account_id: int, ip_address: IPv4Address, agent: str) -> str: # aid = account id (pk)
		return await self.core.account_session_service.create(account_id, ip_address=ip_address, agent=agent)

	async def gel_all(self, page: int, size: int) -> list[Account]:
		offset = (page - 1) * size
		result = []
		for acc in await self.model.all().offset(offset).limit(size):
			result.append(Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active))
		self.core.logger.debug(f"Account page retrieved: page={page}, page_size={size}, returned_count={len(result)}")
		return result

	async def get(self, account_id: int) -> Account:
		acc = await self._get_account(account_id)
		self.core.logger.debug(f"Account record retrieved: account_uuid={acc.uuid.hex}")
		return Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active)

	async def update(self, account_id: int, new_name: str | None, new_email: str | None, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)
		fields = {"dt_modified": self.core.now()}

		if new_name: fields["name"] = new_name
		if new_email: fields["email"] = new_email

		result = await self.model.filter(id=acc.id).update(**fields)
		if not bool(result):
			self.core.logger.debug(f"Account profile update skipped: account_uuid={acc.uuid.hex}, reason=no_fields_changed, initiator={initiator}")
			raise AccDataNotChangedSException()
		self.core.chronicle_service.add(UpdateAccChronicleType(account_id=acc.uuid.hex, new_name=new_name, new_email=new_email, initiator=initiator))
		self.core.logger.debug(f"Account profile updated: account_uuid={acc.uuid.hex}, name_changed={bool(new_name)}, email_changed={bool(new_email)}, initiator={initiator}")

	async def delete(self, account_id: int, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)
		await acc.delete()
		self.core.chronicle_service.add(DeleteAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Account deleted successfully: account_uuid={acc.uuid.hex}, initiator={initiator}")

	async def change_password(self, account_id: int, password: str, new_password: str, initiator: str | int, exclude_session_id: int | None = None):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)
		if not await asyncio.to_thread(bcrypt.checkpw, password.encode(self.encodings), acc.pwdhash):
			self.core.logger.warning(f"Account password change rejected: account_uuid={acc.uuid.hex}, reason=current_password_mismatch, initiator={initiator}")
			raise PwdIncorrectSException()

		pwdhash = await asyncio.to_thread(bcrypt.hashpw, new_password.encode(self.encodings), bcrypt.gensalt())
		acc.pwdhash = pwdhash
		acc.dt_modified_pwdhash = self.core.now()
		await acc.save()
		await self.core.account_session_service.delete_all(account_id=account_id, exclude_session_id=exclude_session_id)
		self.core.chronicle_service.add(ChangePwdAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Account password changed and previous sessions revoked: account_uuid={acc.uuid.hex}, excluded_session_id={exclude_session_id}, initiator={initiator}")

	async def add_group(self, account_id: int, group_id: int | str, initiator: str | int, expiration: timedelta | None = None):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)
		gr = await self.core.group_service._get_group(group_id)

		self.core.logger.debug(f"Checking group eligibility for account assignment: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, group_active={gr.is_active}, initiator={initiator}")
		if not gr.is_active: raise GroupNotFoundSException()

		if await AccountGroupsModel.filter(account=acc, group=gr).exists():
			self.core.logger.warning(f"Account group assignment rejected: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, reason=group_already_assigned, initiator={initiator}")
			raise GroupAddAlreadySException()

		dt_expiration = self.core.now() + expiration if expiration else None
		await AccountGroupsModel.create(account=acc, group=gr, dt_expiration=dt_expiration)
		self.core.chronicle_service.add(AddGroupAccChronicleType(account_id=acc.uuid.hex, group_id=gr.uuid, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
		self.core.logger.info(f"Permission group assigned to account: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, expires_at={dt_expiration}, initiator={initiator}")

	async def remove_group(self, account_id: int, group_id: int | str, initiator: str | int, expiration: timedelta | None = None):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)
		gr = await self.core.group_service._get_group(group_id)

		self.core.logger.debug(f"Checking group eligibility for account removal: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, group_active={gr.is_active}, initiator={initiator}")
		if not gr.is_active: raise GroupNotFoundSException()

		if not await AccountGroupsModel.filter(account=acc, group=gr).exists():
			self.core.logger.warning(f"Account group removal rejected: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, reason=group_not_assigned, initiator={initiator}")
			raise GroupNotAddedAccSException()

		await AccountGroupsModel.filter(account=acc, group=gr).delete()
		self.core.chronicle_service.add(RemoveGroupAccChronicleType(account_id=acc.uuid.hex, group_id=gr.uuid, initiator=initiator))
		self.core.logger.info(f"Permission group removed from account: account_uuid={acc.uuid.hex}, group_uuid={gr.uuid}, initiator={initiator}")

	async def get_groups(self, account_id: int) -> list[GroupB]:
		if account_id == 0: return [] # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		groups = []
		for group in await AccountGroupsModel.filter(account=acc).prefetch_related("group").all():
			groups.append(GroupB(id=group.group.uuid, name=group.group.name, description=group.group.description))
		self.core.logger.debug(f"Account group memberships retrieved: account_uuid={acc.uuid.hex}, group_count={len(groups)}")
		return groups

	async def add_permission(self, account_id: int, permission_code: str, initiator: int, expiration: timedelta | None = None):
		self.core.logger.debug(f"Checking permission delegation: target_account_id={account_id}, permission_code={permission_code}, initiator_account_id={initiator}, expires_in={expiration}")
		if not await self.core.permission_service.has_permission(initiator, permission_code): raise PermissionNotAddedAccSException()
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		permission_code = self.core.permission_service._get_code(permission_code)
		try:
			perm = await self.core.permission_service._get("code", permission_code)
		except NotFoundSException as e:
			self.core.logger.warning(f"Direct permission assignment rejected: account_uuid={acc.uuid.hex}, permission_code={permission_code}, reason=permission_not_found, initiator={initiator}")
			raise PermissionNotFoundSException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while assigning direct account permission: account_uuid={acc.uuid.hex}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		if await AccountPermissionsModel.filter(account=acc, permission=perm).exists():
			self.core.logger.warning(f"Direct permission assignment rejected: account_uuid={acc.uuid.hex}, permission_code={permission_code}, reason=permission_already_assigned, initiator={initiator}")
			raise PermissionAddAlreadySException()

		dt_expiration = self.core.now() + expiration if expiration else None
		try:
			await AccountPermissionsModel.create(account=acc, permission=perm, dt_expiration=dt_expiration)
		except IntegrityError as e:
			self.core.logger.warning(f"Direct permission assignment failed: account_uuid={acc.uuid.hex}, permission_code={permission_code}, reason=database_integrity_error, initiator={initiator}")
			raise PermissionAddAlreadySException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while assigning direct account permission: account_uuid={acc.uuid.hex}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		self.core.chronicle_service.add(AddPermAccChronicleType(account_id=acc.uuid.hex, permission_code=permission_code, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
		self.core.logger.info(f"Direct permission granted to account: account_uuid={acc.uuid.hex}, permission_code={permission_code}, expires_at={dt_expiration}, initiator={initiator}")

	async def remove_permission(self, account_id: int, permission_code: str, initiator: int) -> bool:
		self.core.logger.debug(f"Checking permission delegation for removal: target_account_id={account_id}, permission_code={permission_code}, initiator_account_id={initiator}")
		if not await self.core.permission_service.has_permission(initiator, permission_code): raise PermissionNotAddedAccSException()
		if account_id == 0: return False # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		permission_code = self.core.permission_service._get_code(permission_code)
		try:
			perm = await self.core.permission_service._get("code", permission_code)
		except NotFoundSException as e:
			self.core.logger.warning(f"Direct permission removal rejected: account_uuid={acc.uuid.hex}, permission_code={permission_code}, reason=permission_not_found, initiator={initiator}")
			raise PermissionNotFoundSException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while removing direct account permission: account_uuid={acc.uuid.hex}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		result = await AccountPermissionsModel.filter(account=acc, permission=perm).delete()
		if not result:
			self.core.logger.warning(f"Direct permission removal rejected: account_uuid={acc.uuid.hex}, permission_code={permission_code}, reason=permission_not_assigned, initiator={initiator}")
			raise PermissionNotAddedAccSException()
		self.core.chronicle_service.add(RemovePermAccChronicleType(account_id=acc.uuid.hex, permission_code=permission_code, initiator=initiator))
		self.core.logger.info(f"Direct permission revoked from account: account_uuid={acc.uuid.hex}, permission_code={permission_code}, initiator={initiator}")
		return True

	async def get_permissions(self, account_id: int) -> AccountPermissions:
		if account_id == 0: return AccountPermissions(account_id="0", permissions=[]) # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		now = self.core.now()
		not_expired = (Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now))

		permissions = []
		for acc_perm in await AccountPermissionsModel.filter(account=acc).filter(not_expired).prefetch_related("permission").all():
			perm = acc_perm.permission
			permissions.append(Permission(code=perm.code, name=perm.name, description=perm.description))

		self.core.logger.debug(f"Direct account permissions retrieved: account_uuid={acc.uuid.hex}, permission_count={len(permissions)}")
		return AccountPermissions(account_id=acc.uuid.hex, permissions=permissions)

	async def get_permission_codes(self, account_id: int) -> list[str]:
		if account_id == 0: return [] # Terminate execution for the operator account

		now = self.core.now()

		not_expired = (Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now))
		direct_permissions = await AccountPermissionsModel.filter(account_id=account_id).filter(not_expired).values_list("permission_id", flat=True)
		group_ids = await AccountGroupsModel.filter(account_id=account_id,group__is_active=True).filter(not_expired).values_list("group_id",flat=True)
		group_permissions = await GroupPermissionsModel.filter(group_id__in=group_ids).filter(not_expired).values_list("permission_id",flat=True)

		self.core.logger.debug(f"Effective permission IDs resolved: account_id={account_id}, direct_permission_count={len(direct_permissions)}, active_group_count={len(group_ids)}, group_permission_count={len(group_permissions)}")
		return sorted(set(direct_permissions) | set(group_permissions))

	async def make_operator(self, account_id: int, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		if acc.is_op:
			self.core.logger.warning(f"Operator role assignment rejected: account_uuid={acc.uuid.hex}, reason=account_already_operator, initiator={initiator}")
			raise AccAlreadyOperSException()
		acc.is_op = True
		await acc.save()
		self.core.chronicle_service.add(MakeOpAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Operator privileges granted to account: account_uuid={acc.uuid.hex}, initiator={initiator}")

	async def remove_operator(self, account_id: int, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		if not acc.is_op:
			self.core.logger.warning(f"Operator role removal rejected: account_uuid={acc.uuid.hex}, reason=account_is_not_operator, initiator={initiator}")
			raise AccNotOperSException()
		acc.is_op = False
		await acc.save()
		self.core.chronicle_service.add(RemoveOpAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Operator privileges revoked from account: account_uuid={acc.uuid.hex}, initiator={initiator}")

	async def enable(self, account_id: int, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		if acc.is_active:
			self.core.logger.debug(f"Account activation skipped: account_uuid={acc.uuid.hex}, reason=account_already_active, initiator={initiator}")
			raise AccAlreadyEnableSException()
		acc.is_active = True
		await acc.save()
		self.core.chronicle_service.add(EnableAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Account activated: account_uuid={acc.uuid.hex}, initiator={initiator}")

	async def disable(self, account_id: int, initiator: str | int):
		if account_id == 0: return # Terminate execution for the operator account

		acc = await self._get_account(account_id)

		if not acc.is_active:
			self.core.logger.debug(f"Account deactivation skipped: account_uuid={acc.uuid.hex}, reason=account_already_inactive, initiator={initiator}")
			raise AccNotEnableSException()
		acc.is_active = False
		await acc.save()
		await self.core.account_session_service.delete_all(account_id=account_id)
		self.core.chronicle_service.add(DisableAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Account deactivated and all sessions revoked: account_uuid={acc.uuid.hex}, initiator={initiator}")

	async def delete_invalid_account_permissions(self):
		now = self.core.now()
		await AccountPermissionsModel.filter(dt_expiration__lte=now).delete()
		self.core.logger.debug(f"Expired direct account permission cleanup completed")

	async def delete_invalid_account_groups(self):
		now = self.core.now()
		await AccountGroupsModel.filter(dt_expiration__lte=now).delete()
		self.core.logger.debug(f"Expired account-group membership cleanup completed")

	async def set_password(self, account_id: int, new_password: str, initiator: str | int, exclude_session_id: int | None = None):
		if account_id == 0: return
		acc = await self._get_account(account_id)
		pwdhash = await asyncio.to_thread(bcrypt.hashpw, new_password.encode(self.encodings), bcrypt.gensalt())
		acc.pwdhash = pwdhash
		acc.dt_modified_pwdhash = self.core.now()
		await acc.save()
		await self.core.account_session_service.delete_all(account_id=account_id, exclude_session_id=exclude_session_id)
		self.core.chronicle_service.add(ChangePwdAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
		self.core.logger.info(f"Account password changed and previous sessions revoked: account_uuid={acc.uuid.hex}, excluded_session_id={exclude_session_id}, initiator={initiator}")

	async def verify_turnstile(self, token: str, ip_address: str) -> bool:
		async with httpx.AsyncClient() as client:
			try:
				response = await client.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", json={"secret": self.core.cloudflare_turnstile_secret_key, "response": token, "remoteip": ip_address})
			except Exception as e:
				raise
			result = response.json()
			return result.get("success", False)


class GroupService(Service):

	model = PermissionGroupModel

	@service_exception_handler(NotFoundSException, GroupNotFoundSException)
	async def _get_group(self, group_id: int) -> PermissionGroupModel:
		try:
			return await self._get("id", group_id)
		except NotFoundSException:
			self.core.logger.debug(f"Permission group lookup returned no record: group_id={group_id}, reason=group_not_found")
			raise
		except Exception:
			self.core.logger.exception(f"Unexpected error while resolving permission group: group_id={group_id}")
			raise

	async def get_by_uuid(self, group_id: str) -> int:
		try:
			account = await self.model.filter(uuid=group_id).first()
			result = account.id if account is not None else None
			if not result: raise GroupNotFoundSException(0, f"Record '{group_id}' not found")
			return result
		except NotFoundSException:
			self.core.logger.debug(f"Permission group lookup returned no record: group_uuid={group_id}, reason=group_not_found")
			raise
		except Exception:
			self.core.logger.exception(f"Unexpected error while resolving permission group UUID: group_uuid={group_id}")
			raise

	@service_exception_handler(IntegrityError, GroupDuplSException)
	async def create(self, name: str, description: str, initiator: str | int, is_active: bool = True) -> Group:
		gr = await self._create(name=name, description=description, is_active=is_active)
		self.core.chronicle_service.add(CreateGrChronicleType(group_id=gr.uuid, name=name, description=description, initiator=initiator))
		self.core.logger.info(f"Permission group created successfully: group_uuid={gr.uuid}, group_name={name}, active={is_active}, initiator={initiator}")
		return Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active)

	async def get(self, group_id: int) -> Group:
		gr = await self._get_group(group_id)
		self.core.logger.debug(f"Permission group retrieved: group_uuid={gr.uuid}, active={gr.is_active}")
		return Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active)

	async def get_all(self) -> list[Group]:
		groups = []
		for gr in await self.model.filter().all():
			groups.append(Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active))
		self.core.logger.debug(f"Permission groups retrieved: group_count={len(groups)}")
		return groups

	async def update(self, group_id: int, new_name: str | None, new_description: str | None, initiator: str | int):
		gr = await self._get_group(group_id)

		fields = {"dt_modified": self.core.now()}

		if new_name: fields["name"] = new_name
		if new_description: fields["description"] = new_description

		result = await self.model.filter(id=gr.id).update(**fields)
		if not bool(result):
			self.core.logger.debug(f"Permission group update skipped: group_uuid={gr.uuid}, reason=no_fields_changed, initiator={initiator}")
			raise AccDataNotChangedSException()
		self.core.chronicle_service.add(UpdateGrChronicleType(group_id=gr.uuid, new_name=new_name, new_description=new_description, initiator=initiator))
		self.core.logger.debug(f"Permission group details updated: group_uuid={gr.uuid}, name_changed={bool(new_name)}, description_changed={bool(new_description)}, initiator={initiator}")

	async def delete(self, group_id: int, initiator: str | int):
		gr = await self._get_group(group_id)
		await gr.delete()
		self.core.chronicle_service.add(DeleteGrChronicleType(group_id=gr.uuid, initiator=initiator))
		self.core.logger.info(f"Permission group deleted successfully: group_uuid={gr.uuid}, initiator={initiator}")

	async def add_permission(self, group_id: int, permission_code: str, initiator: str | int, expiration: timedelta | None = None):
		self.core.logger.debug(f"Assigning permission to group: group_id={group_id}, permission_code={permission_code}, initiator={initiator}, expires_in={expiration}")
		gr = await self._get_group(group_id)

		permission_code = self.core.permission_service._get_code(permission_code)
		try:
			perm = await self.core.permission_service._get("code", permission_code)
		except NotFoundSException as e:
			self.core.logger.warning(f"Group permission assignment rejected: group_uuid={gr.uuid}, permission_code={permission_code}, reason=permission_not_found, initiator={initiator}")
			raise PermissionNotFoundSException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while assigning permission to group: group_uuid={gr.uuid}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		if await GroupPermissionsModel.filter(group=gr, permission=perm).exists():
			self.core.logger.warning(f"Group permission assignment rejected: group_uuid={gr.uuid}, permission_code={permission_code}, reason=permission_already_assigned, initiator={initiator}")
			raise GroupPermissionAddAlreadySException()

		dt_expiration = self.core.now() + expiration if expiration else None
		try:
			await GroupPermissionsModel.create(group=gr, permission=perm, dt_expiration=dt_expiration)
		except IntegrityError as e:
			self.core.logger.warning(f"Group permission assignment failed: group_uuid={gr.uuid}, permission_code={permission_code}, reason=database_integrity_error, initiator={initiator}")
			raise GroupPermissionAddAlreadySException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while assigning permission to group: group_uuid={gr.uuid}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		self.core.chronicle_service.add(AddPermGrChronicleType(group_id=gr.uuid, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
		self.core.logger.info(f"Permission granted to group: group_uuid={gr.uuid}, permission_code={permission_code}, expires_at={dt_expiration}, initiator={initiator}")

	async def remove_permission(self, group_id: int, permission_code: str, initiator: str | int) -> bool:
		self.core.logger.debug(f"Removing permission from group: group_id={group_id}, permission_code={permission_code}, initiator={initiator}")
		gr = await self._get_group(group_id)

		permission_code = self.core.permission_service._get_code(permission_code)
		try:
			perm = await self.core.permission_service._get("code", permission_code)
		except NotFoundSException as e:
			self.core.logger.warning(f"Group permission removal rejected: group_uuid={gr.uuid}, permission_code={permission_code}, reason=permission_not_found, initiator={initiator}")
			raise PermissionNotFoundSException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while removing permission from group: group_uuid={gr.uuid}, permission_code={permission_code}, initiator={initiator}")
			raise ServiceException(e)

		result = await GroupPermissionsModel.filter(group=gr, permission=perm).delete()
		if not result:
			self.core.logger.warning(f"Group permission removal rejected: group_uuid={gr.uuid}, permission_code={permission_code}, reason=permission_not_assigned, initiator={initiator}")
			raise GroupPermissionNotAddedSException()

		self.core.chronicle_service.add(RemovePermGrChronicleType(group_id=gr.uuid, initiator=initiator))
		self.core.logger.info(f"Permission revoked from group: group_uuid={gr.uuid}, permission_code={permission_code}, initiator={initiator}")
		return True

	async def get_permissions(self, group_id: int) -> list[Permission]:
		gr = await self._get_group(group_id)

		perms = []
		now = self.core.now()
		for perm in await GroupPermissionsModel.filter(group=gr).prefetch_related("permission").filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).all():
			perms.append(Permission(code=perm.permission.code, name=perm.permission.name, description=perm.permission.description))
		self.core.logger.debug(f"Permission group permissions retrieved: group_uuid={gr.uuid}, active_permission_count={len(perms)}")
		return perms

	async def enable(self, group_id: int, initiator: str | int):
		gr = await self._get_group(group_id)

		if gr.is_active:
			self.core.logger.debug(f"Permission group activation skipped: group_uuid={gr.uuid}, reason=group_already_active, initiator={initiator}")
			raise GroupAlreadyEnableSException()
		gr.is_active = True
		await gr.save()
		self.core.chronicle_service.add(EnableGrChronicleType(group_id=gr.uuid, initiator=initiator))
		self.core.logger.info(f"Permission group activated: group_uuid={gr.uuid}, initiator={initiator}")

	async def disable(self, group_id: int, initiator: str | int):
		gr = await self._get_group(group_id)

		if not gr.is_active:
			self.core.logger.debug(f"Permission group deactivation skipped: group_uuid={gr.uuid}, reason=group_already_inactive, initiator={initiator}")
			raise GroupNotEnableSException()
		gr.is_active = False
		await gr.save()
		await self.revoke_all_links(group_id=group_id)
		self.core.chronicle_service.add(DisableGrChronicleType(group_id=gr.uuid, initiator=initiator))
		self.core.logger.info(f"Permission group deactivated and account memberships revoked: group_uuid={gr.uuid}, initiator={initiator}")

	async def has_group(self, group_id: int) -> bool:
		return await self.model.filter(id=group_id).exists()

	async def has_group_from_name(self, group_name: str) -> bool:
		return await self.model.filter(name=group_name).exists()

	async def delete_invalid_group_permissions(self):
		now = self.core.now()
		await GroupPermissionsModel.filter(dt_expiration__lte=now).delete()
		self.core.logger.debug(f"Expired group permission cleanup completed")

	async def revoke_all_links(self, group_id: int):
		await AccountGroupsModel.filter(group_id=group_id).delete()


class PermissionService(Service):

	model = PermissionModel

	def _get_code(self, code: str) -> str:
		return code.strip().replace(" ","_").lower()

	async def synchronize(self, permissions: list[Permission]) -> bool:
		p = None
		success = False
		for perm in permissions:
			p = await self._get("code", self._get_code(perm.code), null=True)

			if not p:
				await self._create(code=self._get_code(perm.code), name=perm.name, description=perm.description)
				self.core.logger.debug(f"Permission definition created: permission_code={self._get_code(perm.code)}")
				continue

			if p.name == perm.name and p.description == perm.description:
				continue

			p.name = perm.name
			p.description = perm.description
			success = True
			await p.save()
			self.core.logger.debug(f"Permission definition updated: permission_code={p.code}")
		return success

	async def get_all(self, exclude_datetime: bool = True) -> list[Permission]:
		perms = []
		if exclude_datetime:
			for perm in await self.model.filter().all():
				perms.append(Permission(code=perm.code, name=perm.name, description=perm.description, dt_created=perm.dt_created, dt_modified=perm.dt_modified))
		else:
			for perm in await self.model.filter().all():
				perms.append(Permission(code=perm.code, name=perm.name, description=perm.description))
		return perms

	async def has_permission(self, account_id: int, permission_code: str):
		self.core.logger.debug(f"Checking account permission: account_id={account_id}, permission_code={permission_code}")
		try:
			acc = await self.core.account_service._get_account(account_id)
		except NotFoundSException as e:
			self.core.logger.debug(f"Permission check could not resolve account: account_id={account_id}, permission_code={permission_code}, reason=account_not_found")
			raise AccNotFoundSException()
		except Exception as e:
			self.core.logger.exception(f"Unexpected error while checking account permission: account_id={account_id}, permission_code={permission_code}")
			raise ServiceException(e)

		self.core.logger.debug(f"Account state for permission evaluation: account_id={account_id}, active={acc.is_active}, operator={acc.is_op}, permission_code={permission_code}")
		if not acc.is_active: return False

		if acc.is_op: return True

		now = self.core.now()

		direct_permission = await AccountPermissionsModel.filter(account=acc, permission_id=permission_code).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).exists()

		self.core.logger.debug(f"Direct permission lookup completed: account_id={account_id}, permission_code={permission_code}, granted={direct_permission}")
		if direct_permission:
			return True

		group_ids = await AccountGroupsModel.filter(account=acc).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).values_list("group_id", flat=True)

		self.core.logger.debug(f"Account group memberships loaded for permission evaluation: account_id={account_id}, permission_code={permission_code}, group_count={len(group_ids)}")
		if not group_ids:
			return False

		group_permission = await GroupPermissionsModel.filter(group_id__in=group_ids, permission_id=permission_code).filter(group__is_active=True).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).exists()

		self.core.logger.debug(f"Permission check completed: account_id={account_id}, permission_code={permission_code}, granted={group_permission}, grant_source=group_permission")
		return group_permission


class ChronicleService(Service):

	model = ChronicleModel

	def _log_task_result(self, task):
		try:
			task.result()
		except Exception:
			self.core.logger.exception(f"Chronicle event persistence failed: task_name={task.get_name()}")

	def add(self, args: ChronicleTypeArg):
		task = asyncio.create_task(self._create(type=args.type, args=args.model_dump()))
		task.add_done_callback(self._log_task_result)
		self.core.logger.debug(f"Chronicle event queued for persistence: event_type={args.type}")

class SettingsService(Service):

	model = SettingsModel

	async def save(self, section_name: str, model: SettingsSection):
		self.core.logger.debug(f"Persisting settings section: section_name={section_name}, model_type={type(model).__name__}")
		data = model.model_dump(mode="json")
		sett, _ = await self.model.get_or_create(section=section_name, defaults={"data": data})

		self.core.logger.debug(f"Settings section comparison completed: section_name={section_name}, values_match={sett.data == data}")
		if sett.data == data: return

		sett.data = data
		await sett.save(update_fields=["data"])
		self.core.logger.debug(f"Settings section updated: section_name={section_name}, model_type={type(model).__name__}")

	async def load(self, section_name: str, model: type[SettingsSection]) -> SettingsSection:
		self.core.logger.debug(f"Loading settings section: section_name={section_name}, model_type={model.__name__}")
		sett = await self._get("section", section_name, null=True)
		self.core.logger.debug(f"Settings section lookup completed: section_name={section_name}, found={bool(sett)}")
		if not sett: return model()

		if isinstance(sett.data, str):
			self.core.logger.debug(f"Validating legacy JSON-string settings data: section_name={section_name}, model_type={model.__name__}")
			return model.model_validate_json(sett.data)

		self.core.logger.debug(f"Validating stored settings data: section_name={section_name}, model_type={model.__name__}")
		return model.model_validate(sett.data)