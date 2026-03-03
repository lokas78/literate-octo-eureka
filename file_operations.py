import os
import shutil
import time
import hashlib
import threading
import constants
import transaction_log
import utils
import exif_utils
import disk_utils
from decorators import retry
from concurrent.futures import ThreadPoolExecutor, as_completed

stats_lock = threading.Lock()
stats = {
    "processed_files": 0,
    "skipped_files": 0,
    "conflict_files": 0,
    "processed_xmp": 0,
    "skipped_xmp": 0
}

def update_stat(key: str, value: int = 1) -> None:
    with stats_lock:
        stats[key] += value

def validate_path(path: str, max_retries: int = 3, delay: float = 2) -> bool:
    for attempt in range(max_retries):
        try:
            abs_path = os.path.abspath(path)
            if not os.path.exists(abs_path):
                print(f"Ошибка: Путь не существует: {abs_path}")
                return False
            if not os.access(abs_path, os.R_OK):
                print(f"Ошибка: Нет прав на чтение: {abs_path}")
                return False
            return True
        except OSError as e:
            winerror = getattr(e, 'winerror', None)
            if attempt < max_retries - 1 and winerror in constants.NETWORK_ERROR_CODES:
                print(f"Сетевая ошибка ({e}), повторная попытка {attempt+1}/{max_retries}...")
                time.sleep(delay)
            else:
                print(f"Ошибка при проверке пути {path}: {e}")
                return False
    return False

@retry(network_retries=3, delay=2)
def smart_copy(src: str, dst: str, disk_type: str, buffer_size: int) -> bool:
    """Атомарное копирование файла с проверкой целостности"""
    tmp_dst = dst + ".tmp"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        
        with open(src, 'rb') as fsrc, open(tmp_dst, 'wb') as fdst:
            shutil.copyfileobj(fsrc, fdst, length=buffer_size)
        
        # Проверка целостности
        if not verify_file_integrity(src, tmp_dst, buffer_size):
            raise OSError("Ошибка проверки целостности после копирования")
        
        shutil.move(tmp_dst, dst)
        return True
    except Exception as e:
        if os.path.exists(tmp_dst):
            try:
                os.remove(tmp_dst)
            except:
                pass
        raise e
    finally:
        if os.path.exists(tmp_dst):
            try:
                os.remove(tmp_dst)
            except:
                pass

@retry(network_retries=3, delay=2)
def robust_move(src: str, dst: str) -> bool:
    """Атомарное перемещение файла с проверкой целостности"""
    tmp_dst = dst + ".tmp"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        
        shutil.move(src, tmp_dst)
        
        # Проверка целостности
        if not verify_file_integrity(src, tmp_dst, 1024*1024):
            raise OSError("Ошибка проверки целостности после перемещения")
        
        shutil.move(tmp_dst, dst)
        return True
    finally:
        if os.path.exists(tmp_dst):
            try:
                os.remove(tmp_dst)
            except:
                pass

def verify_file_integrity(src: str, dst: str, buffer_size: int) -> bool:
    try:
        src_hash = exif_utils.calculate_file_hash(src, buffer_size)
        dst_hash = exif_utils.calculate_file_hash(dst, buffer_size)
        return src_hash == dst_hash
    except Exception as e:
        print(f"Предупреждение: Не удалось проверить целостность файла {dst}: {e}")
        return False

def process_xmp_file(xmp_source: str, main_dest_path: str, operation: constants.OperationType, 
                    target_dir: str, disk_type: str, disk_params: dict, dry_run: bool) -> None:
    try:
        base_name = os.path.splitext(os.path.basename(main_dest_path))[0]
        xmp_dest = os.path.join(os.path.dirname(main_dest_path), base_name + constants.XMP_EXTENSION)
        
        # Упрощенная проверка конфликтов для dry-run
        if not dry_run:
            xmp_counter = 1
            original_xmp_dest = xmp_dest
            while os.path.exists(xmp_dest):
                base, ext = os.path.splitext(original_xmp_dest)
                xmp_dest = f"{base}_{xmp_counter}{ext}"
                xmp_counter += 1
                update_stat("conflict_files")
        
        src_hash = exif_utils.calculate_file_hash(xmp_source) if not dry_run else None
        tx_entry = transaction_log.log_transaction(
            xmp_source, xmp_dest, operation, 
            is_xmp=True, src_hash=src_hash, 
            dry_run=dry_run
        )
        
        if dry_run:
            action = "Будет скопирован" if operation == constants.OperationType.COPY else "Будет перемещен"
            print(f"{action} XMP: {os.path.basename(xmp_source)} -> {os.path.relpath(xmp_dest, target_dir)}")
            update_stat("processed_xmp")
        else:
            buffer_size = disk_utils.calculate_optimal_buffer_size(os.path.getsize(xmp_source), disk_type)
            if operation == constants.OperationType.COPY:
                if smart_copy(xmp_source, xmp_dest, disk_type, buffer_size):
                    print(f"Скопирован XMP: {os.path.basename(xmp_source)} -> {os.path.relpath(xmp_dest, target_dir)}")
                    update_stat("processed_xmp")
                    transaction_log.mark_transaction_completed(tx_entry)
                else:
                    print(f"Ошибка: Не удалось скопировать XMP {xmp_source}")
                    update_stat("skipped_xmp")
            else:  # Move
                try:
                    if robust_move(xmp_source, xmp_dest):
                        print(f"Перемещен XMP: {os.path.basename(xmp_source)} -> {os.path.relpath(xmp_dest, target_dir)}")
                        update_stat("processed_xmp")
                        transaction_log.mark_transaction_completed(tx_entry)
                    else:
                        print(f"Ошибка: Не удалось переместить XMP {xmp_source}")
                        update_stat("skipped_xmp")
                except Exception as e:
                    print(f"Ошибка: Не удалось переместить XMP {xmp_source}: {e}")
                    update_stat("skipped_xmp")
    except Exception as e:
        print(f"Ошибка при обработке XMP файла {xmp_source}: {e}")
        update_stat("skipped_xmp")

def process_file(file_path: str, target_dir: str, operation: constants.OperationType, 
                preserve_structure: bool, disk_type: str, disk_params: dict, 
                dry_run: bool, name_template: str = constants.DEFAULT_NAME_TEMPLATE) -> None:
    if transaction_log.rollback_required:
        update_stat("skipped_files")
        return
    
    try:
        file_date = exif_utils.get_file_date(file_path)
        file_ext = os.path.splitext(file_path)[1].lower()
        
        if preserve_structure:
            year_dir = str(file_date.year)
            month_dir = f"[{file_date.month:02d}] {constants.RUSSIAN_MONTHS.get(file_date.month, 'Неизвестный')}"
            dest_dir = os.path.join(target_dir, year_dir, month_dir)
        else:
            dest_dir = target_dir
            
        if not dry_run:
            try:
                os.makedirs(dest_dir, exist_ok=True)
            except Exception as e:
                print(f"Ошибка создания директории {dest_dir}: {e}")
                update_stat("skipped_files")
                return
        
        # Генерация имени по шаблону
        new_name = name_template.format(
            year=file_date.year,
            month=file_date.month,
            day=file_date.day,
            hour=file_date.hour,
            minute=file_date.minute,
            second=file_date.second,
            id=utils.generate_id(),
            ext=file_ext
        )
        
        dest_path = os.path.join(dest_dir, new_name)
        
        # Упрощенная проверка конфликтов для dry-run
        if not dry_run:
            counter = 1
            original_dest_path = dest_path
            while os.path.exists(dest_path):
                base, ext = os.path.splitext(new_name)
                dest_path = os.path.join(dest_dir, f"{base}_{counter}{ext}")
                counter += 1
                update_stat("conflict_files")
        
        src_hash = exif_utils.calculate_file_hash(file_path) if not dry_run else None
        tx_entry = transaction_log.log_transaction(
            file_path, dest_path, operation, 
            src_hash=src_hash, dry_run=dry_run
        )
            
        if dry_run:
            action = "Будет скопирован" if operation == constants.OperationType.COPY else "Будет перемещен"
            print(f"{action}: {os.path.basename(file_path)} -> {os.path.relpath(dest_path, target_dir)}")
            update_stat("processed_files")
        else:
            file_size = os.path.getsize(file_path)
            buffer_size = disk_utils.calculate_optimal_buffer_size(file_size, disk_type)
            
            if operation == constants.OperationType.COPY:
                if smart_copy(file_path, dest_path, disk_type, buffer_size):
                    print(f"Скопирован: {os.path.basename(file_path)} -> {os.path.relpath(dest_path, target_dir)}")
                    transaction_log.mark_transaction_completed(tx_entry)
                    update_stat("processed_files")
                else:
                    print(f"Ошибка: Не удалось скопировать {os.path.basename(file_path)}")
                    update_stat("skipped_files")
                    return
            else:  # Move
                try:
                    if robust_move(file_path, dest_path):
                        print(f"Перемещен: {os.path.basename(file_path)} -> {os.path.relpath(dest_path, target_dir)}")
                        transaction_log.mark_transaction_completed(tx_entry)
                        update_stat("processed_files")
                    else:
                        print(f"Ошибка: Не удалось переместить {os.path.basename(file_path)}")
                        update_stat("skipped_files")
                        return
                except Exception as e:
                    print(f"Ошибка: Не удалось переместить {os.path.basename(file_path)}: {e}")
                    update_stat("skipped_files")
                    return
        
        # Обработка XMP файлов для RAW
        if file_ext in constants.RAW_EXTENSIONS:
            xmp_source = os.path.splitext(file_path)[0] + constants.XMP_EXTENSION
            if os.path.isfile(xmp_source):
                process_xmp_file(xmp_source, dest_path, operation, target_dir, disk_type, disk_params, dry_run)
        
    except Exception as e:
        print(f"Ошибка при обработке файла {file_path}: {e}")
        update_stat("skipped_files")

def count_files(directory: str) -> int:
    """Оптимизированный подсчет файлов с os.walk"""
    total = 0
    for root, _, files in os.walk(directory):
        total += sum(
            1 for file in files 
            if os.path.splitext(file)[1].lower() in constants.SUPPORTED_EXTENSIONS
        )
    return total

def get_stats() -> dict:
    with stats_lock:
        return stats.copy()