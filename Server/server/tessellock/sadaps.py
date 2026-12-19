from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING: from tessellock import Tessellock
from tortoise.models import Model
from tortoise.expressions import Q
from tortoise import fields
from .models import PREFIX_TABLE_NAME
from ipaddress import IPv4Address, IPv6Address
from enum import IntEnum
from dataclasses import dataclass
from datetime import datetime, timedelta
import time
import redis.asyncio as redis


class SadapsException(Exception): pass
class IpBannedSadapsException(Exception): pass
class IpAlreadyBannedSadapsException(Exception): pass
class ProblemsRedisSadapsException(Exception): pass

class SadapsBanMethod(IntEnum):
	IP_ADDRESS = 0
	ACCOUNT = 1

class SadapsBanlistModel(Model):
	id = fields.IntField(primary_key=True)
	ipv4_address = fields.CharField(max_length=15, null=True)
	ipv6_address = fields.CharField(max_length=39, null=True)
	account = fields.ForeignKeyField("models.AccountModel", null=True)
	method = fields.IntEnumField(SadapsBanMethod)
	reason = fields.CharField(max_length=255)
	dt_expiration = fields.DatetimeField(null=True)
	dt_created = fields.DatetimeField(db_default=fields.Now())
	dt_modified = fields.DatetimeField(db_default=fields.Now())

	class Meta:
		table=f"{PREFIX_TABLE_NAME}_sadaps_banlist"

class Sadaps: # Suspicious Activity Detection And Prevention System

	def __init__(self, core: Tessellock):
		self.__core = core

	def _rk(self, option: str, key: str) -> str: return f"tsl.sadaps.{option}:{key}"

	async def exists_ban_ip(self, ip_address: IPv4Address | IPv6Address) -> bool:
		addr = str(ip_address)
		return await SadapsBanlistModel.filter(Q(ipv4_address=addr) | Q(ipv6_address=addr)).exists()

	async def ban_ip(self, ip_address: IPv4Address | IPv6Address, reason: str, expiration: datetime | None):
		if await self.exists_ban_ip(ip_address): raise IpAlreadyBannedSadapsException()

		ip = str(ip_address)
		if ip_address.version == 4:
			await SadapsBanlistModel.create(ipv4_address=ip, method=SadapsBanMethod.IP_ADDRESS, reason=reason, dt_expiration=expiration)
		elif ip_address.version == 6:
			await SadapsBanlistModel.create(ipv6_address=ip, method=SadapsBanMethod.IP_ADDRESS, reason=reason, dt_expiration=expiration)

	async def delete_authentication_attempts_ip(self, ip_address: IPv4Address | IPv6Address):
		try:
			key = self._rk("ca", str(ip_address))
			if await self.__core.redis.exists(key):
				await self.__core.redis.delete(key)
		except redis.ConnectionError:
			raise ProblemsRedisSadapsException()
		except Exception as e:
			raise SadapsException(e)

	async def check_authentication_ip(self, ip_address: IPv4Address | IPv6Address):
		if await self.exists_ban_ip(ip_address): raise IpBannedSadapsException()

		try:
			if not await self.__core.redis.exists(self._rk("ca", str(ip_address))):
				await self.__core.redis.setex(self._rk("ca", str(ip_address)), timedelta(minutes=10), 1)
				attempt_ip = 1
			else:
				attempt_ip = await self.__core.redis.get(self._rk("ca", str(ip_address)))
				attempt_ip = int(attempt_ip)

			if attempt_ip >= 5:
				await self.ban_ip(ip_address=ip_address, reason=f"Multiple failed login attempts '{attempt_ip}'", expiration=self.__core.now() + timedelta(minutes=15))
				await self.__core.redis.delete(self._rk("ca", str(ip_address)))
				return
			else:
				await self.__core.redis.setex(self._rk("ca", str(ip_address)), timedelta(minutes=10), attempt_ip + 1)
		except redis.ConnectionError:
			raise ProblemsRedisSadapsException()
		except Exception as e:
			raise SadapsException(e)