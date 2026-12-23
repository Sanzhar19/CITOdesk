USE [CITOdesk];
GO
IF COL_LENGTH(N'dbo.users', N'email_verified') IS NULL
    ALTER TABLE dbo.users ADD email_verified BIT NOT NULL
        CONSTRAINT DF_users_email_verified DEFAULT 0 WITH VALUES;
GO
