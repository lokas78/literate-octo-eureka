import os
import sys
import time
import concurrent.futures
import traceback
import constants
import utils
import file_operations
import disk_utils
import transaction_log
from colorama import init

init()

total_files = 0
dry_run = False
start_time = 0
processed_files = 0

def process_large_videos(files, target_dir, operation, preserve_structure, disk_type, disk_params, max_workers, dry_run, name_template):
    video_executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    futures = []
    
    for file_path in files:
        futures.append(video_executor.submit(
            file_operations.process_file, 
            file_path, 
            target_dir, 
            operation, 
            preserve_structure,
            disk_type,
            disk_params,
            dry_run,
            name_template
        ))
    
    for future in concurrent.futures.as_completed(futures):
        try:
            future.result()
            global processed_files
            processed_files += 1
        except Exception as e:
            print(f"Ошибка при обработке видеофайла: {e}")
            print("Критическая ошибка при обработке видео, требуется откат!")
            transaction_log.handle_error()

def main():
    global total_files, dry_run, start_time, processed_files
    
    utils.print_header()
    utils.print_section("Ввод параметров")
    
    # Проверка exiftool один раз
    if not dry_run:
        import exif_utils
        exif_utils.check_exiftool_available()
    
    source_dir = utils.get_user_input(
        "Введите путь к исходной папке: ",
        validator=lambda x: file_operations.validate_path(x),
        input_type=str
    )
    
    target_dir = utils.get_user_input(
        "Введите путь к целевой папке: ",
        validator=lambda x: os.path.isdir(os.path.dirname(x)) if os.path.dirname(x) else True,
        input_type=str
    )
    
    disk_type = disk_utils.get_disk_type(target_dir)
    print(f"Тип целевого диска определен как: {disk_type.upper()}")
    
    disk_params = disk_utils.optimize_for_disk_type(disk_type)
    
    operation = utils.get_user_input(
        "Копировать (c) или перемещать (m) файлы? [c/m]: ",
        validator=lambda x: x.lower() in ['c', 'm'],
        default='c',
        input_type=str
    ).lower()
    operation = constants.OperationType.COPY if operation == 'c' else constants.OperationType.MOVE
    
    preserve_structure = utils.get_user_input(
        "Создавать структуру каталогов (ГОД/[МЕСЯЦ])? [y/n]: ",
        validator=lambda x: x.lower() in ['y', 'n'],
        default='y',
        input_type=str
    ).lower() == 'y'
    
    name_template = utils.get_user_input(
        "Шаблон имен файлов (оставьте пустым для стандартного): ",
        default=constants.DEFAULT_NAME_TEMPLATE
    )
    
    dry_run = utils.get_user_input(
        "Выполнить тестовый прогон (dry run)? [y/n]: ",
        validator=lambda x: x.lower() in ['y', 'n'],
        default='n',
        input_type=str
    ).lower() == 'y'
    
    if dry_run:
        print("\nРЕЖИМ ТЕСТОВОГО ПРОГОНА (dry run) - реальные изменения не будут внесены\n")
    
    if not file_operations.validate_path(source_dir):
        sys.exit(1)
    
    if not dry_run:
        try:
            os.makedirs(target_dir, exist_ok=True)
        except Exception as e:
            print(f"Ошибка создания целевой директории: {e}")
            sys.exit(1)
        if not file_operations.validate_path(target_dir):
            sys.exit(1)
    
    if not disk_utils.check_disk_space(source_dir, target_dir):
        sys.exit(1)
    
    utils.print_section("Подсчет файлов")
    print("Подсчет файлов для обработки...")
    total_files = file_operations.count_files(source_dir)
    
    if total_files == 0:
        print("Не найдено файлов для обработки в указанной директории.")
        sys.exit(0)
    
    print(f"Найдено файлов для обработки: {total_files}")
    
    utils.print_section("Обработка файлов")
    start_time = time.time()
    
    regular_files = []
    large_videos = []
    
    for root, _, files in os.walk(source_dir):
        for file in files:
            file_path = os.path.join(root, file)
            ext = os.path.splitext(file_path)[1].lower()
            if ext in constants.SUPPORTED_EXTENSIONS:
                try:
                    if ext in constants.VIDEO_EXTENSIONS and os.path.getsize(file_path) > constants.VIDEO_SIZE_THRESHOLD:
                        large_videos.append(file_path)
                    else:
                        regular_files.append(file_path)
                except Exception as e:
                    print(f"Предупреждение: Не удалось получить размер файла {file_path}: {e}")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=disk_params["max_workers"]) as executor:
        futures = []
        for file_path in regular_files:
            futures.append(executor.submit(
                file_operations.process_file,
                file_path, 
                target_dir, 
                operation, 
                preserve_structure,
                disk_type,
                disk_params,
                dry_run,
                name_template
            ))
        
        for i, future in enumerate(concurrent.futures.as_completed(futures), 1):
            processed_files = i
            utils.print_progress(i, len(regular_files), start_time, f"Обработано: {i}/{len(regular_files)}")
            if i % 10 == 0:
                transaction_log.save_transaction_log()
    
    if large_videos:
        print(f"\nОбнаружено {len(large_videos)} больших видеофайлов (>1GB), обработка...")
        process_large_videos(
            large_videos, 
            target_dir, 
            operation, 
            preserve_structure,
            disk_type,
            disk_params,
            min(disk_params["max_video_workers"], constants.MAX_VIDEO_THREADS),
            dry_run,
            name_template
        )
    
    if transaction_log.rollback_required and not dry_run:
        utils.print_section("Откат изменений")
        transaction_log.rollback_transactions()
        
        utils.print_section("Статистика выполнения")
        elapsed_time = time.time() - start_time
        mins, secs = divmod(elapsed_time, 60)
        
        stats = file_operations.get_stats()
        print(f"Общее время выполнения: {int(mins)} мин {secs:.2f} сек")
        print(f"Обработано файлов: {stats['processed_files']}/{total_files} ({stats['processed_files']/total_files*100:.1f}%)")
        print(f"Пропущено файлов: {stats['skipped_files']} ({stats['skipped_files']/total_files*100:.1f}%)")
        print(f"Конфликтов имен: {stats['conflict_files']}")
        print(f"Обработано XMP файлов: {stats['processed_xmp']}")
        print(f"Пропущено XMP файлов: {stats['skipped_xmp']}")
        
        print("\nОБРАБОТКА ПРЕРВАНА ИЗ-ЗА ОШИБКИ. ВСЕ ИЗМЕНЕНИЯ ОТКАТЕНЫ!")
        sys.exit(1)
    
    utils.print_section("Статистика выполнения")
    elapsed_time = time.time() - start_time
    mins, secs = divmod(elapsed_time, 60)
    
    stats = file_operations.get_stats()
    
    print(f"Общее время выполнения: {int(mins)} мин {secs:.2f} сек")
    print(f"Обработано файлов: {stats['processed_files']}/{total_files} ({stats['processed_files']/total_files*100:.1f}%)")
    print(f"Пропущено файлов: {stats['skipped_files']} ({stats['skipped_files']/total_files*100:.1f}%)")
    print(f"Конфликтов имен: {stats['conflict_files']}")
    print(f"Обработано XMP файлов: {stats['processed_xmp']}")
    print(f"Пропущено XMP файлов: {stats['skipped_xmp']}")
    
    if dry_run:
        print("\nТЕСТОВЫЙ ПРОГОН ЗАВЕРШЕН. Реальные изменения не вносились.")
    else:
        print("\nОБРАБОТКА УСПЕШНО ЗАВЕРШЕНА!")
        with transaction_log.transaction_lock:
            transaction_log.transaction_log.clear()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nПрервано пользователем. Выполняю откат...")
        transaction_log.rollback_transactions()
        sys.exit(1)
    except Exception as e:
        print(f"\nКритическая ошибка: {str(e)}")
        print(traceback.format_exc())
        print("Выполняю откат изменений...")
        transaction_log.rollback_transactions()
        sys.exit(1)