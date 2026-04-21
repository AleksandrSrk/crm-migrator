"""
Import all DB models so SQLAlchemy metadata sees them on startup.

Without this, Base.metadata.create_all() may create only a subset of tables.
"""

from app.models.db.amo_company import AmoCompany  # noqa: F401
from app.models.db.amo_contact import AmoContact  # noqa: F401
from app.models.db.amo_task import AmoTask  # noqa: F401
from app.models.db.raw_company import RawCompany  # noqa: F401
from app.models.db.raw_contact import RawContact  # noqa: F401
from app.models.db.raw_task import RawTask  # noqa: F401
from app.models.db.raw_task_comment import RawTaskComment  # noqa: F401
from app.models.db.raw_timeline_comment import RawTimelineComment  # noqa: F401
from app.models.db.widget_comment import WidgetComment  # noqa: F401
from app.models.db.widget_task import WidgetTask  # noqa: F401

