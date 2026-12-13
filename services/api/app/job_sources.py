from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
import re
from urllib.parse import quote


class JobSourceError(RuntimeError):
    def __init__(self, code: str, status_code: int = 502):
        self.code = code
        self.status_code = status_code
        super().__init__(code)


def _provider_http_error(response) -> JobSourceError:
    if response.status_code == 429:
        return JobSourceError("provider_rate_limited", 429)
    if response.status_code == 404:
        return JobSourceError("provider_board_not_found", 404)
    return JobSourceError("provider_http_error", 502)


@dataclass
class Listing:
    external_id: str
    title: str
    company: str
    location: str | None
    url: str | None
    description: str
    workplace_type: str | None = None
    employment_type: str | None = None
    posted_at: datetime | None = None


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip_depth += 1
        elif tag in {"p", "div", "li", "br", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag in {"p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def html_to_text(value: str | None) -> str:
    parser = _TextExtractor()
    # Greenhouse may entity-encode hosted editor content more than once.
    parser.feed(unescape(unescape(value or "")))
    return re.sub(r"[ \t]+", " ", "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())).strip()


def _date(value) -> datetime | None:
    if not value:
        return None
    try:
        if isinstance(value, (int, float)):
            stamp = value / 1000 if value > 10_000_000_000 else value
            return datetime.fromtimestamp(stamp, timezone.utc)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (ValueError, OverflowError, OSError):
        return None


def parse_greenhouse(payload: dict, source) -> list[Listing]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise JobSourceError("provider_response_error")
    jobs = payload["jobs"]
    result = []
    for row in jobs:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        description = html_to_text(row.get("content") if isinstance(row.get("content"), str) else "")
        if description:
            result.append(Listing(external_id=str(row["id"]), title=str(row.get("title") or "Untitled role"),
                company=source.display_name, location=((row.get("location") or {}).get("name") if isinstance(row.get("location") or {}, dict) else None),
                url=row.get("absolute_url"), description=description,
                posted_at=_date(row.get("first_published") or row.get("updated_at"))))
    return result


def parse_lever(payload: list, source) -> list[Listing]:
    if not isinstance(payload, list):
        raise JobSourceError("provider_response_error")
    result = []
    for row in payload:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        categories = row.get("categories") or {}
        if not isinstance(categories, dict):
            raise JobSourceError("provider_response_error")
        plain = row.get("descriptionPlain")
        description = plain if isinstance(plain, str) and plain.strip() else html_to_text(
            row.get("description") if isinstance(row.get("description"), str) else "")
        if not description.strip():
            continue
        primary_location = categories.get("location")
        all_locations = categories.get("allLocations") or []
        if not isinstance(all_locations, list):
            all_locations = []
        location = primary_location if isinstance(primary_location, str) else ", ".join(str(item) for item in all_locations) or None
        result.append(Listing(external_id=str(row["id"]), title=str(row.get("text") or "Untitled role"),
            company=source.display_name, location=location,
            url=row.get("applyUrl") or row.get("hostedUrl"), description=description,
            workplace_type=row.get("workplaceType"), employment_type=categories.get("commitment"),
            posted_at=_date(row.get("createdAt"))))
    return result


class GreenhouseAdapter:
    async def fetch(self, source) -> list[Listing]:
        import httpx

        token = quote(source.board_token, safe="")
        url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True,
                    headers={"User-Agent": "ApplyPilotAI/0.1 published-job-reader"}) as client:
                response = await client.get(url, params={"content": "true"})
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise JobSourceError("provider_timeout", 504) from exc
        except httpx.HTTPStatusError as exc:
            raise _provider_http_error(exc.response) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise JobSourceError("provider_response_error", 502) from exc
        return parse_greenhouse(payload, source)


class LeverAdapter:
    async def fetch(self, source) -> list[Listing]:
        import httpx

        region_host = "api.eu.lever.co" if source.region == "eu" else "api.lever.co"
        site = quote(source.board_token, safe="")
        url = f"https://{region_host}/v0/postings/{site}"
        results: list[Listing] = []
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True,
                    headers={"Accept": "application/json", "User-Agent": "ApplyPilotAI/0.1 published-job-reader"}) as client:
                for page in range(20):
                    response = await client.get(url, params={"mode": "json", "skip": page * 100, "limit": 100})
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, list):
                        raise JobSourceError("provider_response_error")
                    results.extend(parse_lever(payload, source))
                    if len(payload) < 100:
                        break
                else:
                    raise JobSourceError("provider_result_limit", 502)
        except httpx.TimeoutException as exc:
            raise JobSourceError("provider_timeout", 504) from exc
        except httpx.HTTPStatusError as exc:
            raise _provider_http_error(exc.response) from exc
        except ValueError as exc:
            raise JobSourceError("provider_response_error", 502) from exc
        except httpx.HTTPError as exc:
            raise JobSourceError("provider_response_error", 502) from exc
        return results


ADAPTERS = {"greenhouse": GreenhouseAdapter(), "lever": LeverAdapter()}
