import os
import traceback
import uuid
from ipaddress import IPv4Address
from hashlib import sha256
from .service import Service, service_exception_handler
from .models import AccountModel, AccountSessionModel, PermissionGroupModel, PermissionModel, GroupPermissionsModel, AccountPermissionsModel, AccountGroupsModel, AccountPermissionsModel, ChronicleModel, SourceAccountSessionModel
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


class AccountSessionService(Service):

    model = AccountSessionModel
    encodings: str = "ascii"

    async def _gen_hash_token(self, token: str | None = None):
       return await asyncio.to_thread(sha256(token.encode(self.encodings)).hexdigest)

    async def create(self, account_id: int, ip_address: IPv4Address, agent: str) -> str:
       acc = await self.core.account_service._get_account(account_id)
       token = os.urandom(32).hex()
       session = await self._create(account_id=None if account_id == 0 else acc.id, token=await self._gen_hash_token(token), ip_address=str(ip_address), agent=agent, is_op=not bool(account_id))
       data_ip = await self._get_data_ip(ip_address)
       source_session = await SourceAccountSessionModel.create(session=session, country=data_ip.country, country_code=data_ip.country_code, city=data_ip.city, risk_score=data_ip.risk_score, is_mobile=data_ip.is_mobile, is_vpn=data_ip.is_vpn, is_tor=data_ip.is_tor, is_proxy=data_ip.is_proxy, is_datacenter=data_ip.is_datacenter, isp=data_ip.isp, asn=data_ip.asn)
       self.core.logger.info(f"Account session created: account_id={acc.uuid.hex}, session_id={session.uuid.hex}, ip_address={ip_address}, is_operator={not bool(account_id)}")
       self.core.chronicle_service.add(CreateSessionChronicleType(account_id=acc.uuid.hex, ip_address=str(ip_address), agent=agent, session_id=session.uuid.hex, initiator=acc.uuid.hex))
       return token

    async def authenticate(self, token: str, login_admin_panel: bool = False) -> (int, int): # aid, session id (uuid)
       #session = await self._get("token", await self._gen_hash_token(token), null=True)
       session = await self.model.get_or_none(token=await self._gen_hash_token(token)).prefetch_related("account")
       self.core.logger.debug(f"Session authentication attempt: session_uuid={session.uuid.hex if session else "unknown"}, login_admin_panel={login_admin_panel}")

       if not session or not getattr(session.account, "is_active", True):
          self.core.logger.debug(f"Session authentication failed: session_uuid={session.uuid.hex if session else "unknown"}, account_active={getattr(session.account, 'is_active', None) if session else None}, login_admin_panel={login_admin_panel}")
          raise AuthFailedSException()
       if not session.account and (not self.core.OP_NAME or not self.core.OP_PASSWORD):
          self.core.logger.debug(f"Operator session authentication failed: operator_credentials_configured={bool(self.core.OP_NAME and self.core.OP_PASSWORD)}")
          raise AuthFailedSException()

       now = self.core.now()
       if now >= self.core.datetime(session.dt_created) + self.core.maximum_session_lifetime or now >= self.core.datetime(session.last_access) + self.core.session_expiration:
          await session.delete()
          self.core.logger.debug(f"Session expired and deleted: session_uuid={session.uuid}, account_id={session.account_id}")
          raise AuthFailedSException()

       if login_admin_panel and getattr(session.account, "id", False) and not await self.core.permission_service.has_permission(account_id=session.account.id, permission_code="admin.access"):
          self.core.logger.debug(f"Session admin-panel access denied: session_uuid={session.uuid.hex}, account_id={session.account_id}")
          raise AccNotFoundSException()
       await self.model.filter(id=session.id).update(last_access=tortoise.timezone.now())
       self.core.logger.debug(f"Session authenticated: session_uuid={session.uuid.hex}, account_id={session.account_id}, login_admin_panel={login_admin_panel}")
       return (session.account_id if session.account else 0, session.id)

    async def delete(self, session_id: int, initiator: str | int):
       session = await self._get("id", session_id, null=True)
       if not session:
          self.core.logger.debug(f"Session operation failed: session_id={session_id}, reason=not_found")
          raise AuthFailedSException()
       await session.delete()
       self.core.chronicle_service.add(DeleteSessionChronicleType(session_id=session.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Account session deleted: session_id={session.uuid.hex}, initiator={initiator}")

    async def delete_invalid_sessions(self):
       now = self.core.now()
       await AccountSessionModel.filter(Q(dt_created__lte = now - self.core.maximum_session_lifetime) | Q(last_access__lte = now - self.core.session_expiration)).delete()
       self.core.logger.info(f"Expired account sessions cleanup executed: now={now}")

    def __empty_null(self, text: str, default: str) -> str:
       if not text: return default
       return text

    async def _get_data_ip(self, ip_address: IPv4Address) -> None | DataIp:
       async with httpx.AsyncClient() as client:
          try:
             r = await client.get(f'https://api.ipquery.io/{ip_address}?format=json')
          except Exception as e:
             self.core.logger.error(f"IP metadata lookup failed: ip_address={ip_address}\n{e}")
             raise
          self.core.logger.debug(f"IP metadata lookup response: ip_address={ip_address}, status_code={r.status_code}")
          if r.status_code != 200:
             self.core.logger.error(f"IP metadata service returned an error: ip_address={ip_address}, status_code={r.status_code}")
             return None

          try:
             d = r.json()
          except Exception as e:
             self.core.logger.error(f"IP metadata response parsing failed: ip_address={ip_address}, status_code={r.status_code}\n{e}")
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
          self.core.logger.warning(f"Session operation failed: session_id={session_id}, reason=not_found")
          raise AuthFailedSException()

       source = await SourceAccountSessionModel.get_or_none(session=session)
       self.core.logger.debug(f"Session source record lookup: session_id={session_id}, source_found={bool(source)}")
       if not source:
          self.core.logger.warning(f"Session source lookup failed: session_id={session_id}, reason=not_found")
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

class AccountService(Service):

    model = AccountModel
    encodings: str = "ascii"
    _opacc: AccountModel | None = None

    @service_exception_handler(NotFoundSException, AccNotFoundSException)
    async def get_by_uuid(self, account_uuid: str):
       try:
          return await self._get("uuid", uuid.UUID(account_uuid))
       except NotFoundSException:
          self.core.logger.warning(f"Account lookup failed: account_uuid={account_uuid}, reason=not_found")
          raise
       except Exception:
          self.core.logger.exception(f"Unexpected error during account lookup: account_uuid={account_uuid}")
          raise

    @service_exception_handler(NotFoundSException, AccNotFoundSException)
    async def _get_account(self, account_id: int) -> AccountModel:
       if account_id == 0:
          if self._opacc: return self._opacc
          self._opacc = AccountModel.construct(name="OPERATOR", dt_created=datetime.now(), dt_modified=datetime.now(), uuid=uuid.uuid4(), is_active=True, is_op=True)
          return self._opacc
       try:
          return await self._get("id", account_id)
       except NotFoundSException:
          self.core.logger.warning(f"Account lookup failed: account_id={account_id}, reason=not_found")
          raise
       except Exception:
          self.core.logger.exception(f"Unexpected error during account lookup: account_id={account_id}")
          raise

    @staticmethod
    async def get_hash_password(password: str) -> bytes: return await asyncio.to_thread(bcrypt.hashpw, password.encode(AccountService.encodings), bcrypt.gensalt())

    @service_exception_handler(IntegrityError, AccDuplSException)
    async def create(self, name: str, email: str | None, password: str, is_operator: bool) -> Account:
       pwdhash = await self.get_hash_password(password)
       acc = await self._create(name=name, email=email, pwdhash=pwdhash, is_op=is_operator)

       if await self.core.group_service.has_group(self.core.settings.DEFAULT_GROUP):
          await self.add_group(acc.id, self.core.settings.DEFAULT_GROUP, initiator=acc.id)

       self.core.chronicle_service.add(RegisterChronicleType(name=name, email=email, initiator=acc.id))
       self.core.logger.info(f"Account created: account_id={acc.uuid.hex}, is_operator={is_operator}, initiator={acc.id}")
       return Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active)

    async def authenticate(self, name_or_email: str, password: str, ip_address: IPv4Address, agent: str, login_admin_panel: bool = False) -> int: # return id of AccountModel
       await self.core.sadaps.check_authentication_ip(ip_address=ip_address)
       self.core.logger.debug(f"Account authentication attempt: ip_address={ip_address}, login_admin_panel={login_admin_panel}")

       if (self.core.OP_NAME and self.core.OP_PASSWORD) and name_or_email == self.core.OP_NAME and password == self.core.OP_PASSWORD:
          self.core.logger.info(f"Operator account authenticated: ip_address={ip_address}")
          return 0

       account = await AccountModel.filter(Q(name=name_or_email) | Q(email=name_or_email)).get_or_none()
       self.core.logger.debug(f"Account authentication lookup completed: account_found={bool(account)}, ip_address={ip_address}")
       if not account:
          self.core.logger.warning(f"Account authentication failed: account_found=False, ip_address={ip_address}, login_admin_panel={login_admin_panel}")
          raise AccNotFoundSException()

       if login_admin_panel and not await self.core.permission_service.has_permission(account_id=account.id, permission_code="admin.access"):
          self.core.logger.warning(f"Account admin-panel access denied: account_id={account.uuid.hex}, ip_address={ip_address}")
          raise AccNotFoundSException()
       if not await asyncio.to_thread(bcrypt.checkpw, password.encode(self.encodings), account.pwdhash):
          self.core.logger.warning(f"Account authentication failed: account_id={account.uuid.hex}, reason=invalid_password, ip_address={ip_address}")
          raise AccNotFoundSException()

       await self.core.sadaps.delete_authentication_attempts_ip(ip_address=ip_address)
       self.core.logger.info(f"Account authenticated: account_id={account.uuid.hex}, ip_address={ip_address}, login_admin_panel={login_admin_panel}")
       return account.id

    async def authorize(self, account_id: int, ip_address: IPv4Address, agent: str) -> str: # aid = account id (pk)
       return await self.core.account_session_service.create(account_id, ip_address=ip_address, agent=agent)

    async def gel_all(self, page: int, size: int) -> list[Account]:
       offset = (page - 1) * size
       result = []
       for acc in await self.model.all().offset(offset).limit(size):
          result.append(Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active))
       return result

    async def get(self, account_id: int) -> Account:
       acc = await self._get_account(account_id)
       return Account(id=acc.uuid.hex, name=acc.name, email=acc.email, dt_created=acc.dt_created, dt_modified=acc.dt_modified, dt_modified_pwdhash=acc.dt_modified_pwdhash, is_op=acc.is_op, is_active=acc.is_active)

    async def update(self, account_id: int, new_name: str | None, new_email: str | None, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)
       fields = {"dt_modified": datetime.now()}

       if new_name: fields["name"] = new_name
       if new_email: fields["email"] = new_email

       result = await self.model.filter(id=acc.id).update(**fields)
       if not bool(result):
          self.core.logger.warning(f"Account update failed: account_id={acc.uuid.hex}, reason=no_data_changed, initiator={initiator}")
          raise AccDataNotChangedSException()
       self.core.chronicle_service.add(UpdateAccChronicleType(account_id=acc.uuid.hex, new_name=new_name, new_email=new_email, initiator=initiator))
       self.core.logger.info(f"Account updated: account_id={acc.uuid.hex}, name_changed={bool(new_name)}, email_changed={bool(new_email)}, initiator={initiator}")

    async def delete(self, account_id: int, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)
       await acc.delete()
       self.core.chronicle_service.add(DeleteAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Account deleted: account_id={acc.uuid.hex}, initiator={initiator}")

    async def change_password(self, account_id: int, password: str, new_password: str, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)
       if not await asyncio.to_thread(bcrypt.checkpw, password.encode(self.encodings), acc.pwdhash):
          self.core.logger.warning(f"Account password change rejected: account_id={acc.uuid.hex}, reason=incorrect_current_password, initiator={initiator}")
          raise PwdIncorrectSException()

       pwdhash = await asyncio.to_thread(bcrypt.hashpw, new_password.encode(self.encodings), bcrypt.gensalt())
       acc.pwdhash = pwdhash
       acc.dt_modified_pwdhash = datetime.now()
       await acc.save()
       self.core.chronicle_service.add(ChangePwdAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Account password changed: account_id={acc.uuid.hex}, initiator={initiator}")

    async def add_group(self, account_id: int, group_id: int | str, initiator: str | int, expiration: timedelta | None = None):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)
       gr = await self.core.group_service.get_from_id(group_id)

       if await AccountGroupsModel.filter(account=acc, group=gr).exists():
          self.core.logger.warning(f"Account group assignment rejected: account_id={acc.uuid.hex}, group_id={gr.uuid}, reason=already_assigned, initiator={initiator}")
          raise GroupAddAlreadySException()

       dt_expiration = datetime.now() + expiration if expiration else None
       await AccountGroupsModel.create(account=acc, group=gr, dt_expiration=dt_expiration)
       self.core.chronicle_service.add(AddGroupAccChronicleType(account_id=acc.uuid.hex, group_id=gr.uuid, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
       self.core.logger.info(f"Group added to account: account_id={acc.uuid.hex}, group_id={gr.uuid}, expiration={dt_expiration}, initiator={initiator}")

    async def remove_group(self, account_id: int, group_id: int | str, initiator: str | int, expiration: timedelta | None = None):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)
       gr = await self.core.group_service.get_from_id(group_id)

       if not await AccountGroupsModel.filter(account=acc, group=gr).exists():
          self.core.logger.warning(f"Account group removal rejected: account_id={acc.uuid.hex}, group_id={gr.uuid}, reason=not_assigned, initiator={initiator}")
          raise GroupNotAddedAccSException()

       await AccountGroupsModel.filter(account=acc, group=gr).delete()
       self.core.chronicle_service.add(RemoveGroupAccChronicleType(account_id=acc.uuid.hex, group_id=gr.uuid, initiator=initiator))
       self.core.logger.info(f"Group removed from account: account_id={acc.uuid.hex}, group_id={gr.uuid}, initiator={initiator}")

    async def get_groups(self, account_id: int) -> list[GroupB]:
       if account_id == 0: return [] # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       groups = []
       for group in await AccountGroupsModel.filter(account=acc).prefetch_related("group").all():
          groups.append(GroupB(id=group.group.uuid, name=group.group.name, description=group.group.description))
       return groups

    async def add_permission(self, account_id: int, permission_code: str, initiator: str | int, expiration: timedelta | None = None):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       permission_code = self.core.permission_service._get_code(permission_code)
       try:
          perm = await self.core.permission_service._get("code", permission_code)
       except NotFoundSException as e:
          self.core.logger.warning(f"Permission operation failed: account_id={acc.uuid.hex}, permission_code={permission_code}, reason=not_found")
          raise PermissionNotFoundSException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during account permission operation: account_id={acc.uuid.hex}, permission_code={permission_code}")
          raise ServiceException(e)

       if await AccountPermissionsModel.filter(account=acc, permission=perm).exists():
          self.core.logger.warning(f"Account permission assignment rejected: account_id={acc.uuid.hex}, permission_code={permission_code}, reason=already_assigned, initiator={initiator}")
          raise PermissionAddAlreadySException()

       dt_expiration = datetime.now() + expiration if expiration else None
       try:
          await AccountPermissionsModel.create(account=acc, permission=perm, dt_expiration=dt_expiration)
       except IntegrityError as e:
          self.core.logger.warning(f"Account permission assignment failed: account_id={acc.uuid.hex}, permission_code={permission_code}, reason=integrity_error")
          raise PermissionAddAlreadySException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during account permission operation: account_id={acc.uuid.hex}, permission_code={permission_code}")
          raise ServiceException(e)

       self.core.chronicle_service.add(AddPermAccChronicleType(account_id=acc.uuid.hex, permission_code=permission_code, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
       self.core.logger.info(f"Permission added to account: account_id={acc.uuid.hex}, permission_code={permission_code}, expiration={dt_expiration}, initiator={initiator}")

    async def remove_permission(self, account_id: int, permission_code: str, initiator: str | int) -> bool:
       if account_id == 0: return False # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       permission_code = self.core.permission_service._get_code(permission_code)
       try:
          perm = await self.core.permission_service._get("code", permission_code)
       except NotFoundSException as e:
          self.core.logger.warning(f"Permission operation failed: account_id={acc.uuid.hex}, permission_code={permission_code}, reason=not_found")
          raise PermissionNotFoundSException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during account permission operation: account_id={acc.uuid.hex}, permission_code={permission_code}")
          raise ServiceException(e)

       result = await AccountPermissionsModel.filter(account=acc, permission=perm).delete()
       if not result:
          self.core.logger.warning(f"Account permission removal rejected: account_id={acc.uuid.hex}, permission_code={permission_code}, reason=not_assigned, initiator={initiator}")
          raise PermissionNotAddedAccSException()
       self.core.chronicle_service.add(RemovePermAccChronicleType(account_id=acc.uuid.hex, permission_code=permission_code, initiator=initiator))
       self.core.logger.info(f"Permission removed from account: account_id={acc.uuid.hex}, permission_code={permission_code}, initiator={initiator}")
       return True

    async def get_permissions(self, account_id: int) -> AccountPermissions:
       if account_id == 0: return AccountPermissions(account_id="0", permissions=[]) # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       permissions = []
       for acc_perm in await AccountPermissionsModel.filter(account=acc).prefetch_related("permission").all():
          perm = acc_perm.permission
          permissions.append(Permission(code=perm.code, name=perm.name, description=perm.description))

       return AccountPermissions(account_id=acc.uuid.hex, permissions=permissions)

    async def get_permission_codes(self, account_id: int) -> list[str]:
       if account_id == 0: return [] # Terminate execution for the operator account

       now = datetime.now()

       not_expired = (Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now))
       direct_permissions = await AccountPermissionsModel.filter(account_id=account_id).filter(not_expired).values_list("permission_id", flat=True)
       group_ids = await AccountGroupsModel.filter(account_id=account_id,group__is_active=True).filter(not_expired).values_list("group_id",flat=True)
       group_permissions = await GroupPermissionsModel.filter(group_id__in=group_ids).filter(not_expired).values_list("permission_id",flat=True)

       return sorted(set(direct_permissions) | set(group_permissions))

    async def make_operator(self, account_id: int, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       if acc.is_op:
          self.core.logger.warning(f"Operator role grant rejected: account_id={acc.uuid.hex}, reason=already_operator, initiator={initiator}")
          raise AccAlreadyOperSException()
       acc.is_op = True
       await acc.save()
       self.core.chronicle_service.add(MakeOpAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Operator role granted: account_id={acc.uuid.hex}, initiator={initiator}")

    async def remove_operator(self, account_id: int, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       if not acc.is_op:
          self.core.logger.warning(f"Operator role removal rejected: account_id={acc.uuid.hex}, reason=not_operator, initiator={initiator}")
          raise AccNotOperSException()
       acc.is_op = False
       await acc.save()
       self.core.chronicle_service.add(RemoveOpAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Operator role revoked: account_id={acc.uuid.hex}, initiator={initiator}")

    async def enable(self, account_id: int, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       if acc.is_active:
          self.core.logger.warning(f"Account enable rejected: account_id={acc.uuid.hex}, reason=already_enabled, initiator={initiator}")
          raise AccAlreadyEnableSException()
       acc.is_active = True
       await acc.save()
       self.core.chronicle_service.add(EnableAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Account enabled: account_id={acc.uuid.hex}, initiator={initiator}")

    async def disable(self, account_id: int, initiator: str | int):
       if account_id == 0: return # Terminate execution for the operator account

       acc = await self._get_account(account_id)

       if not acc.is_active:
          self.core.logger.warning(f"Account disable rejected: account_id={acc.uuid.hex}, reason=already_disabled, initiator={initiator}")
          raise AccNotEnableSException()
       acc.is_active = False
       await acc.save()
       self.core.chronicle_service.add(DisableAccChronicleType(account_id=acc.uuid.hex, initiator=initiator))
       self.core.logger.info(f"Account disabled: account_id={acc.uuid.hex}, initiator={initiator}")

    async def delete_invalid_account_permissions(self):
       now = self.core.now()
       await AccountPermissionsModel.filter(dt_expiration__lte=now).delete()
       self.core.logger.debug(f"Expired account permissions cleanup executed: now={now}")

    async def delete_invalid_account_groups(self):
       now = self.core.now()
       await AccountGroupsModel.filter(dt_expiration__lte=now).delete()
       self.core.logger.debug(f"Expired account groups cleanup executed: now={now}")


class GroupService(Service):

    model = PermissionGroupModel

    @service_exception_handler(NotFoundSException, GroupNotFoundSException)
    async def _get_group(self, group_id: int) -> PermissionGroupModel:
       try:
          return await self._get("id", group_id)
       except NotFoundSException:
          self.core.logger.warning(f"Permission group lookup failed: group_id={group_id}, reason=not_found")
          raise
       except Exception:
          self.core.logger.exception(f"Unexpected error during permission group lookup: group_id={group_id}")
          raise

    @service_exception_handler(NotFoundSException, AccNotFoundSException)
    async def get_by_uuid(self, account_uuid: str):
       try:
          return await self._get("uuid", uuid.UUID(account_uuid))
       except NotFoundSException:
          self.core.logger.warning(f"Permission group lookup failed: uuid={account_uuid}, reason=not_found")
          raise
       except Exception:
          self.core.logger.exception(f"Unexpected error during permission group lookup: uuid={account_uuid}")
          raise

    async def create(self, name: str, description: str, initiator: str | int, is_active: bool = True) -> Group:
       gr = await self._create(name=name, description=description, is_active=is_active)
       self.core.chronicle_service.add(CreateGrChronicleType(group_id=gr.uuid, name=name, description=description, initiator=initiator))
       self.core.logger.info(f"Permission group created: group_id={gr.uuid}, name={name}, is_active={is_active}, initiator={initiator}")
       return Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active)

    async def get(self, group_id: int) -> Group:
       gr = await self._get_group(group_id)
       return Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active)

    async def get_all(self) -> list[Group]:
       groups = []
       for gr in await self.model.filter().all():
          groups.append(Group(id=gr.uuid, name=gr.name, description=gr.description, dt_created=gr.dt_created, dt_modified=gr.dt_modified, is_active=gr.is_active))
       return groups

    async def update(self, group_id: int, new_name: str | None, new_description: str | None, initiator: str | int):
       gr = await self._get_group(group_id)

       fields = {"dt_modified": datetime.now()}

       if new_name: fields["name"] = new_name
       if new_description: fields["description"] = new_description

       result = await self.model.filter(id=gr.id).update(**fields)
       if not bool(result):
          self.core.logger.warning(f"Permission group update failed: group_id={gr.uuid}, reason=no_data_changed, initiator={initiator}")
          raise AccDataNotChangedSException()
       self.core.chronicle_service.add(UpdateGrChronicleType(group_id=gr.uuid, new_name=new_name, new_description=new_description, initiator=initiator))
       self.core.logger.info(f"Permission group updated: group_id={gr.uuid}, name_changed={bool(new_name)}, description_changed={bool(new_description)}, initiator={initiator}")

    async def delete(self, group_id: int, initiator: str | int):
       gr = await self._get_group(group_id)
       await gr.delete()
       self.core.chronicle_service.add(DeleteGrChronicleType(group_id=gr.uuid, initiator=initiator))
       self.core.logger.info(f"Permission group deleted: group_id={gr.uuid}, initiator={initiator}")

    async def add_permission(self, group_id: int, permission_code: str, initiator: str | int, expiration: timedelta | None = None):
       gr = await self._get_group(group_id)

       permission_code = self.core.permission_service._get_code(permission_code)
       try:
          perm = await self.core.permission_service._get("code", permission_code)
       except NotFoundSException as e:
          self.core.logger.warning(f"Group permission operation failed: group_id={gr.uuid}, permission_code={permission_code}, reason=not_found")
          raise PermissionNotFoundSException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during group permission operation: group_id={gr.uuid}, permission_code={permission_code}")
          raise ServiceException(e)

       if await GroupPermissionsModel.filter(group=gr, permission=perm).exists():
          self.core.logger.warning(f"Group permission assignment rejected: group_id={gr.uuid}, permission_code={permission_code}, reason=already_assigned, initiator={initiator}")
          raise GroupPermissionAddAlreadySException()

       dt_expiration = datetime.now() + expiration if expiration else None
       try:
          await GroupPermissionsModel.create(group=gr, permission=perm, dt_expiration=dt_expiration)
       except IntegrityError as e:
          self.core.logger.warning(f"Group permission assignment failed: group_id={gr.uuid}, permission_code={permission_code}, reason=integrity_error")
          raise GroupPermissionAddAlreadySException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during group permission operation: group_id={gr.uuid}, permission_code={permission_code}")
          raise ServiceException(e)

       self.core.chronicle_service.add(AddPermGrChronicleType(group_id=gr.uuid, expiration=dt_expiration.timestamp() if dt_expiration else None, initiator=initiator))
       self.core.logger.info(f"Permission added to group: group_id={gr.uuid}, permission_code={permission_code}, expiration={dt_expiration}, initiator={initiator}")

    async def remove_permission(self, group_id: int, permission_code: str, initiator: str | int) -> bool:
       gr = await self._get_group(group_id)

       permission_code = self.core.permission_service._get_code(permission_code)
       try:
          perm = await self.core.permission_service._get("code", permission_code)
       except NotFoundSException as e:
          self.core.logger.warning(f"Group permission operation failed: group_id={gr.uuid}, permission_code={permission_code}, reason=not_found")
          raise PermissionNotFoundSException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during group permission operation: group_id={gr.uuid}, permission_code={permission_code}")
          raise ServiceException(e)

       result = await GroupPermissionsModel.filter(group=gr, permission=perm).delete()
       if not result:
          self.core.logger.warning(f"Group permission removal rejected: group_id={gr.uuid}, permission_code={permission_code}, reason=not_assigned, initiator={initiator}")
          raise GroupPermissionNotAddedSException()

       self.core.chronicle_service.add(RemovePermGrChronicleType(group_id=gr.uuid, initiator=initiator))
       self.core.logger.info(f"Permission removed from group: group_id={gr.uuid}, permission_code={permission_code}, initiator={initiator}")
       return True

    async def get_permissions(self, group_id: int) -> list[Permission]:
       gr = await self._get_group(group_id)

       perms = []
       now = datetime.now()
       for perm in await GroupPermissionsModel.filter(group=gr).prefetch_related("permission").filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).all():
          perms.append(Permission(code=perm.permission.code, name=perm.permission.name, description=perm.permission.description))
       return perms

    async def enable(self, group_id: int, initiator: str | int):
       gr = await self._get_group(group_id)

       if gr.is_active:
          self.core.logger.warning(f"Permission group enable rejected: group_id={gr.uuid}, reason=already_enabled, initiator={initiator}")
          raise GroupAlreadyEnableSException()
       gr.is_active = True
       await gr.save()
       self.core.chronicle_service.add(EnableGrChronicleType(group_id=gr.uuid, initiator=initiator))
       self.core.logger.info(f"Permission group enabled: group_id={gr.uuid}, initiator={initiator}")

    async def disable(self, group_id: int, initiator: str | int):
       gr = await self._get_group(group_id)

       if not gr.is_active:
          self.core.logger.warning(f"Permission group disable rejected: group_id={gr.uuid}, reason=already_disabled, initiator={initiator}")
          raise GroupNotEnableSException()
       gr.is_active = False
       await gr.save()
       self.core.chronicle_service.add(DisableGrChronicleType(group_id=gr.uuid, initiator=initiator))
       self.core.logger.info(f"Permission group disabled: group_id={gr.uuid}, initiator={initiator}")

    async def has_group(self, group_id: int) -> bool:
       return await self.model.filter(id=group_id).exists()

    async def has_group_from_name(self, group_name: str) -> bool:
       return await self.model.filter(name=group_name).exists()

    async def delete_invalid_group_permissions(self):
       now = self.core.now()
       await GroupPermissionsModel.filter(dt_expiration__lte=now).delete()
       self.core.logger.debug(f"Expired group permissions cleanup executed: now={now}")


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
             self.core.logger.info(f"Permission created: code={self._get_code(perm.code)}")
             continue

          if p.name == perm.name and p.description == perm.description:
             continue

          p.name = perm.name
          p.description = perm.description
          success = True
          await p.save()
          self.core.logger.info(f"Permission updated: code={p.code}")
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
       try:
          acc = await self.core.account_service._get_account(account_id)
       except NotFoundSException as e:
          self.core.logger.warning(f"Permission check failed: account_id={account_id}, permission_code={permission_code}, reason=account_not_found")
          raise AccNotFoundSException()
       except Exception as e:
          self.core.logger.exception(f"Unexpected error during permission check: account_id={account_id}, permission_code={permission_code}")
          raise ServiceException(e)

       if not acc.is_active: return False

       if acc.is_op: return True

       now = datetime.now()

       direct_permission = await AccountPermissionsModel.filter(account=acc, permission_id=permission_code).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).exists()

       if direct_permission:
          return True

       group_ids = await AccountGroupsModel.filter(account=acc).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).values_list("group_id", flat=True)

       if not group_ids:
          return False

       group_permission = await GroupPermissionsModel.filter(group_id__in=group_ids, permission_id=permission_code).filter(group__is_active=True).filter(Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=now)).exists()

       return group_permission


class ChronicleService(Service):

    model = ChronicleModel

    def _log_task_result(self, task):
       try:
          task.result()
       except Exception:
          self.core.logger.exception("Chronicle event persistence failed")

    def add(self, args: ChronicleTypeArg):
       task = asyncio.create_task(self._create(type=args.type, args=args.model_dump()))
       task.add_done_callback(self._log_task_result)
       self.core.logger.debug(f"Chronicle event scheduled: type={args.type}")