from fastapi import FastAPI, HTTPException
from app.odoo_client import OdooCrmClient
from app.schemas import CreateDealRequest, CreateDealResponse

app = FastAPI(
    title="Odoo 19 CRM Middleware API",
    version="1.0.0",
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/v1/crm/deals", response_model=CreateDealResponse)
def create_deal(payload: CreateDealRequest):
    try:
        client = OdooCrmClient()
        partner_id, partner_created = client.find_or_create_partner(payload)
        deal_id = client.create_opportunity(payload, partner_id)
        return CreateDealResponse(
            status="success",
            partner_id=partner_id,
            deal_id=deal_id,
            partner_created=partner_created,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Lỗi gọi Odoo API: {exc}") from exc