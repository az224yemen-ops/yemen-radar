from fastapi import APIRouter, HTTPException, Query, Response
import httpx
from app.maps.layer_guard import enforce_layers_on_startup
from app.maps.sources import PROVIDERS, LAYER_BINDINGS, check_all_providers
from app.maps.live_data import fetch_live_layer, fetch_gdelt_news

router = APIRouter(prefix="/api/v1/maps", tags=["maps"])

@router.get("/layers")
def get_layers():
    manifest = enforce_layers_on_startup()
    categories = []
    for category in manifest.categories:
        layers = [{"key": key, **LAYER_BINDINGS[key]} for key in category.layers]
        categories.append({"key": category.key, "name": category.name, "layers": layers})
    return {"schema_version": manifest.schema_version, "locked_count": manifest.locked_count,
            "categories": categories, "activation_mode": "source_registry",
            "note": "فحص الوصول لا يعني اعتماد بيانات الطبقة كحية؛ لا توجد كتابة إلى قاعدة بيانات."}

@router.get("/sources")
def get_sources():
    return {"count":len(PROVIDERS),"providers":PROVIDERS,"layer_bindings":LAYER_BINDINGS,
            "note":"بيانات تعريفية فقط؛ لا يتم الاتصال بالمزودين في هذا المسار."}

@router.get("/sources/check")
async def check_sources():
    results = await check_all_providers()
    return {"checked":len(results),"reachable":sum(1 for item in results if item["reachable"]),
            "live_data_confirmed":0,"results":results,
            "warning":"حالة reachable تثبت استجابة نقطة النهاية فقط، ولا تثبت توافر سجلات جغرافية صالحة أو حداثتها."}

@router.get("/intel/news")
async def get_intel_news(
    scope: str = Query("yemen", pattern="^(yemen|red_sea|middle_east)$"),
    limit: int = Query(30, ge=1, le=75),
):
    try:
        return await fetch_gdelt_news(scope=scope, limit=limit)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"GDELT request failed: {type(exc).__name__}")
    except ValueError:
        raise HTTPException(status_code=502, detail="GDELT returned an invalid or non-JSON response.")

@router.get("/layers/{layer_key}/data")
async def get_layer_data(
    layer_key: str,
    response: Response,
    lat: float = Query(15.0, ge=-90, le=90),
    lon: float = Query(48.0, ge=-180, le=180),
    radius: int = Query(250, ge=10, le=250),
):
    manifest = enforce_layers_on_startup()
    known = {key for category in manifest.categories for key in category.layers}
    if layer_key not in known:
        raise HTTPException(status_code=404, detail="Unknown layer key")
    response.headers["Cache-Control"] = "no-store"
    try:
        return await fetch_live_layer(layer_key, lat=lat, lon=lon, radius=radius)
    except KeyError:
        raise HTTPException(status_code=409, detail="No validated live data adapter is available for this layer.")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Provider request failed: {type(exc).__name__}")
    except (ValueError, TypeError):
        raise HTTPException(status_code=502, detail="Provider returned an invalid or unsupported payload.")

@router.post("/layers/{layer_key}/toggle")
def toggle_layer(layer_key: str):
    manifest = enforce_layers_on_startup()
    known = {key for category in manifest.categories for key in category.layers}
    if layer_key not in known:
        raise HTTPException(status_code=404, detail="Unknown layer key")
    raise HTTPException(status_code=501, detail="Layer preferences require authenticated user settings; no state is changed in this preview scaffold.")
