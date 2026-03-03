import os
import datetime
import json
import threading
import constants
import shutil
from typing import List, Optional, Dict, Any
import exif_utils

transaction_log: List['TransactionEntry'] = []
transaction_lock = threading.Lock()
rollback_required = False
rollback_lock = threading.Lock()

class TransactionEntry:
    def __init__(self, src: str, dst: str, operation_type: constants.OperationType, 
                is_xmp: bool = False, src_hash: Optional[str] = None):
        self.src = src
        self.dst = dst
        self.operation_type = operation_type
        self.is_xmp = is_xmp
        self.completed = False
        self.timestamp = datetime.datetime.now().isoformat()
        self.src_hash = src_hash
        
    def to_dict(self) -> Dict[str, Any]:
        return {
            'src': self.src,
            'dst': self.dst,
            'operation_type': 'COPY' if self.operation_type == constants.OperationType.COPY else 'MOVE',
            'is_xmp': self.is_xmp,
            'completed': self.completed,
            'timestamp': self.timestamp,
            'src_hash': self.src_hash
        }

def log_transaction(src: str, dst: str, operation_type: constants.OperationType, 
                   is_xmp: bool = False, src_hash: Optional[str] = None, 
                   dry_run: bool = False) -> Optional['TransactionEntry']:
    if dry_run:
        return None
        
    with transaction_lock:
        entry = TransactionEntry(src, dst, operation_type, is_xmp, src_hash)
        transaction_log.append(entry)
        return entry

def mark_transaction_completed(entry: Optional['TransactionEntry']) -> None:
    if entry is None:
        return
    entry.completed = True

def rollback_transactions() -> int:
    global rollback_required
    
    if not transaction_log:
        return 0
        
    print("\nНачинаю откат изменений...")
    rollback_count = 0
    error_count = 0
    
    for entry in reversed(transaction_log):
        try:
            if not entry.completed:
                continue
                
            if entry.operation_type == constants.OperationType.COPY:
                if os.path.exists(entry.dst):
                    # Проверка целостности перед удалением
                    if entry.src_hash and os.path.exists(entry.src):
                        if exif_utils.calculate_file_hash(entry.src) != entry.src_hash:
                            print(f"Предупреждение: Исходный файл изменился: {entry.src}")
                            
                    os.remove(entry.dst)
                    try:
                        dir_path = os.path.dirname(entry.dst)
                        if os.path.exists(dir_path) and not os.listdir(dir_path):
                            os.rmdir(dir_path)
                    except:
                        pass
                    rollback_count += 1
                    print(f"Откат [COPY]: удален {entry.dst}")
                    
            elif entry.operation_type == constants.OperationType.MOVE:
                if os.path.exists(entry.dst):
                    # Проверка целостности перед восстановлением
                    if entry.src_hash and os.path.exists(entry.dst):
                        if exif_utils.calculate_file_hash(entry.dst) != entry.src_hash:
                            print(f"Предупреждение: Файл назначения изменился: {entry.dst}")
                    
                    os.makedirs(os.path.dirname(entry.src), exist_ok=True)
                    shutil.move(entry.dst, entry.src)
                    rollback_count += 1
                    print(f"Откат [MOVE]: возвращен {entry.dst} -> {entry.src}")
        except Exception as e:
            error_count += 1
            print(f"Ошибка отката для {entry.dst}: {str(e)}")
    
    with transaction_lock:
        transaction_log.clear()
    
    print(f"Откат завершен. Операций отменено: {rollback_count}, ошибок: {error_count}")
    return rollback_count

def handle_error() -> bool:
    global rollback_required
    with rollback_lock:
        if not rollback_required:
            rollback_required = True
            return True
    return False

def save_transaction_log() -> None:
    if not transaction_log:
        return
        
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rename_transaction.log")
    try:
        with open(log_path, 'w', encoding='utf-8') as log_file:
            json.dump([entry.to_dict() for entry in transaction_log], log_file, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Ошибка сохранения журнала транзакций: {e}")