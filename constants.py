from enum import Enum, auto
from typing import Tuple

class OperationType(Enum):
    COPY = auto()
    MOVE = auto()

# Замена frozenset на tuple для экономии памяти
IMAGE_EXTENSIONS: Tuple[str, ...] = (
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.heic', '.heif', '.webp', '.avif', '.tif', '.svg'
)
RAW_EXTENSIONS: Tuple[str, ...] = (
    '.cr2', '.nef', '.arw', '.dng', '.raf', '.orf', '.rw2', '.pef', '.srf', '.sr2', '.kdc', 
    '.proraw', '.cinemadng', '.3fr', '.erf', '.mrw', '.nrw', '.srw', '.cr3', '.crw'
)
# Удален .flac из видео-расширений
VIDEO_EXTENSIONS: Tuple[str, ...] = (
    '.mp4', '.mov', '.avi', '.mkv', '.flv', '.wmv', '.m4v', '.mpg', '.mpeg', '.mts', '.m2ts', '.3gp'
)

XMP_EXTENSION = '.xmp'
NETWORK_ERROR_CODES = (53, 59, 64, 121, 1223, 1231, 1236, 1722, 1727)

RUSSIAN_MONTHS = {
    1: "Январь",
    2: "Февраль",
    3: "Март",
    4: "Апрель",
    5: "Май",
    6: "Июнь",
    7: "Июль",
    8: "Август",
    9: "Сентябрь",
    10: "Октябрь",
    11: "Ноябрь",
    12: "Декабрь"
}

MAX_BUFFER_SIZE = 1024 * 1024 * 64
MIN_BUFFER_SIZE = 1024 * 1024
VIDEO_SIZE_THRESHOLD = 1024 * 1024 * 1024
MAX_VIDEO_THREADS = 2

DEFAULT_NAME_TEMPLATE = "{year}{month:02d}{day:02d}_{hour:02d}{minute:02d}{second:02d}_{id}{ext}"

# Объединение всех расширений для быстрой проверки
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS + RAW_EXTENSIONS + VIDEO_EXTENSIONS