# @file conftest.py
# @brief Make the wittypi package importable when running pytest from Python/.
# @author Jerome Briot
# @date 11/12/2026
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
