from fastapi import APIRouter

from app.core.http_client import BaseHTTPClient

router = APIRouter(prefix="/test", tags=["test"])


@router.get("/http")
async def test_http():
    client = BaseHTTPClient("https://httpbin.org")
    response = await client.request("GET", "/get")
    await client.close()
    return response
