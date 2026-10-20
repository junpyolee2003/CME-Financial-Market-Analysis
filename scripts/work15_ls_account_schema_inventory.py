"""Inspect installed LS overseas futures SDK for next account-read gates, offline only.

Does not load credentials, invoke broker SDK methods, reveal account data or place orders.
"""
from __future__ import annotations
import importlib, json
from pathlib import Path

TRS=("CIDBQ01500","CIDBQ03000","CIDBQ01800","CIDBQ02400")
def inspect_schema(tr, importer=importlib.import_module):
    try:
        module=importer("programgarden_finance.ls.overseas_futureoption.accno."+tr+".blocks")
        input_cls=getattr(module,tr+"InBlock1")
        reply_cls=getattr(module,tr+"Response")
        fields=getattr(input_cls,"model_fields",{})
        classes={n:obj for n,obj in vars(module).items() if n.startswith(tr) and hasattr(obj,"model_fields")}
        model_schema={n:{k:{"required":v.is_required(),"description":(str(v.description)[:120] if v.description else None)} for k,v in cls.model_fields.items()} for n,cls in classes.items()}
        return {"tr":tr,"sdk_available":True,"sdk_model_fields":model_schema,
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
