# Архитектура ЛР4

Основа — модульный монолит из отчёта ЛР2 и ADR-001–ADR-008. Один процесс приложения на Django отвечает за серверную отрисовку, PostgreSQL 16 хранит данные в отдельных схемах, а внешние системы подключаются через адаптеры. В этой редакции уточнены только интерфейсы проверок доступа.

## Интерфейсы проверок

| Интерфейс | Владелец | Операции | Карточки |
|---|---|---|---|
| IAccessCheck | Пользователи и доступ | `hasRole(user, role, department)`, `isModerator(user, department)`, `canSeeReport(user, department)`, `canSeePersonalData(actor, department, teaches_student=False)`. Факт преподавания студенту передаёт веб-слой после проверки через IClasses. | TASK-025 |
| IClasses | Классы | `isTeacherOf(user, class)`, `isStudentOf(user, class)`, `getClassesOf(user)`. Проверки читают данные класса через собственный репозиторий. | TASK-031 |
| IProjects, права | Проекты | `canUpload(user, class)`, `canViewProject(user, project)`, `canEditProject(user, project)`. Для загрузки нужно членство в выбранном классе с ролью студента. Архив скрывает карточку и файл, даже при `approved`. | TASK-036, TASK-037 |
| IProjects, операции | Проекты | Модерация использует `getForUpdate`, `changeStatus`, `setRating`, `setBestMark`, `addComment`. Веб-слой вызывает `reassignModerator` при передаче проектов. | TASK-044, TASK-046 |

Проверка роли и её области относится к IAccessCheck, проверка членства — к IClasses, проверка автора, статуса и архива — к IProjects. Допустимые зависимости: IClasses → IAccessCheck, IProjects → IClasses и IAccessCheck. Веб-слой объединяет ответы для ФТ-30. Проверки выполняются до выдачи защищённых данных и до записи. По ДП-04 полномочие `isModerator` есть также у администратора в пределах его области. Для проверки конкретного назначения используется `hasRole`. Схемы и ответственность других модулей берутся из ЛР2.

## Решения

- ADR-001–ADR-008. Исходная архитектура ЛР2.
- [ADR-009](adr/ADR-009.md). Границы ролевых и объектных проверок для TASK-025, TASK-031 и TASK-037.
