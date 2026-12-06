# لازم يكون أول سطر يتنفّذ: بيمنع وقوع السيرفر على ويندوز لما torch و numpy يحمّلوا نسختين من libiomp5md.dll
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
