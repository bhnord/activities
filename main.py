import cloudscraper
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
import threading
import re
import pytz
import urllib.parse
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BASE_URL = "https://www.thebostoncalendar.com"
NUM_DESCRIPTION_SENTENCES = 3
time_format = "%Y-%m-%d %I:%M%p EST"
est = pytz.timezone("US/Eastern")
scraper = cloudscraper.create_scraper()

write_lock = threading.Lock()

# set up by date
today = datetime.today().date()

## setup dict by day
events_by_day = {}
for i in range(7):
    events_by_day[today + timedelta(days=i)] = []


def addEventTimePeriod(start_time, end_time, event_description):
    start_day, end_day = start_time.date(), end_time.date()
    while start_day <= end_day:
        events_by_day[start_day].append(event_description)
        start_day += timedelta(days=1)


def getEventsLists(n: int):
    content = scraper.get(BASE_URL).text
    soup = BeautifulSoup(content, "lxml")
    events = soup.find(id="events")  # ul of events
    n_events = events.find_all(class_="event")[:n]
    event_list_links = []
    for event in n_events:
        link = str(event.find("a").get("href"))
        event_list_links.append(link)
    return event_list_links


def getDescriptionText(soup: BeautifulSoup) -> str:
    text = soup.find(id="event_description")
    return text.get_text(separator="\n", strip=True) if text is not None else ""


def getTimePeriod(soup: BeautifulSoup) -> tuple[datetime, datetime]:
    time_frame = soup.find_all(id="startdate")
    start_time = time_frame[0].get("content")
    end_time = time_frame[1].get("content")

    start_time = est.localize(datetime.strptime(start_time, time_format))
    end_time = est.localize(datetime.strptime(end_time, time_format))

    return (start_time, end_time)


def saveEventPageData(link: str):
    # get soup
    content = scraper.get(link).text
    soup = BeautifulSoup(content, "lxml")
    full_description = getDescriptionText(soup)

    sentences = re.findall(r".*?[.!?]", full_description, re.IGNORECASE)
    firstNSentences = min(len(sentences), NUM_DESCRIPTION_SENTENCES)

    description = (
        " ".join([s.strip() for s in sentences[:firstNSentences]])
        if sentences
        else full_description
    )

    try:
        header = soup.find("h1")
        event_name = header.text.strip() if header else ""
        location_content = soup.find("p", itemprop="location")
        location_search = (
            location_content.find("span", itemprop="name") if location_content else ""
        )
        location = location_search.text.strip() if location_search else ""
        location_url_search = location_content.find("span", itemprop="url")
        url = location_url_search.text.strip() if location_url_search else ""
        if not re.match(r"^https?://.*", url):
            url = "https://" + url
        start_time, end_time = getTimePeriod(soup)
        event = (
            "### "
            + event_name
            + "\n\n"
            + "**"
            + start_time.strftime("%m/%d %I:%M%p")
            + " - "
            + end_time.strftime("%m/%d %I:%M%p")
            + " @ "
            + location
            + "**"
            + "  \n"
            + "*Source: ["
            + urlparse(link).netloc
            + "]("
            + link
            + ")*"
            + "  \n"
            + description
            + "  \n"
            + '<a href="'
            + url
            + '" target="_blank">info link</a>'
            + "  \n"
            + "[google cal]("
            + google_calendar_event_link(
                (start_time, end_time),
                event_name,
                full_description + "\n\nlink: " + url,
                location,
            )
            + ")"
            + "\n\n"
        )
        addEventTimePeriod(start_time, end_time, event)
    except Exception as e:
        raise


def addEventPage(url: str):
    content = scraper.get(url).text

    soup = BeautifulSoup(content, "lxml")

    links = soup.find(id="event_description").find_all("a")
    links = [
        i.get("href")
        for i in links
        if re.search(r".*thebostoncalendar.*", i.get("href"))
    ]
    with ThreadPoolExecutor(max_workers=4) as executor:
        executor.map(saveEventPageData, links)


EST = ZoneInfo("America/New_York")


def google_calendar_event_link(
    event_times: tuple[datetime, datetime], title: str, description: str, location: str
) -> str:
    start, end = event_times

    # Attach EST if datetimes are naive
    if start.tzinfo is None:
        start = start.replace(tzinfo=EST)
    if end.tzinfo is None:
        end = end.replace(tzinfo=EST)

    # Convert to UTC for Google Calendar
    start_utc = start.astimezone(timezone.utc)
    end_utc = end.astimezone(timezone.utc)

    start_str = start_utc.strftime("%Y%m%dT%H%M%SZ")
    end_str = end_utc.strftime("%Y%m%dT%H%M%SZ")

    base_url = "https://calendar.google.com/calendar/render?action=TEMPLATE"

    params = {
        "text": title,
        "dates": f"{start_str}/{end_str}",
        "details": description,
        "location": location,
    }

    return base_url + "&" + urllib.parse.urlencode(params)


if __name__ == "__main__":
    filename = "README"

    event_list_urls = getEventsLists(3)
    for event_url in event_list_urls:
        addEventPage(BASE_URL + event_url)
    with open(filename + ".md", "w") as file:
        for day, events in events_by_day.items():
            file.write("# " + day.strftime("%A, %B %d, %Y") + "\n\n")
            for event in events:
                file.write(event)
