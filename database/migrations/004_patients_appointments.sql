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
