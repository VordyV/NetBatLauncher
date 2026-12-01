from dotenv import load_dotenv
load_dotenv()
from nbl_server import NetBatLauncherServer
import uvicorn
import os


if __name__ == "__main__":
	nbl = NetBatLauncherServer()

	uvicorn.run(
		nbl.app,
		host=os.getenv("NBL_SERV_ADDR", "0.0.0.0"),
		port=int(os.getenv("NBL_SERV_PORT", "5000")),
		proxy_headers=True,
		forwarded_allow_ips="*",
	)