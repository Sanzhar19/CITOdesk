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
