import base64
import hashlib
import time
import ipaddress
import struct
import asyncio

# Code from Luigi Auriemma's enctypex_decoder.c
# It's kind of sloppy in parts, but it works. Unless there's some issues then it'll probably not change any longer.
class EncTypeX:
	def __init__(self):
		return

	def decrypt(self, key, validate, data):
		if not key or not validate or not data:
			return None

		encxkey = bytearray([0] * 261)
		data = self.init(encxkey, key, validate, data)
		self.func6(encxkey, data, len(data))

		return data

	def encrypt(self, key, validate, data):
		if not key or not validate or not data:
			return None

		# Convert data from strings to byte arrays before use or else it'll raise an error
		key = bytearray(key)
		validate = bytearray(validate)

		# Add room for the header
		tmp_len = 20
		data = bytearray(tmp_len) + data

		keylen = len(key)
		vallen = len(validate)
		rnd = ~int(time.time())

		for i in range(tmp_len):
			rnd = (rnd * 0x343FD) + 0x269EC3
			data[i] = (rnd ^ key[i % keylen] ^ validate[i % vallen]) & 0xff

		header_len = 7
		data[0] = (header_len - 2) ^ 0xec
		data[1] = 0x00
		data[2] = 0x00
		data[header_len - 1] = (tmp_len - header_len) ^ 0xea

		header = data[:tmp_len]  # The header of the data gets chopped off in init(), so save it
		encxkey = bytearray([0] * 261)
		data = self.init(encxkey, key, validate, data)
		self.func6e(encxkey, data, len(data))

		# Reappend header that we saved earlier before returning to make the complete buffer
		return header + data


	def init(self, encxkey, key, validate, data):
		data_len = len(data)

		if data_len < 1:
			return None

		header_len = (data[0] ^ 0xec) + 2
		if data_len < header_len:
			return None

		data_start = (data[header_len - 1] ^ 0xea)
		if data_len < (header_len + data_start):
			return None

		data = self.enctypex_funcx(encxkey, bytearray(key), bytearray(validate), data[header_len:], data_start)
		return data[data_start:]


	def enctypex_funcx(self, encxkey, key, validate, data, datalen):
		keylen = len(key)

		for i in range(datalen):
			validate[(key[i % keylen] * i) & 7] ^= validate[i & 7] ^ data[i]

		self.func4(encxkey, validate, 8)
		return data

	def func4(self, encxkey, id, idlen):
		if idlen < 1:
			return

		for i in range(256):
			encxkey[i] = i

		n1 = 0
		n2 = 0
		for i in range(255,-1,-1):
			t1, n1, n2 = self.func5(encxkey, i, id, idlen, n1, n2)
			t2 = encxkey[i]
			encxkey[i] = encxkey[t1]
			encxkey[t1] = t2

		encxkey[256] = encxkey[1]
		encxkey[257] = encxkey[3]
		encxkey[258] = encxkey[5]
		encxkey[259] = encxkey[7]
		encxkey[260] = encxkey[n1 & 0xff]

	def func5(self, encxkey, cnt, id, idlen, n1, n2):
		if cnt == 0:
			return 0, n1, n2

		mask = 1
		doLoop = True
		if cnt > 1:
			while doLoop:
				mask = (mask << 1) + 1
				doLoop = mask < cnt

		i = 0
		tmp = 0
		doLoop = True
		while doLoop:
			n1 = encxkey[n1 & 0xff] + id[n2]
			n2 += 1

			if n2 >= idlen:
				n2 = 0
				n1 += idlen

			tmp = n1 & mask

			i += 1
			if i > 11:
				tmp %= cnt

			doLoop = tmp > cnt

		return tmp, n1, n2

	def func6(self, encxkey, data, data_len):
		for i in range(data_len):
			data[i] = self.func7(encxkey, data[i])
		return len(data)

	def func7(self, encxkey, d):
		a = encxkey[256]
		b = encxkey[257]
		c = encxkey[a]
		encxkey[256] = (a + 1) & 0xff
		encxkey[257] = (b + c) & 0xff

		a = encxkey[260]
		b = encxkey[257]
		b = encxkey[b]
		c = encxkey[a]
		encxkey[a] = b

		a = encxkey[259]
		b = encxkey[257]
		a = encxkey[a]
		encxkey[b] = a

		a = encxkey[256]
		b = encxkey[259]
		a = encxkey[a]
		encxkey[b] = a

		a = encxkey[256]
		encxkey[a] = c

		b = encxkey[258]
		a = encxkey[c]
		c = encxkey[259]
		b = (a + b) & 0xff
		encxkey[258] = b

		a = b
		c = encxkey[c]
		b = encxkey[257]
		b = encxkey[b]
		a = encxkey[a]
		c = (b + c) & 0xff
		b = encxkey[260]
		b = encxkey[b]
		c = (b + c) & 0xff
		b = encxkey[c]
		c = encxkey[256]
		c = encxkey[c]
		a = (a + c) & 0xff
		c = encxkey[b]
		b = encxkey[a]
		encxkey[260] = d

		c ^= b ^ d
		encxkey[259] = c

		return c

	def func6e(self, encxkey, data, data_len):
		for i in range(data_len):
			data[i] = self.func7e(encxkey, data[i])
		return len(data)

	def func7e(self, encxkey, d):
		a = encxkey[256]
		b = encxkey[257]
		c = encxkey[a]
		encxkey[256] = (a + 1) & 0xff
		encxkey[257] = (b + c) & 0xff

		a = encxkey[260]
		b = encxkey[257]
		b = encxkey[b]
		c = encxkey[a]
		encxkey[a] = b

		a = encxkey[259]
		b = encxkey[257]
		a = encxkey[a]
		encxkey[b] = a

		a = encxkey[256]
		b = encxkey[259]
		a = encxkey[a]
		encxkey[b] = a

		a = encxkey[256]
		encxkey[a] = c

		b = encxkey[258]
		a = encxkey[c]
		c = encxkey[259]
		b = (a + b) & 0xff
		encxkey[258] = b

		a = b
		c = encxkey[c]
		b = encxkey[257]
		b = encxkey[b]
		a = encxkey[a]
		c = (b + c) & 0xff
		b = encxkey[260]
		b = encxkey[b]
		c = (b + c) & 0xff
		b = encxkey[c]
		c = encxkey[256]
		c = encxkey[c]
		a = (a + c) & 0xff
		c = encxkey[b]
		b = encxkey[a]
		c ^= b ^ d
		encxkey[260] = c
		encxkey[259] = d

		return c


class GameServerScanner:

	bytes_to_send = bytes([
		0x1, 0x88, 0x0, 0x1, 0x3, 0x0, 0x0, 0x0, 0x0, 0x73, 0x74, 0x65, 0x6c, 0x6c, 0x61, 0x0,
		0x73, 0x74, 0x65, 0x6c, 0x6c, 0x61, 0x0, 0x28, 0x74, 0x53, 0x42, 0x4b, 0x40, 0x35, 0x5a,
		0x6e, 0x75, 0x6d, 0x70, 0x6c, 0x61, 0x79, 0x65, 0x72, 0x73, 0x3e, 0x30, 0x20, 0x41, 0x4e,
		0x44, 0x20, 0x6e, 0x75, 0x6d, 0x70, 0x6c, 0x61, 0x79, 0x65, 0x72, 0x73, 0x3c, 0x6d, 0x61,
		0x78, 0x70, 0x6c, 0x61, 0x79, 0x65, 0x72, 0x73, 0x20, 0x41, 0x4e, 0x44, 0x20, 0x62, 0x66,
		0x32, 0x31, 0x34, 0x32, 0x5f, 0x72, 0x61, 0x6e, 0x6b, 0x65, 0x64, 0x3d, 0x31, 0x20, 0x41,
		0x4e, 0x44, 0x20, 0x67, 0x61, 0x6d, 0x65, 0x76, 0x61, 0x72, 0x69, 0x61, 0x6e, 0x74, 0x3d,
		0x27, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x27, 0x20, 0x41, 0x4e, 0x44, 0x20, 0x67, 0x61,
		0x6d, 0x65, 0x76, 0x65, 0x72, 0x3d, 0x27, 0x31, 0x2e, 0x31, 0x30, 0x2e, 0x31, 0x31, 0x32,
		0x2e, 0x30, 0x27, 0x0, 0x5c, 0x68, 0x6f, 0x73, 0x74, 0x6e, 0x61, 0x6d, 0x65, 0x5c, 0x67,
		0x61, 0x6d, 0x65, 0x74, 0x79, 0x70, 0x65, 0x5c, 0x6d, 0x61, 0x70, 0x6e, 0x61, 0x6d, 0x65,
		0x5c, 0x6e, 0x75, 0x6d, 0x70, 0x6c, 0x61, 0x79, 0x65, 0x72, 0x73, 0x5c, 0x6d, 0x61, 0x78,
		0x70, 0x6c, 0x61, 0x79, 0x65, 0x72, 0x73, 0x5c, 0x68, 0x6f, 0x73, 0x74, 0x70, 0x6f, 0x72,
		0x74, 0x5c, 0x67, 0x61, 0x6d, 0x65, 0x76, 0x61, 0x72, 0x69, 0x61, 0x6e, 0x74, 0x5c, 0x70,
		0x61, 0x73, 0x73, 0x77, 0x6f, 0x72, 0x64, 0x5c, 0x67, 0x61, 0x6d, 0x65, 0x76, 0x65, 0x72,
		0x5c, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x61, 0x6e, 0x74, 0x69, 0x63, 0x68, 0x65,
		0x61, 0x74, 0x5c, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x72, 0x61, 0x6e, 0x6b, 0x65,
		0x64, 0x5c, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x76, 0x6f, 0x69, 0x70, 0x5c, 0x62,
		0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x61, 0x75, 0x74, 0x6f, 0x72, 0x65, 0x63, 0x5c, 0x62,
		0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x70, 0x75, 0x72, 0x65, 0x5c, 0x62, 0x66, 0x32, 0x31,
		0x34, 0x32, 0x5f, 0x6d, 0x61, 0x70, 0x73, 0x69, 0x7a, 0x65, 0x5c, 0x62, 0x66, 0x32, 0x31,
		0x34, 0x32, 0x5f, 0x72, 0x65, 0x73, 0x65, 0x72, 0x76, 0x65, 0x64, 0x73, 0x6c, 0x6f, 0x74,
		0x73, 0x5c, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x66, 0x72, 0x69, 0x65, 0x6e, 0x64,
		0x6c, 0x79, 0x66, 0x69, 0x72, 0x65, 0x5c, 0x62, 0x66, 0x32, 0x31, 0x34, 0x32, 0x5f, 0x61,
		0x75, 0x74, 0x6f, 0x62, 0x61, 0x6c, 0x61, 0x6e, 0x63, 0x65, 0x64, 0x5c, 0x62, 0x66, 0x32,
		0x31, 0x34, 0x32, 0x5f, 0x6d, 0x61, 0x78, 0x72, 0x61, 0x6e, 0x6b, 0x0, 0x0, 0x0, 0x0, 0x0
	])

	validate = b"\x28\x74\x53\x42\x4b\x40\x35\x5a"

	@classmethod
	def _parse_gs_response(cls, data: bytes | bytearray) -> dict[str, object]:
		data = bytes(data)
		result = {
			"format": None,
			"keys": [],
			"servers": []
		}

		if b"hostname" in data and b"gametype" in data:
			try:
				pos = 0
				length = len(data)

				while pos < length and not (data[pos:pos+8] == b"hostname"):
					pos += 1

				keys = []
				while pos < length - 2:
					end = data.find(b"\x00", pos)
					if end == -1:
						break

					key = data[pos:end].decode("ascii", errors="ignore").strip()
					if key:
						keys.append(key)

					pos = end + 1

					if pos < length and data[pos] == 0x00:
						pos += 1

					if pos < length and data[pos] == 0x72:
						break
					if pos < length and data[pos:pos+4] == b"\xff\xff\xff\xff":
						break

				result["keys"] = keys
				result["format"] = "full"

				if not keys:
					pass
				else:
					while pos < length - 10:
						if data[pos] == 0x72:
							pos += 1
							try:
								ip1 = str(ipaddress.IPv4Address(data[pos:pos+4]))
								port1 = struct.unpack(">H", data[pos+4:pos+6])[0]
								ip2 = str(ipaddress.IPv4Address(data[pos+6:pos+10]))
								port2 = struct.unpack(">H", data[pos+10:pos+12])[0]
								pos += 12

								server_data = {}
								for key in keys:
									if pos >= length:
										break

									if data[pos] == 0xff:
										pos += 1
										end = data.find(b"\x00", pos)
										if end == -1:
											break
										value = data[pos:end].decode("utf-8", errors="ignore")
										server_data[key] = value
										pos = end + 1
									else:
										break

								result["servers"].append({
									"ip": ip1,
									"port": port1,
									"ip2": ip2,
									"port2": port2,
									"data": server_data
								})
							except Exception:
								pos += 1
								continue

						elif data[pos:pos+4] == b"\xff\xff\xff\xff":
							break
						else:
							pos += 1

					return result

			except Exception:
				pass

		result["format"] = "compact"
		result["keys"] = []
		result["servers"] = []

		i = 0
		length = len(data)

		while i < length - 6:
			if data[i] == 0x11:
				try:
					ip_bytes = data[i+1:i+5]
					port_bytes = data[i+5:i+7]

					ip = str(ipaddress.IPv4Address(ip_bytes))
					port = struct.unpack(">H", port_bytes)[0]

					if 1 <= port <= 65535 and not ip.startswith("0."):
						result["servers"].append({
							"ip": ip,
							"port": port,
							"data": {}
						})
						i += 12
						continue
				except Exception:
					pass

			if data[i:i+4] == b"\xff\xff\xff\xff":
				break

			i += 1

		return result

	@classmethod
	async def get_server_list(cls, host: str, port: int, key: str, timeout: float = 5.0):
		reader, writer = await asyncio.wait_for(
			asyncio.open_connection(host, port), timeout=timeout,
		)
		try:
			writer.write(cls.bytes_to_send)
			await writer.drain()

			response = b""
			try:
				while True:
					chunk = await asyncio.wait_for(reader.read(4096), timeout=timeout)
					if not chunk:
						break
					response += chunk
			except asyncio.TimeoutError:
				pass

			decresult = await asyncio.to_thread(EncTypeX().decrypt, key.encode(), cls.validate, bytearray(response))

			return await asyncio.to_thread(cls._parse_gs_response, bytearray(decresult))
		finally:
			writer.close()
			try:
				await writer.wait_closed()
			except Exception:
				pass