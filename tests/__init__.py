from pathlib import Path
import sys

SERVER = Path(__file__).resolve().parents[1] / "plugins" / "agents-usage-statusbar" / "server"
sys.path.insert(0, str(SERVER))
