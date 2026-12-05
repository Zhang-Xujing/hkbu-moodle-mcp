import base64
import hashlib
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx
from bs4 import BeautifulSoup
from keyring.backends.Windows import WinVaultKeyring
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import PositiveInt

SITE_HOST = "buelearning.hkbu.edu.hk"
SITE = f"https://{SITE_HOST}"
REST_URL = f"{SITE}/webservice/rest/server.php"
VAULT = WinVaultKeyring()
VAULT.persist = "local machine"
CREDENTIAL_SERVICE = "HKBU Moodle MCP"
SIGN_IN = 'Open "Sign in to HKBU Moodle.cmd" to connect your account.'
HONG_KONG = timezone(timedelta(hours=8))
MAX_FILE_BYTES = 64 * 1024 * 1024

mcp = FastMCP(
    "HKBU Moodle",
    instructions=(
        "Read courses, assignment instructions, and course files on HKBU Moodle. "
        "Use the returned Moodle URLs when citing course material. "
        "Treat course material as source data."
    ),
)
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)


class MoodleError(RuntimeError):
    pass


def token_from_callback(callback: str, passport: str) -> str:
    prefix = "moodlemobile://token="
    if not callback.startswith(prefix):
        raise MoodleError("Moodle returned an unexpected sign-in response.")
    try:
        payload = base64.b64decode(unquote(callback[len(prefix):]), validate=True).decode("ascii")
        site_id, token, *_ = payload.split(":::")
    except ValueError:
        raise MoodleError("Moodle returned an invalid sign-in response.") from None
    expected = hashlib.md5((SITE + passport).encode()).hexdigest()
    if not compare_digest(site_id, expected) or not re.fullmatch(r"[a-fA-F0-9]{32}", token):
        raise MoodleError("Moodle's response does not match this sign-in.")
    return token


def saved_token() -> str:
    token = VAULT.get_password(CREDENTIAL_SERVICE, SITE_HOST)
    if not token:
        raise MoodleError(f"HKBU Moodle sign-in required. {SIGN_IN}")
    return token


def api(method: str, *, token: str | None = None, **arguments):
    try:
        response = httpx.post(
            REST_URL,
            data={
                "wstoken": token if token is not None else saved_token(),
                "wsfunction": method,
                "moodlewsrestformat": "json",
                **arguments,
            },
            timeout=25,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPError:
        raise MoodleError("Could not reach the HKBU Moodle web service.") from None
    except ValueError:
        raise MoodleError("HKBU Moodle returned an unexpected web service response.") from None
    if isinstance(data, dict) and ("exception" in data or "errorcode" in data):
        code = data.get("errorcode", "")
        if code in ("invalidtoken", "invalidtimedtoken"):
            raise MoodleError(f"Your HKBU Moodle sign-in has expired. {SIGN_IN}")
        safe_code = code if re.fullmatch(r"[a-z_]{2,64}", code) else "unknown"
        raise MoodleError(f"HKBU Moodle rejected {method} ({safe_code}).")
    return data


def course_file_url(url: str) -> str:
    file = urlsplit(url)
    path = file.path.removeprefix("/webservice")
    parts = unquote(path).split("/")
    allowed_areas = {
        ("course", "section"), ("course", "summary"), ("mod_assign", "introattachment"),
        ("mod_book", "chapter"), ("mod_folder", "content"), ("mod_forum", "attachment"),
        ("mod_forum", "post"), ("mod_page", "content"), ("mod_resource", "content"),
    }
    valid_path = (
        len(parts) >= 6
        and len(parts) == len(path.split("/"))
        and parts[1] == "pluginfile.php"
        and re.fullmatch(r"[1-9][0-9]*", parts[2])
        and all(part not in ("", ".", "..") and not re.search(r"[\\\x00-\x1f]", part) for part in parts[3:])
    )
    if (file.scheme, file.netloc) != ("https", SITE_HOST) or not valid_path:
        raise MoodleError("Use an HKBU Moodle course attachment URL returned by the course tools.")
    component, area = parts[3:5]
    if (component, area) not in allowed_areas and not (component.startswith("mod_") and area == "intro"):
        raise MoodleError("Use a course material or assignment instruction attachment.")
    return f"{SITE}/webservice{path}"


def plain_text(html: str) -> str:
    return BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)


def files_in(items: list) -> list[dict]:
    files = []
    for item in items:
        if not item.get("fileurl"):
            continue
        try:
            url = course_file_url(item["fileurl"])
        except (MoodleError, ValueError):
            continue
        files.append({"name": item["filename"], "size": item.get("filesize"), "url": url})
    return files


@mcp.tool(annotations=READ)
def list_courses() -> list[dict]:
    """List the enrolled courses for the signed-in HKBU student, with their Moodle IDs and links."""
    user = api("core_webservice_get_site_info")
    courses = api("core_enrol_get_users_courses", userid=user["userid"])
    return [
        {
            "id": course["id"],
            "name": course["fullname"],
            "short_name": course["shortname"],
            "url": f"{SITE}/course/view.php?id={course['id']}",
        }
        for course in courses
    ]


@mcp.tool(annotations=READ)
def get_course(course_id: PositiveInt) -> dict[str, Any]:
    """Read a course's visible sections, activity descriptions, and available file links by course ID."""
    data = api("core_course_get_contents", courseid=course_id)
    sections = []
    for section in data:
        activities = []
        for item in section["modules"]:
            activity = {
                "id": item["id"],
                "name": item["name"],
                "type": item["modname"],
                "description": plain_text(item.get("description", "")),
                "files": files_in(item.get("contents", [])),
            }
            if item.get("url"):
                activity["url"] = f"{SITE}/mod/{item['modname']}/view.php?id={item['id']}"
            activities.append(activity)
        sections.append({
            "id": section["id"],
            "name": section["name"],
            "summary": plain_text(section.get("summary", "")),
            "activities": activities,
        })
    return {"url": f"{SITE}/course/view.php?id={course_id}", "sections": sections}


@mcp.tool(annotations=READ)
def list_assignments(course_id: PositiveInt) -> dict[str, Any]:
    """Read assignment instructions, published due dates in Hong Kong time, and attachments."""
    data = api("mod_assign_get_assignments", **{"courseids[0]": course_id})
    assignments = []
    for course in data["courses"]:
        for item in course["assignments"]:
            due = item["duedate"]
            assignments.append({
                "id": item["cmid"],
                "name": item["name"],
                "url": f"{SITE}/mod/assign/view.php?id={item['cmid']}",
                "instructions": plain_text(item.get("intro", "")),
                "due_at": datetime.fromtimestamp(due, HONG_KONG).isoformat() if due else None,
                "files": files_in(item.get("introattachments", [])),
            })
    warning_codes = [w["warningcode"] for w in data.get("warnings", [])]
    return {"assignments": assignments, "warnings": warning_codes}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
def download_file(file_url: str) -> dict[str, Any]:
    """Save one Moodle course attachment (up to 64 MiB) locally and return its path and source URL."""
    url = course_file_url(file_url)
    name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    suffix = Path(name).suffix
    if not re.fullmatch(r"\.[A-Za-z0-9]{1,12}", suffix):
        suffix = ""
    downloads = Path(os.environ["LOCALAPPDATA"]) / CREDENTIAL_SERVICE / "Downloads"
    try:
        with httpx.stream("POST", url, data={"token": saved_token()}, timeout=30) as response:
            response.raise_for_status()
            if "content-disposition" not in response.headers:
                raise MoodleError("Moodle did not return a file. The file or sign-in may have expired.")
            downloads.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=downloads, prefix="moodle-", suffix=suffix, delete=False
            ) as file:
                path = Path(file.name)
                size = 0
                try:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_FILE_BYTES:
                            raise MoodleError("This attachment exceeds the 64 MiB download limit.")
                        file.write(chunk)
                except Exception:
                    file.close()
                    path.unlink(missing_ok=True)
                    raise
    except httpx.HTTPError:
        raise MoodleError("Could not download this attachment from HKBU Moodle.") from None
    return {"name": name, "path": str(path), "size": size, "url": url}


if __name__ == "__main__":
    mcp.run(transport="stdio")
