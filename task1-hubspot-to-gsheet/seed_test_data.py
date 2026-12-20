import os
import requests
from dotenv import load_dotenv

load_dotenv()
HUBSPOT_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN")

SAMPLE_CONTACTS = [
    {
        "properties": {
            "firstname": "An",
            "lastname": "Nguyen Van",
            "email": "an.nguyen.test@example.com",
            "phone": "0901234567",
            "mobilephone": "0901234567",
            "company": "Cong Ty Cong Nghe ABC",
            "jobtitle": "Sales Manager",
            "website": "https://abc-tech.vn",
            "country": "Vietnam",
            "lifecyclestage": "lead"
        }
    },
    {
        "properties": {
            "firstname": "Binh",
            "lastname": "Tran Thi",
            "email": "binh.tran.test@example.com",
            # Cố tình thiếu phone và mobilephone để test case thiếu SĐT
            "company": "XYZ Retail",
            "jobtitle": "Marketing Executive",
            "country": "Vietnam",
            "lifecyclestage": "marketingqualifiedlead"
        }
    },
    {
        "properties": {
            "firstname": "Cuong",
            "lastname": "Le Minh",
            # Cố tình thiếu email để test case thiếu Email
            "phone": "0988777666",
            "company": "Minh Cuong Logistics",
            "jobtitle": "Director",
            "country": "Vietnam",
            "lifecyclestage": "opportunity"
        }
    }
]

def seed_contacts():
    url = "https://api.hubapi.com/crm/v3/objects/contacts/batch/create"
    headers = {
        "Authorization": f"Bearer {HUBSPOT_TOKEN}",
        "Content-Type": "application/json"
    }
    res = requests.post(url, headers=headers, json={"inputs": SAMPLE_CONTACTS}, timeout=30)
    print("Status:", res.status_code)
    print("Response:", res.json())

if __name__ == "__main__":
    seed_contacts()