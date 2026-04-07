"""
Shared constants for the algo trading platform.

Import from here rather than re-defining in each module.

    from backend.core.constants import IST, IST_PYTZ
"""
from datetime import timezone, timedelta

import pytz

# Fixed-offset IST: use for standard datetime arithmetic and SQLAlchemy queries.
IST: timezone = timezone(timedelta(hours=5, minutes=30))

# pytz-aware IST: required by APScheduler CronTrigger / IntervalTrigger.
IST_PYTZ = pytz.timezone("Asia/Kolkata")
