from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import Integer

from app.models.db.base import Base


class RawCompany(Base):
    __tablename__ = "raw_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    bitrix_id: Mapped[int] = mapped_column(Integer, index=True)
    data: Mapped[dict] = mapped_column(JSONB)