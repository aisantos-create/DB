"""Open the local app after its server starts."""
import time
import webbrowser
from urllib.request import urlopen

for _ in range(30):
    try:
        with urlopen("http://127.0.0.1:8000/api/health", timeout=1):
            webbrowser.open("http://127.0.0.1:8000")
            break
    except OSError:
        time.sleep(.5)
