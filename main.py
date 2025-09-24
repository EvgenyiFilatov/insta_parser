import json
import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from instaloader import Instaloader, Profile, exceptions
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from cashe import CACHE_EXPIRE, REDIS_CLIENT

load_dotenv()

app = FastAPI()

# Логирование настроек
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

loader = Instaloader()

"""
Используйте прокси(добавить в .env данные прокси) или VPN, если
используете прокси то код ниже следует раскомментировать
"""
proxy = os.environ.get('PROXY')

loader.context._session.proxies = {
    "http": proxy,
    "https": proxy,
}

"""
Добавьте в .env свои USER и PASSWD
"""
loader.login(user=os.environ.get('USER'), passwd=os.environ.get('PASSWD'))

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"error": "Превышен лимит запросов. Попробуйте позже."}
    )


@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.info(f"Запрос: {request.method} {request.url}")
    response = await call_next(request)
    logger.info(f"Ответ статус: {response.status_code}")
    return response


@app.get("/instagram/{username}")
@limiter.limit("10/minute")
async def get_instagram_profile(
    username: str,
    request: Request
):
    cache_key = f"instagram_profile:{username}"

    cached_data = REDIS_CLIENT.get(cache_key)
    if cached_data:
        logger.info(f"Данные из кеша для {username}")
        return json.loads(cached_data)

    try:
        profile = Profile.from_username(loader.context, username)
    except exceptions.ProfileNotExistsException:
        raise HTTPException(
            status_code=404,
            detail={"error": "User not found"}
        )
    except exceptions.ConnectionException:
        raise HTTPException(
            status_code=503,
            detail={"error": "Service temporarily unavailable"}
        )

    if profile.is_private and not profile.followed_by_viewer:
        raise HTTPException(
            status_code=403,
            detail={"error": "Profile is private"}
        )

    latest_photos = []
    for post in profile.get_posts():
        latest_photos.append(post.url)
        if len(latest_photos) >= 3:
            break

    result = {
        "username": profile.username,
        "full_name": profile.full_name,
        "bio": profile.biography,
        "profile_pic_url": profile.profile_pic_url,
        "followers": profile.followers,
        "following": profile.followees,
        "posts": profile.mediacount,
        "latest_photos": latest_photos,
    }

    REDIS_CLIENT.setex(cache_key, CACHE_EXPIRE, json.dumps(result))
    logger.info(f"Данные пользователя {username} кэшированы")

    return result
