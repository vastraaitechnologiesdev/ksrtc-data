import json
import os
import time
from datetime import datetime, timedelta
import requests

GET_CITIES_URL = "https://assets.onlineksrtcswift.com/api/resource/getCities"
SEARCH_ROUTES_URL = "https://assets.onlineksrtcswift.com/api/resource/searchRoutesV4"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://onlineksrtcswift.com/"
}

TOMORROW = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

# കേരളത്തിലെ 14 ജില്ലകളിലെയും പ്രധാന ഹബ്ബുകൾ
TARGET_HUBS = [
    "Trivandrum", "Neyyattinkara", "Attingal", "Kollam", "Kottarakkara", "Punalur",
    "Pathanamthitta", "Adoor", "Thiruvalla", "Alappuzha", "Kayamkulam", "Chengannur",
    "Cherthala", "Kottayam", "Changanassery", "Pala", "Erattupetta", "Thodupuzha",
    "Munnar", "Kumily", "Ernakulam", "Aluva", "Muvattupuzha", "Perumbavoor",
    "Thrissur", "Chalakudy", "Guruvayoor", "Palakkad", "Ottapalam", "Mannarkkad",
    "Malappuram", "Perinthalmanna", "Tirur", "Nilambur", "Kozhikode", "Vatakara",
    "Kalpetta", "Sulthan Bathery", "Mananthavady", "Kannur", "Thalassery",
    "Payyanur", "Kasaragod", "Kanhangad"
]

def extract_city_list(raw_data):
    """getCities റെസ്പോൺസ് dict ആയാലും list ആയാലും സിറ്റികളുടെ ലിസ്റ്റ് വേർതിരിച്ചെടുക്കുന്നു"""
    if isinstance(raw_data, list):
        return raw_data
    if isinstance(raw_data, dict):
        for key in ["data", "cities", "Cities", "result", "list", "items"]:
            if isinstance(raw_data.get(key), list):
                return raw_data[key]
        # ഏതെങ്കിലും ഒരു key-യുടെ value list ആണെങ്കിൽ അത് എടുക്കുക
        for val in raw_data.values():
            if isinstance(val, list) and len(val) > 0 and isinstance(val[0], dict):
                return val
        # {'10684': {'Name': '8th Mile', 'ToCities': {...}}, ...} ഫോർമാറ്റ് ആണെങ്കിൽ
        cities = []
        for city_id, info in raw_data.items():
            if isinstance(info, dict) and any(k in info for k in ("Name", "name", "CityName", "cityName")):
                cities.append({"CityID": str(city_id), **info})
        if cities:
            return cities
    return []

def get_all_cities():
    resp = requests.get(GET_CITIES_URL, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    raw = resp.json()
    return extract_city_list(raw), raw

def main():
    print("1. KSRTC Cities ലിസ്റ്റ് ഡൗൺലോഡ് ചെയ്യുന്നു...")
    cities_list, raw_response = get_all_cities()

    if not cities_list:
        print("[!] Cities ലിസ്റ്റ് വേർതിരിച്ചെടുക്കാൻ കഴിഞ്ഞില്ല. Raw response സാമ്പിൾ:")
        print(str(raw_response)[:500])
        return

    print(f"ആകെ ലഭിച്ച സിറ്റികൾ/സ്റ്റോപ്പുകൾ: {len(cities_list)}")

    # getCities-ൽ നിന്ന് നമ്മുടെ പ്രധാന ഹബ്ബുകളുടെ ID കണ്ടുപിടിക്കുന്നു
    hub_list = []
    for c in cities_list:
        if not isinstance(c, dict):
            continue
        name = str(c.get("CityName") or c.get("cityName") or c.get("name") or c.get("Name") or "")
        cid = c.get("CityID") or c.get("cityId") or c.get("id") or c.get("ID")
        if cid and any(h.lower() in name.lower() for h in TARGET_HUBS):
            to_cities = c.get("ToCities")
            to_city_ids = set(str(k) for k in to_cities.keys()) if isinstance(to_cities, dict) else set()
            hub_list.append({"id": str(cid), "name": name, "toCities": to_city_ids})

    print(f"കണ്ടെത്തിയ പ്രധാന ഹബ്ബുകൾ: {len(hub_list)}")

    all_buses = {}  # TripCode വെച്ച് ഡ്യൂപ്ലിക്കേറ്റ് ഒഴിവാക്കാൻ
    next_version = "1.0"
    output_file = "all_kerala_ksrtc.json"

    if os.path.exists(output_file):
        try:
            with open(output_file, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
            old_version = str(existing_data.get("version", "1.0"))
            parts = old_version.split(".")
            if len(parts) >= 2 and parts[-1].isdigit():
                parts[-1] = str(int(parts[-1]) + 1)
                next_version = ".".join(parts)
            else:
                next_version = "1.1"

            for bus in existing_data.get("buses", []):
                code = bus.get("tripCode")
                if code:
                    bus["status"] = "CANCELLED"
                    all_buses[code] = bus
            print(f"പഴയ ഡാറ്റ ലോഡ് ചെയ്തു ({len(all_buses)} ബസുകൾ). പുതിയ പതിപ്പ്: {next_version}")
        except Exception as e:
            print(f"[!] പഴയ JSON വായിക്കുന്നതിൽ പിശക്: {e}")

    seen_today = set()

    # ഓരോ ഹബ്ബിൽ നിന്നും മറ്റ് പ്രധാന ഹബ്ബുകളിലേക്കുള്ള ബസുകൾ ശേഖരിക്കുന്നു
    for i in range(len(hub_list)):
        for j in range(len(hub_list)):
            if i == j:
                continue
            src = hub_list[i]
            dst = hub_list[j]
            if src["toCities"] and dst["id"] not in src["toCities"]:
                continue

            params = {
                "fromCityID": src["id"],
                "toCityID": dst["id"],
                "fromCityName": src["name"],
                "toCityName": dst["name"],
                "journeyDate": TOMORROW,
                "mode": "oneway"
            }

            try:
                r = requests.get(SEARCH_ROUTES_URL, params=params, headers=HEADERS, timeout=15)
                if r.status_code == 200:
                    trips_raw = r.json()
                    trips = trips_raw if isinstance(trips_raw, list) else extract_city_list(trips_raw)
                    for t in trips:
                        if not isinstance(t, dict):
                            continue
                        code = t.get("TripCode")
                        if not code:
                            continue

                        if code not in seen_today:
                            seen_today.add(code)
                            all_buses[code] = {
                                "tripCode": code,
                                "routeName": t.get("RouteName", ""),
                                "depot": str(t.get("CompanyName", "")).title(),
                                "serviceType": t.get("ServiceType", ""),
                                "arrangement": t.get("Arrangement", ""),
                                "hasAC": t.get("HasAC", 0) == 1,
                                "days": "SMTWTFS",
                                "status": "ACTIVE",
                                "segments": []
                            }

                        all_buses[code]["segments"].append({
                            "fromId": src["id"],
                            "from": src["name"],
                            "toId": dst["id"],
                            "to": dst["name"],
                            "departure": str(t.get("DepartureTime", ""))[11:16],
                            "arrival": str(t.get("ArrivalTime", ""))[11:16],
                            "fare": t.get("Fare", 0)
                        })
                    if trips:
                        print(f"[OK] {src['name']} -> {dst['name']} | ആകെ ബസുകൾ: {len(all_buses)}")
            except Exception as e:
                print(f"[Err] {src['name']} -> {dst['name']}: {e}")

            time.sleep(0.8)  # സെർവർ ബ്ലോക്ക് ആകാതിരിക്കാൻ

    output = {
        "version": next_version,
        "lastUpdated": datetime.now().strftime("%Y-%m-%d"),
        "totalCities": len(cities_list),
        "totalBuses": len(all_buses),
        "cities": cities_list,
        "buses": list(all_buses.values())
    }

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n✅ പൂർത്തിയായി! ആകെ {len(all_buses)} ബസുകൾ 'all_kerala_ksrtc.json'-ൽ സേവ് ചെയ്തു.")

if __name__ == "__main__":
    main()