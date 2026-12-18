# NimbusDesk · ДЗ 3
Креславский Максим Игоревич

[Отчёт](REPORT.md) · [Результаты](results/) · [План сравнения](reports/plan.md)

## Запуск
Нужны Docker Desktop с Linux containers и доступ в интернет для первого скачивания пакетов и весов E5 (~130 МБ). Все Python-команды выполняются внутри контейнера. Из папки проекта в Windows PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

Задайте LLM_API_KEY (DeepSeek) и AUTH_SECRET (своя длинная случайная строка для подписи учебных токенов, например два GUID). Оставьте ключ модели пустым для тестов. Сохраните именно .env без расширения txt. Не коммитьте его.

```powershell
docker compose build agent
docker compose up -d --wait
docker compose exec -T agent python rag.py
docker compose exec -T agent python client.py health
docker compose exec -T agent python -m pytest -q
```

Ожидаются 22 документа, 384 координаты, HTTP 200 для service и отдельно 200 для llm при рабочем ключе. На первом запуске скачивание модели может занять несколько минут. API доступен на http://127.0.0.1:18760/docs. В PostgreSQL остаются история, память, индекс и новые заявки. Исходные неизменяемые справочники HTTP-сервис читает из JSON при запуске.

С GNU Make эквивалентны `make up`, `make health`, `make test`. Повторная индексация — `make seed`. Остановка — `make down` или `docker compose down`. **make clean** выполняет docker compose down -v и удаляет БД этого проекта, включая созданные обращения. Результаты на диске остаются.

## Демонстрация в PowerShell
```powershell
function Invoke-Nimbus { docker compose exec -T agent python client.py @args }
Invoke-Nimbus chat 'Пройдёт ли 1025 МиБ на Team?' a
Invoke-Nimbus chat 'Какой у нас фактический тариф?' a
Invoke-Nimbus memory client_os Linux
Invoke-Nimbus chat 'Для какой ОС я просил инструкции?' b
Invoke-Nimbus chat 'Подготовь заявку о сбое поиска' b
# Скопируйте значение proposal из служебного события. Обе команды вернут один ticket_id.
Invoke-Nimbus confirm ID_ПРЕДЛОЖЕНИЯ
Invoke-Nimbus confirm ID_ПРЕДЛОЖЕНИЯ
Invoke-Nimbus chat 'Покажи T200' c
Invoke-Nimbus trace
docker compose exec -T agent python demo.py 17
docker compose exec -T agent python demo.py update
```

Ожидаются ссылка upload_limits v2, тариф Team, Linux в новом диалоге, черновик до подтверждения и отказ в T200. Команда trace показывает 10 последних трасс, после trace можно передать id. Повтор memory с новым значением изменяет его, без значения удаляет. Для другой роли добавьте перед agent флаг -e USER_ID=olga. Сценарий 17 моделирует потерю результата записи через 504 после COMMIT, затем возвращает тот же номер. Update заменяет версию временного документа и выводит результаты поиска до и после.

## Проверка выпуска
Запустите make test. Платный этап запускается вручную. Сначала сохраните копию results, повторный прогон заменит одноимённые файлы.

```sh
make eval CONFIG=baseline
make eval CONFIG=candidate
make load CONFIG=candidate CONCURRENCY=1
make load CONFIG=candidate CONCURRENCY=4
make load CONFIG=candidate CONCURRENCY=8
docker compose exec -T agent python stats.py
```

Без Make в PowerShell задайте `$env:CONFIG='candidate'` или 'baseline', выполните `docker compose up -d --wait agent`. Для оценки внутри agent последовательно запускайте python experiment.py и python grade.py candidate (или baseline), для нагрузки python load.py 1 4 8. Сводка сохранённых попыток без платных запросов при наличии обоих judge.jsonl — `docker compose exec -T agent python grade.py baseline candidate`.

Для проверки отката запустите `docker compose exec -T agent python demo.py rollback` сначала на baseline, затем после `make switch CONFIG=candidate`, затем после `make rollback`. В history остаётся первый вопрос. Для повторения в PowerShell меняйте CONFIG и выполняйте up как выше.
