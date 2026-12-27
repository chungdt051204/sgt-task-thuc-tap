import time
import requests

PROPERTIES = [
    "firstname",
    "lastname",
    "phone",
    "mobilephone",
    "email",
    "jobtitle",
    "website",
    "country",
    "lastmodifieddate",
    "hs_object_id",
]


class HubSpotClient:
    def __init__(self, token: str, base_url: str = "https://api.hubapi.com"):
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _post_with_retry(self, url: str, payload: dict, retries: int = 3) -> dict:
        for attempt in range(retries):
            res = requests.post(url, headers=self.headers, json=payload, timeout=30)
            if res.status_code == 429:
                wait = int(res.headers.get("Retry-After", 2 ** attempt))
                time.sleep(wait)
                continue
            res.raise_for_status()
            return res.json()
        raise RuntimeError("HubSpot rate limit exceeded after retries.")

    def fetch_contacts(self, since_ms: int | None = None, limit: int = 100) -> list[dict]:
        url = f"{self.base_url}/crm/v3/objects/contacts/search"
        after = None
        results: list[dict] = []

        while True:
            filters = []
            if since_ms is not None:
                filters.append({
                    "propertyName": "lastmodifieddate",
                    "operator": "GTE",
                    "value": str(since_ms),
                })

            payload = {
                "filterGroups": [{"filters": filters}] if filters else [],
                "properties": PROPERTIES,
                "sorts": [{"propertyName": "lastmodifieddate", "direction": "ASCENDING"}],
                "limit": limit,
            }
            if after:
                payload["after"] = after

            data = self._post_with_retry(url, payload)
            batch = data.get("results", [])
            results.extend(batch)

            paging = data.get("paging", {}).get("next", {})
            after = paging.get("after")
            if not after:
                break

        return results