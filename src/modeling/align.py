from __future__ import annotations

import pandas as pd
from .pit import backward_asof_join


def align_release_feature(calendar: pd.DataFrame,releases: pd.DataFrame,*,feature_id: str) -> pd.DataFrame:
    required={"reference_date","available_at","value"}
    if missing:=required-set(releases): raise ValueError(f"release data missing {sorted(missing)}")
    aligned=backward_asof_join(calendar,releases,observation_time="observation_time",available_at="available_at")
    aligned=aligned.rename(columns={"value":feature_id,"reference_date":f"{feature_id}__reference_date","available_at":f"{feature_id}__available_at"})
    return aligned
