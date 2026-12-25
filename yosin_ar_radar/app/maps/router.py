from fastapi import APIRouter, HTTPException
from app.maps.layer_guard import enforce_layers_on_startup

router = APIRouter(prefix="/api/v1/maps", tags=["maps"])

@router.get("/layers")
def get_layers():
    manifest = enforce_layers_on_startup()
    return {"schema_version": manifest.schema_version, "locked_count": manifest.locked_count,
            "categories": [category.model_dump() for category in manifest.categories],
            "activation_mode": "catalog_only", "note": "مصادر البيانات غير المهيأة لا تُعرض كطبقات حية."}

@router.post("/layers/{layer_key}/toggle")
def toggle_layer(layer_key: str):
    manifest = enforce_layers_on_startup()
    known = {key for category in manifest.categories for key in category.layers}
    if layer_key not in known:
        raise HTTPException(status_code=404, detail="Unknown layer key")
    raise HTTPException(status_code=501, detail="Layer preferences require authenticated user settings; no state is changed in this preview scaffold.")
