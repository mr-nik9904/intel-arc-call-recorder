"""Call Recorder: локальная запись созвонов с расшифровкой на Intel Arc."""
from __future__ import annotations

import os

# OpenBLAS по умолчанию резервирует сотни МБ private commit под пул потоков ещё при импорте numpy.
# В основном процессе тяжёлый BLAS не нужен; ASR работает в отдельном процессе.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
