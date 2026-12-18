"""Where the tools write reports and experiment records: a clone of the dash-reports repo."""

import os
from pathlib import Path


def reports_dir():
    """DASH_REPORTS_DIR if set, else the dash-reports clone next to this repo. Exits if it is missing."""
    default = Path(__file__).resolve().parents[3] / "dash-reports"
    path = Path(os.environ.get("DASH_REPORTS_DIR") or default).expanduser()
    if not path.is_dir():
        raise SystemExit(
            f"dash-reports not found at {path}. Clone it next to dash-sim2real "
            "(git clone https://github.com/Dash-organisation/dash-reports.git) or set DASH_REPORTS_DIR."
        )
    return path.resolve()
