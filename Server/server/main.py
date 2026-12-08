from dotenv import load_dotenv
load_dotenv()
from nbl_server import NetBatLauncherServer
import uvicorn
import os
import argparse
import pathlib
from tortoise.context import TortoiseContext
from tortoise.migrations.autodetector import MigrationAutodetector
from tortoise.migrations.api import migrate
import asyncio
import sys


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
			print("No model changes detected")

		for writer in writers:
			path = writer.write()
			print(f"Migration '{path}' created")

		if appmig:
			try:
				await migrate(config=cfg, fake=fake)
				print(f"Changes applied")
			except Exception as e:
				print(f"Changes were not applied: {e}")
				return

		print("Done.")

if __name__ == "__main__":

	parser = argparse.ArgumentParser()
	parser.add_argument('--mig', action="store_true", help='Execute DB migration in case of changes')
	parser.add_argument('--fakemig', action="store_true", help='Execute a fake migration')
	parser.add_argument('--appmig', action="store_true", help='Apply the created changes migration')
	args = parser.parse_args()

	if args.mig:
		asyncio.run(_migrate(args.fakemig, args.appmig))
	else:
		nbl = NetBatLauncherServer()

		uvicorn.run(
			nbl.app,
			host=os.getenv("NBL_SERV_ADDR", "0.0.0.0"),
			port=int(os.getenv("NBL_SERV_PORT", "5000")),
			proxy_headers=True,
			forwarded_allow_ips="*",
		)