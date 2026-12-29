"""Essaie le mode en ligne sur cet ordinateur : comptes, quotas, e-mails affichés dans la console. http://localhost:7871"""
import os, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); os.chdir(R)
for k, v in dict(STUDIO_ONLINE="1", STUDIO_DEV="1", STUDIO_URL="http://localhost:7871", STUDIO_MAIL="console", STUDIO_CONTACT="abus@exemple.org", STUDIO_DATA=str(R / "data_essai")).items(): os.environ.setdefault(k, v)
import uvicorn
uvicorn.run("studio.api:app", host="127.0.0.1", port=7871, log_level="warning", server_header=False)
