"""
Configuration for website URLs and field mappings.
"""

# Website URLs
SITES = {
    # Taiwan medical/biotech societies
    "tmhima": {
        "name": "TMHIMA",
        "url": "https://www.tmhima.org.tw/publicUI/D/D102.aspx",
        "enabled": True,
    },
    "tche": {
        "name": "TCHE",
        "url": "https://www.tche.org.tw/newUI/D1/D10001.aspx",
        "enabled": True,
    },
    "taiwanbio": {
        "name": "Taiwan BIO",
        "url": "https://taiwanbio.org.tw/zhtw/news/list",
        "enabled": True,
    },
    "dcb": {
        "name": "DCB",
        "url": "https://www.dcb.org.tw/post_categories/2",
        "enabled": True,
    },
    "trpma": {
        "name": "TRPMA",
        "url": "https://trpma.org.tw/cmn/events",
        "enabled": True,
    },
    "ibmi": {
        "name": "IBMI",
        "url": "https://ibmi.taiwan-healthcare.org/",
        "enabled": False,  # Currently inaccessible, disabled
    },
    "bmes": {
        "name": "BMES",
        "url": "https://www.bmes.org.tw/seminar.php",
        "enabled": True,
    },
    # International pharmaceutical societies
    "dia_global": {
        "name": "DIA Global",
        "url": "https://www.diaglobal.org/en/general/global-events",
        "enabled": True,
        "priority": 1,
    },
    "phrma": {
        "name": "PhRMA",
        "url": "https://phrma.org/events?page=1",
        "enabled": True,
        "priority": 2,
    },
    "ispe": {
        "name": "ISPE",
        "url": "https://ispe.org/",
        "enabled": True,
        "priority": 3,
    },
    "dia_webinar": {
        "name": "DIA Webinar",
        "url": "https://www.diaglobal.org/en/course-listing/webinar/listing",
        "enabled": True,
        "priority": 4,
    },
    "ifpma": {
        "name": "IFPMA",
        "url": "https://www.ifpma.org/past-events/",
        "enabled": False,  # Only past events, low priority
        "priority": 5,
    },
}

# Google Sheets configuration
SHEET_HEADERS = ["活動名稱", "活動日期", "活動地點", "報名連結", "來源網站"]

# Request settings
REQUEST_TIMEOUT = 15
REQUEST_DELAY = 1  # seconds between requests
MAX_RETRIES = 3