import os
import datetime
import subprocess
import platform
from typing import Optional
from PIL import Image, ExifTags, UnidentifiedImageError
import constants
import hashlib
import threading
import json

# Кэш для EXIF данных
_exif_cache = {}
_cache_lock = threading.Lock()

def get_creation_date(file_path: str) -> datetime.datetime:
    try:
        if platform.system() == 'Windows':
            return datetime.datetime.fromtimestamp(os.path.getctime(file_path))
        else:
            stat = os.stat(file_path)
            try:
                return datetime.datetime.fromtimestamp(stat.st_birthtime)
            except AttributeError:
                return datetime.datetime.fromtimestamp(stat.st_mtime)
    except Exception as e:
        print(f"Ошибка получения даты создания: {e}")
        return datetime.datetime.now()

def calculate_file_hash(file_path: str, buffer_size: int = 65536) -> str:
    """Вычисляет MD5 хеш файла для проверки целостности"""
    file_hash = hashlib.md5()
    with open(file_path, 'rb') as f:
        while chunk := f.read(buffer_size):
            file_hash.update(chunk)
    return file_hash.hexdigest()

def get_exif_date_via_exiftool(file_path: str) -> Optional[datetime.datetime]:
    try:
        # Получаем все теги за один вызов
        result = subprocess.run(
            ['exiftool', '-json', '-DateTimeOriginal', '-CreateDate', 
             '-ModifyDate', '-FileModifyDate', '-d', '%Y:%m:%d %H:%M:%S', file_path],
            capture_output=True, 
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if platform.system() == 'Windows' else 0
        )
        
        if result.stdout.strip():
            data = json.loads(result.stdout)
            tags = data[0]
            
            for tag in ['DateTimeOriginal', 'CreateDate', 'ModifyDate', 'FileModifyDate']:
                if value := tags.get(tag):
                    return datetime.datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
        return None
    except Exception as e:
        print(f"Ошибка exiftool: {e}")
        return None

def get_exif_date(file_path: str) -> Optional[datetime.datetime]:
    # Проверка кэша
    with _cache_lock:
        if file_path in _exif_cache:
            return _exif_cache[file_path]
    
    try:
        ext = os.path.splitext(file_path)[1].lower()
        result = None
        
        # Для HEIC/HEIF/AVIF всегда используем exiftool
        if ext in ('.heic', '.heif', '.avif'):
            result = get_exif_date_via_exiftool(file_path)
        
        # Для WebP
        elif ext == '.webp':
            try:
                with Image.open(file_path) as img:
                    if hasattr(img, 'info') and 'exif' in img.info:
                        exif_data = img.getexif()
                        if exif_data:
                            datetime_original_id = next(
                                (tag_id for tag_id, tag_name in ExifTags.TAGS.items() 
                                if tag_name == 'DateTimeOriginal'), None
                            )
                            if datetime_original_id:
                                date_str = exif_data.get(datetime_original_id)
                                if date_str:
                                    result = datetime.datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S")
            except (UnidentifiedImageError, Exception):
                result = get_exif_date_via_exiftool(file_path)
        
        # Для обычных изображений и RAW
        elif ext in constants.IMAGE_EXTENSIONS or ext in constants.RAW_EXTENSIONS:
            try:
                with Image.open(file_path) as img:
                    exif_data = img.getexif()
                    if exif_data:
                        datetime_original_id = next(
                            (tag_id for tag_id, tag_name in ExifTags.TAGS.items() 
                            if tag_name == 'DateTimeOriginal'), None
                        )
                        if datetime_original_id:
                            date_str = exif_data.get(datetime_original_id)
                            if date_str:
                                result = datetime.datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S")
            except (UnidentifiedImageError, Exception):
                result = get_exif_date_via_exiftool(file_path)
        
        # Для видео
        elif ext in constants.VIDEO_EXTENSIONS:
            result = get_exif_date_via_exiftool(file_path)
        
        # Кэшируем результат
        with _cache_lock:
            _exif_cache[file_path] = result
        
        return result
    
    except Exception as e:
        print(f"Ошибка получения EXIF: {e}")
        return None

def get_file_date(file_path: str) -> datetime.datetime:
    try:
        exif_date = get_exif_date(file_path)
        if exif_date:
            return exif_date
        
        return get_creation_date(file_path)
    except Exception as e:
        print(f"Критическая ошибка даты файла: {e}")
        return datetime.datetime.now()

def check_exiftool_available() -> bool:
    try:
        subprocess.run(['exiftool', '-ver'], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Предупреждение: exiftool не установлен. Для некоторых форматов файлов может потребоваться exiftool.")
        return False