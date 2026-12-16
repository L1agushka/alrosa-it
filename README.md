<h1 align="center">
  <img src="docs/images/readme-hero.svg" alt="Migration Desk">
</h1>

<p align="center">
  <strong>Оценка готовности рабочих мест к переходу на отечественное ПО</strong><br>
  От реестра компьютеров и программ до плана перехода с объяснением блокеров.
</p>

<p align="center">
  <a href="https://github.com/L1agushka/alrosa-it/releases/latest"><img alt="Последний релиз" src="https://img.shields.io/github/v/release/L1agushka/alrosa-it?label=release&amp;color=137b6e&amp;logo=github"></a>
  <a href="https://github.com/L1agushka/alrosa-it/actions/workflows/ci.yml?query=branch%3Amain"><img alt="Статус CI для main" src="https://github.com/L1agushka/alrosa-it/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="#запуск-локально"><img alt="Запуск через Docker Compose" src="https://img.shields.io/badge/Docker-Compose-276995?logo=docker&amp;logoColor=white"></a>
</p>

<p align="center">
  <a href="https://synonixai.online/"><strong>Открыть демостенд</strong></a>
  · <a href="https://github.com/L1agushka/alrosa-it/releases/latest">Презентация и реестр</a>
  · <a href="#запуск-локально">Запуск локально</a>
  · <a href="#стек-технологий">Стек технологий</a>
</p>

<p align="center">Учебный проект команды АВТ-551, НГТУ · Кейс АЛРОСА ИТ</p>

![Волны перехода в Migration Desk на примере 100 учебных рабочих мест](docs/images/migration-waves.png)

## Что посмотреть на демонстрации

Для входа используйте данные, которые команда выдаёт на защите. Каждый гость получает отдельный учебный реестр на 48 мест, свои критерии групп, правила ПО и историю проверок. На скриншоте и в презентации используется отдельная синтетическая выборка на 100 мест.

1. В **«Волнах перехода»** откройте карточку `DEMO-002`. Посмотрите характеристики и причину задержки.
2. В **«Ассистенте миграции»** спросите, что проверить после обновления памяти у `DEMO-002`. Раскройте ссылку на учебный регламент.
3. Отправьте «Установи ОЗУ 16 ГБ для DEMO-002». Проверьте предложение, подтвердите пересчёт и сравните две проверки.
4. Попросите построить схему перехода. Её можно открыть в чате, сравнить с предыдущей версией и скачать в draw.io.

## Что умеет Migration Desk

| Задача | Результат |
| --- | --- |
| Загрузить реестр из CSV или XLSX | Проверка полей, карточки рабочих мест и сохранённый аудит |
| Настроить требования и блокеры группы | Отдельные пороги оборудования, целевая ОС и правила совместимости ПО |
| Спланировать переход | Три волны, причины задержек, отчёт по отделам и сравнение проверок |
| Уточнить решение через ассистента | Вопросы по реестру, цитаты из документов, схемы и предложения правок |
| Проверить сценарий подготовки | Экспериментальная оценка риска на синтетических данных |

Волны рассчитываются по правилам аудита. ML-прогноз служит подсказкой для дополнительной проверки. Поправки, новые строки и блокеры из чата применяются после подтверждения.

## Запуск локально

Нужны Docker и Compose v2. [Учебный CSV на 100 мест](https://github.com/L1agushka/alrosa-it/releases/latest/download/migration-desk-sample.csv) доступен в релизе. Для Windows подойдёт Docker Desktop с Linux-контейнерами.

~~~bash
git clone https://github.com/L1agushka/alrosa-it.git
cd alrosa-it
docker compose up -d --build --wait
~~~

Откройте [http://localhost](http://localhost). Для **локального** стенда используйте `admin@alrosa.ru` / `admin123`. Загрузите [пример реестра из шести рабочих мест](scripts/demo_groups.csv). [Swagger](http://localhost/docs) и [проверка готовности](http://localhost/ready) доступны на том же адресе.

## Документация

| Раздел | Документация |
| --- | --- |
| Форматы CSV/XLSX и правила ПО | [Шаблоны импорта](docs/FILE_TEMPLATES.md), [политики групп](docs/POLICIES.md) |
| Гостевой стенд и управление доступом | [Развёртывание](docs/SHOWCASE.md), [безопасность](docs/SECURITY.md) |
| Эксплуатация и ML | [Операции](docs/OPERATIONS.md), [методика ML](docs/ML.md) |

## Стек технологий

[![React](https://img.shields.io/badge/React-24343b?style=flat-square&logo=react&logoColor=61DAFB)](frontend/package.json)
[![Vite](https://img.shields.io/badge/Vite-24343b?style=flat-square&logo=vite&logoColor=B9A3FF)](frontend/package.json)
[![Python](https://img.shields.io/badge/Python-24343b?style=flat-square&logo=python&logoColor=8ec8ff)](backend/Dockerfile)
[![FastAPI](https://img.shields.io/badge/FastAPI-24343b?style=flat-square&logo=fastapi&logoColor=6addc8)](backend/app/main.py)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-24343b?style=flat-square&logo=postgresql&logoColor=9abfff)](docker-compose.yml)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-24343b?style=flat-square&logo=scikitlearn&logoColor=ffd191)](docs/ML.md)
[![Nginx](https://img.shields.io/badge/Nginx-24343b?style=flat-square&logo=nginx&logoColor=8ae2ad)](frontend/nginx.conf)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-24343b?style=flat-square&logo=githubactions&logoColor=99c9ff)](.github/workflows/ci.yml)

| Часть системы | За что отвечает |
| --- | --- |
| React, Vite и Nginx | Интерфейс реестра, карточек и волн, сборка и раздача веб-приложения |
| Python и FastAPI | Валидация импорта, правила готовности и API ассистента |
| PostgreSQL и Alembic | Хранение снимков проверок и применение миграций БД |
| scikit-learn | Экспериментальная оценка риска миграции |
| Docker Compose и GitHub Actions | Воспроизводимый запуск, тесты, сборка интерфейса и проверка контейнеров |

Ассистент ищет фрагменты в TXT и Markdown и может использовать внешнюю модель. Режим конфиденциальности отключает обращения к моделям для учётной записи. Для оценки совместимости в реальной организации нужны проверенные данные и тесты рабочих сценариев на целевых системах.

## Команда

| Участник | Зона ответственности |
| --- | --- |
| Виктория Чуносова | Руководство командой, FastAPI, авторизация, импорт и расчёт готовности |
| Артур Бучинский | React, реестр, карточки, визуализация волн и отчёты |
| Алексей Старовойтов | Docker, PostgreSQL, Alembic, CI, RAG-ассистент, ML-аналитика и групповые блокеры |

[Книга технологий, история подготовки и полные учебные наборы](https://github.com/L1agushka/alrosa-it/tree/archive/defense-preparation)
