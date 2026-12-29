from dotenv import load_dotenv
load_dotenv()
import tessellock
from nbl_server import NetBatLauncherServer, __version__
import uvicorn
import os
import argparse
import pathlib
from tortoise.context import TortoiseContext
from tortoise.migrations.autodetector import MigrationAutodetector
from tortoise.migrations.api import migrate
import asyncio
import sys
from loguru import logger
import multiprocessing
import logging
import inspect

class InterceptHandler(logging.Handler):

	def emit(self, record: logging.LogRecord):
		try:
			level = logger.level(record.levelname).name
		except ValueError:
			level = record.levelno

		frame, depth = inspect.currentframe(), 0

		while frame:
			filename = frame.f_code.co_filename

			if depth > 0 and filename != logging.__file__:
				break

			frame = frame.f_back
			depth += 1

		logger.opt(depth=depth,exception=record.exc_info).log(level, record.getMessage())

async def _migrate(fake: bool, appmig: bool):
	cfg = {
		"connections": {
			"default": os.getenv("DB_URL", "sqlite://:memory:"),
		},
		"apps": {
			"models": {
				"models": [
					'tessellock.models',
					'tessellock.sadaps',
					'nbl_server.models',
				],
				"default_connection": "default",
				"migrations": "migrations",
			},
		},
	}

	migrations_dir = pathlib.Path("migrations")
	migrations_dir.mkdir(parents=True, exist_ok=True)

	m_d = str(migrations_dir.resolve().parent)
	sys.path.append(m_d)

	init_file = migrations_dir / "__init__.py"
	init_file.touch(exist_ok=True)

	async with TortoiseContext() as ctx:
		await ctx.init(config=cfg)

		autodetector = MigrationAutodetector(ctx.apps, apps_config=cfg.get("apps"))

		writers = await autodetector.changes()

		if not writers:
			logger.info("MIGRATION: No model changes detected")

		for writer in writers:
			path = writer.write()
			logger.info(f"MIGRATION: Migration '{path}' created")

		if appmig:
			try:
				await migrate(config=cfg, fake=fake)
				logger.info(f"MIGRATION: Changes applied")
			except Exception as e:
				logger.info(f"MIGRATION: Changes were not applied: {e}")
				return

		logger.info("MIGRATION: Done.")

if __name__ == "__main__":
	multiprocessing.freeze_support()

	pathlib.Path("logs").mkdir(parents=True, exist_ok=True)

	logger.remove()
	logger.add(sys.stdout, colorize=True, format="[{time:HH:mm:ss}] <level>{level}</level>: {message}", level="INFO", enqueue=True, filter=lambda record: record["level"].name in ["DEBUG", "INFO", "ERROR"])
	logger.add("logs/{time:DD-MM-YYYY}.log", format="{time:HH:mm:ss}: {level}: {message}", rotation="00:00", level="TRACE", enqueue=True)

	tessellock_logger = logging.getLogger("tessellock")
	tessellock_logger.handlers.clear()
	tessellock_logger.addHandler(InterceptHandler())
	tessellock_logger.setLevel(logging.DEBUG)
	tessellock_logger.propagate = False

	parser = argparse.ArgumentParser()
	parser.add_argument('--mig', action="store_true", help='Execute DB migration in case of changes')
	parser.add_argument('--fakemig', action="store_true", help='Execute a fake migration')
	parser.add_argument('--appmig', action="store_true", help='Apply the created changes migration')
	args = parser.parse_args()

	if args.mig:
		logger.info(f"Program is running in DB migration mode: mig={args.mig}, fakemig={args.fakemig}, appmig={args.appmig}")
		asyncio.run(_migrate(args.fakemig, args.appmig))
	else:
		logger.info(f"Net Bat Launcher server API - v{__version__}")

		host = os.getenv("NBL_SERV_ADDR", "0.0.0.0")
		port = int(os.getenv("NBL_SERV_PORT", "5000"))

		logger.info(f"Host: {host}:{port}")

		nbl = NetBatLauncherServer()

		uvicorn.run(
			nbl.app,
			host=host,
			port=port,
			proxy_headers=True,
			forwarded_allow_ips="*",
			log_level="CRITICAL"
		)