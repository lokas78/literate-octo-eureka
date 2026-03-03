import time
import functools
import constants

def retry(network_retries: int = 3, delay: float = 2, on_retry=None):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(network_retries):
                try:
                    return func(*args, **kwargs)
                except OSError as e:
                    winerror = getattr(e, 'winerror', None)
                    if winerror in constants.NETWORK_ERROR_CODES and attempt < network_retries - 1:
                        if on_retry:
                            on_retry(attempt + 1, network_retries, e)
                        time.sleep(delay)
                        last_exception = e
                    else:
                        raise
                # Убрана обработка общих исключений - пусть исключения всплывают
            raise last_exception if last_exception else Exception("Unknown error")
        return wrapper
    return decorator