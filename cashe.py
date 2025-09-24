import redis

# Подключение к локальному Redis
REDIS_CLIENT = redis.Redis(
    host='localhost',
    port=6379,
    db=0,
    decode_responses=True
)

CACHE_EXPIRE = 300  # Время жизни кеша в секундах (например, 5 минут)
