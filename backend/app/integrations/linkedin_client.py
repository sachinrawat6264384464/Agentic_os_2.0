"""LinkedIn REST API client for post publishing and authorized post listing."""

from typing import Any

import httpx

from app.config import Settings


def is_linkedin_configured(settings: Settings) -> bool:
    """Return True when LinkedIn access token and author URN are set."""
    return bool(settings.linkedin_access_token.strip() and settings.linkedin_author_urn.strip())


def _linkedin_headers(settings: Settings) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.linkedin_access_token.strip()}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Linkedin-Version": settings.linkedin_api_version.strip() or "202601",
        "Content-Type": "application/json",
    }


async def publish_linkedin_post(settings: Settings, commentary: str) -> dict[str, Any]:
    """Publish an approved text post to LinkedIn /rest/posts."""
    if not is_linkedin_configured(settings):
        raise ValueError("linkedin_credentials_not_configured")

    payload = {
        "author": settings.linkedin_author_urn.strip(),
        "commentary": commentary,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.linkedin.com/rest/posts",
            headers=_linkedin_headers(settings),
            json=payload,
        )
        resp.raise_for_status()
        post_urn = resp.headers.get("x-restli-id", "")
        return {"published": True, "post_urn": post_urn, "author": settings.linkedin_author_urn.strip()}


async def fetch_linkedin_posts(settings: Settings, count: int = 10) -> dict[str, Any]:
    """Fetch authored posts when LinkedIn read permissions allow it."""
    if not is_linkedin_configured(settings):
        return {"configured": False, "posts": [], "note": "LinkedIn credentials not configured."}

    author = settings.linkedin_author_urn.strip()
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(
            "https://api.linkedin.com/rest/posts",
            headers=_linkedin_headers(settings),
            params={"author": author, "q": "author", "count": count},
        )
        if resp.status_code in (401, 403):
            return {
                "configured": True,
                "read_restricted": True,
                "posts": [],
                "note": (
                    f"LinkedIn API returned {resp.status_code}: reading historical posts requires "
                    "Community Management API / r_organization_social scope (personal Share on LinkedIn "
                    "only grants w_member_social write access)."
                ),
            }
        resp.raise_for_status()
        elements = resp.json().get("elements", [])
        return {"configured": True, "read_restricted": False, "posts": elements}
