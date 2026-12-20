from typing import Optional
from pydantic import BaseModel, Field, model_validator


class CreateDealRequest(BaseModel):
    deal_name: str = Field(..., min_length=1, description="Tên deal / cơ hội bán hàng")
    firstname: Optional[str] = ""
    lastname: Optional[str] = ""
    phone: Optional[str] = ""
    email: Optional[str] = ""
    source: Optional[str] = ""
    event: Optional[str] = ""
    note: Optional[str] = ""

    @model_validator(mode="after")
    def check_contact_info(self) -> "CreateDealRequest":
        email = (self.email or "").strip()
        phone = (self.phone or "").strip()
        if not email and not phone:
            raise ValueError("Cần cung cấp ít nhất email hoặc phone")
        return self


class CreateDealResponse(BaseModel):
    status: str
    partner_id: int
    deal_id: int
    partner_created: bool