import os
import requests
from dotenv import load_dotenv

load_dotenv()
HUBSPOT_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN")

HEADERS = {
    "Authorization": f"Bearer {HUBSPOT_TOKEN}",
    "Content-Type": "application/json"
}


def get_or_create_sample_contact():
    search_url = "https://api.hubapi.com/crm/v3/objects/contacts/search"
    res = requests.post(search_url, headers=HEADERS, json={"limit": 1}, timeout=20)
    results = res.json().get("results", [])
    if results:
        return results[0]["id"]

    create_url = "https://api.hubapi.com/crm/v3/objects/contacts"
    payload = {
        "properties": {
            "firstname": "Khach Hang",
            "lastname": "Demo Deal",
            "email": "khachhang.deal@example.com"
        }
    }
    res = requests.post(create_url, headers=HEADERS, json=payload, timeout=20)
    res.raise_for_status()
    return res.json()["id"]


def seed_deals():
    contact_id = get_or_create_sample_contact()
    print(f"Sử dụng Contact ID {contact_id} để gắn Associated Contact cho Deal...")

    # Association Type ID mặc định từ Deal -> Contact trong HubSpot là 3 (HUBSPOT_DEFINED)
    sample_deals = [
        {
            "properties": {
                "dealname": "Gói Giải Pháp CRM Enterprise - TechViet",
                "amount": "15000",
                "pipeline": "default",
                "dealstage": "appointmentscheduled",
                "closedate": "2026-12-25T00:00:00Z"
            },
            "associations": [
                {
                    "to": {"id": contact_id},
                    "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 3}]
                }
            ]
        },
        {
            "properties": {
                "dealname": "Hợp Đồng Bảo Trì Hệ Thống 2027",
                "amount": "4500",
                "pipeline": "default",
                "dealstage": "qualifiedtobuy",
                "closedate": "2026-12-30T00:00:00Z"
            },
            "associations": [
                {
                    "to": {"id": contact_id},
                    "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 3}]
                }
            ]
        },
        {
            "properties": {
                "dealname": "Tư Vấn Triển Khai Cloud",
                "amount": "8200",
                "pipeline": "default",
                "dealstage": "closedwon",
                "closedate": "2026-12-10T00:00:00Z"
            }
        }
    ]

    url = "https://api.hubapi.com/crm/v3/objects/deals/batch/create"
    res = requests.post(url, headers=HEADERS, json={"inputs": sample_deals}, timeout=30)
    print("Status:", res.status_code)
    print("Response:", res.json())


if __name__ == "__main__":
    seed_deals()