# М11. Серверная проверка и CI
База: e52dd3f93a398de20ddf59bc7165c844e696a2f1 (М10; main ещё не содержит М10).
М02: input-points.md, строка реестра 4 — формат email не проверялся сервером. В public/index.php добавлен вызов email('email').
Успешный CI: https://github.com/12112007df/kait-library/actions/runs/47064949064 — PP03 PHP checks, PHP syntax и Validator contract success.
Роли по API: 12112007df — admin; AlexandrAndreevichB — write. Публичный репозиторий. Правила main: API вернул 403, список rulesets пуст; обязательность PR/CI не подтверждена. Требуется настройка администратором Settings → Branches или Rules → Rulesets: main, обязательный PR, успешный PP03 PHP checks. Неуспешный CI пока не подтверждён.
Локальный стенд: Git 2.47.3, pre-receive в hooks/ bare-репозитория, work принят (0), main отклонён (1). Протокол hook-log.txt. Для повторения создать bare и рабочий репозиторий, сделать первый push main до установки хука, скопировать pre-receive в hooks/, chmod +x, создать рабочую ветку и новый коммит, push work, push HEAD:main.
PR: https://github.com/12112007df/kait-library/pull/14 (Draft, не слит).
