from .supervisor import main
import json
print(json.dumps(main(),sort_keys=True,indent=2))
