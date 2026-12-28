"""Запуск ZipUp через Cloudflare Tunnel: py start.py"""
import os, re, sys, json, shutil, subprocess, threading, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = os.environ.get('PORT', '8080')
API = os.environ.get('API_URL', 'https://my-peargram-bot.duckdns.org/{token}/{method}')


def find_cloudflared():
    for p in (os.path.join(HERE, 'cloudflared.exe'),
              os.path.join(os.path.expanduser('~'), 'cloudflared.exe'),
              shutil.which('cloudflared')):
        if p and os.path.exists(p):
            return p
    sys.exit('Не найден cloudflared.exe: положите его рядом с start.py')


def main():
    token = os.environ.get('BOT_TOKEN') or input('Токен бота: ').strip()
    tunnel = subprocess.Popen(
        [find_cloudflared(), 'tunnel', '--protocol', 'http2', '--url', 'http://127.0.0.1:' + PORT],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    server = None
    try:
        print('Создаю туннель...')
        url = None
        for line in tunnel.stdout:
            m = re.search(r'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com', line)
            if m:
                url = m.group(0)
                break
        if not url:
            sys.exit('Туннель не создан, проверьте интернет')
        threading.Thread(target=lambda: [None for _ in tunnel.stdout], daemon=True).start()
        print('Адрес игры:', url)

        server = subprocess.Popen([sys.executable, 'server.py'], cwd=HERE,
                                  env=dict(os.environ, BOT_TOKEN=token, PORT=PORT, WEBAPP_URL=url))
        try:
            data = {'menu_button': {'type': 'web_app', 'text': 'Играть', 'web_app': {'url': url}}}
            req = urllib.request.Request(API.format(token=token, method='setChatMenuButton'),
                                         json.dumps(data).encode(), {'Content-Type': 'application/json'})
            ok = json.load(urllib.request.urlopen(req, timeout=20)).get('ok')
        except Exception:
            ok = False
        print('Кнопка «Играть» обновлена' if ok else
              'Кнопку не удалось обновить: укажите этот адрес в @BotFather вручную')
        server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.terminate()
        tunnel.terminate()


if __name__ == '__main__':
    main()
