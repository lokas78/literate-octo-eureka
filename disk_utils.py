import os
import shutil
import platform
import random
import time
import constants
import subprocess
import stat

_disk_type_cache = {}

def get_disk_type(path: str) -> str:
    """Определяем тип диска с кэшированием результатов"""
    normalized_path = os.path.abspath(path).lower()
    if normalized_path in _disk_type_cache:
        return _disk_type_cache[normalized_path]
    
    try:
        # Сетевые пути
        if path.startswith('\\\\') or (platform.system() == 'Windows' and path.startswith('//')):
            _disk_type_cache[normalized_path] = "network"
            return "network"
            
        # Для Windows: проверка SSD через WMI
        if platform.system() == 'Windows':
            drive = os.path.splitdrive(normalized_path)[0]
            if not drive:
                _disk_type_cache[normalized_path] = "hdd"
                return "hdd"
            
            import wmi
            c = wmi.WMI()
            for disk in c.Win32_DiskDrive():
                for partition in disk.associators("Win32_DiskDriveToDiskPartition"):
                    for logical_disk in partition.associators("Win32_LogicalDiskToPartition"):
                        if logical_disk.DeviceID.lower() == drive.lower():
                            model = getattr(disk, 'Model', '').upper()
                            media_type = getattr(disk, 'MediaType', '').upper()
                            
                            if "SSD" in model or "SOLID" in model or "SSD" in media_type:
                                _disk_type_cache[normalized_path] = "ssd"
                                return "ssd"
            _disk_type_cache[normalized_path] = "hdd"
            return "hdd"
        
        # Для Linux: правильное определение точки монтирования
        if platform.system() == 'Linux':
            try:
                path = os.path.abspath(path)
                mount_point = path
                while mount_point != '/':
                    if os.path.ismount(mount_point):
                        break
                mount_point = os.path.dirname(mount_point)
        
                st_dev = os.stat(mount_point).st_dev
                # Исправление: используем os.makedev() для получения major/minor
                major = (st_dev >> 8) & 0xff
                minor = st_dev & 0xff
        
                rotational_path = f"/sys/dev/block/{major}:{minor}/queue/rotational"
                if os.path.exists(rotational_path):
                    with open(rotational_path, "r") as f:
                        rotational = f.read().strip()
                        if rotational == '0':
                            _disk_type_cache[normalized_path] = "ssd"
                            return "ssd"
                return "hdd"
            except Exception as e:
                print(f"Предупреждение: Не удалось определить тип диска через sysfs: {e}")
        
        # Для macOS: проверка через diskutil
        if platform.system() == 'Darwin':
            try:
                # Получаем точку монтирования
                mount_point = os.path.splitdrive(normalized_path)[0]
                if not mount_point:
                    raise ValueError("Не удалось определить точку монтирования")
                
                # Запускаем diskutil info
                result = subprocess.run(
                    ['diskutil', 'info', mount_point],
                    capture_output=True,
                    text=True
                )
                output = result.stdout.lower()
                
                # Ищем признаки SSD
                if 'solid state' in output or 'ssd' in output:
                    _disk_type_cache[normalized_path] = "ssd"
                    return "ssd"
                return "hdd"
            except Exception as e:
                print(f"Предупреждение: Не удалось определить тип диска через diskutil: {e}")
        
        # Fallback на HDD
        print("Не удалось определить тип диска, используется значение по умолчанию HDD")
        return "hdd"
    except Exception as e:
        print(f"Ошибка определения типа диска: {e}, используется значение по умолчанию HDD")
        _disk_type_cache[normalized_path] = "hdd"
        return "hdd"

def optimize_for_disk_type(disk_type: str) -> dict:
    if disk_type == "ssd":
        return {
            "max_workers": 8,
            "max_video_workers": 4,
            "buffer_multiplier": 2,
            "max_retries": 3,
            "retry_delay": 2
        }
    elif disk_type == "network":
        return {
            "max_workers": 2,
            "max_video_workers": 1,
            "buffer_multiplier": 0.5,
            "max_retries": 5,
            "retry_delay": 3
        }
    else:  # HDD
        return {
            "max_workers": 4,
            "max_video_workers": 1,
            "buffer_multiplier": 1,
            "max_retries": 3,
            "retry_delay": 2
        }

def check_disk_space(source: str, target: str) -> bool:
    try:
        source_drive = os.path.splitdrive(os.path.abspath(source))[0]
        target_drive = os.path.splitdrive(os.path.abspath(target))[0]
        
        if source_drive.lower() == target_drive.lower():
            return True
        
        total_size = 0
        for root, _, files in os.walk(source):
            for file in files:
                file_path = os.path.join(root, file)
                try:
                    total_size += os.path.getsize(file_path)
                except OSError as e:
                    if getattr(e, 'winerror', None) in constants.NETWORK_ERROR_CODES:
                        print(f"Сетевая ошибка при подсчете размера: {e}")
                        return False
                    continue
        
        target_usage = shutil.disk_usage(os.path.dirname(target))
        free_space = target_usage.free
        
        # Добавляем 10% буфер на случай ошибок расчета
        required_space = total_size * 1.1
        
        if required_space > free_space:
            print(f"Ошибка: Недостаточно места. Требуется: {required_space / (1024**3):.2f} GB, доступно: {free_space / (1024**3):.2f} GB")
            return False
        return True
    except OSError as e:
        if getattr(e, 'winerror', None) in constants.NETWORK_ERROR_CODES:
            print(f"Сетевая ошибка при проверке места: {e}")
        return False

def calculate_optimal_buffer_size(file_size: int, disk_type: str) -> int:
    if disk_type == "ssd":
        if file_size <= 1024 * 1024 * 10:  # < 10 MB
            return 2 * 1024 * 1024
        elif file_size <= 1024 * 1024 * 100:  # < 100 MB
            return 8 * 1024 * 1024
        elif file_size <= 1024 * 1024 * 500:  # < 500 MB
            return 16 * 1024 * 1024
        else:
            return constants.MAX_BUFFER_SIZE
    elif disk_type == "hdd":
        if file_size <= 1024 * 1024 * 10:
            return constants.MIN_BUFFER_SIZE
        elif file_size <= 1024 * 1024 * 100:
            return 4 * 1024 * 1024
        else:
            return 8 * 1024 * 1024
    else:  # network
        if file_size <= 1024 * 1024 * 10:
            return constants.MIN_BUFFER_SIZE
        elif file_size <= 1024 * 1024 * 100:
            return 2 * 1024 * 1024
        else:
            return 4 * 1024 * 1024