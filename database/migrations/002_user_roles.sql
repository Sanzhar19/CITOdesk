-- Для уже созданной базы. Выполнить администратором базы в SSMS (F5).
USE [CITOdesk];
GO
IF COL_LENGTH(N'dbo.users', N'role') IS NULL
    ALTER TABLE dbo.users ADD role NVARCHAR(20) NOT NULL
        CONSTRAINT DF_users_role DEFAULT N'employee' WITH VALUES;
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_users_role' AND parent_object_id = OBJECT_ID(N'dbo.users'))
    ALTER TABLE dbo.users ADD CONSTRAINT CK_users_role CHECK (role IN (N'admin', N'employee'));
GO
-- Все существующие пользователи остаются сотрудниками.
-- Первого администратора создайте командой python -m tools.create_admin.
