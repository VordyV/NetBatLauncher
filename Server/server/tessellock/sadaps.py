from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING: from tessellock import Tessellock
from functools import wraps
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
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response, JSONResponse
from starlette.requests import Request
import ipaddress


class SadapsException(Exception): pass
class IpBannedSadapsException(Exception): pass
class IpAlreadyBannedSadapsException(Exception): pass
class ProblemsRedisSadapsException(Exception): pass


class SadapsBanMethod(IntEnum):
	IP_ADDRESS = 0
	ACCOUNT = 1


class Sadaps: # Suspicious Activity Detection And Prevention System

	class Middleware(BaseHTTPMiddleware):

		async def dispatch(self, request, call_next):
			try:
				await self.sadaps.increment_request_counter()
				addr = ipaddress.ip_address(request.client.host)
				if await self.sadaps.exists_ban_ip(addr):
					self.core.logger.debug(f"HTTP request rejected by SADAPS IP ban: client_ip={addr}, method={request.method}, path={request.url.path}")
					return Response(status_code=403)
				response = await call_next(request)
				return response
			except IpBannedSadapsException:
				self.core.logger.debug(f"HTTP request rejected by SADAPS protection: client_ip={request.client.host if request.client else 'unknown'}, method={request.method}, path={request.url.path}, reason=ip_banned_or_rate_limit_exceeded")
				return JSONResponse(status_code=403, content={"detail": self.core.ml.get_phrase(26, self.core.ext_lang(request), "Too many requests are coming from you. Try again later")})
			except ProblemsRedisSadapsException:
				self.core.logger.error(f"HTTP request rejected because SADAPS Redis operation failed: client_ip={request.client.host if request.client else 'unknown'}, method={request.method}, path={request.url.path}")
				return Response(status_code=500)

	@staticmethod
	def rate_limiter(number_requests: int, time_limit: timedelta, ban_period: timedelta):

		async def func(request: Request):
			core = request.app.state.tessellock

			route = request.scope.get("route")
			endpoint_name = route.name if route else None

			addr = ipaddress.ip_address(request.client.host)

			await core.sadaps.check_rate_limit(endpoint_name=endpoint_name, number_requests=number_requests, time_limit=time_limit, ban_period=ban_period, ip_address=addr)
		return func

		#await core.sadaps.check_rate_limit(endpoint_name=request.)

	def __init__(self, core: Tessellock):
		self.__core = core
		self.Middleware.sadaps = self
		self.Middleware.core = self.__core

	def _rk(self, option: str, *keys: str) -> str: return f"tsl.sadaps.{option}:{":".join(keys)}"

	async def _ban(self, ident: str, period: timedelta | None, reason: str):
		key = self._rk("ban", ident)
		await self.__core.redis.set(name=key, value=reason, px=period if period else None)

	async def _exists_ban(self, ident: str) -> bool:
		key = self._rk("ban", ident)
		return await self.__core.redis.exists(key) > 0

	async def exists_ban_ip(self, ip_address: IPv4Address | IPv6Address) -> bool:
		# TODO: move the registry to redis. mysql for the ban status report, redis for quick checking of whether a ban is present
		addr = str(ip_address)
		return await self._exists_ban(addr)
		#return await SadapsBanlistModel.filter((Q(ipv4_address=addr) | Q(ipv6_address=addr)) & (Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=self.__core.now()))).exists()

	async def ban_ip(self, ip_address: IPv4Address | IPv6Address, reason: str, expiration: datetime | None):
		if await self.exists_ban_ip(ip_address):
			self.__core.logger.debug(f"SADAPS IP ban rejected because a ban is already active: ip_address={ip_address}, requested_reason={reason}")
			raise IpAlreadyBannedSadapsException()

		ip = str(ip_address)
		period = (expiration - self.__core.now()) if expiration else None
		try:
			await self._ban(ident=ip, period=period, reason=reason)
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS failed to create IP ban because Redis is unavailable: ip_address={ip_address}, expires_at={expiration}, error={e}")
			raise
		except Exception:
			self.__core.logger.exception(f"SADAPS failed to create IP ban: ip_address={ip_address}, expires_at={expiration}, reason={reason}")
			raise
		self.__core.logger.info(f"SADAPS IP ban created: ip_address={ip_address}, reason={reason}, expires_at={expiration}, permanent={expiration is None}")

	async def exists_ban_account(self, account_id: int) -> bool:
		return await self._exists_ban(str(account_id))
		#return await SadapsBanlistModel.filter(Q(account_id=account_id) & (Q(dt_expiration__isnull=True) | Q(dt_expiration__gt=self.__core.now()))).exists()

	async def ban_account(self, account_id: int, reason: str, expiration: datetime | None):
		if await self.exists_ban_account(account_id):
			self.__core.logger.debug(f"SADAPS account ban rejected because a ban is already active: account_id={account_id}, requested_reason={reason}")
			raise IpAlreadyBannedSadapsException()
		period = (expiration - self.__core.now()) if expiration else None
		try:
			await self._ban(ident=str(account_id), period=period, reason=reason)
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS failed to create account ban because Redis is unavailable: account_id={account_id}, expires_at={expiration}, error={e}")
			raise
		except Exception:
			self.__core.logger.exception(f"SADAPS failed to create account ban: account_id={account_id}, expires_at={expiration}, reason={reason}")
			raise
		self.__core.logger.info(f"SADAPS account ban created: account_id={account_id}, reason={reason}, expires_at={expiration}, permanent={expiration is None}")

	async def check_ban_ip(self, ip_address: IPv4Address | IPv6Address):
		if await self.exists_ban_ip(ip_address=ip_address):
			self.__core.logger.debug(f"SADAPS rejected operation for banned IP address: ip_address={ip_address}, operation=authentication")
			raise IpBannedSadapsException()

	async def delete_authentication_attempts_ip(self, ip_address: IPv4Address | IPv6Address):
		try:
			key = self._rk("ca", str(ip_address))
			deleted = await self.__core.redis.delete(key)
			self.__core.logger.debug(f"SADAPS authentication attempt counter reset: ip_address={ip_address}, counter_deleted={bool(deleted)}")
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS failed to reset authentication attempt counter because Redis is unavailable: ip_address={ip_address}, error={e}")
			raise ProblemsRedisSadapsException()
		except Exception as e:
			self.__core.logger.exception(f"SADAPS failed to reset authentication attempt counter: ip_address={ip_address}")
			raise SadapsException(e)

	async def check_authentication_ip(self, ip_address: IPv4Address | IPv6Address):
		if await self.exists_ban_ip(ip_address):
			self.__core.logger.debug(f"SADAPS rejected authentication attempt from banned IP address: ip_address={ip_address}")
			raise IpBannedSadapsException()

		try:
			attempt_ip, delta = await self.__core.redis.increx(self._rk("ca", str(ip_address)), ex=timedelta(minutes=10))

			if attempt_ip >= 5:
				self.__core.logger.warning(f"SADAPS authentication attempt threshold exceeded; IP address banned: ip_address={ip_address}, attempts={attempt_ip}, threshold=5, tracking_window=10m, ban_period=15m")
				await self.ban_ip(ip_address=ip_address, reason=f"Multiple failed login attempts '{attempt_ip}'", expiration=self.__core.now() + timedelta(minutes=15))
				await self.__core.redis.delete(self._rk("ca", str(ip_address)))
				raise IpBannedSadapsException()

		except IpBannedSadapsException:
			raise
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS authentication attempt check failed because Redis is unavailable: ip_address={ip_address}, error={e}")
			raise ProblemsRedisSadapsException()
		except Exception as e:
			self.__core.logger.exception(f"SADAPS authentication attempt check failed: ip_address={ip_address}")
			raise SadapsException(e)

	async def check_ban_account(self, account_id: int):
		if await self.exists_ban_account(account_id=account_id):
			self.__core.logger.debug(f"SADAPS rejected operation for banned account: account_id={account_id}")
			raise IpBannedSadapsException()

	async def check_authentication_account(self, account_id: int):
		await self.check_ban_account(account_id=account_id)

	async def check_rate_limit(self, endpoint_name: str, number_requests: int, time_limit: timedelta, ban_period: timedelta, ip_address: IPv4Address | IPv6Address):
		if await self.exists_ban_ip(ip_address):
			self.__core.logger.debug(f"SADAPS rejected request from banned IP address: ip_address={ip_address}, endpoint={endpoint_name}")
			raise IpBannedSadapsException()

		try:
			attempt_ip, delta = await self.__core.redis.increx(self._rk("rl", endpoint_name, str(ip_address)), ex=int(time_limit.total_seconds()))

			if attempt_ip > number_requests:
				self.__core.logger.warning(f"SADAPS request rate limit exceeded; IP address banned: ip_address={ip_address}, endpoint={endpoint_name}, requests={attempt_ip}, allowed_requests={number_requests}, tracking_window={time_limit}, ban_period={ban_period}")
				await self.ban_ip(ip_address=ip_address, reason=f"Request limit exceeded '{attempt_ip}'", expiration=self.__core.now() + ban_period)
				await self.__core.redis.delete(self._rk("rl", endpoint_name, str(ip_address)))
				raise IpBannedSadapsException()

		except IpBannedSadapsException:
			raise
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS request rate-limit check failed because Redis is unavailable: ip_address={ip_address}, endpoint={endpoint_name}, error={e}")
			raise ProblemsRedisSadapsException()
		except Exception as e:
			self.__core.logger.exception(f"SADAPS request rate-limit check failed: ip_address={ip_address}, endpoint={endpoint_name}, allowed_requests={number_requests}, tracking_window={time_limit}")
			raise SadapsException(e)

	async def increment_request_counter(self):
		try:
			minute = int(time.time() // 60)
			await self.__core.redis.increx(name=self._rk("irc", str(minute)), ex=60*60)
		except redis.ConnectionError as e:
			self.__core.logger.error(f"SADAPS request counter update failed because Redis is unavailable: error={e}")
			raise ProblemsRedisSadapsException()
		except Exception as e:
			self.__core.logger.exception(f"SADAPS request counter update failed")
			raise SadapsException(e)

	async def get_requests_per_minute(self) -> int:
		try:
			minute = int(time.time() // 60)
			result = await self.__core.redis.get(self._rk("irc", str(minute)))
			if not result: return 0
			return int(result)
		except redis.ConnectionError:
			raise ProblemsRedisSadapsException()
		except Exception as e:
			raise SadapsException(e)

	async def get_requests_over_last_hour(self) -> int:
		try:
			now = int(time.time() // 60)
			values = []
			for key in [self._rk("irc", str(minute)) for minute in range(now - 59, now + 1)]:
				values.append(await self.__core.redis.get(key))
			return sum(int(value or 0) for value in values)
		except redis.ConnectionError:
			raise ProblemsRedisSadapsException()
		except Exception as e:
			raise SadapsException(e)