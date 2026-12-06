from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import limit_client_error, verify_origin
from app.schemas.telemetry import ClientErrorEvent

router = APIRouter(prefix="/telemetry", tags=["Telemetry"])


@router.post(
    "/client-errors",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(verify_origin), Depends(limit_client_error)],
)
def report_client_error(payload: ClientErrorEvent, request: Request) -> Response:
    request.state.client_error_kind = payload.kind
    request.state.client_error_area = payload.area
    request.state.client_error_name = payload.name
    return Response(status_code=204)
