import argparse
import json
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

THAI_MONTHS = {
    "ม.ค": "01", "ม.ค.": "01",
    "ก.พ": "02", "ก.พ.": "02",
    "มี.ค": "03", "มี.ค.": "03",
    "เม.ย": "04", "เม.ย.": "04",
    "พ.ค": "05", "พ.ค.": "05",
    "มิ.ย": "06", "มิ.ย.": "06",
    "ก.ค": "07", "ก.ค.": "07",
    "ส.ค": "08", "ส.ค.": "08",
    "ก.ย": "09", "ก.ย.": "09",
    "ต.ค": "10", "ต.ค.": "10",
    "พ.ย": "11", "พ.ย.": "11",
    "ธ.ค": "12", "ธ.ค.": "12",
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


def parse_thai_date(text: str) -> str:
    """Convert '29 พ.ย 2569' -> '29/11/2026'."""
    m = re.match(r"^\s*(\d{1,2})\s+([^\s]+)\s+(\d{4})\s*$", text)
    if not m:
        return text.strip()
    day, month_th, year_be = m.groups()
    month = THAI_MONTHS.get(month_th, month_th)
    year_ad = int(year_be) - 543 if int(year_be) > 2400 else int(year_be)
    return f"{int(day):02d}/{month}/{year_ad}"


class FixturesHTMLParser(HTMLParser):
    def __init__(self, referer: str = "https://ballsod789.com", skip_finished: bool = False):
        super().__init__()
        self.referer = referer
        self.skip_finished = skip_finished

        self.groups = []
        self.current_date = ""
        self.current_group = None
        self.pending_league_logo = ""

        # State flags
        self.in_ls_header = False
        self.ls_header_is_date = False
        self.ls_header_buf = []

        self.fixture_depth = 0
        self.current_fixture = None
        self.time_depth = 0
        self.in_fixture_time_b = False
        self.time_buf = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        classes = set(attr_map.get("class", "").split())

        if tag == "img":
            src = attr_map.get("src", "").strip()
            if "ls-league-logo" in classes:
                self.pending_league_logo = src
            elif "ls-team-logo" in classes and self.current_fixture is not None:
                if not self.current_fixture["image"]:
                    self.current_fixture["image"] = src

        elif tag == "b" and "ls-header" in classes:
            self.in_ls_header = True
            self.ls_header_buf = []
            style = attr_map.get("style", "")
            self.ls_header_is_date = "font-size" in style

        elif tag == "div":
            if self.fixture_depth > 0:
                self.fixture_depth += 1
                if "ls-fixture-time" in classes and self.time_depth == 0:
                    self.time_depth = self.fixture_depth
            elif "ls-fixture-item" in classes:
                self.fixture_depth = 1
                self.current_fixture = {
                    "home": attr_map.get("data-home-team", "").strip(),
                    "away": attr_map.get("data-away-team", "").strip(),
                    "time": "",
                    "image": "",
                    "url": "",
                }

        elif tag == "b" and self.time_depth > 0:
            self.in_fixture_time_b = True
            self.time_buf = []

        elif tag == "a" and "ls-tv-btn" in classes and self.current_fixture is not None:
            href = attr_map.get("href", "").strip()
            if href and not self.current_fixture["url"]:
                self.current_fixture["url"] = href

    def handle_data(self, data):
        if self.in_ls_header:
            self.ls_header_buf.append(data)
        elif self.in_fixture_time_b:
            self.time_buf.append(data)

    def handle_endtag(self, tag):
        if tag == "b" and self.in_ls_header:
            text = "".join(self.ls_header_buf).strip()
            self.in_ls_header = False
            if not text:
                return
            if self.ls_header_is_date:
                self.current_date = parse_thai_date(text)
            else:
                group_name = f"{self.current_date} | ⚽ [BALLSOD789] {text}" if self.current_date else f"⚽ [BALLSOD789] {text}"
                self.current_group = {
                    "name": group_name,
                    "league": text,
                    "image": self.pending_league_logo,
                    "stations": [],
                }
                self.groups.append(self.current_group)
                self.pending_league_logo = ""

        elif tag == "b" and self.in_fixture_time_b:
            self.in_fixture_time_b = False
            if self.current_fixture is not None:
                self.current_fixture["time"] = "".join(self.time_buf).strip()

        elif tag == "div" and self.fixture_depth > 0:
            if self.time_depth > 0 and self.fixture_depth == self.time_depth:
                self.time_depth = 0
            self.fixture_depth -= 1
            if self.fixture_depth == 0 and self.current_fixture is not None:
                fx = self.current_fixture
                self.current_fixture = None
                if self.current_group is not None and fx["url"]:
                    if self.skip_finished and fx["time"] == "จบการแข่งขัน":
                        return
                    self.current_group["stations"].append({
                        "name": f"[{fx['time']}] {fx['home']} พบ {fx['away']}",
                        "info": f"⚽ {self.current_group['league']}",
                        "image": fx["image"],
                        "url": fx["url"],
                        "referer": self.referer,
                        "userAgent": USER_AGENT,
                        "isWeb": True,
                    })

    def to_w3u(self, name: str = " Live", author: str = "ใช้แล้วทิ้ง", image: str = "https://ballsod789.com/favicon.ico"):
        clean_groups = [
            {
                "name": g["name"],
                "image": g["image"],
                "stations": g["stations"],
            }
            for g in self.groups
            if g["stations"]
        ]
        return {
            "name": name,
            "author": author,
            "image": image,
            "groups": clean_groups,
        }


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description="Convert livescore HTML into Wiseplay .w3u JSON.")
    ap.add_argument("--input", "-i", help="Path to local HTML file")
    ap.add_argument("--url", "-u", help="URL to fetch HTML from")
    ap.add_argument("--output", "-o", default="playlist.w3u", help="Output .w3u file path")
    ap.add_argument("--skip-finished", action="store_true", help="Exclude finished matches")
    args = ap.parse_args()

    if args.input:
        html_text = Path(args.input).read_text(encoding="utf-8")
    elif args.url:
        html_text = fetch_html(args.url)
    else:
        raise SystemExit("Please specify --input <file.html> or --url <url>")

    parser = FixturesHTMLParser(skip_finished=args.skip_finished)
    parser.feed(html_text)
    data = parser.to_w3u()

    out_path = Path(args.output)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8")
    total_stations = sum(len(g["stations"]) for g in data["groups"])
    print(f"Wrote {out_path} ({len(data['groups'])} groups, {total_stations} stations)")


if __name__ == "__main__":
    main()
