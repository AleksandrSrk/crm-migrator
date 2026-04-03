from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class BaseDTO(BaseModel):
    id: Optional[int] = Field(None, description="ID сущности в исходной системе")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
