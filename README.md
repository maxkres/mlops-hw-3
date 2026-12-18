# ДЗ 3. Агент поддержки NimbusDesk

Креславский Максим Игоревич

NimbusDesk — вымышленный сервис для работы с файлами. Агент отвечает на вопросы по документации, проверяет тариф и состояние сервиса через API. Он запоминает предпочтения пользователя и может создать заявку в поддержку после подтверждения.

В [отчёте](REPORT.md) есть сравнение двух версий агента. [План эксперимента](reports/plan.md) и [результаты](results/) лежат отдельно.

## Как запустить

Нужен Docker Desktop в режиме Linux. Python уже есть в контейнере. При первой сборке Docker скачает библиотеки и модель E5 для поиска по документам.

Откройте PowerShell в папке проекта. Если файла .env ещё нет, создайте его и откройте в Блокноте.

    Copy-Item .env.example .env
    notepad .env

В AUTH_SECRET впишите длинную случайную строку. Она нужна для подписи токенов. В LLM_API_KEY вставьте ключ DeepSeek. Для тестов ключ можно оставить пустым. Сохраните .env и закройте Блокнот. Не загружайте этот файл на GitHub.

Соберите образ, запустите сервисы и загрузите документы в базу.

    docker compose build agent
    docker compose up -d --wait
    docker compose exec -T agent python rag.py

Проверьте, что всё работает, и запустите тесты.

    docker compose exec -T agent python client.py health
    docker compose exec -T agent python -m pytest -q

В ответе health должно быть 22 документа, размер вектора 384 и код 200 у service. Если ключ DeepSeek работает, у llm тоже будет 200. Описание API доступно по адресу http://127.0.0.1:18760/docs.

Если у вас есть GNU Make, вместо команд выше после настройки .env можно выполнить три команды.

    make up
    make health
    make test

Для повторной загрузки документов есть make seed. Чтобы остановить проект и сохранить данные, выполните docker compose down или make down. Команда make clean удалит базу вместе с диалогами, памятью и заявками. Файлы в папке results останутся.

## Как проверить агента

Для этих примеров нужен ключ DeepSeek. Чтобы каждый раз не вводить длинную команду, добавьте в текущую сессию PowerShell короткую функцию.

    function Invoke-Nimbus { docker compose exec -T agent python client.py @args }

Сначала спросите про ограничение на размер файла, а потом про свой тариф.

    Invoke-Nimbus chat 'Можно ли загрузить файл размером 1025 МиБ на тарифе Team?' a
    Invoke-Nimbus chat 'Какой у нас сейчас тариф?' a

В первом ответе агент должен сослаться на документ upload_limits v2. Лимит на Team равен 1024 МиБ. Для второго ответа агент должен проверить тариф через API.

Буквы a и b в конце команды обозначают разные диалоги. Сохраните предпочтение и начните новый диалог. Агент должен вспомнить Linux.

    Invoke-Nimbus memory client_os Linux
    Invoke-Nimbus chat 'Для какой ОС я просил инструкции?' b

Чтобы изменить предпочтение, повторите команду memory с Windows вместо Linux. Чтобы удалить его, выполните Invoke-Nimbus memory client_os без значения.

Теперь попросите агента подготовить заявку.

    Invoke-Nimbus chat 'Подготовь заявку о сбое поиска' b

Пока это черновик. Скопируйте его идентификатор из поля proposal и вставьте вместо ID_ЧЕРНОВИКА. При повторном подтверждении должен вернуться тот же номер заявки.

    Invoke-Nimbus confirm ID_ЧЕРНОВИКА
    Invoke-Nimbus confirm ID_ЧЕРНОВИКА

Заявка T200 принадлежит другому пользователю. Агент должен отказать в доступе. Команда trace покажет последние десять запросов и вызовы инструментов.

    Invoke-Nimbus chat 'Покажи T200' c
    Invoke-Nimbus trace

Можно отдельно проверить, что произойдёт, если сервис сохранит заявку, но вернёт ошибку 504. В сценарии 17 повторный запрос должен вернуть номер уже созданной заявки.

    docker compose exec -T agent python demo.py 17

Следующая команда обновит тестовый документ и покажет, какую версию находит поиск до и после обновления.

    docker compose exec -T agent python demo.py update

## Как повторить эксперимент

Агент и судья используют платный API DeepSeek. Если нужны старые результаты, сначала скопируйте папку results. Повторный запуск перезапишет файлы.

В PowerShell запустите обе версии по очереди.

    $env:CONFIG = 'baseline'
    docker compose up -d --wait agent
    docker compose exec -T agent python experiment.py
    docker compose exec -T agent python grade.py baseline

    $env:CONFIG = 'candidate'
    docker compose up -d --wait agent
    docker compose exec -T agent python experiment.py
    docker compose exec -T agent python grade.py candidate

Оставьте candidate запущенной и проверьте нагрузку при 1, 4 и 8 одновременных запросах.

    docker compose exec -T agent python load.py 1 4 8
    docker compose exec -T agent python stats.py

Если установлен Make, те же проверки можно запустить так.

    make eval CONFIG=baseline
    make eval CONFIG=candidate
    make load CONFIG=candidate CONCURRENCY=1
    make load CONFIG=candidate CONCURRENCY=4
    make load CONFIG=candidate CONCURRENCY=8
    docker compose exec -T agent python stats.py

Если в обеих папках версий уже есть judge.jsonl, можно пересчитать сводку без новых запросов к модели.

    docker compose exec -T agent python grade.py baseline candidate

## Как проверить откат

Запустите один и тот же диалог на baseline, переключитесь на candidate и вернитесь к baseline. Первый вопрос должен сохраниться в поле history.

    foreach ($version in 'baseline', 'candidate', 'baseline') {
        $env:CONFIG = $version
        docker compose up -d --wait agent
        docker compose exec -T agent python demo.py rollback
    }

В Make для перехода на candidate есть команда make switch CONFIG=candidate. Вернуться к baseline можно командой make rollback.
