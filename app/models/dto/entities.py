from typing import Optional
from pydantic import BaseModel, Field, EmailStr

from .base import BaseDTO


class DealDTO(BaseDTO):
    name: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    stage: Optional[str] = None
    status: Optional[str] = None
    contact_id: Optional[int] = None
    company_id: Optional[int] = None
    owner_id: Optional[int] = None


class ContactDTO(BaseDTO):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    owner_id: Optional[int] = None


class CompanyDTO(BaseDTO):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    owner_id: Optional[int] = None


class UserDTO(BaseDTO):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    is_active: bool = True
