"""저장소 루트를 import 경로에 넣는다 (python tests/test_xxx.py 로 직접 돌릴 때도 쓰인다)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
