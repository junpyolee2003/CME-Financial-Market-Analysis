"""P2 broker adapter contract inventory: official SDK order schema, NO order calls.

Only introspects the installed programgarden_finance models. This is needed
before mapping broker wire fields; field names are not authorization to submit.
"""
from __future__ import annotations
import importlib,json
TRS=("CIDBT00100","CIDBT00900","CIDBT01000")
def contract_for(tr,importer=importlib.import_module):
    if tr not in TRS:raise ValueError("ORDER_TR_NOT_ALLOWLISTED")
    try:
        module=None
        for namespace in ("order","ord","trade","accno"):
            try:
                module=importer(f"programgarden_finance.ls.overseas_futureoption.{namespace}.{tr}.blocks")
                break
            except ImportError:
                continue
        if module is None:
            raise ImportError("ORDER_MODEL_NAMESPACE_NOT_FOUND")
        classes={n:obj for n,obj in vars(module).items()
                 if n.startswith(tr) and hasattr(obj,"model_fields")}
        return {"tr":tr,"available":bool(classes),
                "models":{n:{"required":[k for k,v in obj.model_fields.items() if v.is_required()],
                    "fields":list(obj.model_fields)} for n,obj in classes.items()},
                "order_calls":0}
    except (ImportError,AttributeError,TypeError,ValueError) as e:
        return {"tr":tr,"available":False,"error_class":type(e).__name__,"order_calls":0}
def main():
    print(json.dumps({"status":"ORDER_SCHEMA_OFFLINE_ONLY",
      "results":[contract_for(t) for t in TRS],
      "execution_permitted":False,"orders_sent":0},indent=2))
if __name__=="__main__":main()
