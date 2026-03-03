import os
import re
import random
import string
import colorama
from colorama import Fore, Style
import sys
import time

colorama.init()

def sanitize_input(input_str: str) -> str:
    try:
        input_str = input_str.strip('"\'')
        sanitized = re.sub(r'[^\w\s\-\.\\\/:]', '', input_str)
        sanitized = re.sub(r'(?<=[\\/])[\\/]+', '', sanitized)
        sanitized = sanitized.replace('/', os.sep).replace('\\', os.sep)
        return sanitized.strip()
    except UnicodeEncodeError:
        return input_str.encode('utf-8', 'ignore').decode('utf-8')

def print_header() -> None:
    print(Fore.CYAN + "=" * 80)
    print(" МЕДИА ОРГАНИЗАТОР ".center(80, ' '))
    print("=" * 80 + Style.RESET_ALL)
    print()

def print_section(title: str) -> None:
    print(Fore.YELLOW + f"\n{title.upper()}\n" + "-" * len(title) + Style.RESET_ALL)

def print_progress(current: int, total: int, start_time: float, message: str = "") -> None:
    if total == 0:
        return
        
    bar_length = 50
    progress = float(current) / total
    block = int(round(bar_length * progress))
    progress_percent = round(progress * 100, 1)
    
    # Цветовая индикация
    if progress > 0.7:
        color = Fore.GREEN
    elif progress > 0.4:
        color = Fore.YELLOW
    else:
        color = Fore.RED
    
    # Расчет оставшегося времени
    elapsed = time.time() - start_time
    if current > 0 and elapsed > 1:
        remaining = (elapsed / current) * (total - current)
        mins, secs = divmod(remaining, 60)
        time_str = f"Осталось: {int(mins)} мин {secs:.0f} сек"
    else:
        time_str = "Оценка времени..."
    
    progress_bar = color + "[" + "=" * block + " " * (bar_length - block) + "]"
    progress_bar += f" {progress_percent}% ({current}/{total}) {time_str} {message}" + Style.RESET_ALL
    
    sys.stdout.write("\r" + progress_bar)
    sys.stdout.flush()

def get_user_input(prompt: str, validator=None, default=None, input_type=str) -> str:
    while True:
        try:
            user_input = input(prompt).strip()
            if not user_input and default is not None:
                return default
            if input_type == str:
                user_input = sanitize_input(user_input)
            if validator is None or validator(user_input):
                return user_input if input_type == str else input_type(user_input)
            print("Неверный ввод. Пожалуйста, попробуйте снова.")
        except ValueError:
            print(f"Ошибка: Ожидалось значение типа {input_type.__name__}")

def generate_id(length: int = 10) -> str:
    chars = string.ascii_lowercase + string.digits
    return ''.join(random.choice(chars) for _ in range(length))