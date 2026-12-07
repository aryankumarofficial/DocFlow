import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.security import HTTPBasic

from docflow.application.reviews import Reviewer
from docflow.web.uploads import RequestError

LOOPBACK = {"127.0.0.1", "::1"}
LOCAL_HOSTS = LOOPBACK | {"localhost"}
basic = HTTPBasic(realm="DocFlow local review", auto_error=False)


@dataclass(frozen=True)
class LocalReviewerContext:
    reviewer: Reviewer
    password: str | None

    def is_available(self, request: Request) -> bool:
        if not (
            self.password
            and request.client is not None
            and request.client.host in LOOPBACK
            and "forwarded" not in request.headers
            and "x-forwarded-for" not in request.headers
        ):
            return False
        try:
            return request.url.hostname in LOCAL_HOSTS
        except ValueError:
            return False

    async def resolve(self, request: Request) -> Reviewer:
        password = self.password
        if not password or not self.is_available(request):
            raise RequestError(403, "reviewer_unavailable", "Local review is unavailable.")

        try:
            credentials = await basic(request)
        except HTTPException:
            credentials = None
        if (
            credentials is None
            or not secrets.compare_digest(credentials.password.encode(), password.encode())
            or credentials.username != self.reviewer.actor
        ):
            raise RequestError(
                401,
                "reviewer_required",
                "Sign in as the local demo reviewer.",
                headers={"WWW-Authenticate": 'Basic realm="DocFlow local review"'},
            )
        return self.reviewer
