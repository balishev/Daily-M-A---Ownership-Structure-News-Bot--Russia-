import subprocess
import time
import signal
import sys
import os

def main():
    # Запускаем бота в фоне
    proc = subprocess.Popen(
        [sys.executable, 'ma_bot.py', 'listen'],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        universal_newlines=True,
    )
    print(f'Bot started with PID {proc.pid}')
    # Ждем 10 секунд, собираем вывод
    output = []
    try:
        for _ in range(20):  # 20 итераций по 0.5 сек = 10 сек
            line = proc.stdout.readline()
            if line:
                output.append(line.strip())
                print(line.strip())
            time.sleep(0.5)
            if proc.poll() is not None:
                print('Bot process exited')
                break
    except KeyboardInterrupt:
        pass
    finally:
        # Завершаем процесс
        proc.terminate()
        proc.wait(timeout=5)
        print('Bot stopped')
    
    # Проверяем вывод на ошибки
    errors = [line for line in output if 'error' in line.lower() or 'exception' in line.lower()]
    if errors:
        print('\nFound errors:')
        for err in errors:
            print(err)
    else:
        print('\nNo errors detected.')
    # Проверяем наличие SSL ошибок
    ssl_errors = [line for line in output if 'ssl' in line.lower() or 'certificate' in line.lower()]
    if ssl_errors:
        print('\nSSL warnings:')
        for err in ssl_errors:
            print(err)
    else:
        print('No SSL errors.')

if __name__ == '__main__':
    main()