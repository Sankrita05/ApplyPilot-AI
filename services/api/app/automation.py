import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ATS_DOMAINS = {
    "greenhouse": ("greenhouse.io", "grnh.se"),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
    "workday": ("myworkdayjobs.com",),
}


def provider_for_url(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    if not host or host.replace(".", "").isdigit():
        return None
    for provider, roots in ATS_DOMAINS.items():
        if any(host == root or host.endswith("." + root) for root in roots):
            return provider
    return None


def map_candidate_fact(label: str, input_type: str, profile) -> tuple[str | None, str | None]:
    """Map only exact-ish identity fields whose values the candidate marked verified."""
    text = re.sub(r"[_\-]+", " ", f"{label} {input_type}").lower()
    verified = profile.verified_fields or {}
    facts = {"full_name": profile.full_name, "email": profile.email,
             "phone": profile.phone, "location": profile.location}
    if input_type == "email" or re.search(r"\b(e ?mail|email address)\b", text):
        key = "email"
    elif input_type == "tel" or re.search(r"\b(phone|mobile|telephone)\b", text):
        key = "phone"
    elif re.search(r"\b(first|given) name\b", text):
        if not verified.get("full_name") or not profile.full_name:
            return None, None
        return "full_name", profile.full_name.strip().split()[0]
    elif re.search(r"\b(last|family|surname)\b", text) and "name" in text:
        if not verified.get("full_name") or not profile.full_name:
            return None, None
        parts = profile.full_name.strip().split()
        return ("full_name", parts[-1]) if len(parts) > 1 else (None, None)
    elif re.search(r"\b(full|legal|your) name\b|\bname\b", text):
        key = "full_name"
    elif re.search(r"\b(city|location|address|country|state|province)\b", text):
        key = "location"
    else:
        return None, None
    value = facts.get(key)
    if not value or not verified.get(key):
        return None, None
    return key, str(value)


def detect_human_gate(text: str, has_password: bool, frame_urls: list[str]) -> str | None:
    lowered = text.lower()
    if has_password or any(re.search(r"captcha|recaptcha|hcaptcha|challenge-platform", url, re.I) for url in frame_urls):
        return "verification_required"
    if any(word in lowered for word in ("verify you are human", "security challenge", "complete the captcha", "robot check")):
        return "verification_required"
    if any(word in lowered for word in ("multi-factor authentication", "two-factor authentication", "enter your verification code", "one-time password")):
        return "mfa_required"
    if any(word in lowered for word in ("sign in to continue", "log in to continue", "please sign in")):
        return "authentication_required"
    return None


def _fernet():
    from cryptography.fernet import Fernet
    from app.core import settings
    secret = settings.app_secret_key or "development-only-change-this-secret-key-now"
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_state(state: dict) -> bytes:
    return _fernet().encrypt(json.dumps(state, separators=(",", ":")).encode("utf-8"))


def decrypt_state(blob: bytes) -> dict:
    return json.loads(_fernet().decrypt(blob).decode("utf-8"))


async def inspect_and_prepare(url: str, profile, resume_path: Path | None,
                              screenshot_path: Path, encrypted_storage_state: bytes | None = None) -> dict:
    """Fill only verified identity fields. Never locates or activates a submit control."""
    provider = provider_for_url(url)
    if provider is None:
        return {"state": "needs_human", "error_code": "unsupported_application_host", "provider": None,
                "fields": [], "warnings": ["This application URL is outside the supported HTTPS ATS domains."]}
    try:
        from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    except ImportError:
        return {"state": "failed", "error_code": "playwright_unavailable", "provider": provider,
                "final_url": url, "title": "", "fields": [], "warnings": [
                    "Browser automation dependencies are unavailable. No application was submitted."],
                "required_missing": [], "submission_performed": False}

    browser = None
    context = None
    page = None
    result = {"state": "failed", "error_code": "browser_error", "provider": provider,
              "final_url": url, "title": "", "fields": [], "warnings": [], "required_missing": [],
              "submission_performed": False}
    try:
        state = decrypt_state(encrypted_storage_state) if encrypted_storage_state else None
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])
            context_args = {"viewport": {"width": 1440, "height": 1000}, "accept_downloads": False}
            if state:
                context_args["storage_state"] = state
            context = await browser.new_context(**context_args)

            async def restrict_requests(route):
                if provider_for_url(route.request.url) == provider:
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", restrict_requests)
            page = await context.new_page()
            page.set_default_timeout(5000)
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            except PlaywrightTimeout:
                result["warnings"].append("The application page did not finish loading before timeout.")
            final_url = page.url
            result["final_url"] = final_url
            if provider_for_url(final_url) != provider:
                result["state"] = "needs_human"
                result["error_code"] = "unsupported_redirect"
                result["warnings"].append("The application page redirected outside its supported ATS host.")
            else:
                result["title"] = (await page.title())[:250]
                body_text = ""
                try:
                    body_text = (await page.locator("body").inner_text(timeout=3000))[:20000]
                except Exception:
                    pass
                frame_urls = [frame.url for frame in page.frames if frame.url]
                has_password = await page.locator('input[type="password"]').count() > 0
                gate = detect_human_gate(body_text, has_password, frame_urls)
                if gate:
                    result["state"] = "needs_human"
                    result["error_code"] = gate
                    result["warnings"].append("The page needs human assistance; automation stopped without filling fields.")
                else:
                    fields = await page.locator("input,textarea,select").evaluate_all("""elements => elements.map((el, index) => {
                      el.setAttribute('data-applypilot-field', String(index));
                      const explicit = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
                      const wrapping = el.closest('label');
                      const labelled = el.getAttribute('aria-labelledby')?.split(/\\s+/).map(id => document.getElementById(id)?.innerText || '').join(' ');
                      const label = explicit?.innerText || wrapping?.innerText || labelled || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('name') || el.id || '';
                      const style = getComputedStyle(el);
                      const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) && style.visibility !== 'hidden';
                      return {index, label: String(label).trim().slice(0, 300), name: String(el.getAttribute('name') || el.id || '').slice(0, 200), type: (el.getAttribute('type') || el.tagName).toLowerCase(),
                        tag: el.tagName.toLowerCase(), required: !!el.required || el.getAttribute('aria-required') === 'true',
                        disabled: !!el.disabled, visible, options: el.tagName === 'SELECT' ? Array.from(el.options).slice(0, 40).map(o => ({label:o.text.trim().slice(0,150), value:o.value})) : []};
                    })""")
                    if not fields:
                        result["state"] = "needs_human"
                        result["error_code"] = "unsupported_form"
                        result["warnings"].append("No supported form fields were found.")
                    else:
                        result["state"] = "ready_for_review"
                        for field in fields:
                            if not field["visible"] or field["disabled"] or field["type"] in {"hidden", "submit", "button", "reset"}:
                                continue
                            label = field["label"]
                            locator = page.locator(f'[data-applypilot-field="{field["index"]}"]')
                            if field["type"] == "file":
                                if resume_path and re.search(r"resume|cv", label, re.I):
                                    await locator.set_input_files(str(resume_path))
                                    result["fields"].append({"label": label, "type": field["type"], "mapped_to": "tailored_resume", "filled": True, "required": field["required"], "candidate_value": resume_path.name})
                                elif field["required"]:
                                    result["required_missing"].append(label or "file upload")
                                    result["state"] = "needs_human"
                                    result["error_code"] = "required_upload_unmapped"
                                    break
                                continue
                            if field["type"] in {"checkbox", "radio"}:
                                if field["required"]:
                                    result["required_missing"].append(label or "required choice")
                                    result["state"] = "needs_human"
                                    result["error_code"] = "required_choice_unmapped"
                                    break
                                continue
                            mapped, value = map_candidate_fact(f"{label} {field.get('name', '')}", field["type"], profile)
                            if mapped and field["type"] == "select":
                                options = field["options"]
                                match = next((o for o in options if o["label"].casefold() == value.casefold()), None)
                                if match:
                                    await locator.select_option(value=match["value"])
                                else:
                                    mapped = None
                            elif mapped and field["type"] in {"text", "email", "tel", "textarea", "input"}:
                                await locator.fill(value)
                            else:
                                mapped = None
                            result["fields"].append({"label": label, "type": field["type"], "mapped_to": mapped,
                                "filled": bool(mapped), "required": field["required"],
                                "candidate_value": value if mapped else None})
                            if not mapped and field["required"]:
                                result["required_missing"].append(label or "required field")
                                result["state"] = "needs_human"
                                result["error_code"] = "required_field_unmapped"
                                break
                        if result["required_missing"]:
                            result["warnings"].append("Required or ambiguous fields remain; automation stopped for human assistance.")
                        result["submission_performed"] = False
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                await page.screenshot(path=str(screenshot_path), full_page=True, timeout=5000)
                result["screenshot_captured"] = True
            except Exception:
                result["screenshot_captured"] = False
                result["warnings"].append("Screenshot capture failed.")
            if context:
                result["encrypted_storage_state"] = encrypt_state(await context.storage_state())
    except Exception:
        result["state"] = "failed"
        result["error_code"] = result.get("error_code") or "browser_error"
        result["warnings"].append("Browser preparation failed. No application was submitted.")
    finally:
        if browser:
            await browser.close()
    return result
