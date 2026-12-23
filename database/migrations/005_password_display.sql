-- Учебный режим по явному требованию: исходный пароль виден читателю dbo.users.
-- Для рабочих систем открытое хранение паролей не подходит.
IF COL_LENGTH(N'dbo.users', N'password_display') IS NULL
    ALTER TABLE dbo.users ADD password_display NVARCHAR(128) NULL;
GO
