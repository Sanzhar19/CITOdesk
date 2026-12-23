USE [CITOdesk];
GO
SELECT id, name AS [Сотрудник], email AS [Почта],
       password_display AS [Пароль],
       CASE WHEN password_display IS NULL THEN N'Заполнится после успешного входа'
            ELSE N'Доступен' END AS [Состояние]
FROM dbo.users ORDER BY id;
