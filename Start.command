#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [[ ! -x venv/bin/python ]]; then
    if ! command -v python3.12 >/dev/null; then
        echo "Установите Python 3.12 и снова запустите Start.command."
        exit 1
    fi
    python3.12 -m venv venv
fi
source venv/bin/activate
python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' || {
    echo "Окружение venv должно использовать Python 3.12."
    exit 1
}
if ! cmp -s requirements.txt venv/.installed-requirements; then
    python -m pip install --disable-pip-version-check -r requirements.txt
    cp requirements.txt venv/.installed-requirements
fi
if [[ ! -s .local-key ]]; then
    python -c 'import secrets; print(secrets.token_urlsafe(48))' > .local-key
fi
export DJANGO_SECRET_KEY="$(<.local-key)"
export DJANGO_DEBUG=0
export BLOGICUM_DEMO=1
if [[ ! -s blogicum/demo.sqlite3 && -s .demo-passwords.txt ]]; then
    echo "Демобаза отсутствует. Сохраните прежний файл паролей под другим именем."
    exit 1
fi
python blogicum/manage.py migrate --noinput
if [[ ! -s .demo-passwords.txt ]]; then
    python blogicum/manage.py seed_demo
fi
port=${BLOGICUM_PORT:-8000}
address="http://127.0.0.1:$port/"
echo "Сайт $address"
echo "Логины и пароли в $PWD/.demo-passwords.txt (Finder ⇧⌘.)"
echo "Чтобы остановить сайт, нажмите Ctrl+C."
if [[ "${BLOGICUM_OPEN:-1}" == 1 ]]; then
    (sleep 2; open "$address") &
fi
# Только локальный показ. При DEBUG=False runserver сам не отдаёт CSS.
exec python blogicum/manage.py runserver "127.0.0.1:$port" --insecure --noreload
