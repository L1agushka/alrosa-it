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
  <a href="backend/alembic/versions"><img alt="Миграции базы данных через Alembic" src="https://img.shields.io/badge/DB%20migrations-Alembic-3c6360?logo=sqlalchemy&amp;logoColor=white"></a>
</p>

<p align="center">
  <a href="https://github.com/L1agushka/alrosa-it/stargazers"><img alt="Звёзды GitHub" src="https://img.shields.io/github/stars/L1agushka/alrosa-it?style=flat&amp;label=stars&amp;color=947235&amp;logo=github"></a>
  <a href="https://github.com/L1agushka/alrosa-it/forks"><img alt="Форки GitHub" src="https://img.shields.io/github/forks/L1agushka/alrosa-it?style=flat&amp;label=forks&amp;color=526d82"></a>
  <a href="https://github.com/L1agushka/alrosa-it/commits/main/"><img alt="Количество коммитов в main" src="https://img.shields.io/github/commit-activity/t/L1agushka/alrosa-it/main?label=commits&amp;color=3d7770"></a>
  <a href="https://github.com/L1agushka/alrosa-it/graphs/contributors"><img alt="Контрибьюторы на GitHub" src="https://img.shields.io/github/contributors/L1agushka/alrosa-it?label=contributors&amp;color=526d82"></a>
  <a href="https://github.com/L1agushka/alrosa-it/commits/main/"><img alt="Последний коммит в main" src="https://img.shields.io/github/last-commit/L1agushka/alrosa-it/main?label=last%20commit&amp;color=526d82"></a>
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

### Как задать вопрос по документам

Нажмите скрепку в поле сообщения. Выберите файл из базы знаний чата или перетащите документы в диалог. Для сравнения редакций отметьте две версии и спросите, какие требования изменились. Рядом с именем файла указан короткий идентификатор версии.

- К вопросу можно приложить до пяти документов. Поддерживаются текстовые PDF до 100 страниц, DOCX, TXT и Markdown. Лимит на файл — 900 КБ и до 128 КБ извлечённого текста. Распознавания сканов нет.
- При отправке новые документы сохраняются в этом чате. Для поиска используются выбранные версии. Если ничего не выбрано, поиск идёт по последним версиям. В запросах на обзор или сравнение без совпадений по словам для явно выбранных файлов берётся начало текста.
- В Docker поиск объединяет BM25 и локальные эмбеддинги multilingual MiniLM (ONNX, 384 измерения). При первом запросе сервер рассчитывает векторы фрагментов и хранит до 4096 записей в памяти процесса. Для кодов вида OFF-003 используется точный поиск. Вне Docker укажите MD_ENCODER_DIR с файлами из backend/Dockerfile, иначе доступен только BM25. В режиме конфиденциальности поиск показывает цитаты без внешних запросов. В режиме анализа реестра модель может получить найденные фрагменты. Выбор файлов ограничивает поиск по документам, история диалога и доступ к реестру управляются отдельно.
- Реестры CSV и XLSX загружаются отдельно через пункт «Загрузить реестр» в том же окне.

### Как сравнить варианты подготовки

1. Выберите собственную проверку в обзоре. На странице «Сценарии» выберите отдел, объём ОЗУ или замену программы. Изменение минимума ОЗУ в политике доступно только для прогноза.
2. Сравните волны до и после. Обе стороны рассчитаны по текущим правилам. В раскрывающемся списке видны оставшиеся ограничения. До пяти вариантов сохраняются до ухода со страницы. Цена на ПК задаётся вручную.
3. В разделе «План подготовки» назначьте ответственных, сроки и критерии приёмки. План сохраняется в PostgreSQL для каждой проверки. При одновременной правке устаревшая версия не перезапишет новую. Доступ на чтение проверки открывает просмотр плана. Скачайте задачи в TXT или перенесите сроки в календарь через ICS.
4. После фактических работ подтвердите изменения в сценарии или загрузите обновлённый реестр. Подтверждение создаёт новую проверку. История ПК в карточке показывает до 50 связанных собственных проверок.

### Контекст и материалы ассистента

Скрепка открывает выбор файлов, реестра и настроек контекста. При включённом анализе реестра вопрос и сводка входят в запрос. История, поиск по документам, строки ПК и сохранённые правила отключаются отдельно для текущей вкладки. Предыдущая переписка может содержать сведения из прошлых ответов. Для работы без обращений к внешним моделям включите режим конфиденциальности. Для выбранных документов без совпадений начало текста используется только при запросах на обзор или сравнение.

В собственном однокорпоративном развёртывании администратор может подключить каталог только для чтения `/etc/migration-desk/knowledge` к backend-контейнеру. До 20 общих файлов TXT/MD в UTF-8 размером до 128 КБ доступны всем авторизованным пользователям этого экземпляра. Используйте только разрешённые к общему доступу материалы. Для обновления перезапустите backend. Демо использует отдельный учебный каталог. Загруженные в чат документы в него не попадают.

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
[![Node.js 20](https://img.shields.io/badge/Node.js-20-24343b?style=flat-square&logo=nodedotjs&logoColor=8ae2ad)](frontend/Dockerfile)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-24343b?style=flat-square&logo=python&logoColor=8ec8ff)](backend/Dockerfile)
[![FastAPI](https://img.shields.io/badge/FastAPI-24343b?style=flat-square&logo=fastapi&logoColor=6addc8)](backend/app/main.py)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-24343b?style=flat-square&logo=postgresql&logoColor=9abfff)](docker-compose.yml)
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
