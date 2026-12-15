"""Tiny shared NSE HTTP helper (cookie warm-up + JSON/text getters). Used by tab06, tab07, tab14."""
import time
import requests

B = "https://www.nseindia.com"
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9", "Referer": B + "/"}


def make_session(warm="/market-data/pre-open-market-cm-and-emerge-market"):
    s = requests.Session()
    s.headers.update(HEAD)
    try:
        s.get(B + warm, timeout=25)
    except Exception:
        pass
    return s


def make_json_getter(session=None, tries=2):
    s = session or make_session()

    def get(url):
        for _ in range(tries):
            try:
                r = s.get(url, timeout=25)
                t = r.text.lstrip()
                if r.status_code == 200 and t[:1] in "[{":
                    return r.json()
            except Exception:
                pass
            time.sleep(2)
        return None
    return get


def make_text_getter(session=None):
    s = session or make_session()

    def get(url):
        try:
            r = s.get(url, timeout=40)
            if r.status_code == 200 and r.text.strip() and not r.text.lstrip().startswith("<"):
                return r.text
        except Exception:
            pass
        return None
    return get
