from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()


@router.get("/whoami")
async def whoami(request: Request):
    return JSONResponse(
        {
            "ip": request.client.host if request.client else None,
            "mac": getattr(request.state, "mac", None),
            "role": getattr(request.state, "role", "guest"),
        }
    )
