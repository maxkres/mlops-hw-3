# NimbusDesk · ДЗ 3
Креславский Максим Игоревич

[Отчёт](REPORT.md) · [Результаты](results/) · [План сравнения](reports/plan.md)

## Запуск
Запустите Docker Desktop в режиме Linux. При первой сборке нужен интернет для загрузки библиотек и модели E5 (около 130 МБ). Python на компьютере устанавливать не нужно.

Откройте PowerShell в папке проекта. Если файла `.env` ещё нет, создайте его из шаблона.

```powershell
Copy-Item .env.example .env
notepad .env
```

В поле `AUTH_SECRET` запишите длинную случайную строку для подписи токенов. Для общения с моделью укажите ключ DeepSeek в `LLM_API_KEY`. Для тестов это поле можно оставить пустым. Сохраните файл под именем `.env` без расширения `.txt`. Не отправляйте его в GitHub.

```powershell
docker compose build agent
docker compose up -d --wait
docker compose exec -T agent python rag.py
docker compose exec -T agent python client.py health
docker compose exec -T agent python -m pytest -q
```

Команда `health` должна показать 22 документа, размер вектора 384 и код 200 для `service`. Если ключ DeepSeek работает, у `llm` тоже будет код 200. [Описание API](http://127.0.0.1:18760/docs) доступно после запуска.

PostgreSQL хранит историю, память, индекс и новые заявки. Сервис читает справочники из JSON при запуске.

Если установлен GNU Make, для запуска и проверки достаточно `make up`, `make health` и `make test`. Команда `make seed` заново строит индекс.

Остановить проект можно командой `make down` или `docker compose down`. **Команда `make clean` удалит базу проекта вместе с заявками.** Файлы в `results` сохранятся.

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

В первом ответе должна быть ссылка на `upload_limits v2`. Затем агент должен назвать тариф Team и вспомнить Linux в новом диалоге. Заявка появится только после подтверждения. Доступ к чужой заявке T200 должен быть закрыт.

- `trace` показывает десять последних запросов. Чтобы посмотреть один запрос, укажите его идентификатор после `trace`.
- `memory client_os Windows` меняет систему на Windows. Команда `memory client_os` удаляет запись.
- Для проверки роли оператора добавьте `-e USER_ID=olga` перед `agent` в команде Docker.
- В сценарии 17 сервис сохраняет заявку и возвращает ошибку 504. При повторе он выдаёт номер уже созданной заявки.
- Команда `demo.py update` показывает поиск до и после обновления тестового документа.

## Проверка выпуска
Сначала запустите тесты. Следующие команды оценки и нагрузки расходуют деньги на счёте DeepSeek. Сохраните копию папки `results`, если нужны старые результаты.

```sh
make eval CONFIG=baseline
make eval CONFIG=candidate
make load CONFIG=candidate CONCURRENCY=1
make load CONFIG=candidate CONCURRENCY=4
make load CONFIG=candidate CONCURRENCY=8
docker compose exec -T agent python stats.py
```

В PowerShell без Make выполните команды ниже. Повторите их для второй версии, заменив `baseline` на `candidate`.

```powershell
$env:CONFIG = "baseline"
docker compose up -d --wait agent
docker compose exec -T agent python experiment.py
docker compose exec -T agent python grade.py $env:CONFIG
```

После перехода на candidate запустите нагрузку командой `docker compose exec -T agent python load.py 1 4 8`.

Если в обеих папках версий есть файлы `judge.jsonl`, команда `docker compose exec -T agent python grade.py baseline candidate` пересчитает сводку без платных запросов.

Для проверки отката запустите `docker compose exec -T agent python demo.py rollback` три раза. Первый раз на baseline, второй после перехода на candidate и третий после возврата на baseline. Проверьте, что в поле `history` сохранился первый вопрос.

Переключать версии можно через `$env:CONFIG` и `docker compose up -d --wait agent`. С Make используйте `make switch CONFIG=candidate` и `make rollback`.
