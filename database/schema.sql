-- Microsoft SQL Server 2016+. Открыть в SSMS и выполнить целиком (F5).
-- Создаёт только базу CITOdesk и таблицу dbo.users, существующие данные сохраняет.
USE [master];
GO
IF DB_ID(N'CITOdesk') IS NULL
    EXEC(N'CREATE DATABASE [CITOdesk]');
GO
USE [CITOdesk];
GO
IF OBJECT_ID(N'dbo.users', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.users (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_users PRIMARY KEY,
        name NVARCHAR(120) NOT NULL,
        email VARCHAR(254) COLLATE Latin1_General_100_CI_AS NOT NULL,
        password_hash CHAR(64) NOT NULL,
        password_salt CHAR(32) NOT NULL,
        password_iterations INT NOT NULL,
        phone NVARCHAR(40) NOT NULL CONSTRAINT DF_users_phone DEFAULT N'',
        position NVARCHAR(120) NOT NULL CONSTRAINT DF_users_position DEFAULT N'',
        department NVARCHAR(120) NOT NULL CONSTRAINT DF_users_department DEFAULT N'',
        created_at DATETIME2(0) NOT NULL CONSTRAINT DF_users_created DEFAULT SYSUTCDATETIME(),
        role NVARCHAR(20) NOT NULL CONSTRAINT DF_users_role DEFAULT N'employee',
        email_verified BIT NOT NULL CONSTRAINT DF_users_email_verified DEFAULT 0,
        CONSTRAINT UQ_users_email UNIQUE (email),
        CONSTRAINT CK_users_role CHECK (role IN (N'admin', N'employee')),
        CONSTRAINT CK_users_iterations CHECK (password_iterations > 0)
    );
END;
GO
-- Обновление базы предыдущей версии без удаления пользователей.
IF COL_LENGTH(N'dbo.users', N'role') IS NULL
    ALTER TABLE dbo.users ADD role NVARCHAR(20) NOT NULL
        CONSTRAINT DF_users_role DEFAULT N'employee' WITH VALUES;
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_users_role' AND parent_object_id = OBJECT_ID(N'dbo.users'))
    ALTER TABLE dbo.users ADD CONSTRAINT CK_users_role CHECK (role IN (N'admin', N'employee'));
GO
IF COL_LENGTH(N'dbo.users', N'email_verified') IS NULL
    ALTER TABLE dbo.users ADD email_verified BIT NOT NULL
        CONSTRAINT DF_users_email_verified DEFAULT 0 WITH VALUES;
GO
-- Для отдельной учётной записи приложения администратор выдаёт права
-- SELECT, INSERT, UPDATE на dbo.users. Смотрите README.md.

-- Выполнять в базе CITOdesk. Повторный запуск сохраняет существующие данные.
IF OBJECT_ID(N'dbo.patients', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.patients (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_patients PRIMARY KEY,
        name NVARCHAR(120) NOT NULL,
        iin VARCHAR(12) NOT NULL CONSTRAINT UQ_patients_iin UNIQUE,
        birth_date DATE NOT NULL,
        sex NVARCHAR(20) NOT NULL,
        phone NVARCHAR(40) NOT NULL CONSTRAINT DF_patients_phone DEFAULT N'',
        insurer NVARCHAR(120) NOT NULL CONSTRAINT DF_patients_insurer DEFAULT N'',
        insurance_limit DECIMAL(12,2) NOT NULL CONSTRAINT DF_patients_limit DEFAULT 0,
        balance DECIMAL(12,2) NOT NULL CONSTRAINT DF_patients_balance DEFAULT 0,
        blood_group NVARCHAR(30) NOT NULL,
        allergies NVARCHAR(2000) NOT NULL CONSTRAINT DF_patients_allergies DEFAULT N'',
        chronic_conditions NVARCHAR(2000) NOT NULL CONSTRAINT DF_patients_chronic DEFAULT N'',
        revision INT NOT NULL CONSTRAINT DF_patients_revision DEFAULT 1,
        created_at DATETIME2(0) NOT NULL CONSTRAINT DF_patients_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_patients_iin CHECK (LEN(iin)=12 AND iin NOT LIKE '%[^0-9]%'),
        CONSTRAINT CK_patients_money CHECK (insurance_limit>=0 AND balance>=0 AND balance<=insurance_limit),
        CONSTRAINT CK_patients_sex CHECK (sex IN (N'Не указано',N'Мужской',N'Женский'))
    );
    CREATE INDEX IX_patients_name ON dbo.patients(name);
END;
GO
IF OBJECT_ID(N'dbo.doctors', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.doctors (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_doctors PRIMARY KEY,
        name NVARCHAR(120) NOT NULL,
        specialty NVARCHAR(120) NOT NULL,
        room NVARCHAR(120) NOT NULL CONSTRAINT DF_doctors_room DEFAULT N''
    );
END;
GO
IF OBJECT_ID(N'dbo.appointments', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.appointments (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_appointments PRIMARY KEY,
        patient_id INT NOT NULL CONSTRAINT FK_appointments_patient REFERENCES dbo.patients(id),
        doctor_id INT NOT NULL CONSTRAINT FK_appointments_doctor REFERENCES dbo.doctors(id),
        starts_at DATETIME2(0) NOT NULL,
        duration_minutes INT NOT NULL CONSTRAINT DF_appointments_duration DEFAULT 30,
        reason NVARCHAR(2000) NOT NULL CONSTRAINT DF_appointments_reason DEFAULT N'',
        status NVARCHAR(20) NOT NULL CONSTRAINT DF_appointments_status DEFAULT N'scheduled',
        revision INT NOT NULL CONSTRAINT DF_appointments_revision DEFAULT 1,
        created_by INT NOT NULL CONSTRAINT FK_appointments_user REFERENCES dbo.users(id),
        created_at DATETIME2(0) NOT NULL CONSTRAINT DF_appointments_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_appointments_status CHECK(status IN (N'scheduled',N'completed',N'cancelled')),
        CONSTRAINT CK_appointments_duration CHECK(duration_minutes=30)
    );
    CREATE INDEX IX_appointments_doctor_time ON dbo.appointments(doctor_id,starts_at) INCLUDE(status,patient_id,duration_minutes);
    CREATE INDEX IX_appointments_patient_time ON dbo.appointments(patient_id,starts_at) INCLUDE(status,doctor_id);
END;
GO

-- Учебный режим по явному требованию: исходный пароль виден читателю dbo.users.
-- Для рабочих систем открытое хранение паролей не подходит.
IF COL_LENGTH(N'dbo.users', N'password_display') IS NULL
    ALTER TABLE dbo.users ADD password_display NVARCHAR(128) NULL;
GO

-- Выполняется после предыдущей схемы. Существующие карточки сохраняются.
IF OBJECT_ID(N'dbo.catalog',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.catalog (
  id INT IDENTITY PRIMARY KEY, name NVARCHAR(120) NOT NULL,
  kind NVARCHAR(20) NOT NULL CHECK(kind IN(N'service',N'medicine')),
  price DECIMAL(12,2) NOT NULL CHECK(price>=0), stock INT NOT NULL DEFAULT 0 CHECK(stock>=0),
  active BIT NOT NULL DEFAULT 1, revision INT NOT NULL DEFAULT 1
 );
END;
GO
IF OBJECT_ID(N'dbo.invoices',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.invoices (
  id INT IDENTITY PRIMARY KEY, request_key VARCHAR(36) NOT NULL UNIQUE,
  appointment_id INT NOT NULL REFERENCES dbo.appointments(id),
  patient_id INT NOT NULL REFERENCES dbo.patients(id),
  total DECIMAL(12,2) NOT NULL CHECK(total>=0),
  insurance DECIMAL(12,2) NOT NULL CHECK(insurance>=0),
  cash DECIMAL(12,2) NOT NULL CHECK(cash>=0),
  status NVARCHAR(20) NOT NULL DEFAULT N'posted' CHECK(status IN(N'posted',N'refunded')),
  created_by INT NOT NULL REFERENCES dbo.users(id), created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
  refund_reason NVARCHAR(1000) NOT NULL DEFAULT N'',
  CHECK(total=insurance+cash)
 );
 CREATE UNIQUE INDEX UX_invoice_active_appointment ON dbo.invoices(appointment_id) WHERE status=N'posted';
 CREATE TABLE dbo.invoice_lines (
  id INT IDENTITY PRIMARY KEY, invoice_id INT NOT NULL REFERENCES dbo.invoices(id),
  catalog_id INT NOT NULL REFERENCES dbo.catalog(id), name NVARCHAR(120) NOT NULL,
  kind NVARCHAR(20) NOT NULL, quantity INT NOT NULL CHECK(quantity>0),
  price DECIMAL(12,2) NOT NULL CHECK(price>=0), amount DECIMAL(12,2) NOT NULL CHECK(amount>=0),
  CHECK(amount=quantity*price)
 );
END;
GO
IF OBJECT_ID(N'dbo.audit_log',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.audit_log (
  id INT IDENTITY PRIMARY KEY, user_id INT NULL REFERENCES dbo.users(id),
  action NVARCHAR(80) NOT NULL, details NVARCHAR(2000) NOT NULL,
  created_at DATETIME2 NOT NULL DEFAULT GETDATE()
 );
 CREATE INDEX IX_audit_date ON dbo.audit_log(created_at,user_id);
END;
GO
IF COL_LENGTH(N'dbo.users',N'doctor_id') IS NULL
 ALTER TABLE dbo.users ADD doctor_id INT NULL REFERENCES dbo.doctors(id);
GO
IF EXISTS(SELECT 1 FROM sys.check_constraints WHERE name=N'CK_users_role')
 ALTER TABLE dbo.users DROP CONSTRAINT CK_users_role;
GO
ALTER TABLE dbo.users ADD CONSTRAINT CK_users_role CHECK(role IN(N'admin',N'employee',N'registry',N'callcenter',N'doctor',N'pharmacy'));
GO

IF COL_LENGTH(N'dbo.doctors',N'consultation_fee') IS NULL
 ALTER TABLE dbo.doctors ADD consultation_fee DECIMAL(12,2) NOT NULL DEFAULT 5000 CHECK(consultation_fee>=0);
GO

-- Экспертная оценка. Повторный запуск сохраняет существующие данные.
IF OBJECT_ID(N'dbo.expert_sessions',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.expert_sessions (
  id INT IDENTITY PRIMARY KEY, user_id INT NOT NULL REFERENCES dbo.users(id),
  recommendation NVARCHAR(500) NOT NULL, explanation NVARCHAR(4000) NOT NULL,
  created_at DATETIME2(0) NOT NULL DEFAULT GETDATE()
 );
 CREATE TABLE dbo.expert_criteria (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  criterion NVARCHAR(120) NOT NULL, weight INT NOT NULL CHECK(weight BETWEEN 0 AND 100),
  PRIMARY KEY(session_id,criterion)
 );
 CREATE TABLE dbo.expert_scores (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  expert NVARCHAR(120) NOT NULL, alternative NVARCHAR(120) NOT NULL,
  criterion NVARCHAR(120) NOT NULL, score INT NOT NULL CHECK(score BETWEEN 1 AND 10),
  PRIMARY KEY(session_id,expert,alternative,criterion)
 );
 CREATE TABLE dbo.expert_results (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  alternative NVARCHAR(120) NOT NULL, place INT NOT NULL, total DECIMAL(6,4) NOT NULL,
  PRIMARY KEY(session_id,alternative)
 );
END;
GO
