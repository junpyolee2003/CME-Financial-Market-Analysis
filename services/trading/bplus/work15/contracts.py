"""HTTP contract, independent from ProgramGarden's workflow DSL."""
from typing import Literal,Any,Union,Annotated
from datetime import datetime
from pydantic import BaseModel,ConfigDict,Field

class InferRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    event_id:str=Field(pattern='^[0-9a-f]{64}$')
    execution_permitted:Literal[False]

class JournalRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    inference_id:str=Field(pattern='^[0-9a-f]{64}$')
    execution_permitted:Literal[False]

class BarObservation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['bar']
    contract:str=Field(pattern='^MNQ[HMUZ][0-9]{2}$')
    source:Literal['LS_DEMO']
    start_at:str
    received_at:str
    completed:bool
    actual_contract:bool
    provider_clock_verified:bool
    roll_verified:bool
    open:float=Field(gt=0,allow_inf_nan=False)
    high:float=Field(gt=0,allow_inf_nan=False)
    low:float=Field(gt=0,allow_inf_nan=False)
    close:float=Field(gt=0,allow_inf_nan=False)
    volume:float=Field(ge=0,allow_inf_nan=False)

class MacroObservation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['macro']
    series:str
    source:Literal['ALFRED_VINTAGE']
    vintage_verified:bool
    observation_date:str=Field(pattern='^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    vintage_date:str=Field(pattern='^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    revision:int=Field(default=0,ge=0)
    value:float=Field(allow_inf_nan=False)
    received_at:str
    available_at:str

class NewsObservation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['news']
    channel:str
    message_id:str
    revision:int=Field(default=0,ge=0)
    published_at:str
    received_at:str
    available_at:str
    edited_at:str|None=None
    text:str=Field(default='',max_length=20000)

class ObservationBatch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    observations:list[Annotated[Union[BarObservation,MacroObservation,NewsObservation],Field(discriminator='kind')]]=Field(min_length=1,max_length=1000)
    execution_permitted:Literal[False]

class SafeResponse(BaseModel):
    model_config=ConfigDict(extra='allow')
    schema_version:Literal['work15.http.v1']
    status:str
    generated_at:datetime
    valid_until:datetime
    approved_strategies:Literal[0]
    execution_permitted:Literal[False]
    operational_side:Literal['HOLD']
    operational_quantity:Literal[0]
