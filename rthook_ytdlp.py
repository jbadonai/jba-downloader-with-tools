
import sys
from pathlib import Path
_upd = Path.home() / '.jba_downloader' / 'yt_dlp_pkg'
if _upd.is_dir():
    udir = str(_upd)
    if udir not in sys.path:
        sys.path.insert(0, udir)
