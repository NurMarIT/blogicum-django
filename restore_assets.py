"""Восстанавливает недостающие ресурсы из учебного ZIP."""

import argparse
from pathlib import Path
from zipfile import ZipFile

ASSETS = Path(__file__).resolve().parent / 'blogicum' / 'assets'
PREFIX = 'django-sprint4-main/blogicum/static/'


def restore(archive):
    with ZipFile(archive) as source:
        for entry in source.infolist():
            if entry.is_dir() or not entry.filename.startswith(PREFIX):
                continue
            relative = Path(entry.filename.removeprefix(PREFIX))
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('Недопустимый путь в архиве')
            target = ASSETS / relative
            if not target.resolve().is_relative_to(ASSETS.resolve()):
                raise ValueError('Выход за пределы каталога ресурсов')
            data = source.read(entry)
            if target.exists():
                if target.read_bytes() != data:
                    raise ValueError(f'Файл отличается от оригинала: {target}')
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                output.write(data)
            print(f'Восстановлен {relative}')
        if PREFIX + 'css/bootstrap.min.css' not in source.namelist():
            raise ValueError('Ожидается исходный django-sprint4-main.zip')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    restore(parser.parse_args().archive)
