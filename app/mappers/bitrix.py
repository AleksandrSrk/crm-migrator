from typing import Dict, Optional

from app.models.dto.entities import (
    DealDTO,
    ContactDTO,
    CompanyDTO,
    UserDTO,
)
from .base import BaseMapper


class BitrixDealMapper(BaseMapper):
    def to_dto(self, data: Dict) -> DealDTO:
        return DealDTO(
            id=int(data["ID"]),
            name=data.get("TITLE"),
            amount=float(data.get("OPPORTUNITY") or 0),
            currency=data.get("CURRENCY_ID"),
            stage=data.get("STAGE_ID"),
            status=data.get("STATUS_ID"),
            contact_id=int(data["CONTACT_ID"]) if data.get("CONTACT_ID") else None,
            company_id=int(data["COMPANY_ID"]) if data.get("COMPANY_ID") else None,
            owner_id=int(data["ASSIGNED_BY_ID"]) if data.get("ASSIGNED_BY_ID") else None,
        )


class BitrixContactMapper(BaseMapper):
    def to_dto(self, data: Dict) -> ContactDTO:
        phone = None
        email = None

        phones = data.get("PHONE", [])
        emails = data.get("EMAIL", [])

        if phones:
            phone = phones[0].get("VALUE")

        if emails:
            email = emails[0].get("VALUE")

        return ContactDTO(
            id=int(data["ID"]),
            first_name=data.get("NAME"),
            last_name=data.get("LAST_NAME"),
            phone=phone,
            email=email,
            owner_id=int(data["ASSIGNED_BY_ID"]) if data.get("ASSIGNED_BY_ID") else None,
        )


class BitrixCompanyMapper(BaseMapper):
    def to_dto(self, data: Dict) -> CompanyDTO:
        phone = None
        email = None

        phones = data.get("PHONE", [])
        emails = data.get("EMAIL", [])

        if phones:
            phone = phones[0].get("VALUE")

        if emails:
            email = emails[0].get("VALUE")

        return CompanyDTO(
            id=int(data["ID"]),
            name=data.get("TITLE"),
            phone=phone,
            email=email,
            owner_id=int(data["ASSIGNED_BY_ID"]) if data.get("ASSIGNED_BY_ID") else None,
        )


class BitrixUserMapper(BaseMapper):
    def to_dto(self, data: Dict) -> UserDTO:
        return UserDTO(
            id=int(data["ID"]),
            first_name=data.get("NAME"),
            last_name=data.get("LAST_NAME"),
            email=data.get("EMAIL"),
            is_active=not data.get("UF_DEACTIVATE", False),
        )
