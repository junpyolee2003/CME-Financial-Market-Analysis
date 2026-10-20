"""Inspect installed LS overseas futures SDK for next account-read gates, offline only.

Does not load credentials, invoke broker SDK methods, reveal account data or place orders.
"""
from __future__ import annotations
import importlib, json
from pathlib import Path

TRS=("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")

# Discovery hints only: matched fields are NOT attested buying power/margin.
FIELD_HINTS={
    "available_funds":("available", "withdrawable", "orderable", "buyingpower",
                       "ordpsbl", "ordabl", "주문가능", "인출가능", "가용"),
    "margin":("initialmargin", "percontractmargin", "위탁증거금",
              "개시증거금", "계약당증거금"),
}
def discover_sizing_candidates(model_schema):
    """Search SDK field definitions for offline human review; no account reads."""
    found=[]
    for model, fields in model_schema.items():
        for name, definition in fields.items():
            label=name.lower()
            kinds=[kind for kind, words in FIELD_HINTS.items()
                   if any(word in label for word in words)]
            if kinds:
                found.append({"model":model,"field":name,"candidate_kinds":kinds,
                              "description":definition.get("description"),
                              "broker_semantics_verified":False,
                              "currency_verified":False,
                              "usable_for_sizing":False})
    return found
def inspect_schema(tr, importer=importlib.import_module):
    try:
        module=importer("programgarden_finance.ls.overseas_futureoption.accno."+tr+".blocks")
        input_cls=getattr(module,tr+"InBlock1")
        reply_cls=getattr(module,tr+"Response")
        fields=getattr(input_cls,"model_fields",{})
        classes={n:obj for n,obj in vars(module).items() if n.startswith(tr) and hasattr(obj,"model_fields")}
        model_schema={n:{k:{"required":v.is_required(),"description":(str(getattr(v,"description",None))[:120] if getattr(v,"description",None) else None)} for k,v in cls.model_fields.items() if callable(getattr(v,"is_required",None))} for n,cls in classes.items()}
        return {"tr":tr,"sdk_available":True,"sdk_model_fields":model_schema,
                "sizing_field_candidates":discover_sizing_candidates(model_schema),
                "required_input_names":[k for k,v in fields.items() if v.is_required()],
                "optional_input_names":[k for k,v in fields.items() if not v.is_required()],
                "response_field_names":list(getattr(reply_cls,"model_fields",{})),
                "requires_explicit_payload":any(v.is_required() for v in fields.values()),
                "read_performed":False,"permission_verified":False}
    except (ImportError,AttributeError,TypeError,ValueError) as exc:
        return {"tr":tr,"sdk_available":False,"error_class":type(exc).__name__,
                "read_performed":False,"permission_verified":False}
def main():
    data={"status":"OFFLINE_LS_ACCOUNT_SCHEMA_INVENTORY","results":[inspect_schema(t) for t in TRS],
          "historical_observations":{
            "CIDBQ01500":{"http_status":200,"rsp_cd":"00707","block2_rows":0,"classification":"UNVERIFIED"},
            "CIDBQ03000":{"http_status":200,"rsp_cd":"00136","block2_rows":5,"classification":"SDK_TREATS_AS_SUPPORTED_CODE_FINAL_ACCOUNT_ATTESTATION_PENDING"}
          },
          "rules":["DO_NOT_INFER_ZERO_POSITIONS_FROM_EMPTY_BLOCK2_WITH_UNATTESTED_CODE",
                   "DO_NOT_INFER_BROKER_ORDER_PERMISSION_FROM_ACCOUNT_READS",
                   "NO_TR_CAN_BE_CALLED_WITH_GUESSED_REQUIRED_FIELDS"],
          "network_requests":0,"orders_sent":0,"execution_permitted":False}
    print(json.dumps(data,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
