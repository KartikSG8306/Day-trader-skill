"""Select the paperbot mode from the GitHub event, independent of run time."""

import os

SCHEDULE_MODES = {
    "30 3 * * 1-5": "premarket",
    "10 10 * * 1-5": "eod",
}


def select_mode(event: str, schedule: str, mode: str) -> str:
    if event == "schedule" and schedule in SCHEDULE_MODES:
        return SCHEDULE_MODES[schedule]
    if event == "workflow_dispatch" and mode in ("premarket", "eod"):
        return mode
    raise ValueError(f"Unsupported paperbot event, schedule or mode: {event}, {schedule}, {mode}")


if __name__ == "__main__":
    try:
        print(select_mode(os.environ.get("GITHUB_EVENT_NAME", ""),
                          os.environ.get("SCHEDULE", ""), os.environ.get("MODE", "")))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
