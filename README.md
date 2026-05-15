# NodeBlk Off Grid Hub Backend

Flask + SQLite backend for Raspberry Pi 4B disaster recovery dashboard.

## Updates included
- World Clock at the top on mobile and desktop
- Local access point connection instructions
- Protected hub IP reveal with password
- Guide image placeholders and optional image uploads
- PDF uploads for guides
- Entertainment / Kodi guide
- Books, Documentaries, Movies, and Offline Maps library sections
- RoboTechi branding SVG included

## Install
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open:
```txt
http://127.0.0.1:5000
```

## Protected IP password
Default password:
```txt
nodeblk
```

Change it before field use:
```bash
export NODEBLK_IP_PASSWORD='your-strong-password'
python app.py
```

## Local access point plan
When your Pi hotspot is configured, users join the Wi-Fi network such as `NODEBLK-HUB` and open:
```txt
http://192.168.4.1:5000
```

## Library folders
Use these folders for offline resources:
```txt
library/books
library/documentaries
library/movies
library/maps
library/pdfs
library/checklists
```

Kodi can point to `library/movies` and `library/documentaries` for local media playback.
