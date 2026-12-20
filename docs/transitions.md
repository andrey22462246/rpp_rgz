# Таблица переходов обращения

Условия вычисляются по значениям полей **после** записи данных действия.
Порог сметы: 30 000 ₽. Срок подтверждения: 3 дня (таймер обрабатывается ролью system).

| Текущее состояние | Действие | Роль | Условие перехода | Новое состояние |
|---|---|---|---|---|
| new | assign | dispatcher | переданы master и contractor | assigned |
| new | return | dispatcher | указан comment | returned |
| new | reject | dispatcher | указан comment | rejected |
| new | cancel | resident | true | cancelled |
| returned | resubmit | resident | true | new |
| returned | cancel | resident | true | cancelled |
| assigned | inspect | master | contractor_confirmed = false | assigned |
| assigned | inspect | master | contractor_confirmed = true AND estimate ≤ 30000 | awaiting_confirmation |
| assigned | inspect | master | contractor_confirmed = true AND estimate > 30000 | awaiting_approval |
| assigned | confirm_visit | contractor | inspection_result не заполнен | assigned |
| assigned | confirm_visit | contractor | inspection_result заполнен AND estimate ≤ 30000 | awaiting_confirmation |
| assigned | confirm_visit | contractor | inspection_result заполнен AND estimate > 30000 | awaiting_approval |
| assigned | cancel | resident | true | cancelled |
| awaiting_approval | approve | dispatcher | true | awaiting_confirmation |
| awaiting_approval | reject_estimate | dispatcher | указан comment | rejected |
| awaiting_approval | cancel | resident | true | cancelled |
| awaiting_confirmation | confirm | resident | true | in_progress |
| awaiting_confirmation | expire | system | таймер: 3 дня истёк | expired |
| awaiting_confirmation | cancel | resident | true | cancelled |
| in_progress | complete_work | contractor | true | completed |

## Состояния

| Код | Название | Описание |
|---|---|---|
| new | Новое | Обращение зарегистрировано и ждёт проверки диспетчером. |
| returned | Возвращено | Обращение возвращено жителю для дополнения. |
| assigned | Назначено | Назначены мастер и подрядчик; выполняются осмотр и подтверждение выезда. |
| awaiting_approval | Ожидает согласования | Смета выше 30 000 ₽ ждёт решения диспетчера. |
| awaiting_confirmation | Ожидает подтверждения | План работ отправлен жителю; действует срок 3 дня. |
| in_progress | В работе | Житель подтвердил план, подрядчик выполняет работы. |
| completed | Выполнено | Работы выполнены; обращение закрыто (успешное завершение). |
| rejected | Отклонено | Обращение или смета отклонены диспетчером (отказ). |
| cancelled | Отменено | Житель отменил обращение (отмена). |
| expired | Закрыто по сроку | Житель не подтвердил план за 3 дня (закрытие по сроку). |
