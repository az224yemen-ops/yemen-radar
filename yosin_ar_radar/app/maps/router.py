from fastapi import APIRouter, HTTPException
from app.maps.layer_guard import enforce_layers_on_startup
from app.maps.sources import PROVIDERS, LAYER_BINDINGS, check_all_providers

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

@router.post("/layers/{layer_key}/toggle")
def toggle_layer(layer_key: str):
    manifest = enforce_layers_on_startup()
    known = {key for category in manifest.categories for key in category.layers}
    if layer_key not in known:
        raise HTTPException(status_code=404, detail="Unknown layer key")
    raise HTTPException(status_code=501, detail="Layer preferences require authenticated user settings; no state is changed in this preview scaffold.")
