"""Current collection targets, not a guarantee of upstream availability.

Minute boundary verified on 2026-10-07; keep a conservative rolling window.
Changing this policy never deletes older observations or certifies completeness.
"""
from datetime import date, datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
MINUTE_DAYS = 180
DAILY_YEARS = 3
VERSION = 'daily3y-minute180d-v1'


def local_today():
    return datetime.now(TZ).date()


def start_date(dataset, today=None):
    today = today or local_today()
    if dataset.startswith('minute_'):
        return today - timedelta(days=MINUTE_DAYS)
    try:
        return today.replace(year=today.year-DAILY_YEARS)
    except ValueError:
        return date(today.year-DAILY_YEARS, 2, 28)


def requirements(today=None):
    today = today or local_today()
    return dict(version=VERSION, daily_years=DAILY_YEARS, minute_calendar_days=MINUTE_DAYS,
                daily_start=str(start_date('daily', today)),
                minute_start=str(start_date('minute_1', today)),
                end=str(today-timedelta(days=1)), timezone='Asia/Shanghai',
                older_data_retained=True, completeness_verified=False)


def clip_minute_spec(spec, today=None):
    """Clamp manual retries of old jobs; original specs/evidence stay immutable."""
    if not str(spec.get('dataset','')).startswith('minute_'):
        return spec
    limits = requirements(today)
    start, end = max(spec['start'], limits['minute_start']), min(spec['end'], limits['end'])
    if start > end:
        return None
    return {**spec, 'start': start, 'end': end}
